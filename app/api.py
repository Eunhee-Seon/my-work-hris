"""HTTP API. Every route checks permissions server-side (401 no session, 403 no permission). Writes need X-Requested-With."""
from __future__ import annotations

import json
import re
import uuid

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse

from . import auth as A
from .auth import Principal, current_user, get_conn, require, require_write_header
from .db import now_utc, transaction
from .services import analytics as AN
from .services import certificates as CERT
from .services import corehr as CH
from .services import excel as XL
from .services import people as PE
from .services.audit import audit, row
from .services.metrics import setting

router = APIRouter(prefix="/api")
W = [Depends(require_write_header)]
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _date(conn, d):
    if d is None:
        return PE.business_date(conn)
    if not DATE.match(d):
        raise HTTPException(422, "date must be YYYY-MM-DD")
    return d


def _errors(fn):
    try:
        return fn()
    except CH.HRValidationError as e:
        raise HTTPException(422, str(e))
    except PermissionError as e:
        raise HTTPException(403, f"permission '{e}' required")


# ------------------------------------------------------------------ auth / meta
@router.post("/auth/login")
def login(response: Response, body: dict = Body(...), conn=Depends(get_conn)):
    token = A.login(conn, str(body.get("login", "")), str(body.get("password", "")))
    if not token:
        raise HTTPException(401, "invalid credentials")
    response.set_cookie(A.COOKIE, token, httponly=True, samesite="strict", max_age=A.SESSION_HOURS * 3600)
    return {"ok": True}


@router.post("/auth/logout", dependencies=W)
def logout(request: Request, response: Response, conn=Depends(get_conn)):
    if request.cookies.get(A.COOKIE):
        A.logout(conn, request.cookies[A.COOKIE])
    response.delete_cookie(A.COOKIE)
    return {"ok": True}


@router.get("/me")
def me(user: Principal = Depends(current_user)):
    actions = sorted({a for r in user.role_names for a in A.ROLE_ACTIONS.get(r, set())})
    return {"user_id": user.user_id, "login": user.login, "display_name": user.display_name, "employee_id": user.employee_id,
            "roles": [{"role": r, "scope": s} for r, s in user.roles], "actions": actions}


@router.get("/meta")
def meta(user: Principal = Depends(current_user), conn=Depends(get_conn)):
    q = conn.execute("SELECT run_id, as_of_date, ran_at, fail_count, warn_count FROM quality_runs ORDER BY ran_at DESC, rowid DESC LIMIT 1").fetchone()
    s = conn.execute("SELECT run_id, as_of_date, created_at, status FROM snapshot_runs ORDER BY created_at DESC, rowid DESC LIMIT 1").fetchone()
    return {"business_date": PE.business_date(conn), "cutoff": setting(conn, "cutoff"), "data_status": setting(conn, "data_status"),
            "source": "var/hris.db (seed: data/ + data_extension/)", "latest_quality": dict(q) if q else None,
            "latest_snapshot": dict(s) if s else None,
            "decisions": [dict(r) for r in conn.execute("SELECT key, value, description FROM app_settings WHERE source LIKE 'USER_DECISION%'")]}


@router.get("/workspace")
def workspace(user: Principal = Depends(current_user), conn=Depends(get_conn)):
    d = PE.business_date(conn)
    ev = [dict(r) for r in conn.execute("""SELECT event_id, event_type, effective_date, org_id, requisition_id, employee_id, certainty, status
        FROM planned_events WHERE effective_date > ? ORDER BY effective_date""", (d,))]
    if not user.can("directory"):
        for e in ev:
            e["employee_id"] = None
    pend = {}
    if user.can("corehr.approve") or user.can("corehr.request") or user.can("comp.request"):
        pend["hr_change_requests"] = conn.execute("SELECT COUNT(*) FROM hr_change_requests WHERE status='PENDING'").fetchone()[0]
    if user.can("cert.review"):
        pend["certificate_requests"] = conn.execute("SELECT COUNT(*) FROM certificate_requests WHERE status='REQUESTED'").fetchone()[0]
    if user.can("quality"):
        q = conn.execute("SELECT run_id FROM quality_runs ORDER BY ran_at DESC, rowid DESC LIMIT 1").fetchone()
        pend["quality_open_items"] = [dict(r) for r in conn.execute("SELECT rule_id, severity, status, error_count, description FROM quality_results WHERE run_id=? AND status<>'PASS'", (q[0],))] if q else []
    if user.can("cert.review") and "restricted" in A.ROLE_SECTIONS.get("HR_ADMIN", set()) and "HR_ADMIN" in user.role_names:
        pend["visa_expiring_90d"] = [dict(r) for r in conn.execute("""SELECT r.employee_id, r.visa_type, r.visa_expiry FROM restricted_personal r
            JOIN employment_spells s ON s.employee_id=r.employee_id AND s.exit_date IS NULL WHERE r.visa_expiry < date(?, '+90 day')""", (d,))]
    actions = [dict(r) for r in conn.execute("SELECT * FROM hr_actions WHERE status IN ('OPEN','IN_PROGRESS') ORDER BY due_date")]
    return {"business_date": d, "upcoming_events": ev, "pending": pend, "actions": actions}


