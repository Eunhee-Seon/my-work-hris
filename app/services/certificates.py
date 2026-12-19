"""Employment / career certificates. request -> review -> approve -> frozen payload (+sha256) -> PDF rendered from payload.

Policy (2026-12-12): employment certificate only for employees employed on the issue date (on-leave allowed, optional
'휴직 중' line); basis date = issue date only. Career certificate for current and former employees; end shown as
exit effective date - 1 day. Excludes exit reason / pay / sensitive data. DEMO watermark, fictional company, no seal.
"""
from __future__ import annotations

import hashlib
import json
import uuid
from datetime import date, timedelta

from ..auth import Principal
from ..db import now_utc, transaction
from .audit import audit, row
from .corehr import HRValidationError
from .people import business_date, status_at

COMPANY = {"KO": "넥소라 컴퓨팅 (가상 회사)", "EN": "NEXORA Computing (fictional company)"}


def _minus1(d: str) -> str:
    return (date.fromisoformat(d) - timedelta(days=1)).isoformat()


def eligibility(conn, eid: str, ctype: str, today: str, period_start=None, period_end=None) -> tuple[bool, str]:
    sp = conn.execute("SELECT * FROM employment_spells WHERE employee_id=? ORDER BY hire_date", (eid,)).fetchall()
    if not sp:
        return False, "고용 이력 없음"
    if ctype == "EMPLOYMENT":
        st = status_at(conn, eid, today)
        if st not in ("ACTIVE", "ON_LEAVE"):
            return False, f"발급일({today}) 기준 재직자가 아님 — 경력증명서를 이용"
        return True, st
    if ctype == "CAREER":
        if sp[0]["hire_date"] > today:
            return False, "입사 전"
        if period_start and period_end and period_end < period_start:
            return False, "요청 기간 오류"
        return True, "OK"
    return False, "유형 오류"


def build_payload(conn, req: dict, today: str) -> dict:
    eid = req["employee_id"]
    lang = req["language"]
    e = row(conn, "employees", "employee_id", eid)
    spells = [dict(r) for r in conn.execute("SELECT * FROM employment_spells WHERE employee_id=? ORDER BY hire_date", (eid,))]
    base = {"certificate_type": req["type"], "language": lang, "company": COMPANY[lang], "issue_date": today,
            "employee": {"name": e["display_name"], "employee_id": eid}, "purpose": req["purpose"], "synthetic_demo": True}
    if req["type"] == "EMPLOYMENT":
        sp = spells[-1]
        a = conn.execute("""SELECT a.org_id, a.job_title, v.org_name FROM assignments a JOIN organization_versions v ON v.org_id=a.org_id
            AND v.valid_from<=:d AND (v.valid_to IS NULL OR :d<v.valid_to) WHERE a.employee_id=:e AND a.assignment_type='PRIMARY'
            AND a.valid_from<=:d AND (a.valid_to IS NULL OR :d<a.valid_to)""", {"e": eid, "d": today}).fetchone()
        pos = [r["role"] for r in conn.execute("""SELECT role FROM org_leadership WHERE employee_id=? AND valid_from<=? AND (valid_to IS NULL OR ?<valid_to)""", (eid, today, today))]
        base["employment"] = {"basis_date": today, "hire_date": sp["hire_date"], "org_name": a["org_name"], "job_title": a["job_title"],
                              "position": ", ".join(pos) or None, "status": "EMPLOYED"}
        if req["show_leave_status"] and status_at(conn, eid, today) == "ON_LEAVE":
            base["employment"]["status"] = "EMPLOYED_ON_LEAVE"
        return base
    # CAREER: rebuild intervals from history, intersect with requested period
    ps, pe = req["period_start"], req["period_end"]
    segs = []
    types = ("PRIMARY", "CONCURRENT") if req["include_concurrent"] else ("PRIMARY",)
    rows = conn.execute(f"""SELECT a.*, COALESCE((SELECT org_name FROM organization_versions v WHERE v.org_id=a.org_id AND v.valid_from<=a.valid_from
            AND (v.valid_to IS NULL OR a.valid_from<v.valid_to)), a.org_id) org_name
        FROM assignments a WHERE employee_id=? AND assignment_type IN ({','.join('?'*len(types))}) ORDER BY valid_from""", (eid, *types)).fetchall()
    for a in rows:
        start, end_excl = a["valid_from"], a["valid_to"] or _plus1(today)
        if ps:
            start = max(start, ps)
        if pe:
            end_excl = min(end_excl, _plus1(pe))
        end_excl = min(end_excl, _plus1(today))
        if start >= end_excl:
            continue
        # position inside this segment: only where leadership history covers it; otherwise blank (never inferred)
        roles = [r["role"] for r in conn.execute("""SELECT role FROM org_leadership WHERE employee_id=? AND org_id=? AND valid_from<=? AND (valid_to IS NULL OR ?<valid_to)""",
                                                 (eid, a["org_id"], start, start))]
        segs.append({"from": start, "to": _minus1(end_excl), "org_name": a["org_name"], "job_title": a["job_title"],
                     "position": ", ".join(roles) or None, "assignment_type": a["assignment_type"], "source_id": a["assignment_id"]})
    base["career"] = {"period_start": ps, "period_end": pe,
                      "employment_spells": [{"hire_date": s["hire_date"],
                                             "last_working_day": _minus1(s["exit_date"]) if s["exit_date"] and s["exit_date"] <= today else None}
                                            for s in spells],
                      "segments": segs, "note": "직책 이력이 없는 구간은 공란(추정하지 않음)"}
    return base


