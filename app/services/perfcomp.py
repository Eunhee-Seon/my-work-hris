"""Performance <-> compensation integration (V2_PERFORMANCE_COMPENSATION_SPEC).

Principles kept in code:
- Links between a review and a pay decision are explicit rows only. Adjacent years are never auto-linked; unlinked = '미연계'.
- No grade -> raise / PBB-rate policy is assumed (app_settings grade_to_comp_policy = NONE): nothing is computed from a grade.
- Base salary is never overwritten: changes close the current row and append a new one (corehr.apply_comp_change).
- Patent/publication counts are evidence for a reviewer, never a score.
- Every section is re-checked on the server with the same rules as Employee 360.
"""
from __future__ import annotations

import json
import statistics
import uuid
from datetime import date, timedelta

from ..auth import Principal
from ..db import now_utc, transaction
from .audit import audit, row
from .corehr import HRValidationError, _active_spell, _need, _next_id, apply_comp_change

GRADES_DEFAULT = "S,A,B,C,D"
EVIDENCE_TYPES = ("PATENT", "PUBLICATION", "PROJECT", "ACHIEVEMENT", "AWARD")
ACH_TYPES = {"PROJECT": "프로젝트 수행·완료", "PRODUCT": "제품 개발 성과", "BUSINESS": "사업·매출 기여", "IMPROVEMENT": "업무 개선·비용 절감",
             "ORG_CONTRIBUTION": "주요 조직 기여", "PRESENTATION": "학회 발표", "OTHER": "기타 업무성과"}
DISC_STAGES = {"CONSULTATION": "단순 상담", "GRIEVANCE": "고충 접수", "INVESTIGATION": "조사 중", "CONFIRMED": "확정 징계",
               "CLOSED_NO_ACTION": "조치 없음 종결", "CANCELLED": "취소"}


# ------------------------------------------------------------------ helpers
def _today(conn):
    from .people import business_date
    return business_date(conn)


def _setting(conn, key, default=None):
    r = conn.execute("SELECT value FROM app_settings WHERE key=?", (key,)).fetchone()
    return r[0] if r else default


def grades(conn) -> list[str]:
    return [g.strip() for g in (_setting(conn, "review_grade_scale", GRADES_DEFAULT) or GRADES_DEFAULT).split(",") if g.strip()]


def _sections(conn, user: Principal, eid: str) -> set[str]:
    return user.sections_for(conn, eid, _today(conn))


def _require_section(conn, user, eid, section):
    if section not in _sections(conn, user, eid):
        raise PermissionError(section)


def _names(conn, ids) -> dict:
    ids = [i for i in ids if i]
    if not ids:
        return {}
    q = ",".join("?" * len(ids))
    return {r["employee_id"]: r["display_name"] for r in conn.execute(f"SELECT employee_id, display_name FROM employees WHERE employee_id IN ({q})", ids)}


def _user_name(conn, uid):
    if not uid:
        return None
    r = conn.execute("SELECT display_name FROM users WHERE user_id=?", (uid,)).fetchone()
    return r[0] if r else uid


def _period(conn, rv) -> tuple[str, str]:
    d = row(conn, "review_details", "review_id", rv["review_id"])
    if d:
        return d["period_start"], d["period_end"]
    return f"{rv['year']}-01-01", f"{rv['year']}-12-31"           # review_cycle = ANNUAL_CALENDAR_YEAR


def _assignment_at(conn, eid, d):
    """Primary org/job on date d, or the last one before it (exited employees)."""
    a = conn.execute("""SELECT a.org_id, a.job_title, COALESCE((SELECT v.org_name FROM organization_versions v WHERE v.org_id=a.org_id
                        AND v.valid_from<=? AND (v.valid_to IS NULL OR ?<v.valid_to)), a.org_id) org_name
                        FROM assignments a WHERE employee_id=? AND assignment_type='PRIMARY' AND valid_from<=? ORDER BY valid_from DESC LIMIT 1""",
                     (d, d, eid, d)).fetchone()
    return dict(a) if a else None


def _comp_at(conn, eid, d):
    r = conn.execute("SELECT * FROM compensation_history WHERE employee_id=? AND valid_from<=? AND (valid_to IS NULL OR ?<valid_to)", (eid, d, d)).fetchone()
    return dict(r) if r else None


def _pct(before, after):
    if not before or before.get("currency") != after.get("currency") or not before.get("annual_base"):
        return None
    return round((after["annual_base"] - before["annual_base"]) / before["annual_base"] * 100, 2)


def _int_or_none(v, label):
    if v in (None, ""):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        raise HRValidationError(f"{label}: 숫자가 아님")
    if f != int(f) or f < 0:
        raise HRValidationError(f"{label}: 0 이상의 정수")
    return int(f)


# ------------------------------------------------------------------ comp change details (called from corehr.apply_comp_change)
def comp_types(conn) -> list[dict]:
    return [dict(r) for r in conn.execute("SELECT * FROM comp_change_types ORDER BY sort_order")]


def validate_comp_meta(conn, p: dict, eid: str, delta: int | None):
    types = p.get("change_types") or []
    if isinstance(types, str):
        types = [t for t in types.split(",") if t]
    if not types:
        raise HRValidationError("보상 변경 유형을 1개 이상 선택")
    valid = {r["code"] for r in conn.execute("SELECT code FROM comp_change_types")}
    bad = [t for t in types if t not in valid]
    if bad:
        raise HRValidationError(f"알 수 없는 변경 유형: {', '.join(bad)}")
    if len(set(types)) != len(types):
        raise HRValidationError("변경 유형 중복")
    amounts = p.get("reason_amounts") or None
    if amounts:
        if not isinstance(amounts, dict):
            raise HRValidationError("사유별 금액 형식 오류")
        clean = {}
        for k, v in amounts.items():
            if v in (None, ""):
                continue
            if k not in types:
                raise HRValidationError(f"사유별 금액의 유형 {k}이(가) 선택한 변경 유형에 없음")
            clean[k] = int(v)
        if clean and delta is not None and sum(clean.values()) != delta:
            raise HRValidationError(f"사유별 금액 합계 {sum(clean.values()):,} ≠ 기본연봉 변경액 {delta:,} (확인된 경우에만 입력)")
        amounts = clean or None
    rv = p.get("review_id") or None
    if rv:
        r = row(conn, "performance_reviews", "review_id", rv)
        if not r or r["employee_id"] != eid or r["status"] != "FINAL":
            raise HRValidationError("연계 평가는 같은 직원의 확정(FINAL) 평가만 가능")
    return types, amounts, rv