@router.post("/actions", dependencies=W)
def create_action(body: dict = Body(...), user: Principal = Depends(require("analytics")), conn=Depends(get_conn)):
    if not body.get("title") or not body.get("due_date"):
        raise HTTPException(422, "title, due_date 필수")
    aid = "ACT-" + uuid.uuid4().hex[:8]
    with transaction(conn):
        conn.execute("INSERT INTO hr_actions VALUES (?,?,?,?,?,?,'OPEN',?,?)", (aid, body["title"][:200], body.get("source_metric"), body.get("source_version"),
                                                                              user.user_id, body["due_date"], body.get("evidence"), now_utc()))
        audit(conn, user.user_id, "ACTION_CREATE", "hr_actions", aid, None, body, correlation_id=aid)
    return row(conn, "hr_actions", "action_id", aid)


# ------------------------------------------------------------------ people / org
@router.get("/employees")
def employees(as_of: str | None = None, status: str = "ACTIVE", country: str | None = None, org_id: str | None = None,
              group: str | None = None, q: str | None = None, limit: int = Query(50, le=500), offset: int = 0,
              user: Principal = Depends(require("directory")), conn=Depends(get_conn)):
    return PE.directory(conn, user, _date(conn, as_of), status, country, org_id, group, q, limit, offset)


@router.get("/employees/{eid}")
def employee(eid: str, as_of: str | None = None, user: Principal = Depends(current_user), conn=Depends(get_conn)):
    d = _date(conn, as_of)
    out = PE.employee_360(conn, user, eid, d)
    if out is None:
        raise HTTPException(404, "employee not found")
    if out.get("forbidden"):
        raise HTTPException(403, "no access to this employee")
    if "restricted" in out or "military" in out:
        with transaction(conn):
            audit(conn, user.user_id, "VIEW_RESTRICTED", "employees", eid, None, {"sections": [s for s in ("restricted", "military") if s in out]},
                  correlation_id=uuid.uuid4().hex)
    return out


@router.get("/orgs")
def orgs(as_of: str | None = None, user: Principal = Depends(require("org")), conn=Depends(get_conn)):
    return sorted(PE.org_versions(conn, _date(conn, as_of)).values(), key=lambda o: o["org_id"])


@router.get("/org/chart")
def org_chart(as_of: str | None = None, user: Principal = Depends(require("org")), conn=Depends(get_conn)):
    return PE.org_chart(conn, _date(conn, as_of))


# ------------------------------------------------------------------ quality / audit
@router.get("/quality/latest")
def quality_latest(user: Principal = Depends(require("quality")), conn=Depends(get_conn)):
    r = conn.execute("SELECT * FROM quality_runs ORDER BY ran_at DESC, rowid DESC LIMIT 1").fetchone()
    if not r:
        return {"run": None, "results": []}
    res = [dict(x) | {"sample": json.loads(x["sample_json"])} for x in conn.execute("SELECT * FROM quality_results WHERE run_id=? ORDER BY CASE severity WHEN 'FAIL' THEN 0 WHEN 'WARN' THEN 1 ELSE 2 END, rule_id", (r["run_id"],))]
    for x in res:
        x.pop("sample_json")
        if not user.can("audit.view"):   # samples may contain ids; keep them to admins
            x["sample"] = []
    return {"run": dict(r), "results": res, "fixtures": [dict(f) for f in conn.execute("SELECT * FROM quality_test_cases")]}


@router.post("/quality/run", dependencies=W)
def quality_run(user: Principal = Depends(require("corehr.approve")), conn=Depends(get_conn)):
    from verify.quality import run_quality
    return run_quality(conn, persist=True)["summary"]