def _plus1(d: str) -> str:
    return (date.fromisoformat(d) + timedelta(days=1)).isoformat()


def canonical(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _checked(conn, user: Principal, body: dict) -> tuple[str, str]:
    """Same permission + eligibility rules for a request and for its preview. Returns (employee_id, today)."""
    eid = body.get("employee_id") or user.employee_id
    if eid != user.employee_id and not user.can("cert.issue"):
        raise PermissionError("cert.issue")
    if eid == user.employee_id and not (user.can("cert.request") or user.can("cert.issue")):
        raise PermissionError("cert.request")
    if body.get("type") not in ("EMPLOYMENT", "CAREER") or body.get("language") not in ("KO", "EN") or not body.get("purpose"):
        raise HRValidationError("type(EMPLOYMENT|CAREER), language(KO|EN), purpose 필수")
    today = business_date(conn)
    if body["type"] == "EMPLOYMENT" and body.get("basis_date") and body["basis_date"] != today:
        raise HRValidationError("재직증명서는 발급일 기준만 가능(과거/임의 기준일 불가)")
    ok, why = eligibility(conn, eid, body["type"], today, body.get("period_start"), body.get("period_end"))
    if not ok:
        raise HRValidationError(why)
    return eid, today


def preview(conn, user: Principal, body: dict) -> dict:
    """What the certificate would contain if issued today. Reads only — no request, no issue, no number, no audit row."""
    eid, today = _checked(conn, user, body)
    req = {"employee_id": eid, "type": body["type"], "language": body["language"], "purpose": str(body["purpose"])[:200],
           "period_start": body.get("period_start"), "period_end": body.get("period_end"),
           "include_concurrent": bool(body.get("include_concurrent")), "show_leave_status": bool(body.get("show_leave_status"))}
    p = build_payload(conn, req, today)
    p["certificate_no"], p["preview"] = ("미리보기" if body["language"] == "KO" else "PREVIEW"), True
    return p


def request_certificate(conn, user: Principal, body: dict) -> dict:
    eid, today = _checked(conn, user, body)
    rid = "CRQ-" + uuid.uuid4().hex[:10]
    with transaction(conn):
        conn.execute("""INSERT INTO certificate_requests(request_id,employee_id,type,purpose,language,period_start,period_end,include_concurrent,
            show_leave_status,status,requester_user_id,requested_at) VALUES (?,?,?,?,?,?,?,?,?, 'REQUESTED',?,?)""",
                     (rid, eid, body["type"], body["purpose"][:200], body["language"], body.get("period_start"), body.get("period_end"),
                      int(bool(body.get("include_concurrent"))), int(bool(body.get("show_leave_status"))), user.user_id, now_utc()))
        audit(conn, user.user_id, "CERT_REQUEST", "certificate_requests", rid, None, body, correlation_id=rid)
    return row(conn, "certificate_requests", "request_id", rid)


def _next_no(conn, year: int) -> str:
    r = conn.execute("SELECT last_seq FROM certificate_sequences WHERE year=?", (year,)).fetchone()
    seq = (r[0] if r else 0) + 1
    conn.execute("INSERT INTO certificate_sequences VALUES (?,?) ON CONFLICT(year) DO UPDATE SET last_seq=excluded.last_seq", (year, seq))
    return f"DEMO-{year}-{seq:05d}"


def _issue(conn, user, req, replaces=None):
    today = business_date(conn)
    payload = build_payload(conn, req, today)
    tv = conn.execute("SELECT value FROM app_settings WHERE key='cert_template_version'").fetchone()[0]
    no = _next_no(conn, int(today[:4]))
    payload["certificate_no"] = no
    payload["template_version"] = tv
    if replaces:
        payload["replaces_certificate_no"] = replaces["certificate_no"]
    text = canonical(payload)
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    iid = "CIS-" + uuid.uuid4().hex[:10]
    conn.execute("INSERT INTO certificate_issues VALUES (?,?,?,?,?,?,?,?,'ISSUED',?,NULL,NULL)",
                 (iid, req["request_id"], no, now_utc(), user.user_id, text, tv, digest, replaces and replaces["issue_id"]))
    audit(conn, user.user_id, "CERT_ISSUE", "certificate_issues", iid, None, {"certificate_no": no, "hash": digest}, correlation_id=req["request_id"])
    return iid


def review(conn, user: Principal, request_id: str, approve: bool, reason: str | None) -> dict:
    if not user.can("cert.review"):
        raise PermissionError("cert.review")
    req = row(conn, "certificate_requests", "request_id", request_id)
    if not req or req["status"] != "REQUESTED":
        raise HRValidationError("검토 대기 요청이 아님")
    if req["requester_user_id"] == user.user_id:
        raise HRValidationError("요청자 본인은 승인할 수 없음")
    with transaction(conn):
        if not approve:
            if not reason:
                raise HRValidationError("반려 사유 필수")
            conn.execute("UPDATE certificate_requests SET status='REJECTED', reviewer_user_id=?, reviewed_at=?, decision_reason=? WHERE request_id=?",
                         (user.user_id, now_utc(), reason, request_id))
            audit(conn, user.user_id, "CERT_REJECT", "certificate_requests", request_id, None, {"reason": reason}, correlation_id=request_id)
            return row(conn, "certificate_requests", "request_id", request_id)
        ok, why = eligibility(conn, req["employee_id"], req["type"], business_date(conn), req["period_start"], req["period_end"])
        if not ok:
            raise HRValidationError(why)
        conn.execute("UPDATE certificate_requests SET status='ISSUED', reviewer_user_id=?, reviewed_at=?, decision_reason=? WHERE request_id=?",
                     (user.user_id, now_utc(), reason, request_id))
        _issue(conn, user, req)
    return row(conn, "certificate_requests", "request_id", request_id)


def reissue(conn, user: Principal, issue_id: str, reason: str) -> dict:
    if not user.can("cert.issue"):
        raise PermissionError("cert.issue")
    old = row(conn, "certificate_issues", "issue_id", issue_id)
    if not old or old["status"] != "ISSUED" or not reason:
        raise HRValidationError("재발급 가능한 발급건이 아니거나 사유 누락")
    req = row(conn, "certificate_requests", "request_id", old["request_id"])
    with transaction(conn):
        conn.execute("UPDATE certificate_issues SET status='SUPERSEDED', reason=? WHERE issue_id=?", (reason, issue_id))
        new = _issue(conn, user, req, replaces=old)
    return row(conn, "certificate_issues", "issue_id", new)


def revoke(conn, user: Principal, issue_id: str, reason: str) -> dict:
    if not user.can("cert.issue"):
        raise PermissionError("cert.issue")
    old = row(conn, "certificate_issues", "issue_id", issue_id)
    if not old or old["status"] != "ISSUED" or not reason:
        raise HRValidationError("취소 가능한 발급건이 아니거나 사유 누락")
    with transaction(conn):
        conn.execute("UPDATE certificate_issues SET status='REVOKED', revoked_at=?, reason=? WHERE issue_id=?", (now_utc(), reason, issue_id))
        audit(conn, user.user_id, "CERT_REVOKE", "certificate_issues", issue_id, {"status": "ISSUED"}, {"status": "REVOKED", "reason": reason}, correlation_id=old["request_id"])
    return row(conn, "certificate_issues", "issue_id", issue_id)


def can_view_issue(conn, user: Principal, issue: dict) -> bool:
    req = row(conn, "certificate_requests", "request_id", issue["request_id"])
    return user.can("cert.issue") or user.can("cert.review") or (user.employee_id is not None and req["employee_id"] == user.employee_id)