def insert_comp_details(conn, comp_id, eid, p, types, amounts, review_id, actor, cid):
    req = conn.execute("SELECT request_id, requested_by FROM hr_change_requests WHERE correlation_id=?", (cid,)).fetchone()
    conn.execute("""INSERT INTO comp_change_details(comp_id, employee_id, change_types, reason, reason_amounts, review_id, round_id, request_id,
                    requested_by, approved_by, doc_link, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                 (comp_id, eid, json.dumps(types), (p.get("reason") or "").strip() or None, json.dumps(amounts) if amounts else None, review_id,
                  p.get("round_id"), req and req["request_id"], req and req["requested_by"], actor, (p.get("doc_link") or "").strip() or None, now_utc()))
    audit(conn, actor, "COMP_CHANGE_DETAIL", "comp_change_details", comp_id, None, row(conn, "comp_change_details", "comp_id", comp_id), correlation_id=cid)


# ------------------------------------------------------------------ compensation views
def comp_history(conn, eid) -> list[dict]:
    """Every comp row with previous row, delta, pct (same currency only) and its explicit details/links."""
    rows = [dict(r) for r in conn.execute("SELECT * FROM compensation_history WHERE employee_id=? ORDER BY valid_from", (eid,))]
    det = {r["comp_id"]: dict(r) for r in conn.execute("SELECT * FROM comp_change_details WHERE employee_id=?", (eid,))}
    revs = {r["review_id"]: dict(r) for r in conn.execute("SELECT review_id, year, final_grade, status FROM performance_reviews WHERE employee_id=?", (eid,))}
    types = {t["code"]: t["name_ko"] for t in comp_types(conn)}
    prev = None
    for i, c in enumerate(rows):
        c["kind"] = "HIRE" if i == 0 else "CHANGE"
        c["prev_comp_id"] = prev and prev["comp_id"]
        c["prev_base"] = prev and prev["annual_base"]
        c["prev_currency"] = prev and prev["currency"]
        c["prev_pbb_target"] = prev and prev["annual_pbb_target"]
        c["delta"] = c["annual_base"] - prev["annual_base"] if prev and prev["currency"] == c["currency"] else None
        c["pct"] = _pct(prev, c) if prev else None
        c["pct_note"] = None if not prev or c["pct"] is not None else "통화가 달라 직접 비교 불가 — 산출 불가"
        d = det.get(c["comp_id"])
        c["detail"] = d and {**d, "change_types": json.loads(d["change_types"]), "type_names": [types.get(t, t) for t in json.loads(d["change_types"])],
                             "reason_amounts": json.loads(d["reason_amounts"]) if d["reason_amounts"] else None}
        rv = d and d["review_id"] and revs.get(d["review_id"])
        c["review"] = rv or None
        c["link_status"] = "HIRE" if i == 0 else ("LINKED" if rv else ("UNLINKED" if d else "UNKNOWN"))
        prev = c
    return rows


def comp_detail(conn, user: Principal, comp_id: str) -> dict:
    c = row(conn, "compensation_history", "comp_id", comp_id)
    if not c:
        raise LookupError(comp_id)
    _require_section(conn, user, c["employee_id"], "compensation")
    hist = comp_history(conn, c["employee_id"])
    me = next(h for h in hist if h["comp_id"] == comp_id)
    d = me["detail"] or {}
    out = {**me, "employee_id": c["employee_id"], "display_name": _names(conn, [c["employee_id"]]).get(c["employee_id"]),
           "requested_by_name": _user_name(conn, d.get("requested_by")), "approved_by_name": _user_name(conn, d.get("approved_by")),
           "round": d.get("round_id") and row(conn, "salary_rounds", "round_id", d["round_id"]),
           "note": None if me["detail"] or me["kind"] == "HIRE" else "시드 이력: 변경 사유·승인자·평가 연계 기록 없음 (미확인)"}
    if me["review"] and "performance" in _sections(conn, user, c["employee_id"]):
        out["review_link"] = me["review"]
    elif me["review"]:
        out["review_link"] = {"review_id": me["review"]["review_id"], "hidden": True}
    return out


def linkage(conn, user: Principal, eid: str) -> list[dict]:
    """Review year -> grade -> explicitly linked pay changes and PBB. No inference from adjacent years."""
    secs = _sections(conn, user, eid)
    see_perf, see_comp, see_bonus = "performance" in secs, "compensation" in secs, "bonus" in secs
    if not (see_perf and (see_comp or see_bonus)):
        return []
    revs = [dict(r) for r in conn.execute("SELECT * FROM performance_reviews WHERE employee_id=? ORDER BY year", (eid,))]
    if user.employee_id == eid and not (user.role_names & {"COMP_HR", "MANAGER", "HR_ADMIN", "HR_LEAD"}):
        revs = [r for r in revs if r["status"] == "FINAL"]
    hist = comp_history(conn, eid) if see_comp else []
    bon = {r["review_id"]: dict(r) for r in conn.execute("SELECT * FROM bonus_payments WHERE employee_id=?", (eid,))} if see_bonus else {}
    out = []
    for r in revs:
        linked = [h for h in hist if h["review"] and h["review"]["review_id"] == r["review_id"]]
        b = bon.get(r["review_id"])
        out.append({"review_id": r["review_id"], "year": r["year"], "status": r["status"], "final_grade": r["final_grade"],
                    "comp_changes": [{"comp_id": h["comp_id"], "valid_from": h["valid_from"], "reflect_year": int(h["valid_from"][:4]), "currency": h["currency"],
                                      "prev_base": h["prev_base"], "annual_base": h["annual_base"], "pct": h["pct"]} for h in linked],
                    "comp_status": "LINKED" if linked else ("PENDING" if r["status"] != "FINAL" else "UNLINKED"),
                    "bonus": b and {"payment_id": b["payment_id"], "amount": b["amount"], "currency": b["currency"], "status": b["payment_status"]}})
    return out


# ------------------------------------------------------------------ PBB payouts
def bonus_rows(conn, eid) -> list[dict]:
    out = []
    for b in conn.execute("""SELECT b.*, r.year, r.final_grade, d.target_amount, d.planned_date, d.paid_date, d.approved_by, d.note
                             FROM bonus_payments b JOIN performance_reviews r USING(review_id) LEFT JOIN bonus_payment_details d USING(payment_id)
                             WHERE b.employee_id=? ORDER BY r.year""", (eid,)):
        b = dict(b)
        if b["target_amount"] is None:                 # seed rows: target = annual PBB target valid at the end of the performance year
            c = _comp_at(conn, eid, f"{b['year']}-12-31")
            b["target_amount"] = c and c["currency"] == b["currency"] and c["annual_pbb_target"]
            b["target_basis"] = "성과연도 말일 유효 목표 PBB (시드 파생)"
        else:
            b["target_basis"] = "등록 시 입력"
        b["rate_pct"] = round(b["amount"] / b["target_amount"] * 100, 1) if b["target_amount"] else None
        b["paid_date"] = b["paid_date"] or (b["payment_date"] if b["payment_status"] == "PAID" else None)
        out.append(b)
    return out


def create_bonus(conn, user: Principal, body: dict) -> dict:
    if not user.can("comp.request"):
        raise PermissionError("comp.request")
    _need(body, "review_id", "amount", "payment_status")
    rv = row(conn, "performance_reviews", "review_id", body["review_id"])
    if not rv or rv["status"] != "FINAL":
        raise HRValidationError("PBB는 확정(FINAL) 평가에만 연결")
    eid = rv["employee_id"]
    _require_section(conn, user, eid, "bonus")
    if row(conn, "bonus_payments", "review_id", rv["review_id"]):
        raise HRValidationError(f"{rv['year']}년 평가에는 이미 PBB 지급 기록이 있음 (평가 1건당 1건)")
    if _setting(conn, "pbb_eligibility_rule") == "EMPLOYED_ON_JAN1_NEXT_YEAR" and not _active_spell(conn, eid, f"{rv['year'] + 1}-01-01"):
        raise HRValidationError(f"지급 요건 미충족: {rv['year'] + 1}-01-01 재직자가 아님 (결정 D3)")
    status = body["payment_status"]
    if status not in ("SCHEDULED", "PAID", "CANCELLED"):
        raise HRValidationError("지급 상태는 예정/지급/취소")
    amount = _int_or_none(body["amount"], "확정 지급액")
    planned, paid = body.get("planned_date") or None, body.get("paid_date") or None
    if status == "PAID" and not paid:
        raise HRValidationError("지급 완료는 실제 지급일 필요")
    if status != "PAID" and paid:
        raise HRValidationError("실제 지급일은 지급 완료일 때만")
    if not (planned or paid):
        raise HRValidationError("지급 예정일 또는 실제 지급일 필요")
    c = _comp_at(conn, eid, f"{rv['year']}-12-31")
    currency = body.get("currency") or (c and c["currency"])
    if not currency:
        raise HRValidationError("통화를 확인할 수 없음")
    target = _int_or_none(body.get("target_amount"), "목표 PBB") if body.get("target_amount") not in (None, "") else (c and c["currency"] == currency and c["annual_pbb_target"]) or None
    cid = uuid.uuid4().hex
    with transaction(conn):
        pid = _next_id(conn, "bonus_payments", "payment_id", "BP-APP-", 4)
        conn.execute("INSERT INTO bonus_payments(payment_id, employee_id, review_id, payment_date, currency, amount, payment_status, data_source) VALUES (?,?,?,?,?,?,?,?)",
                     (pid, eid, rv["review_id"], paid or planned, currency, amount, status, "APP"))
        conn.execute("INSERT INTO bonus_payment_details VALUES (?,?,?,?,?,?,?,?)",
                     (pid, target, planned, paid, (body.get("approved_by") or "").strip() or None, (body.get("note") or "").strip() or None, user.user_id, now_utc()))
        audit(conn, user.user_id, "BONUS_CREATE", "bonus_payments", pid, None, {**row(conn, "bonus_payments", "payment_id", pid), **row(conn, "bonus_payment_details", "payment_id", pid)}, correlation_id=cid)
    return row(conn, "bonus_payments", "payment_id", pid)


# ------------------------------------------------------------------ allowances
def add_allowance(conn, user: Principal, eid: str, body: dict) -> dict:
    if not user.can("comp.request"):
        raise PermissionError("comp.request")
    _require_section(conn, user, eid, "compensation")
    _need(body, "allowance_type", "monthly_amount", "valid_from")
    amt = _int_or_none(body["monthly_amount"], "월 금액")
    c = _comp_at(conn, eid, body["valid_from"])
    if not c or not _active_spell(conn, eid, body["valid_from"]):
        raise HRValidationError("시작일에 재직·보상 이력이 없음")
    with transaction(conn):
        aid = _next_id(conn, "allowances", "allowance_id", "AL-", 4)
        conn.execute("INSERT INTO allowances(allowance_id, employee_id, allowance_type, currency, monthly_amount, valid_from, valid_to, note, created_by, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                     (aid, eid, body["allowance_type"].strip(), c["currency"], amt, body["valid_from"], body.get("valid_to") or None, (body.get("note") or "").strip() or None, user.user_id, now_utc()))
        audit(conn, user.user_id, "ALLOWANCE_ADD", "allowances", aid, None, row(conn, "allowances", "allowance_id", aid), correlation_id=uuid.uuid4().hex)
    return row(conn, "allowances", "allowance_id", aid)


def end_allowance(conn, user: Principal, aid: str, body: dict) -> dict:
    a = row(conn, "allowances", "allowance_id", aid)
    if not a:
        raise LookupError(aid)
    if not user.can("comp.request"):
        raise PermissionError("comp.request")
    _require_section(conn, user, a["employee_id"], "compensation")
    _need(body, "valid_to")
    if body["valid_to"] <= a["valid_from"]:
        raise HRValidationError("종료일은 시작일 이후")
    with transaction(conn):
        conn.execute("UPDATE allowances SET valid_to=?, row_version=row_version+1 WHERE allowance_id=?", (body["valid_to"], aid))
        audit(conn, user.user_id, "ALLOWANCE_END", "allowances", aid, a, row(conn, "allowances", "allowance_id", aid), correlation_id=uuid.uuid4().hex)
    return row(conn, "allowances", "allowance_id", aid)


# ------------------------------------------------------------------ evidence (patents / publications / projects / achievements / awards)
def evidence_for(conn, eid: str, start: str | None = None, end: str | None = None) -> list[dict]:
    """All evidence an employee is linked to; `in_period` marks items whose event dates fall in [start, end]."""
    out = []
    def inp(*ds):
        return bool(start and end) and any(d and start <= d <= end for d in ds)
    for p in conn.execute("""SELECT p.*, i.inventor_order, (SELECT COUNT(*) FROM patent_inventors x WHERE x.patent_id=p.patent_id) n
                             FROM patent_inventors i JOIN patents p USING(patent_id) WHERE i.employee_id=?""", (eid,)):
        out.append({"type": "PATENT", "id": p["patent_id"], "title": p["title"], "date": p["filed_date"],
                    "dates": [["출원", p["filed_date"]]] + ([["등록", p["registered_date"]]] if p["registered_date"] else []),
                    "status": {"PENDING": "출원", "REGISTERED": "등록", "ABANDONED": "포기"}.get(p["status"], p["status"]),
                    "role": f"발명자 {p['inventor_order']}/{p['n']}", "in_period": inp(p["filed_date"], p["registered_date"])})
    for p in conn.execute("""SELECT p.*, a.author_order, (SELECT COUNT(*) FROM publication_authors x WHERE x.publication_id=p.publication_id) n
                             FROM publication_authors a JOIN publications p USING(publication_id) WHERE a.employee_id=?""", (eid,)):
        out.append({"type": "PUBLICATION", "id": p["publication_id"], "title": p["title"], "date": p["published_date"], "dates": [["게재", p["published_date"]]],
                    "status": p["venue"], "role": f"저자 {p['author_order']}/{p['n']}", "in_period": inp(p["published_date"])})
    for p in conn.execute("""SELECT m.*, p.name, p.status pstatus FROM project_members m JOIN research_projects p USING(project_id) WHERE m.employee_id=?""", (eid,)):
        overlap = bool(start and end) and p["start_date"] <= end and (p["end_date"] is None or p["end_date"] >= start)
        out.append({"type": "PROJECT", "id": p["project_id"], "title": p["name"], "date": p["start_date"],
                    "dates": [["참여", p["start_date"]]] + ([["종료", p["end_date"]]] if p["end_date"] else []),
                    "status": {"PLANNED": "계획", "ACTIVE": "진행", "CLOSED": "종료"}.get(p["pstatus"], p["pstatus"]), "role": p["role"], "in_period": overlap})
    for a in conn.execute("""SELECT a.*, m.role, m.member_order, (SELECT COUNT(*) FROM achievement_members x WHERE x.achievement_id=a.achievement_id) n
                             FROM achievement_members m JOIN achievements a USING(achievement_id) WHERE m.employee_id=?""", (eid,)):
        out.append({"type": "ACHIEVEMENT", "id": a["achievement_id"], "title": a["title"], "date": a["occurred_date"], "dates": [["발생", a["occurred_date"]]],
                    "status": {"IN_PROGRESS": "진행", "COMPLETED": "완료", "CANCELLED": "취소"}[a["status"]], "role": f"{a['role']} ({a['member_order']}/{a['n']})",
                    "subtype": ACH_TYPES.get(a["type"], a["type"]), "link": a["link"], "description": a["description"], "note": a["note"],
                    "in_period": inp(a["occurred_date"])})
    for a in conn.execute("SELECT * FROM awards WHERE employee_id=? AND status='ACTIVE'", (eid,)):
        out.append({"type": "AWARD", "id": a["award_id"], "title": f"{a['award_type']} — {a['reason']}", "date": a["award_date"], "dates": [["포상", a["award_date"]]],
                    "status": "포상", "role": "수상", "in_period": inp(a["award_date"])})
    names = dict(conn.execute("SELECT employee_id, display_name FROM employees"))
    for x in out:
        x["members"] = [{"employee_id": m, "name": names.get(m, m)} for m in _evidence_members(conn, x["type"], x["id"])]
    return sorted(out, key=lambda x: x["date"], reverse=True)


def _evidence_members(conn, etype, eid_):
    if etype == "PATENT":
        q = "SELECT employee_id FROM patent_inventors WHERE patent_id=? ORDER BY inventor_order"
    elif etype == "PUBLICATION":
        q = "SELECT employee_id FROM publication_authors WHERE publication_id=? ORDER BY author_order"
    elif etype == "PROJECT":
        q = "SELECT employee_id FROM project_members WHERE project_id=?"
    elif etype == "ACHIEVEMENT":
        q = "SELECT employee_id FROM achievement_members WHERE achievement_id=? ORDER BY member_order"
    else:
        q = "SELECT employee_id FROM awards WHERE award_id=?"
    return [r[0] for r in conn.execute(q, (eid_,))]


def create_achievement(conn, user: Principal, body: dict) -> dict:
    if not (user.can("evidence.edit") or user.can("research.edit")):
        raise PermissionError("evidence.edit")
    _need(body, "type", "title", "occurred_date", "status")
    if body["type"] not in ACH_TYPES:
        raise HRValidationError("성과 유형 오류")
    if body["status"] not in ("IN_PROGRESS", "COMPLETED", "CANCELLED"):
        raise HRValidationError("상태 오류")
    members = [m for m in (body.get("members") or []) if m.get("employee_id")]
    if not members:
        raise HRValidationError("참여 직원 최소 1명")
    ids = [m["employee_id"] for m in members]
    if len(set(ids)) != len(ids):
        raise HRValidationError("참여 직원 중복")
    date.fromisoformat(body["occurred_date"])
    with transaction(conn):
        for e in ids:
            if not _active_spell(conn, e, body["occurred_date"]):
                raise HRValidationError(f"{e}: 발생일에 재직 중이 아님")
        aid = _next_id(conn, "achievements", "achievement_id", "ACH-", 4)
        conn.execute("INSERT INTO achievements(achievement_id, type, title, occurred_date, status, description, link, note, created_by, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                     (aid, body["type"], body["title"].strip(), body["occurred_date"], body["status"], (body.get("description") or "").strip() or None,
                      (body.get("link") or "").strip() or None, (body.get("note") or "").strip() or None, user.user_id, now_utc()))
        for n, m in enumerate(members, start=1):
            conn.execute("INSERT INTO achievement_members VALUES (?,?,?,?)", (aid, m["employee_id"], (m.get("role") or "참여").strip(), n))
        audit(conn, user.user_id, "ACHIEVEMENT_CREATE", "achievements", aid, None, {**row(conn, "achievements", "achievement_id", aid), "members": members}, correlation_id=uuid.uuid4().hex)
    return {**row(conn, "achievements", "achievement_id", aid), "members": ids}


def create_publication(conn, user: Principal, body: dict) -> dict:
    if not user.can("research.edit"):
        raise PermissionError("research.edit")
    _need(body, "title", "venue", "published_date", "type")
    authors = [a for a in (body.get("authors") or []) if a]
    if not authors or len(set(authors)) != len(authors):
        raise HRValidationError("저자 최소 1명, 중복 불가")
    date.fromisoformat(body["published_date"])
    with transaction(conn):
        for e in authors:
            if not _active_spell(conn, e, body["published_date"]):
                raise HRValidationError(f"{e}: 게재일에 재직 중이 아님")
        dup = conn.execute("SELECT publication_id FROM publications WHERE lower(trim(title))=lower(trim(?)) AND published_date=?", (body["title"], body["published_date"])).fetchone()
        if dup:
            raise HRValidationError(f"같은 논문이 이미 등록됨 ({dup[0]}) — 공동저자는 기존 기록에 연결")
        pid = _next_id(conn, "publications", "publication_id", "PB-APP-", 4)
        conn.execute("INSERT INTO publications VALUES (?,?,?,?,?)", (pid, body["title"].strip(), body["venue"].strip(), body["published_date"], body["type"]))
        for n, e in enumerate(authors, start=1):
            conn.execute("INSERT INTO publication_authors VALUES (?,?,?)", (pid, e, n))
        audit(conn, user.user_id, "PUBLICATION_CREATE", "publications", pid, None, {**row(conn, "publications", "publication_id", pid), "authors": authors}, correlation_id=uuid.uuid4().hex)
    return {**row(conn, "publications", "publication_id", pid), "authors": authors}


# ------------------------------------------------------------------ reviews
def review_detail(conn, user: Principal, review_id: str) -> dict:
    rv = row(conn, "performance_reviews", "review_id", review_id)
    if not rv:
        raise LookupError(review_id)
    eid = rv["employee_id"]
    secs = _sections(conn, user, eid)
    if "performance" not in secs:
        raise PermissionError("performance")
    if user.employee_id == eid and rv["status"] != "FINAL" and not (user.role_names & {"COMP_HR", "MANAGER", "HR_ADMIN", "HR_LEAD"}):
        raise PermissionError("performance")
    start, end = _period(conn, rv)
    det = row(conn, "review_details", "review_id", review_id) or {}
    snap = {"org_id": det.get("org_id_at_review"), "org_name": det.get("org_name_at_review"), "job_title": det.get("job_title_at_review"), "source": "평가 시 저장"}
    if not snap["org_id"]:
        sp_end = min(end, _today(conn))
        a = _assignment_at(conn, eid, sp_end)
        snap = {"org_id": a and a["org_id"], "org_name": a and a["org_name"], "job_title": a and a["job_title"], "source": f"발령 이력 기준 {sp_end} 시점 (현재 조직 아님)"}
    parts = [dict(r) for r in conn.execute("SELECT * FROM review_participants WHERE review_id=? ORDER BY role, added_at", (review_id,))]
    nm = _names(conn, [eid] + [p["employee_id"] for p in parts])
    for p in parts:
        p["display_name"] = nm.get(p["employee_id"])
    linked = {(r["evidence_type"], r["evidence_id"]): dict(r) for r in conn.execute("SELECT * FROM review_evidence_links WHERE review_id=?", (review_id,))}
    ev = evidence_for(conn, eid, start, end) if "research" in secs or "performance" in secs else []
    for e in ev:
        e["linked"] = (e["type"], e["id"]) in linked
    out = {**rv, "display_name": nm.get(eid), "period_start": start, "period_end": end, "review_type": det.get("review_type") or "ANNUAL",
           "snapshot": snap, "comments": det.get("comments"), "strengths": det.get("strengths"), "development": det.get("development"), "doc_link": det.get("doc_link"),
           "participants": parts, "goals": [dict(r) for r in conn.execute("SELECT * FROM performance_goals WHERE review_id=? ORDER BY goal_id", (review_id,))],
           "revisions": [{**dict(r), "approved_by_name": _user_name(conn, r["approved_by"])} for r in conn.execute("SELECT * FROM performance_review_revisions WHERE review_id=? ORDER BY revision_no", (review_id,))],
           "evidence": ev, "history": [dict(r) for r in conn.execute("SELECT review_id, year, status, final_grade, finalized_date FROM performance_reviews WHERE employee_id=? ORDER BY year DESC", (eid,))],
           "grades": grades(conn), "evidence_note": "성과자료는 평가자의 정성 판단을 돕는 참고자료입니다. 건수로 등급을 계산하지 않습니다."}
    if "compensation" in secs:
        out["comp_links"] = [h for h in comp_history(conn, eid) if h["review"] and h["review"]["review_id"] == review_id]
    if "bonus" in secs:
        out["bonus"] = [b for b in bonus_rows(conn, eid) if b["review_id"] == review_id]
    out["can_manage"] = user.can("performance.manage") and "performance" in secs
    if user.employee_id != eid:   # grade path (본인 -> 조직장 -> 캘리브레이션 n차 -> 확정): reviewers only, not the reviewee
        c = row(conn, "review_calibrations", "review_id", review_id) or {}
        out["grade_steps"] = [dict(r) for r in conn.execute("""SELECT s.stage, s.round_no, s.grade, s.note, s.entered_at, COALESCE(u.display_name, s.entered_by) AS entered_by_name
            FROM review_grade_steps s LEFT JOIN users u ON u.user_id=s.entered_by WHERE s.review_id=? ORDER BY s.step_id""", (review_id,))]
        out["grade_now"] = {k: c.get(k) for k in ("self_grade", "proposed_grade", "calibrated_grade")}
    if out["can_manage"]:   # previous / next in the same year's list the user manages (performance.html order)
        ids = [x["review_id"] for x in review_list(conn, user, rv["year"])]
        i = ids.index(review_id) if review_id in ids else -1
        out["nav"] = {"pos": i + 1, "n": len(ids), "prev": ids[i - 1] if i > 0 else None, "next": ids[i + 1] if 0 <= i < len(ids) - 1 else None}
    return out


def save_review(conn, user: Principal, review_id: str, body: dict) -> dict:
    if not user.can("performance.manage"):
        raise PermissionError("performance.manage")
    rv = row(conn, "performance_reviews", "review_id", review_id)
    if not rv:
        raise LookupError(review_id)
    _require_section(conn, user, rv["employee_id"], "performance")
    if rv["status"] == "FINAL":
        raise HRValidationError("확정된 평가는 잠금 — 등급 정정 절차를 사용")
    ps, cs = body.get("performance_score"), body.get("competency_score")
    for v, l in ((ps, "성과평가"), (cs, "역량평가")):
        if v not in (None, "") and (not str(v).isdigit() or not 1 <= int(v) <= 5):
            raise HRValidationError(f"{l} 점수는 1–5")
    start, end = _period(conn, rv)
    parts = body.get("participants")
    cid = uuid.uuid4().hex
    with transaction(conn):
        before = {**rv, "details": row(conn, "review_details", "review_id", review_id)}
        conn.execute("UPDATE performance_reviews SET performance_score=?, competency_score=? WHERE review_id=?",
                     (int(ps) if ps not in (None, "") else None, int(cs) if cs not in (None, "") else None, review_id))
        _upsert_details(conn, user, rv, start, end, body)
        if parts is not None:
            conn.execute("DELETE FROM review_participants WHERE review_id=?", (review_id,))
            seen = set()
            for p in parts:
                if not p.get("employee_id") or p.get("role") not in ("EVALUATOR", "REVIEWER", "APPROVER"):
                    raise HRValidationError("참여자 사번·역할 확인")
                if p["employee_id"] == rv["employee_id"]:
                    raise HRValidationError("평가 대상자는 평가 참여자가 될 수 없음")
                if (p["employee_id"], p["role"]) in seen:
                    continue
                seen.add((p["employee_id"], p["role"]))
                if not conn.execute("SELECT 1 FROM employees WHERE employee_id=?", (p["employee_id"],)).fetchone():
                    raise HRValidationError(f"직원 없음: {p['employee_id']}")
                conn.execute("INSERT INTO review_participants VALUES (?,?,?,?,?)", (review_id, p["employee_id"], p["role"], user.user_id, now_utc()))
        audit(conn, user.user_id, "REVIEW_EDIT", "performance_reviews", review_id, before,
              {**row(conn, "performance_reviews", "review_id", review_id), "details": row(conn, "review_details", "review_id", review_id),
               "participants": parts}, correlation_id=cid)
    return review_detail(conn, user, review_id)


def _upsert_details(conn, user, rv, start, end, body=None):
    body = body or {}
    det = row(conn, "review_details", "review_id", rv["review_id"])
    if det is None:
        a = _assignment_at(conn, rv["employee_id"], min(end, _today(conn)))
        conn.execute("""INSERT INTO review_details(review_id, review_type, period_start, period_end, org_id_at_review, org_name_at_review, job_title_at_review,
                        comments, strengths, development, doc_link, updated_by, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                     (rv["review_id"], "ANNUAL", start, end, a and a["org_id"], a and a["org_name"], a and a["job_title"],
                      body.get("comments"), body.get("strengths"), body.get("development"), body.get("doc_link"), user.user_id, now_utc()))
    elif body:
        conn.execute("UPDATE review_details SET comments=?, strengths=?, development=?, doc_link=?, updated_by=?, updated_at=? WHERE review_id=?",
                     (body.get("comments", det["comments"]), body.get("strengths", det["strengths"]), body.get("development", det["development"]),
                      body.get("doc_link", det["doc_link"]), user.user_id, now_utc(), rv["review_id"]))


def finalize_snapshot(conn, user, review_id):
    """Called inside the FINAL transition: freezes org/job snapshot (never replaced by the current org later)."""
    rv = row(conn, "performance_reviews", "review_id", review_id)
    start, end = _period(conn, rv)
    _upsert_details(conn, user, rv, start, end)


def link_evidence(conn, user: Principal, review_id: str, body: dict) -> dict:
    if not user.can("performance.manage"):
        raise PermissionError("performance.manage")
    rv = row(conn, "performance_reviews", "review_id", review_id)
    if not rv:
        raise LookupError(review_id)
    _require_section(conn, user, rv["employee_id"], "performance")
    et, ei = body.get("evidence_type"), body.get("evidence_id")
    if et not in EVIDENCE_TYPES or not ei:
        raise HRValidationError("성과자료 유형·ID 확인")
    if rv["employee_id"] not in _evidence_members(conn, et, ei):
        raise HRValidationError("평가 대상자가 참여한 성과자료만 참조 가능")
    with transaction(conn):
        if body.get("unlink"):
            conn.execute("DELETE FROM review_evidence_links WHERE review_id=? AND evidence_type=? AND evidence_id=?", (review_id, et, ei))
            audit(conn, user.user_id, "REVIEW_EVIDENCE_UNLINK", "review_evidence_links", review_id, {"evidence_type": et, "evidence_id": ei, "employee_id": rv["employee_id"]}, None, correlation_id=uuid.uuid4().hex)
        else:
            conn.execute("INSERT OR IGNORE INTO review_evidence_links VALUES (?,?,?,?,?,?)", (review_id, et, ei, (body.get("note") or "").strip() or None, user.user_id, now_utc()))
            audit(conn, user.user_id, "REVIEW_EVIDENCE_LINK", "review_evidence_links", review_id, None, {"evidence_type": et, "evidence_id": ei, "employee_id": rv["employee_id"]}, correlation_id=uuid.uuid4().hex)
    return review_detail(conn, user, review_id)


def manages_perf(conn, user: Principal, eid: str, d: str) -> bool:
    """Performance visibility through a staff role. EMPLOYEE·SELF alone does not put one's own review on a management screen."""
    from ..auth import ROLE_SECTIONS, in_scope
    return any(r != "EMPLOYEE" and "performance" in ROLE_SECTIONS.get(r, set()) and in_scope(conn, s, user.employee_id, eid, d) for r, s in user.roles)


def review_list(conn, user: Principal, year: int, status: str | None = None, q: str | None = None) -> list[dict]:
    d = _today(conn)
    rows = [dict(r) for r in conn.execute("""SELECT r.*, e.display_name, d.org_name_at_review, d.job_title_at_review,
            (SELECT COUNT(*) FROM review_participants p WHERE p.review_id=r.review_id) n_participants,
            (SELECT group_concat(e2.display_name, ', ') FROM review_participants p JOIN employees e2 USING(employee_id) WHERE p.review_id=r.review_id AND p.role='EVALUATOR') evaluators
            , c.proposed_grade, c.calibrated_grade
            FROM performance_reviews r JOIN employees e USING(employee_id) LEFT JOIN review_details d USING(review_id) LEFT JOIN review_calibrations c USING(review_id)
            WHERE r.year=? ORDER BY r.employee_id""", (year,))]
    out = []
    for r in rows:
        if not manages_perf(conn, user, r["employee_id"], d):
            continue
        if status == "OPEN" and r["status"] == "FINAL" or status == "FINAL" and r["status"] != "FINAL":
            continue
        if q and q.lower() not in (r["employee_id"] + " " + (r["display_name"] or "")).lower():
            continue
        if not r["org_name_at_review"]:
            a = _assignment_at(conn, r["employee_id"], min(f"{year}-12-31", d))
            r["org_name_at_review"], r["job_title_at_review"] = a and a["org_name"], a and a["job_title"]
        out.append(r)
    return out


# ------------------------------------------------------------------ awards & discipline
def create_award(conn, user: Principal, eid: str, body: dict) -> dict:
    if not user.can("award.edit"):
        raise PermissionError("award.edit")
    _require_section(conn, user, eid, "awards")
    _need(body, "award_date", "award_type", "reason")
    if not _active_spell(conn, eid, body["award_date"]):
        raise HRValidationError("포상일에 재직 중이 아님")
    amt = _int_or_none(body.get("amount"), "포상금")
    ccy = body.get("currency") or None
    if (amt is None) != (ccy is None):
        if amt is not None and not ccy:
            c = _comp_at(conn, eid, body["award_date"])
            ccy = c and c["currency"]
        else:
            ccy = None
    with transaction(conn):
        aid = _next_id(conn, "awards", "award_id", "AW-", 4)
        conn.execute("""INSERT INTO awards(award_id, employee_id, award_date, award_type, reason, related, currency, amount, benefit, approved_by, doc_link, created_by, created_at)
                        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                     (aid, eid, body["award_date"], body["award_type"].strip(), body["reason"].strip(), (body.get("related") or "").strip() or None, ccy, amt,
                      (body.get("benefit") or "").strip() or None, (body.get("approved_by") or "").strip() or None, (body.get("doc_link") or "").strip() or None, user.user_id, now_utc()))
        audit(conn, user.user_id, "AWARD_CREATE", "awards", aid, None, row(conn, "awards", "award_id", aid), correlation_id=uuid.uuid4().hex)
    return row(conn, "awards", "award_id", aid)


def cancel_award(conn, user: Principal, aid: str, body: dict) -> dict:
    a = row(conn, "awards", "award_id", aid)
    if not a:
        raise LookupError(aid)
    if not user.can("award.edit"):
        raise PermissionError("award.edit")
    _need(body, "reason")
    with transaction(conn):
        conn.execute("UPDATE awards SET status='CANCELLED', row_version=row_version+1 WHERE award_id=?", (aid,))
        audit(conn, user.user_id, "AWARD_CANCEL", "awards", aid, a, row(conn, "awards", "award_id", aid), reason=body["reason"], correlation_id=uuid.uuid4().hex)
    return row(conn, "awards", "award_id", aid)


DISC_FIELDS = ["stage", "action_type", "opened_date", "decision_date", "effective_date", "end_date", "reason", "rule_basis", "decided_by",
               "appeal_status", "appeal_result", "doc_link", "retention_until"]


def discipline_list(conn, user: Principal, eid: str) -> list[dict]:
    _require_section(conn, user, eid, "discipline")
    rows = [dict(r) for r in conn.execute("SELECT * FROM disciplinary_cases WHERE employee_id=? ORDER BY opened_date DESC", (eid,))]
    for r in rows:
        r["revisions"] = [{**dict(x), "changed_by_name": _user_name(conn, x["changed_by"])} for x in conn.execute("SELECT * FROM disciplinary_revisions WHERE case_id=? ORDER BY revision_no", (r["case_id"],))]
    with transaction(conn):
        audit(conn, user.user_id, "VIEW_DISCIPLINE", "disciplinary_cases", eid, None, {"employee_id": eid, "cases": len(rows)}, correlation_id=uuid.uuid4().hex)
    return rows


def _disc_clean(body):
    out = {k: (str(body[k]).strip() if body.get(k) not in (None, "") else None) for k in DISC_FIELDS if k in body}
    if out.get("stage") and out["stage"] not in DISC_STAGES:
        raise HRValidationError("단계 오류")
    if out.get("appeal_status") is None and "appeal_status" in out:
        out["appeal_status"] = "NONE"
    return out


def save_discipline(conn, user: Principal, eid: str, body: dict, case_id: str | None = None) -> dict:
    if not user.can("discipline.edit"):
        raise PermissionError("discipline.edit")
    _require_section(conn, user, eid, "discipline")
    v = _disc_clean(body)
    cid = uuid.uuid4().hex
    with transaction(conn):
        if case_id is None:
            _need(v, "stage", "opened_date", "reason")
            new = _next_id(conn, "disciplinary_cases", "case_id", "DC-", 4)
            v.setdefault("appeal_status", "NONE")
            cols = ["case_id", "employee_id"] + list(v) + ["created_by", "created_at"]
            conn.execute(f"INSERT INTO disciplinary_cases({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", [new, eid, *v.values(), user.user_id, now_utc()])
            audit(conn, user.user_id, "DISCIPLINE_CREATE", "disciplinary_cases", new, None, row(conn, "disciplinary_cases", "case_id", new), correlation_id=cid)
            return row(conn, "disciplinary_cases", "case_id", new)
        cur = row(conn, "disciplinary_cases", "case_id", case_id)
        if not cur or cur["employee_id"] != eid:
            raise LookupError(case_id)
        reason = (body.get("change_reason") or "").strip()
        if not reason:
            raise HRValidationError("변경(정정·취소) 사유 필수 — 변경 이력으로 보존됩니다")
        after = {**{k: cur[k] for k in DISC_FIELDS}, **v}
        if after == {k: cur[k] for k in DISC_FIELDS}:
            raise HRValidationError("변경 사항 없음")
        n = cur["revision_no"] + 1
        conn.execute("INSERT INTO disciplinary_revisions VALUES (?,?,?,?,?,?,?)",
                     (case_id, n, json.dumps({k: cur[k] for k in DISC_FIELDS}, ensure_ascii=False), json.dumps(after, ensure_ascii=False), reason, user.user_id, now_utc()))
        conn.execute(f"UPDATE disciplinary_cases SET {', '.join(f'{k}=?' for k in DISC_FIELDS)}, revision_no=? WHERE case_id=?", [*after.values(), n, case_id])
        audit(conn, user.user_id, "DISCIPLINE_REVISE", "disciplinary_cases", case_id, cur, row(conn, "disciplinary_cases", "case_id", case_id), reason=reason, correlation_id=cid)
        return row(conn, "disciplinary_cases", "case_id", case_id)


# ------------------------------------------------------------------ integrated HR chronology (read-only union of source tables)
def timeline(conn, user: Principal, eid: str, d: str) -> list[dict]:
    secs = user.sections_for(conn, eid, d)
    ev = []
    def add(dt, kind, title, tab=None, ref=None, recorded=None, sec=None, status=None):
        if dt and dt <= d:
            ev.append({"date": dt, "kind": kind, "title": title, "tab": tab, "ref": ref, "recorded_at": recorded, "status": status})
    vname = lambda o, dt: (conn.execute("SELECT org_name FROM organization_versions WHERE org_id=? AND valid_from<=? AND (valid_to IS NULL OR ?<valid_to)", (o, dt, dt)).fetchone() or [o])[0]
    if "basic" in secs:
        for s in conn.execute("SELECT * FROM employment_spells WHERE employee_id=?", (eid,)):
            add(s["hire_date"], "입사", "신규 입사", "history", s["spell_id"])
            if s["exit_date"]:
                add(s["exit_date"], "퇴사", f"퇴사 ({ {'Voluntary': '자발', 'Involuntary': '비자발', 'Contractual': '계약만료'}.get(s['exit_type'], s['exit_type'] or '') })",
                    "history" if "exit_summary" not in secs else "history", s["spell_id"])
    if "org_history" in secs:
        for t in conn.execute("SELECT * FROM transfer_events WHERE employee_id=?", (eid,)):
            add(t["effective_date"], "인사발령", f"{vname(t['from_org_id'], t['effective_date'])} → {vname(t['to_org_id'], t['effective_date'])} 이동", "history", t["event_id"])
        prev = None
        for a in conn.execute("SELECT * FROM assignments WHERE employee_id=? AND assignment_type='PRIMARY' ORDER BY valid_from", (eid,)):
            if prev and prev["valid_to"] == a["valid_from"] and prev["job_title"] != a["job_title"]:
                add(a["valid_from"], "직무 변경", f"{prev['job_title']} → {a['job_title']}", "history", a["assignment_id"])
            prev = dict(a)
        for a in conn.execute("SELECT * FROM assignments WHERE employee_id=? AND assignment_type<>'PRIMARY'", (eid,)):
            add(a["valid_from"], "겸직", f"{vname(a['org_id'], a['valid_from'])} 겸직 시작", "history", a["assignment_id"])
            add(a["valid_to"], "겸직", f"{vname(a['org_id'], a['valid_from'])} 겸직 종료", "history", a["assignment_id"])
        for l in conn.execute("SELECT * FROM org_leadership WHERE employee_id=?", (eid,)):
            add(l["valid_from"], "직책", f"{vname(l['org_id'], l['valid_from'])} {l['role']} 부여", "history", l["leadership_id"])
            add(l["valid_to"], "직책", f"{vname(l['org_id'], l['valid_from'])} {l['role']} 해제", "history", l["leadership_id"])
    if "leave" in secs:
        medical = "leave_medical" in secs or user.employee_id == eid
        for l in conn.execute("SELECT l.*, t.restricted, t.name_ko FROM leave_records l JOIN leave_types t USING(leave_type) WHERE employee_id=? AND l.status<>'CANCELLED'", (eid,)):
            nm = l["name_ko"] if (medical or not l["restricted"]) else "휴직(제한)"
            add(l["start_date"], "휴직", f"{nm} 시작", "history", l["leave_id"])
            add(l["actual_return_date"], "복직", f"{nm} 복직", "history", l["leave_id"])
    if "performance" in secs:
        for r in conn.execute("SELECT * FROM performance_reviews WHERE employee_id=? AND status='FINAL'", (eid,)):
            add(r["finalized_date"], "평가", f"{r['year']}년 평가 {r['final_grade']} 확정", "perf", r["review_id"])
        for x in conn.execute("SELECT x.*, r.year FROM performance_review_revisions x JOIN performance_reviews r USING(review_id) WHERE r.employee_id=?", (eid,)):
            add(x["approved_at"][:10], "평가", f"{x['year']}년 평가 정정 ({json.loads(x['before_json']).get('final_grade')} → {json.loads(x['after_json']).get('final_grade')})", "perf", x["review_id"])
    if "compensation" in secs:
        for h in comp_history(conn, eid):
            if h["kind"] == "HIRE":
                add(h["valid_from"], "보상", f"입사 처우 기본연봉 {h['currency']} {h['annual_base']:,} · 목표 PBB {h['currency']} {h['annual_pbb_target']:,}", "comp", h["comp_id"])
            elif h["prev_base"] != h["annual_base"]:
                pct = (f" ({h['pct']:+.1f}".rstrip("0").rstrip(".") + "%)") if h["pct"] is not None else ""
                pp = h.get("prev_pbb_target")
                pbb = f"목표 PBB {pp:,} → {h['annual_pbb_target']:,}" if pp is not None and pp != h["annual_pbb_target"] else f"목표 PBB {h['annual_pbb_target']:,}"
                add(h["valid_from"], "보상", f"연봉 {h['prev_base']:,} → {h['annual_base']:,} {h['currency']}{pct} · {pbb}", "comp", h["comp_id"],
                    recorded=h["detail"] and h["detail"]["created_at"][:10])
            else:
                add(h["valid_from"], "보상", f"목표 PBB 변경 → {h['annual_pbb_target']:,} {h['currency']}", "comp", h["comp_id"])
    if "bonus" in secs:
        for b in bonus_rows(conn, eid):
            st = {'PAID': '지급', 'SCHEDULED': '지급 예정', 'CANCELLED': '취소'}[b['payment_status']]
            g = f" ({b['final_grade']})" if "performance" in secs and b.get("final_grade") else ""
            tg = f"목표 {b['currency']} {b['target_amount']:,} → " if b["target_amount"] else ""
            rate = f" ({b['rate_pct']:g}%)" if b["rate_pct"] is not None else ""
            add(b["paid_date"] or b["payment_date"], "PBB", f"{b['year']}년 성과 PBB{g} · {tg}확정 {b['currency']} {b['amount']:,}{rate} · {st}", "comp", b["payment_id"])
    if "stock" in secs:
        for g in conn.execute("SELECT * FROM stock_grants WHERE employee_id=?", (eid,)):
            add(g["grant_date"], "Stock Option", f"{g['shares_granted']:,}주 부여 (행사가 USD {g['exercise_price_usd']})", "comp", g["grant_id"])
        for t in conn.execute("SELECT t.* FROM stock_transactions t JOIN stock_grants g USING(grant_id) WHERE g.employee_id=?", (eid,)):
            add(t["transaction_date"], "Stock Option", f"{abs(t['shares']):,}주 { {'EXERCISE': '행사', 'CANCEL': '취소', 'ADJUST': '조정'}[t['type']] }", "comp", t["grant_id"])
    if "awards" in secs:
        for a in conn.execute("SELECT * FROM awards WHERE employee_id=?", (eid,)):
            add(a["award_date"], "포상", f"{a['award_type']} — {a['reason']}" + (" (취소됨)" if a["status"] == "CANCELLED" else ""), "other", a["award_id"],
                recorded=a["created_at"][:10], status=a["status"])
    if "discipline" in secs:
        for c in conn.execute("SELECT * FROM disciplinary_cases WHERE employee_id=? AND stage IN ('CONFIRMED','CANCELLED') AND effective_date IS NOT NULL", (eid,)):
            add(c["effective_date"], "징계", f"{c['action_type'] or ''} 확정" if c["stage"] == "CONFIRMED" else f"{c['action_type'] or ''} — 취소됨", "other", c["case_id"],
                recorded=c["created_at"][:10], status=c["stage"])
    order = {"입사": 0, "인사발령": 1, "직무 변경": 2, "직책": 3, "겸직": 4}
    return sorted(ev, key=lambda x: (x["date"], -order.get(x["kind"], 9)), reverse=True)


# ------------------------------------------------------------------ salary adjustment rounds
def _round(conn, rid):
    r = row(conn, "salary_rounds", "round_id", rid)
    if not r:
        raise LookupError(rid)
    return r


def create_round(conn, user: Principal, body: dict) -> dict:
    if not user.can("comp.request"):
        raise PermissionError("comp.request")
    _need(body, "year", "name", "effective_date")
    d = body["effective_date"]
    date.fromisoformat(d)
    fx, fxd = body.get("fx_usd_krw") or None, body.get("fx_basis_date") or None
    if (fx is None) != (fxd is None):
        raise HRValidationError("환율과 환율 기준일은 함께 입력")
    review_year = int(body["review_year"]) if body.get("review_year") not in (None, "") else None
    org = body.get("org_id") or None
    from ..auth import org_subtree
    scope = org_subtree(conn, org, d) if org else None
    today = _today(conn)
    with transaction(conn):
        rid = "SR-" + uuid.uuid4().hex[:8].upper()
        conn.execute("INSERT INTO salary_rounds(round_id, year, name, effective_date, review_year, budget_krw, fx_usd_krw, fx_basis_date, status, note, created_by, created_at) VALUES (?,?,?,?,?,?,?,?, 'DRAFT', ?,?,?)",
                     (rid, int(body["year"]), body["name"].strip(), d, review_year, _int_or_none(body.get("budget_krw"), "예산"), float(fx) if fx else None, fxd,
                      (body.get("note") or "").strip() or None, user.user_id, now_utc()))
        n = 0
        for e in conn.execute("""SELECT DISTINCT s.employee_id FROM employment_spells s WHERE s.hire_date < ? AND (s.exit_date IS NULL OR ? < s.exit_date) ORDER BY s.employee_id""", (d, d)):
            eid = e[0]
            c = _comp_at(conn, eid, d)
            if not c or c["valid_from"] >= d:
                continue
            if scope is not None:
                a = _assignment_at(conn, eid, min(d, today))
                if not a or a["org_id"] not in scope:
                    continue
            if "compensation" not in user.sections_for(conn, eid, today):
                continue
            rq = "SELECT review_id FROM performance_reviews WHERE employee_id=? AND status='FINAL'" + (" AND year=?" if review_year else "") + " ORDER BY year DESC LIMIT 1"
            rv = conn.execute(rq, (eid, review_year) if review_year else (eid,)).fetchone()
            conn.execute("INSERT INTO salary_round_lines(round_id, employee_id, base_comp_id, currency, current_base, current_pbb, review_id) VALUES (?,?,?,?,?,?,?)",
                         (rid, eid, c["comp_id"], c["currency"], c["annual_base"], c["annual_pbb_target"], rv and rv[0]))
            n += 1
        if not n:
            raise HRValidationError("대상자 없음 (효력일 재직·보상 이력 기준)")
        audit(conn, user.user_id, "ROUND_CREATE", "salary_rounds", rid, None, {**row(conn, "salary_rounds", "round_id", rid), "lines": n}, correlation_id=rid)
    return round_view(conn, user, rid)


def _float_or_none(v, label):
    if v in (None, ""):
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        raise HRValidationError(f"{label}: 숫자가 아님")


def _resolve_line(line: dict, inp: dict) -> int | None:
    """Base change entered as rate, amount or new base: whichever is given, all must agree (rounding to the unit)."""
    cur = line["current_base"]
    nb = _int_or_none(inp.get("new_base"), "변경 Base")
    amt = inp.get("raise_amount")
    pct = inp.get("raise_pct")
    cands = []
    if nb is not None:
        cands.append(("변경 Base", nb))
    if amt not in (None, ""):
        try:
            cands.append(("인상액", cur + int(float(amt))))
        except ValueError:
            raise HRValidationError("인상액: 숫자가 아님")
    if pct not in (None, ""):
        try:
            cands.append(("인상률", round(cur * (1 + float(pct) / 100))))
        except ValueError:
            raise HRValidationError("인상률: 숫자가 아님")
    if not cands:
        return None
    base = cands[0][1]
    for label, v in cands[1:]:
        tol = max(1, round(cur * 0.0005)) if label == "인상률" or cands[0][0] == "인상률" else 0
        if abs(v - base) > tol:
            raise HRValidationError(f"{line['employee_id']}: 인상률·인상액·변경 Base 계산 불일치 ({cands[0][0]} {base:,} vs {label} {v:,})")
    if base < 0:
        raise HRValidationError(f"{line['employee_id']}: 변경 Base는 0 이상")
    return base


def update_lines(conn, user: Principal, rid: str, lines: list[dict], actor_action="ROUND_EDIT") -> dict:
    if not user.can("comp.request"):
        raise PermissionError("comp.request")
    r = _round(conn, rid)
    if r["status"] != "DRAFT":
        raise HRValidationError("초안 상태에서만 수정 가능")
    valid_types = {t["code"] for t in comp_types(conn)}
    changed = []
    with transaction(conn):
        for inp in lines:
            ln = conn.execute("SELECT * FROM salary_round_lines WHERE round_id=? AND employee_id=?", (rid, inp.get("employee_id"))).fetchone()
            if not ln:
                raise HRValidationError(f"대상자가 아님: {inp.get('employee_id')}")
            ln = dict(ln)
            bp, ex = ln.get("base_pct"), ln.get("extra_amount")
            if "base_pct" in inp or "extra_amount" in inp:          # plan components: new_base = base × (1 + rate) + extra share
                bp = _float_or_none(inp["base_pct"], "기본 인상률") if "base_pct" in inp else bp
                ex = _int_or_none(inp["extra_amount"], "추가 배분액") if "extra_amount" in inp else ex
                if bp is not None and not -20 <= bp <= 50:
                    raise HRValidationError(f"{ln['employee_id']}: 기본 인상률은 -20 ~ 50%")
                if ex is not None and ex < 0:
                    raise HRValidationError(f"{ln['employee_id']}: 추가 배분액은 0 이상")
                nb = None if bp is None and ex is None else round(ln["current_base"] * (1 + (bp or 0) / 100)) + (ex or 0)
            elif any(k in inp for k in ("new_base", "raise_pct", "raise_amount")):
                nb = _resolve_line(ln, inp)
                bp, ex = (float(inp["raise_pct"]) if inp.get("raise_pct") not in (None, "") and nb is not None else None), None
            else:
                nb = ln["new_base"]
            pbb = _int_or_none(inp.get("new_pbb_target"), "변경 후 목표 PBB") if "new_pbb_target" in inp else ln["new_pbb_target"]
            types = inp.get("change_types", json.loads(ln["change_types"]))
            if isinstance(types, str):
                types = [t.strip() for t in types.replace("/", ",").split(",") if t.strip()]
            bad = [t for t in types if t not in valid_types]
            if bad:
                raise HRValidationError(f"{ln['employee_id']}: 알 수 없는 변경 유형 {', '.join(bad)}")
            link = 1 if str(inp.get("link_review", ln["link_review"])) in ("1", "true", "True") else 0
            if link and not ln["review_id"]:
                raise HRValidationError(f"{ln['employee_id']}: 연계할 확정 평가 없음")
            if (nb is not None or pbb is not None) and not types:
                raise HRValidationError(f"{ln['employee_id']}: 변경 유형 필수")
            new = {"new_base": nb, "new_pbb_target": pbb, "change_types": json.dumps(types), "link_review": link,
                   "comment": (inp.get("comment") if "comment" in inp else ln["comment"]) or None, "base_pct": bp, "extra_amount": ex}
            if any(new[k] != ln[k] for k in new):
                conn.execute("UPDATE salary_round_lines SET new_base=?, new_pbb_target=?, change_types=?, link_review=?, comment=?, base_pct=?, extra_amount=? WHERE round_id=? AND employee_id=?",
                             (*new.values(), rid, ln["employee_id"]))
                changed.append({"employee_id": ln["employee_id"], "before": {k: ln[k] for k in new}, "after": new})
        if changed:
            audit(conn, user.user_id, actor_action, "salary_rounds", rid, None, {"changed": changed}, correlation_id=rid)
    return {"changed": len(changed), **round_view(conn, user, rid)}


POSITIONS = {"EXEC": "임원", "GROUP_LEAD": "그룹장", "TEAM_LEAD": "팀장", "MEMBER": "팀원"}


def positions_at(conn, d: str) -> dict[str, str]:
    """employee_id -> EXEC / GROUP_LEAD / TEAM_LEAD from org_leadership valid on d (highest role wins); others are MEMBER."""
    rank = {"EXEC": 3, "GROUP": 2, "TEAM": 1}
    out: dict[str, tuple[int, str]] = {}
    for r in conn.execute("""SELECT l.employee_id, o.org_type FROM org_leadership l JOIN organizations o USING(org_id)
                             WHERE l.valid_from <= ? AND (l.valid_to IS NULL OR ? < l.valid_to)""", (d, d)):
        k = rank.get(r["org_type"], 0)
        if k and k > out.get(r["employee_id"], (0, ""))[0]:
            out[r["employee_id"]] = (k, {3: "EXEC", 2: "GROUP_LEAD", 1: "TEAM_LEAD"}[k])
    return {e: v[1] for e, v in out.items()}


def save_round_plan(conn, user: Principal, rid: str, body: dict) -> dict:
    """Store the position base rates, grade add-ons and extra pool (all HR input). apply=true fills base_pct on the lines:
    base_pct = position rate + add-on of the line's final grade. Extra shares already entered are kept."""
    if not user.can("comp.request"):
        raise PermissionError("comp.request")
    r = _round(conn, rid)
    if r["status"] != "DRAFT":
        raise HRValidationError("초안 상태에서만 수정 가능")
    gs = grades(conn)
    pos = {k: _float_or_none(v, "직책 기본률") for k, v in (body.get("position") or {}).items() if k in POSITIONS}
    bonus = {k: _float_or_none(v, "등급 가산률") for k, v in (body.get("grade_bonus") or {}).items() if k in gs}
    pos = {k: v for k, v in pos.items() if v is not None}
    bonus = {k: v for k, v in bonus.items() if v is not None}
    if any(not -20 <= v <= 50 for v in [*pos.values(), *bonus.values()]):
        raise HRValidationError("인상률은 -20 ~ 50%")
    pool = _int_or_none(body.get("extra_pool_krw"), "추가 재원") if "extra_pool_krw" in body else r["extra_pool_krw"]
    plan = {"position": pos, "grade_bonus": bonus}
    with transaction(conn):
        conn.execute("UPDATE salary_rounds SET plan_json=?, extra_pool_krw=? WHERE round_id=?", (json.dumps(plan), pool, rid))
        audit(conn, user.user_id, "ROUND_PLAN", "salary_rounds", rid, {"plan": r["plan_json"] and json.loads(r["plan_json"]), "extra_pool_krw": r["extra_pool_krw"]},
              {"plan": plan, "extra_pool_krw": pool}, correlation_id=rid)
    if not body.get("apply"):
        return round_view(conn, user, rid)
    if not pos:
        raise HRValidationError("직책 기본률을 하나 이상 입력")
    ctype = body.get("change_type")
    if not ctype:
        raise HRValidationError("변경 유형 선택")
    only_blank = body.get("only_blank", True) not in (False, 0, "0", "false")
    where = positions_at(conn, min(r["effective_date"], _today(conn)))
    lines = []
    for ln in conn.execute("""SELECT l.*, v.final_grade FROM salary_round_lines l LEFT JOIN performance_reviews v ON v.review_id=l.review_id
                              WHERE l.round_id=?""", (rid,)):
        p = where.get(ln["employee_id"], "MEMBER")
        if p not in pos or (only_blank and ln["base_pct"] is not None):
            continue
        add = bonus.get(ln["final_grade"]) if ln["final_grade"] else None
        types = json.loads(ln["change_types"])
        lines.append({"employee_id": ln["employee_id"], "base_pct": round(pos[p] + (add or 0), 4),
                      "link_review": 1 if add is not None else ln["link_review"], "change_types": [ctype] + [t for t in types if t != ctype]})
    if not lines:
        raise HRValidationError("적용할 대상 없음 (모두 입력됐거나 해당 직책 기본률이 비어 있음)")
    return update_lines(conn, user, rid, lines, actor_action="ROUND_PLAN_APPLY")


def apply_grade_guide(conn, user: Principal, rid: str, body: dict) -> dict:
    """Fill raise % per grade that the user typed in (no default guide exists). Only lines with a FINAL review grade; the review is
    marked as the basis (link_review). only_blank keeps lines that already have an input."""
    gs = grades(conn)
    pct = {g: float(v) for g, v in (body.get("guide") or {}).items() if g in gs and v not in (None, "")}
    if not pct:
        raise HRValidationError("등급별 인상률을 하나 이상 입력")
    if any(not -20 <= v <= 50 for v in pct.values()):
        raise HRValidationError("인상률은 -20 ~ 50%")
    ctype = body.get("change_type")
    if not ctype:
        raise HRValidationError("변경 유형 선택")
    only_blank = body.get("only_blank", True) not in (False, 0, "0", "false")
    lines = []
    for ln in conn.execute("""SELECT l.*, r.final_grade FROM salary_round_lines l LEFT JOIN performance_reviews r ON r.review_id=l.review_id
                              WHERE l.round_id=?""", (rid,)):
        if ln["final_grade"] not in pct or (only_blank and ln["new_base"] is not None):
            continue
        types = json.loads(ln["change_types"])
        lines.append({"employee_id": ln["employee_id"], "raise_pct": pct[ln["final_grade"]], "link_review": 1,
                      "change_types": [ctype] + [t for t in types if t != ctype]})
    if not lines:
        raise HRValidationError("적용할 대상 없음 (해당 등급이 있는 대상자가 없거나 모두 입력됨)")
    return update_lines(conn, user, rid, lines, actor_action="ROUND_GRADE_GUIDE")


def round_view(conn, user: Principal, rid: str) -> dict:
    if not (user.can("comp.request") or user.can("analytics.comp") or user.can("corehr.approve")):
        raise PermissionError("comp.view")
    r = _round(conn, rid)
    d = _today(conn)
    see_lines = user.can("comp.request")
    lines = [dict(x) for x in conn.execute("""SELECT l.*, e.display_name, r.year review_year_, r.final_grade FROM salary_round_lines l JOIN employees e USING(employee_id)
                                             LEFT JOIN performance_reviews r ON r.review_id=l.review_id WHERE l.round_id=? ORDER BY l.employee_id""", (rid,))]
    fx = {"KRW": 1.0, "USD": r["fx_usd_krw"]}
    pos = positions_at(conn, min(r["effective_date"], d))
    for ln in lines:
        ln["position"] = pos.get(ln["employee_id"], "MEMBER")
        ln["position_ko"] = POSITIONS[ln["position"]]
        ln["current_total"] = ln["current_base"] + ln["current_pbb"]
        ln["base_raise"] = round(ln["current_base"] * ln["base_pct"] / 100) if ln["base_pct"] is not None else None
        a = _assignment_at(conn, ln["employee_id"], min(r["effective_date"], d))
        ln["org_id"], ln["org_name"], ln["job_title"] = a and a["org_id"], a and a["org_name"], a and a["job_title"]
        ln["change_types"] = json.loads(ln["change_types"])
        ln["delta"] = ln["new_base"] - ln["current_base"] if ln["new_base"] is not None else None
        ln["pct"] = round(ln["delta"] / ln["current_base"] * 100, 2) if ln["delta"] is not None and ln["current_base"] else None
        ln["pbb_delta"] = ln["new_pbb_target"] - ln["current_pbb"] if ln["new_pbb_target"] is not None else None
    sim = simulate(conn, r, lines, fx)
    out = {**r, "created_by_name": _user_name(conn, r["created_by"]), "simulation": sim, "n_lines": len(lines),
           "plan": json.loads(r["plan_json"]) if r["plan_json"] else None, "positions": POSITIONS,
           "request": r["request_id"] and row(conn, "hr_change_requests", "request_id", r["request_id"])}
    if see_lines:
        out["lines"] = lines
    return out


def simulate(conn, r, lines, fx) -> dict:
    from .people import org_versions
    vers = org_versions(conn, min(r["effective_date"], _today(conn)))
    def group_of(o):
        seen = set()
        while o and o not in seen:
            seen.add(o)
            v = vers.get(o)
            if not v:
                return o
            if v.get("org_type") == "GROUP" or not v.get("parent_org_id"):
                return v.get("org_name") or o
            o = v.get("parent_org_id")
        return o or "미확인"
    by_ccy, by_group, by_grade, by_pos = {}, {}, {}, {}
    pcts = []
    for ln in lines:
        c = by_ccy.setdefault(ln["currency"], {"currency": ln["currency"], "headcount": 0, "changed": 0, "base_before": 0, "base_after": 0, "pbb_before": 0, "pbb_after": 0,
                                               "base_raise": 0, "extra": 0, "other_raise": 0})
        c["headcount"] += 1
        after = ln["new_base"] if ln["new_base"] is not None else ln["current_base"]
        pafter = ln["new_pbb_target"] if ln["new_pbb_target"] is not None else ln["current_pbb"]
        c["changed"] += int(ln["new_base"] is not None or ln["new_pbb_target"] is not None)
        c["base_before"] += ln["current_base"]; c["base_after"] += after
        br = round(ln["current_base"] * ln["base_pct"] / 100) if ln.get("base_pct") is not None else 0
        c["base_raise"] += br; c["extra"] += ln.get("extra_amount") or 0
        c["other_raise"] += (after - ln["current_base"]) - br - (ln.get("extra_amount") or 0)     # direct edits / Excel (no components)
        if ln.get("position"):
            ps = by_pos.setdefault((ln["position"], ln["currency"]), {"position": ln.get("position_ko") or ln["position"], "order": list(POSITIONS).index(ln["position"]),
                                                                     "currency": ln["currency"], "headcount": 0, "base_before": 0, "base_after": 0, "extra": 0})
            ps["headcount"] += 1; ps["base_before"] += ln["current_base"]; ps["base_after"] += after; ps["extra"] += ln.get("extra_amount") or 0
        c["pbb_before"] += ln["current_pbb"]; c["pbb_after"] += pafter
        if ln["pct"] is not None:
            pcts.append(ln["pct"])
        gr = by_grade.setdefault((ln.get("final_grade") or "평가 없음", ln["currency"]), {"grade": ln.get("final_grade") or "평가 없음", "currency": ln["currency"], "headcount": 0, "raised": 0, "base_before": 0, "base_after": 0})
        gr["headcount"] += 1; gr["raised"] += int(ln["pct"] is not None); gr["base_before"] += ln["current_base"]; gr["base_after"] += after
        g = by_group.setdefault((group_of(ln["org_id"]), ln["currency"]), {"group": group_of(ln["org_id"]), "currency": ln["currency"], "headcount": 0, "base_before": 0, "base_after": 0})
        g["headcount"] += 1; g["base_before"] += ln["current_base"]; g["base_after"] += after
    for c in list(by_ccy.values()) + list(by_group.values()) + list(by_grade.values()) + list(by_pos.values()):
        c["increase"] = c["base_after"] - c["base_before"]
        c["increase_pct"] = round(c["increase"] / c["base_before"] * 100, 2) if c["base_before"] else None
    total = None
    if all(fx.get(k) for k in by_ccy):
        bb = sum(c["base_before"] * fx[c["currency"]] for c in by_ccy.values())
        ba = sum(c["base_after"] * fx[c["currency"]] for c in by_ccy.values())
        total = {"base_before_krw": round(bb), "base_after_krw": round(ba), "increase_krw": round(ba - bb),
                 "increase_pct": round((ba - bb) / bb * 100, 2) if bb else None,
                 "budget_krw": r["budget_krw"], "budget_diff_krw": r["budget_krw"] - round(ba - bb) if r["budget_krw"] is not None else None,
                 "fx_basis": f"USD 1 = KRW {r['fx_usd_krw']:,} ({r['fx_basis_date']} 기준, 라운드 입력값)" if r["fx_usd_krw"] else "KRW 단일 통화",
                 "base_raise_krw": round(sum(c["base_raise"] * fx[c["currency"]] for c in by_ccy.values())),
                 "extra_krw": round(sum(c["extra"] * fx[c["currency"]] for c in by_ccy.values())),
                 "other_raise_krw": round(sum(c["other_raise"] * fx[c["currency"]] for c in by_ccy.values())),
                 "comp_before_krw": round(sum((c["base_before"] + c["pbb_before"]) * fx[c["currency"]] for c in by_ccy.values())),
                 "comp_after_krw": round(sum((c["base_after"] + c["pbb_after"]) * fx[c["currency"]] for c in by_ccy.values()))}
    pool = r["extra_pool_krw"] if "extra_pool_krw" in r.keys() else None
    extra = {"pool_krw": pool, "used_krw": total["extra_krw"] if total else None,
             "remaining_krw": pool - total["extra_krw"] if total and pool is not None else None,
             "note": None if total else "USD 대상자가 있어 환율을 입력해야 추가 재원 사용액(원화)을 합산할 수 있습니다"}
    return {"by_currency": sorted(by_ccy.values(), key=lambda x: x["currency"]), "by_group": sorted(by_group.values(), key=lambda x: (x["currency"], x["group"])),
            "by_position": sorted(by_pos.values(), key=lambda x: (x["currency"], x["order"])), "extra_pool": extra,
            "by_grade": sorted(by_grade.values(), key=lambda x: (x["currency"], (grades(conn) + ["평가 없음"]).index(x["grade"]) if x["grade"] in grades(conn) + ["평가 없음"] else 99)),
            "total_krw": total, "total_note": None if total else "다통화 대상 — 환율·기준일을 입력해야 원화 통합 합계를 표시합니다 (원통화별 합계는 위 표)",
            "avg_pct": round(statistics.mean(pcts), 2) if pcts else None, "median_pct": round(statistics.median(pcts), 2) if pcts else None, "n_raised": len(pcts),
            "basis": "연간 기본연봉(run-rate) 기준. 기본연봉에 주 12시간 한도 고정 OT 포함 — OT 별도 합산 없음. 목표 PBB 증가는 별도 표시"}


def submit_round(conn, user: Principal, rid: str) -> dict:
    from . import corehr
    r = _round(conn, rid)
    if r["status"] != "DRAFT":
        raise HRValidationError("초안만 결재 요청 가능")
    n = conn.execute("SELECT COUNT(*) FROM salary_round_lines WHERE round_id=? AND (new_base IS NOT NULL OR new_pbb_target IS NOT NULL)", (rid,)).fetchone()[0]
    if not n:
        raise HRValidationError("변경 입력된 대상자가 없음")
    pv = corehr.preview(conn, user, "SALARY_ROUND", {"round_id": rid, "effective_date": r["effective_date"], "_dry": True})
    if not pv["ok"]:
        raise HRValidationError(pv["error"])
    req = corehr.submit(conn, user, "SALARY_ROUND", {"round_id": rid, "effective_date": r["effective_date"]})
    with transaction(conn):
        conn.execute("UPDATE salary_rounds SET status='REVIEW', request_id=?, row_version=row_version+1 WHERE round_id=?", (req["request_id"], rid))
        audit(conn, user.user_id, "ROUND_SUBMIT", "salary_rounds", rid, r, row(conn, "salary_rounds", "round_id", rid), correlation_id=rid)
    return round_view(conn, user, rid)


def apply_salary_round(conn, p, actor, cid):
    rid = p.get("round_id")
    r = row(conn, "salary_rounds", "round_id", rid)
    if not r:
        raise HRValidationError("연봉조정 라운드 없음")
    if r["status"] not in ("REVIEW",) and not p.get("_dry"):
        raise HRValidationError("검토(결재 대기) 상태가 아님")
    if r["status"] not in ("DRAFT", "REVIEW"):
        raise HRValidationError("반영 가능한 상태가 아님")
    done = []
    for ln in conn.execute("SELECT * FROM salary_round_lines WHERE round_id=? AND (new_base IS NOT NULL OR new_pbb_target IS NOT NULL) ORDER BY employee_id", (rid,)).fetchall():
        payload = {"employee_id": ln["employee_id"], "effective_date": r["effective_date"], "expected_comp_id": ln["base_comp_id"],
                   "annual_base": ln["new_base"], "annual_pbb_target": ln["new_pbb_target"], "change_types": json.loads(ln["change_types"]),
                   "review_id": ln["review_id"] if ln["link_review"] else None, "reason": ln["comment"] or r["name"], "round_id": rid}
        try:
            res = apply_comp_change(conn, payload, actor, cid)
        except HRValidationError as e:
            raise HRValidationError(f"{ln['employee_id']}: {e}")
        conn.execute("UPDATE salary_round_lines SET result_comp_id=? WHERE round_id=? AND employee_id=?", (res["new_comp_id"], rid, ln["employee_id"]))
        done.append(res["new_comp_id"])
    if not done:
        raise HRValidationError("변경 입력된 대상자가 없음")
    conn.execute("UPDATE salary_rounds SET status='APPLIED', applied_at=?, row_version=row_version+1 WHERE round_id=?", (now_utc(), rid))
    audit(conn, actor, "ROUND_APPLY", "salary_rounds", rid, dict(r), {**row(conn, "salary_rounds", "round_id", rid), "comp_ids": done}, correlation_id=cid)
    return {"round_id": rid, "applied": len(done)}


def on_round_rejected(conn, p, actor, cid):
    rid = p.get("round_id")
    r = row(conn, "salary_rounds", "round_id", rid)
    if r and r["status"] == "REVIEW":
        conn.execute("UPDATE salary_rounds SET status='DRAFT', request_id=NULL, row_version=row_version+1 WHERE round_id=?", (rid,))
        audit(conn, actor, "ROUND_RETURNED", "salary_rounds", rid, r, row(conn, "salary_rounds", "round_id", rid), correlation_id=cid)


def cancel_round(conn, user: Principal, rid: str) -> dict:
    if not user.can("comp.request"):
        raise PermissionError("comp.request")
    r = _round(conn, rid)
    if r["status"] != "DRAFT":
        raise HRValidationError("초안만 취소 가능")
    with transaction(conn):
        conn.execute("UPDATE salary_rounds SET status='CANCELLED', row_version=row_version+1 WHERE round_id=?", (rid,))
        audit(conn, user.user_id, "ROUND_CANCEL", "salary_rounds", rid, r, row(conn, "salary_rounds", "round_id", rid), correlation_id=rid)
    return round_view(conn, user, rid)


def rounds(conn, user: Principal) -> list[dict]:
    if not (user.can("comp.request") or user.can("analytics.comp")):
        raise PermissionError("comp.view")
    return [dict(r) for r in conn.execute("""SELECT s.*, (SELECT COUNT(*) FROM salary_round_lines l WHERE l.round_id=s.round_id) n_lines,
        (SELECT COUNT(*) FROM salary_round_lines l WHERE l.round_id=s.round_id AND (l.new_base IS NOT NULL OR l.new_pbb_target IS NOT NULL)) n_changed
        FROM salary_rounds s ORDER BY s.created_at DESC""")]


# ------------------------------------------------------------------ header summary for Employee 360
def header_summary(conn, user: Principal, eid: str, d: str) -> dict:
    secs = user.sections_for(conn, eid, d)
    out = {}
    if "compensation" in secs:
        hist = [h for h in comp_history(conn, eid) if h["valid_from"] <= d]
        cur = next((h for h in reversed(hist) if not h["valid_to"] or d < h["valid_to"]), None)
        last_raise = next((h for h in reversed(hist) if h["kind"] == "CHANGE" and h["delta"]), None)
        out["comp"] = cur and {"comp_id": cur["comp_id"], "currency": cur["currency"], "annual_base": cur["annual_base"], "annual_pbb_target": cur["annual_pbb_target"],
                               "valid_from": cur["valid_from"]}
        out["last_raise"] = last_raise and {"comp_id": last_raise["comp_id"], "pct": last_raise["pct"], "valid_from": last_raise["valid_from"]}
    if "performance" in secs:
        r = conn.execute("SELECT review_id, year, final_grade FROM performance_reviews WHERE employee_id=? AND status='FINAL' AND finalized_date<=? ORDER BY year DESC LIMIT 1", (eid, d)).fetchone()
        out["last_grade"] = dict(r) if r else None
    if "stock" in secs:
        from .comp import vesting
        gs = [vesting(conn, g["grant_id"], d) | {"granted": g["shares_granted"]} for g in conn.execute("SELECT grant_id, shares_granted FROM stock_grants WHERE employee_id=? AND grant_date<=?", (eid, d))]
        out["stock"] = gs and {"granted": sum(g["granted"] for g in gs), "vested": sum(g["vested_shares"] for g in gs), "outstanding": sum(g["outstanding_shares"] for g in gs)}
    return out


# ------------------------------------------------------------------ Excel: review results, salary-round sheet (download -> edit -> upload -> preview -> apply)
REVIEW_XL_COLUMNS = ["사번", "이름(참고)", "평가연도", "현재 상태(참고)", "성과평가(1-5)", "역량평가(1-5)", "최종등급", "평가자 사번", "평가 의견"]
ROUND_XL_COLUMNS = ["사번", "이름(참고)", "조직(참고)", "최근 평가(참고)", "통화", "현재 Base(참고)", "제안 인상률(%)", "인상액", "변경 Base", "변경 후 목표 PBB", "변경 유형", "평가 연계(Y/N)", "검토 의견"]


def _wb_bytes(wb):
    import io
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def _read_sheet(data: bytes, columns: list[str]) -> list[dict]:
    import io
    from openpyxl import load_workbook
    if len(data) > 2 * 1024 * 1024 or not data.startswith(b"PK"):
        raise HRValidationError(".xlsx 파일만 허용 (2MB 이하)")
    try:
        ws = load_workbook(io.BytesIO(data), read_only=True, data_only=False).worksheets[0]
        rows = list(ws.iter_rows(values_only=True))
    except Exception as e:
        raise HRValidationError(f"엑셀 파싱 실패: {type(e).__name__}") from e
    head = [str(c).strip() if c is not None else "" for c in (rows[0] if rows else [])][:len(columns)]
    if head != columns:
        raise HRValidationError(f"헤더가 양식과 다름: {columns}")
    out = []
    for n, raw in enumerate(rows[1:], start=2):
        vals = {}
        for i, k in enumerate(columns):
            v = raw[i] if i < len(raw) else None
            if isinstance(v, float) and v.is_integer():
                v = int(v)
            vals[k] = "" if v is None else str(v).strip()
        if not any(vals.values()):
            continue
        if any(v.startswith("=") for v in vals.values()):
            raise HRValidationError(f"{n}행: 수식 셀은 허용되지 않음(값만 입력)")
        out.append({"row_no": n, **vals})
    return out


def review_template(conn, user: Principal, year: int) -> bytes:
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "reviews"
    ws.append(REVIEW_XL_COLUMNS)
    for r in review_list(conn, user, year, "OPEN"):
        ws.append([r["employee_id"], r["display_name"], year, r["status"], r["performance_score"], r["competency_score"], "", "", ""])
    g = wb.create_sheet("안내")
    for line in [["최종등급", f"{'/'.join(grades(conn))} — 입력하면 해당 평가를 확정(FINAL)합니다. 비우면 점수·의견만 저장"],
                 ["평가자 사번", "입력 시 평가자(EVALUATOR)로 등록 (기존 평가자 목록을 대체)"], ["재업로드", "같은 내용은 변경 없음으로 처리 — 중복 기록 없음"],
                 ["확정된 평가", "수정 불가 — 화면의 정정 절차 사용"]]:
        g.append(line)
    return _wb_bytes(wb)


def review_import(conn, user: Principal, data: bytes, commit: bool) -> dict:
    if not (user.can("performance.manage") and user.can("excel.import")):
        raise PermissionError("performance.manage")
    gs = grades(conn)
    rows, plan = _read_sheet(data, REVIEW_XL_COLUMNS), []
    for r in rows:
        errs, act = [], "SAME"
        rv = conn.execute("SELECT * FROM performance_reviews WHERE employee_id=? AND year=?", (r["사번"], int(r["평가연도"]) if r["평가연도"].isdigit() else -1)).fetchone()
        if not rv:
            errs.append("해당 직원·연도 평가 없음")
        elif "performance" not in _sections(conn, user, rv["employee_id"]):
            errs.append("권한 범위 밖")
        else:
            for k in ("성과평가(1-5)", "역량평가(1-5)"):
                if r[k] and r[k] not in ("1", "2", "3", "4", "5"):
                    errs.append(f"{k}: 1–5")
            if r["최종등급"] and r["최종등급"] not in gs:
                errs.append(f"최종등급: {'/'.join(gs)}")
            if r["평가자 사번"] and not conn.execute("SELECT 1 FROM employees WHERE employee_id=?", (r["평가자 사번"],)).fetchone():
                errs.append("평가자 사번 없음")
            if r["평가자 사번"] == r["사번"]:
                errs.append("평가 대상자는 평가자가 될 수 없음")
            if rv["status"] == "FINAL":
                same = (not r["최종등급"] or r["최종등급"] == rv["final_grade"])
                if not same:
                    errs.append("확정된 평가 — 등급 변경은 정정 절차로")
                act = "SAME"
            else:
                changed = (r["성과평가(1-5)"] and int(r["성과평가(1-5)"]) != rv["performance_score"]) or (r["역량평가(1-5)"] and int(r["역량평가(1-5)"]) != rv["competency_score"]) or r["평가 의견"] or r["평가자 사번"]
                act = "FINALIZE" if r["최종등급"] else ("UPDATE" if changed else "SAME")
        plan.append({"row_no": r["row_no"], "employee_id": r["사번"], "year": r["평가연도"], "review_id": rv and rv["review_id"], "before": rv and {"status": rv["status"], "grade": rv["final_grade"],
                     "perf": rv["performance_score"], "comp": rv["competency_score"]}, "after": {"grade": r["최종등급"] or None, "perf": r["성과평가(1-5)"] or None, "comp": r["역량평가(1-5)"] or None},
                     "action": "ERROR" if errs else act, "errors": errs, "_row": r})
    counts = {}
    for p in plan:
        counts[p["action"]] = counts.get(p["action"], 0) + 1
    out = {"rows": [{k: v for k, v in p.items() if k != "_row"} for p in plan], "counts": counts, "committed": False}
    if not commit:
        return out
    if counts.get("ERROR"):
        raise HRValidationError("오류 행이 있어 반영하지 않음 (전체 중단)")
    today = _today(conn)
    with transaction(conn):
        for p in plan:
            if p["action"] not in ("UPDATE", "FINALIZE"):
                continue
            r, rid = p["_row"], p["review_id"]
            before = row(conn, "performance_reviews", "review_id", rid)
            if r["성과평가(1-5)"] or r["역량평가(1-5)"]:
                conn.execute("UPDATE performance_reviews SET performance_score=COALESCE(?,performance_score), competency_score=COALESCE(?,competency_score) WHERE review_id=?",
                             (int(r["성과평가(1-5)"]) if r["성과평가(1-5)"] else None, int(r["역량평가(1-5)"]) if r["역량평가(1-5)"] else None, rid))
            rvd = row(conn, "performance_reviews", "review_id", rid)
            s, e = _period(conn, rvd)
            _upsert_details(conn, user, rvd, s, e, {"comments": r["평가 의견"]} if r["평가 의견"] else None)
            if r["평가자 사번"]:
                conn.execute("DELETE FROM review_participants WHERE review_id=? AND role='EVALUATOR'", (rid,))
                conn.execute("INSERT INTO review_participants VALUES (?,?,?,?,?)", (rid, r["평가자 사번"], "EVALUATOR", user.user_id, now_utc()))
            if p["action"] == "FINALIZE":
                conn.execute("UPDATE performance_reviews SET status='FINAL', final_grade=?, finalized_date=? WHERE review_id=?", (r["최종등급"], today, rid))
            audit(conn, user.user_id, "REVIEW_FINAL" if p["action"] == "FINALIZE" else "REVIEW_EDIT", "performance_reviews", rid, before,
                  {**row(conn, "performance_reviews", "review_id", rid), "via": "EXCEL"}, correlation_id="XL-REV")
    return {**out, "committed": True}


def round_sheet(conn, user: Principal, rid: str) -> bytes:
    from openpyxl import Workbook
    v = round_view(conn, user, rid)
    if "lines" not in v:
        raise PermissionError("comp.request")
    wb = Workbook()
    ws = wb.active
    ws.title = "salary_round"
    ws.append(ROUND_XL_COLUMNS)
    names = {t["code"]: t["name_ko"] for t in comp_types(conn)}
    for ln in v["lines"]:
        ws.append([ln["employee_id"], ln["display_name"], ln["org_name"], f"{ln['review_year_']} {ln['final_grade']}" if ln["final_grade"] else "", ln["currency"], ln["current_base"],
                   ln["pct"] if ln["pct"] is not None else "", "", ln["new_base"] if ln["new_base"] is not None else "", ln["new_pbb_target"] if ln["new_pbb_target"] is not None else "",
                   ", ".join(names.get(t, t) for t in ln["change_types"]), "Y" if ln["link_review"] else "", ln["comment"] or ""])
    g = wb.create_sheet("안내")
    for line in [["라운드", f"{v['name']} · 효력일 {v['effective_date']}"], ["입력", "제안 인상률·인상액·변경 Base 중 하나 이상. 여러 개 입력 시 서로 일치해야 함"],
                 ["변경 유형", ", ".join(names.values())], ["평가 연계", "Y = 이 직원의 최근 확정 평가를 인상의 근거로 명시 (자동 연결 없음)"],
                 ["재업로드", "같은 값은 변경 없음 — 중복 기록 없음. 승인 전에는 실제 연봉이 바뀌지 않음"]]:
        g.append(line)
    return _wb_bytes(wb)


def round_import(conn, user: Principal, rid: str, data: bytes, commit: bool) -> dict:
    if not user.can("comp.request"):
        raise PermissionError("comp.request")
    r = _round(conn, rid)
    if r["status"] != "DRAFT":
        raise HRValidationError("초안 상태에서만 업로드 가능")
    tmap = {}
    for t in comp_types(conn):
        tmap[t["code"]] = t["code"]; tmap[t["name_ko"]] = t["code"]
    rows, plan = _read_sheet(data, ROUND_XL_COLUMNS), []
    seen = set()
    for x in rows:
        errs = []
        ln = conn.execute("SELECT * FROM salary_round_lines WHERE round_id=? AND employee_id=?", (rid, x["사번"])).fetchone()
        inp = {"employee_id": x["사번"], "raise_pct": x["제안 인상률(%)"], "raise_amount": x["인상액"], "new_base": x["변경 Base"], "new_pbb_target": x["변경 후 목표 PBB"],
               "link_review": 1 if x["평가 연계(Y/N)"].upper() in ("Y", "YES", "1") else 0, "comment": x["검토 의견"] or None}
        types = [t.strip() for t in x["변경 유형"].replace("/", ",").split(",") if t.strip()]
        bad = [t for t in types if t not in tmap]
        inp["change_types"] = [tmap[t] for t in types if t in tmap]
        nb = None
        if x["사번"] in seen:
            errs.append("파일 내 사번 중복")
        seen.add(x["사번"])
        if not ln:
            errs.append("라운드 대상자가 아님")
        else:
            if bad:
                errs.append(f"알 수 없는 변경 유형: {', '.join(bad)}")
            if x["통화"] and x["통화"] != ln["currency"]:
                errs.append("통화 변경 불가")
            try:
                nb = _resolve_line(dict(ln), inp)
            except HRValidationError as e:
                errs.append(str(e))
            if (nb is not None or inp["new_pbb_target"]) and not inp["change_types"]:
                errs.append("변경 유형 필수")
            if inp["link_review"] and not ln["review_id"]:
                errs.append("연계할 확정 평가 없음")
        same = ln is not None and nb == ln["new_base"] and (int(inp["new_pbb_target"]) if inp["new_pbb_target"] else None) == ln["new_pbb_target"] \
            and sorted(inp["change_types"]) == sorted(json.loads(ln["change_types"])) and inp["link_review"] == ln["link_review"] and (inp["comment"] or None) == (ln["comment"] or None)
        plan.append({"row_no": x["row_no"], "employee_id": x["사번"], "currency": ln and ln["currency"], "current_base": ln and ln["current_base"], "new_base": nb,
                     "pct": round((nb - ln["current_base"]) / ln["current_base"] * 100, 2) if nb is not None and ln and ln["current_base"] else None,
                     "action": "ERROR" if errs else ("SAME" if same else "UPDATE"), "errors": errs, "_inp": inp})
    counts = {}
    for p in plan:
        counts[p["action"]] = counts.get(p["action"], 0) + 1
    out = {"rows": [{k: v for k, v in p.items() if k != "_inp"} for p in plan], "counts": counts, "committed": False}
    if not commit:
        return out
    if counts.get("ERROR"):
        raise HRValidationError("오류 행이 있어 반영하지 않음 (전체 중단)")
    res = update_lines(conn, user, rid, [p["_inp"] for p in plan if p["action"] == "UPDATE"], actor_action="ROUND_EXCEL")
    return {**out, "committed": True, "changed": res["changed"]}


# ------------------------------------------------------------------ People Analytics: performance / compensation (descriptive, no causal claims)
def _q(vals, p):
    if not vals:
        return None
    s = sorted(vals)
    k = (len(s) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def analytics(conn, user: Principal, as_of: str | None = None) -> dict:
    if not (user.can("analytics.comp") or user.can("performance.manage")):
        raise PermissionError("analytics.comp")
    from .people import org_versions
    d = as_of or _today(conn)
    k = int(_setting(conn, "min_group_size_sensitive", "5"))
    gs = grades(conn)
    fx = {r["currency"]: r["rate_to_krw"] for r in conn.execute("SELECT currency, rate_to_krw FROM fx_rates WHERE valid_from<=? AND (valid_to IS NULL OR ?<valid_to)", (d, d))}
    fx_note = " · ".join(f"{c} 1 = KRW {v:,.0f}" for c, v in fx.items() if c != "KRW") + " (시드 고정 가정 환율, 통합 합계에만 사용)"
    revs = [dict(r) for r in conn.execute("SELECT * FROM performance_reviews")]
    years = sorted({r["year"] for r in revs})
    # --- performance
    by_year = []
    for y in years:
        ys = [r for r in revs if r["year"] == y]
        fin = [r for r in ys if r["status"] == "FINAL"]
        by_year.append({"year": y, "n": len(ys), "final": len(fin), "completion_pct": round(len(fin) / len(ys) * 100, 1) if ys else None,
                        **{g: sum(r["final_grade"] == g for r in fin) for g in gs}})
    # latest year whose review cycle is (mostly) closed; a few early finals in an open year would otherwise empty every group
    closed = [y["year"] for y in by_year if y["n"] and y["final"] / y["n"] >= 0.8]
    last_final_year = max(closed, default=max((r["year"] for r in revs if r["status"] == "FINAL"), default=None))
    vers = org_versions(conn, d)
    def group_of(o):
        seen = set()
        while o and o not in seen:
            seen.add(o)
            v = vers.get(o)
            if not v:
                return "미확인"
            if v["org_type"] == "GROUP" or not v["parent_org_id"]:
                return v["org_name"]
            o = v["parent_org_id"]
        return "미확인"
    by_group, suppressed = [], 0
    if last_final_year:
        acc = {}
        for r in revs:
            if r["year"] == last_final_year and r["status"] == "FINAL":
                a = _assignment_at(conn, r["employee_id"], f"{last_final_year}-12-31")
                acc.setdefault(group_of(a and a["org_id"]), []).append(r["final_grade"])
        for g, lst in sorted(acc.items()):
            if len(lst) < k:
                suppressed += 1
                continue
            by_group.append({"group": g, "n": len(lst), **{x: lst.count(x) for x in gs}})
    # --- individual grade change (consecutive final years)
    seq = {}
    for r in sorted(revs, key=lambda x: x["year"]):
        if r["status"] == "FINAL":
            seq.setdefault(r["employee_id"], []).append(r)
    order = {g: i for i, g in enumerate(gs)}
    moves = {"up": 0, "same": 0, "down": 0}
    for lst in seq.values():
        for a, b in zip(lst, lst[1:]):
            if b["year"] == a["year"] + 1:
                moves["up" if order[b["final_grade"]] < order[a["final_grade"]] else "down" if order[b["final_grade"]] > order[a["final_grade"]] else "same"] += 1
    # --- compensation
    hist_all = {}
    for e in conn.execute("SELECT DISTINCT employee_id FROM compensation_history"):
        hist_all[e[0]] = comp_history(conn, e[0])
    changes = [h for hs in hist_all.values() for h in hs if h["kind"] == "CHANGE" and h["delta"]]  # approved incl. scheduled (valid_from > as_of)
    raise_by_year = []
    for y in sorted({int(h["valid_from"][:4]) for h in changes}):
        ps = [h["pct"] for h in changes if int(h["valid_from"][:4]) == y and h["pct"] is not None]
        sch = sum(1 for h in changes if int(h["valid_from"][:4]) == y and h["valid_from"] > d)
        raise_by_year.append({"year": y, "n": len(ps), "scheduled": sch, "avg_pct": round(statistics.mean(ps), 2) if ps else None, "median_pct": round(statistics.median(ps), 2) if ps else None})
    totals = []
    first_year = int(min((h[0]["valid_from"] for h in hist_all.values() if h), default=d)[:4])
    for y in range(first_year, int(d[:4]) + 1):
        dd = min(f"{y}-12-31", d)
        rows = conn.execute("""SELECT c.currency, SUM(c.annual_base) s, COUNT(*) n FROM compensation_history c JOIN employment_spells s ON s.employee_id=c.employee_id AND s.hire_date<=:d AND (s.exit_date IS NULL OR :d<s.exit_date)
                               WHERE c.valid_from<=:d AND (c.valid_to IS NULL OR :d<c.valid_to) GROUP BY c.currency""", {"d": dd}).fetchall()
        by_c = {r["currency"]: {"sum": r["s"], "n": r["n"]} for r in rows}
        totals.append({"year": y, "as_of": dd, "by_currency": by_c, "total_krw": round(sum(v["sum"] * fx.get(c, 0) for c, v in by_c.items())) if all(c in fx for c in by_c) else None})
    cost_by_group = {}
    for r in conn.execute("""SELECT c.employee_id, c.currency, c.annual_base FROM compensation_history c JOIN employment_spells s ON s.employee_id=c.employee_id AND s.hire_date<=:d AND (s.exit_date IS NULL OR :d<s.exit_date)
                             WHERE c.valid_from<=:d AND (c.valid_to IS NULL OR :d<c.valid_to)""", {"d": d}):
        a = _assignment_at(conn, r["employee_id"], d)
        g = cost_by_group.setdefault(group_of(a and a["org_id"]), {"n": 0, "krw": 0})
        g["n"] += 1; g["krw"] += r["annual_base"] * fx.get(r["currency"], 0)
    cost_groups = [{"group": g, "n": v["n"], "base_total_krw": round(v["krw"])} for g, v in sorted(cost_by_group.items()) if v["n"] >= k]
    tnames = {t["code"]: t["name_ko"] for t in comp_types(conn)}
    type_dist = {}
    for h in changes:
        for t in (h["detail"]["change_types"] if h["detail"] else ["_UNKNOWN"]):
            type_dist[t] = type_dist.get(t, 0) + 1
    types = [{"type": tnames.get(t, "사유 미확인 (시드 이력)"), "n": n} for t, n in sorted(type_dist.items(), key=lambda x: -x[1])]
    rounds_ = []
    for r in conn.execute("SELECT * FROM salary_rounds WHERE status='APPLIED' ORDER BY effective_date"):
        rv = round_view(conn, Principal("analytics", "", "", None, [("COMP_HR", "ALL")]), r["round_id"])
        t = rv["simulation"]["total_krw"]
        rounds_.append({"round_id": r["round_id"], "name": r["name"], "effective_date": r["effective_date"], "budget_krw": r["budget_krw"],
                        "applied_increase_krw": t and t["increase_krw"], "diff_krw": t and r["budget_krw"] is not None and r["budget_krw"] - t["increase_krw"]})
    # --- job & tenure distribution (KRW only, suppressed below k)
    act = conn.execute("""SELECT c.employee_id, c.annual_base, s.hire_date FROM compensation_history c JOIN employment_spells s ON s.employee_id=c.employee_id AND s.hire_date<=:d AND (s.exit_date IS NULL OR :d<s.exit_date)
                          WHERE c.currency='KRW' AND c.valid_from<=:d AND (c.valid_to IS NULL OR :d<c.valid_to)""", {"d": d}).fetchall()
    jobs = {}
    for r in act:
        a = _assignment_at(conn, r["employee_id"], d)
        m = (date.fromisoformat(d) - date.fromisoformat(r["hire_date"])).days // 30
        jobs.setdefault((a and a["job_title"]) or "미확인", []).append((r["annual_base"], m))
    job_dist, new_vs = [], []
    for j, lst in sorted(jobs.items()):
        if len(lst) < k:
            continue
        v = [x[0] for x in lst]
        job_dist.append({"job_title": j, "n": len(v), "p25": round(_q(v, .25)), "median": round(_q(v, .5)), "p75": round(_q(v, .75)), "min": min(v), "max": max(v)})
        new = [x[0] for x in lst if x[1] < 12]
        old = [x[0] for x in lst if x[1] >= 12]
        if len(new) >= 2 and len(old) >= 2:
            new_vs.append({"job_title": j, "n_new": len(new), "median_new": round(statistics.median(new)), "n_existing": len(old), "median_existing": round(statistics.median(old)),
                           "gap_pct": round((statistics.median(new) / statistics.median(old) - 1) * 100, 1)})
    # --- linkage (explicit links only)
    linked = [h for h in changes if h["review"]]
    by_grade_raise = []
    for g in gs:
        ps = [h["pct"] for h in linked if h["review"]["final_grade"] == g and h["pct"] is not None]
        by_grade_raise.append({"grade": g, "n": len(ps), "avg_pct": round(statistics.mean(ps), 2) if ps else None, "median_pct": round(statistics.median(ps), 2) if ps else None})
    bon = []
    for e in hist_all:
        bon += bonus_rows(conn, e)
    by_grade_pbb = []
    for g in gs:
        rs = [b["rate_pct"] for b in bon if b["final_grade"] == g and b["rate_pct"] is not None and b["payment_status"] != "CANCELLED"]
        by_grade_pbb.append({"grade": g, "n": len(rs), "avg_rate_pct": round(statistics.mean(rs), 1) if rs else None, "median_rate_pct": round(statistics.median(rs), 1) if rs else None})
    after_review = []
    for y in years:
        fin = [r for r in revs if r["year"] == y and r["status"] == "FINAL"]
        if not fin:
            continue
        lk_ = sum(any(h["review"] and h["review"]["review_id"] == r["review_id"] for h in hist_all.get(r["employee_id"], [])) for r in fin)
        nxt = sum(any(h["kind"] == "CHANGE" and h["delta"] and f"{y + 1}-01-01" <= h["valid_from"] <= f"{y + 1}-12-31" for h in hist_all.get(r["employee_id"], [])) for r in fin)
        bonus_n = sum(any(b["review_id"] == r["review_id"] for b in bon) for r in fin)
        after_review.append({"year": y, "final": len(fin), "linked_comp": lk_, "comp_change_next_year": nxt, "pbb_paid_or_scheduled": bonus_n})
    hp = []
    for y in years:
        top = [r for r in revs if r["year"] == y and r["status"] == "FINAL" and r["final_grade"] in gs[:2]]
        if not top:
            continue
        exited = [r for r in top if conn.execute("SELECT 1 FROM employment_spells WHERE employee_id=? AND exit_date IS NOT NULL AND exit_date>? AND exit_date<=?", (r["employee_id"], f"{y}-12-31", d)).fetchone()]
        still = [r for r in top if _active_spell(conn, r["employee_id"], d)]
        hp.append({"year": y, "n": len(top), "employed_now": len(still), "exited_since": len(exited)})
    return {"as_of": d, "k": k, "grades": gs, "fx_note": fx_note,
            "performance": {"by_year": by_year, "by_group": by_group, "by_group_year": last_final_year, "suppressed_groups": suppressed, "grade_moves": moves},
            "comp": {"raise_by_year": raise_by_year, "totals": totals, "cost_by_group": cost_groups, "types": types, "rounds": rounds_, "job_dist": job_dist, "new_vs_existing": new_vs},
            "link": {"by_grade_raise": by_grade_raise, "n_linked": len(linked), "n_changes": len(changes), "n_scheduled": sum(h["valid_from"] > d for h in changes), "by_grade_pbb": by_grade_pbb, "after_review": after_review, "high_performers": hp},
            "notes": ["평가와 보상의 연계는 명시적으로 연결된 기록만 집계합니다. 시드 이력의 연봉 변경은 사유·근거가 기록되어 있지 않아 '미확인'입니다.",
                      "'다음 해 연봉 변경 있음'은 시점이 겹친다는 뜻일 뿐 평가가 원인이라는 의미가 아닙니다 (인과 아님).",
                      f"직무별·그룹별 표는 {k}명 미만 집단을 표시하지 않습니다. 기본연봉은 연간 run-rate(고정 OT 포함), KRW 직원 기준 분포.",
                      "PBB 지급률 = 확정 지급액 ÷ 성과연도 목표 PBB (실적 표시). 등급별 지급률 정책은 없음.",
                      "특허·논문 건수와 평가등급을 연결한 점수·순위는 산출하지 않습니다."]}