@router.get("/audit")
def audit_logs(entity: str | None = None, limit: int = Query(100, le=500), user: Principal = Depends(require("audit.view")), conn=Depends(get_conn)):
    sql, p = "SELECT * FROM audit_logs", []
    if entity:
        sql, p = sql + " WHERE entity=?", [entity]
    return [dict(r) for r in conn.execute(sql + " ORDER BY audit_id DESC LIMIT ?", (*p, limit))]


# ------------------------------------------------------------------ core HR
@router.get("/corehr/requests")
def hr_requests(status: str | None = None, user: Principal = Depends(current_user), conn=Depends(get_conn)):
    if not (user.can("corehr.request") or user.can("comp.request")):
        raise HTTPException(403, "permission 'corehr.request' required")
    types = [t for t in CH.APPLIERS if user.can(CH.REQUEST_PERMISSION.get(t, "corehr.request")) or user.can("corehr.approve")]
    sql = f"SELECT * FROM hr_change_requests WHERE type IN ({','.join('?'*len(types))})"
    p = list(types)
    if status:
        sql += " AND status=?"
        p.append(status)
    return [dict(r) for r in conn.execute(sql + " ORDER BY requested_at DESC", p)]


@router.post("/corehr/requests", dependencies=W)
def hr_submit(body: dict = Body(...), user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: CH.submit(conn, user, body.get("type"), body.get("payload") or {}))


@router.post("/corehr/requests/{rid}/decision", dependencies=W)
def hr_decide(rid: str, body: dict = Body(...), user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: CH.decide(conn, user, rid, bool(body.get("approve")), body.get("reason")))


# ------------------------------------------------------------------ certificates
@router.post("/certificates/requests", dependencies=W)
def cert_request(body: dict = Body(...), user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: CERT.request_certificate(conn, user, body))


@router.get("/certificates/requests")
def cert_requests(user: Principal = Depends(current_user), conn=Depends(get_conn)):
    if user.can("cert.review") or user.can("cert.issue"):
        rows = conn.execute("SELECT * FROM certificate_requests ORDER BY requested_at DESC").fetchall()
    elif user.employee_id:
        rows = conn.execute("SELECT * FROM certificate_requests WHERE employee_id=? ORDER BY requested_at DESC", (user.employee_id,)).fetchall()
    else:
        raise HTTPException(403, "no certificate access")
    return [dict(r) for r in rows]


@router.post("/certificates/requests/{rid}/decision", dependencies=W)
def cert_decide(rid: str, body: dict = Body(...), user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: CERT.review(conn, user, rid, bool(body.get("approve")), body.get("reason")))


@router.get("/certificates/issues")
def cert_ledger(user: Principal = Depends(current_user), conn=Depends(get_conn)):
    base = """SELECT i.issue_id, i.request_id, i.certificate_no, i.issued_at, i.issuer_user_id, i.template_version, i.document_hash, i.status,
              i.replaces_issue_id, i.revoked_at, i.reason, q.employee_id, q.type, q.language FROM certificate_issues i JOIN certificate_requests q USING(request_id)"""
    if user.can("cert.issue") or user.can("cert.review"):
        return [dict(r) for r in conn.execute(base + " ORDER BY i.issued_at DESC")]
    if user.employee_id:
        return [dict(r) for r in conn.execute(base + " WHERE q.employee_id=? ORDER BY i.issued_at DESC", (user.employee_id,))]
    raise HTTPException(403, "no certificate access")


@router.get("/certificates/issues/{iid}/pdf")
def cert_pdf(iid: str, user: Principal = Depends(current_user), conn=Depends(get_conn)):
    from .services.pdf import render
    issue = row(conn, "certificate_issues", "issue_id", iid)
    if not issue:
        raise HTTPException(404, "not found")
    if not CERT.can_view_issue(conn, user, issue):
        raise HTTPException(403, "no access to this certificate")
    if issue["status"] != "ISSUED":
        raise HTTPException(409, f"certificate is {issue['status']}")
    pdf = render(issue["payload_json"])
    with transaction(conn):
        audit(conn, user.user_id, "CERT_DOWNLOAD", "certificate_issues", iid, None, {"certificate_no": issue["certificate_no"]}, correlation_id=issue["request_id"])
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="{issue["certificate_no"]}.pdf"',
                                                                 "Cache-Control": "no-store"})


@router.post("/certificates/issues/{iid}/reissue", dependencies=W)
def cert_reissue(iid: str, body: dict = Body(...), user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: CERT.reissue(conn, user, iid, body.get("reason")))


@router.post("/certificates/issues/{iid}/revoke", dependencies=W)
def cert_revoke(iid: str, body: dict = Body(...), user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: CERT.revoke(conn, user, iid, body.get("reason")))


# ------------------------------------------------------------------ excel
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@router.get("/excel/export")
def excel_export(as_of: str | None = None, status: str = "ACTIVE", country: str | None = None, org_id: str | None = None,
                 sheets: str = "assignments,education,career", user: Principal = Depends(require("excel.export")), conn=Depends(get_conn)):
    d = _date(conn, as_of)
    data, info = XL.export_workbook(conn, user, d, status, country, org_id, [s.strip() for s in sheets.split(",") if s.strip()])
    with transaction(conn):
        audit(conn, user.user_id, "EXCEL_EXPORT", "employees", None, None, {"as_of": d, "status": status, "country": country, "org_id": org_id, **info},
              correlation_id=uuid.uuid4().hex)
    return Response(data, media_type=XLSX, headers={"Content-Disposition": f'attachment; filename="nexora_export_{d}.xlsx"', "Cache-Control": "no-store"})


@router.get("/excel/templates/compensation")
def excel_template(user: Principal = Depends(require("excel.import"))):
    return Response(XL.comp_template(), media_type=XLSX, headers={"Content-Disposition": 'attachment; filename="compensation_import_template.xlsx"'})


@router.post("/excel/imports", dependencies=W)
async def excel_upload(request: Request, user: Principal = Depends(require("excel.import")), conn=Depends(get_conn)):
    data = await request.body()
    name = request.headers.get("X-Filename", "upload.xlsx")
    return _errors(lambda: XL.stage_comp_import(conn, user, name, data))


@router.get("/excel/imports/{bid}")
def excel_preview(bid: str, user: Principal = Depends(require("excel.import")), conn=Depends(get_conn)):
    return _errors(lambda: XL.batch_preview(conn, bid))


@router.post("/excel/imports/{bid}/commit", dependencies=W)
def excel_commit(bid: str, user: Principal = Depends(require("excel.import")), conn=Depends(get_conn)):
    return _errors(lambda: XL.commit_comp_import(conn, user, bid))


# ------------------------------------------------------------------ performance
FLOW = {"DRAFT": "IN_REVIEW", "IN_REVIEW": "CALIBRATION", "CALIBRATION": "FINAL"}


@router.get("/performance/reviews")
def reviews(year: int = 2026, user: Principal = Depends(require("performance.view")), conn=Depends(get_conn)):
    d = PE.business_date(conn)
    rows = [dict(r) for r in conn.execute("SELECT * FROM performance_reviews WHERE year=? ORDER BY employee_id", (year,))]
    return [r for r in rows if "performance" in user.sections_for(conn, r["employee_id"], d)]


@router.post("/performance/reviews/{rid}/transition", dependencies=W)
def review_transition(rid: str, body: dict = Body(...), user: Principal = Depends(require("performance.manage")), conn=Depends(get_conn)):
    r = row(conn, "performance_reviews", "review_id", rid)
    if not r:
        raise HTTPException(404, "not found")
    if FLOW.get(r["status"]) != body.get("to"):
        raise HTTPException(422, f"허용 전환: {r['status']} → {FLOW.get(r['status'])}")
    grade = body.get("final_grade")
    if body["to"] == "FINAL" and grade not in ("S", "A", "B", "C", "D"):
        raise HTTPException(422, "FINAL 확정에는 final_grade(S/A/B/C/D) 필요")
    with transaction(conn):
        if body["to"] == "FINAL":
            conn.execute("UPDATE performance_reviews SET status='FINAL', final_grade=?, finalized_date=? WHERE review_id=?", (grade, PE.business_date(conn), rid))
        else:
            conn.execute("UPDATE performance_reviews SET status=? WHERE review_id=?", (body["to"], rid))
        audit(conn, user.user_id, "REVIEW_" + body["to"], "performance_reviews", rid, r, row(conn, "performance_reviews", "review_id", rid), correlation_id=rid)
    return row(conn, "performance_reviews", "review_id", rid)


@router.post("/performance/reviews/{rid}/correction", dependencies=W)
def review_correction(rid: str, body: dict = Body(...), user: Principal = Depends(require("performance.manage")), conn=Depends(get_conn)):
    r = row(conn, "performance_reviews", "review_id", rid)
    if not r or r["status"] != "FINAL":
        raise HTTPException(422, "정정은 FINAL 평가만")
    if body.get("final_grade") not in ("S", "A", "B", "C", "D") or not body.get("reason"):
        raise HTTPException(422, "final_grade와 reason 필수")
    n = r["revision_no"] + 1
    after = {**r, "final_grade": body["final_grade"], "revision_no": n}
    with transaction(conn):
        conn.execute("INSERT INTO performance_review_revisions VALUES (?,?,?,?,?,?,?)",
                     (rid, n, json.dumps(r, ensure_ascii=False), json.dumps(after, ensure_ascii=False), body["reason"], user.user_id, now_utc()))
        conn.execute("UPDATE performance_reviews SET final_grade=?, revision_no=? WHERE review_id=?", (body["final_grade"], n, rid))
        audit(conn, user.user_id, "REVIEW_CORRECTION", "performance_reviews", rid, r, after, reason=body["reason"], correlation_id=rid)
    return row(conn, "performance_reviews", "review_id", rid)


# ------------------------------------------------------------------ recruiting / research
@router.get("/recruiting/requisitions")
def requisitions(plan_id: str = "2027-Q1-41", status: str | None = None, user: Principal = Depends(current_user), conn=Depends(get_conn)):
    if not (user.can("recruiting") or user.can("corehr.request")):
        raise HTTPException(403, "permission 'recruiting' required")
    sql, p = "SELECT r.*, (SELECT COUNT(*) FROM candidates c WHERE c.requisition_id=r.requisition_id) candidates FROM requisitions r WHERE plan_id=?", [plan_id]
    if status:
        sql += " AND status=?"
        p.append(status)
    rows = [dict(r) for r in conn.execute(sql + " ORDER BY requisition_id", p)]
    if not user.can("analytics.comp"):
        for r in rows:
            r.pop("annual_base_budget_krw", None)
    return rows


@router.get("/recruiting/requisitions/{rid}/timeline")
def req_timeline(rid: str, user: Principal = Depends(require("recruiting")), conn=Depends(get_conn)):
    return [dict(r) for r in conn.execute("""SELECT e.candidate_id, c.channel, e.stage, e.event_date FROM candidate_stage_events e
        JOIN candidates c USING(candidate_id) WHERE e.requisition_id=? ORDER BY e.candidate_id, e.event_date, e.stage_event_id""", (rid,))]


@router.get("/recruiting/summary")
def recruiting_summary(user: Principal = Depends(require("recruiting")), conn=Depends(get_conn)):
    return AN.recruiting(conn, PE.business_date(conn))


@router.get("/research/summary")
def research_summary(user: Principal = Depends(require("research")), conn=Depends(get_conn)):
    d = PE.business_date(conn)
    out = AN.rnd(conn, d)
    out["patents"] = [dict(r) for r in conn.execute("""SELECT p.*, (SELECT group_concat(employee_id, ', ') FROM (SELECT employee_id FROM patent_inventors i
        WHERE i.patent_id=p.patent_id ORDER BY inventor_order)) inventors FROM patents p ORDER BY filed_date DESC""")]
    return out


# ------------------------------------------------------------------ analytics
@router.get("/analytics/latest")
def analytics_latest(user: Principal = Depends(require("analytics")), conn=Depends(get_conn)):
    snap = AN.latest(conn)
    last_any = AN.latest(conn, published_only=False)
    if not snap:
        raise HTTPException(404, "no published snapshot")
    p = json.loads(snap["payload_json"])
    if not user.can("analytics.comp"):
        p.pop("compensation", None)
        p.pop("performance", None)
        p["overview"] = {k: v for k, v in p["overview"].items() if not k.startswith("annual_")}
    return {"run_id": snap["run_id"], "status": snap["status"], "created_at": snap["created_at"],
            "latest_attempt": {k: last_any[k] for k in ("run_id", "status", "created_at")} if last_any else None, "payload": p}


@router.post("/analytics/publish", dependencies=W)
def analytics_publish(user: Principal = Depends(require("corehr.approve")), conn=Depends(get_conn)):
    return AN.publish(conn)
