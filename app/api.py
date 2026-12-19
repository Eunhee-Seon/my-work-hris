"""HTTP API. Every route checks permissions server-side (401 no session, 403 no permission). Writes need X-Requested-With."""
from __future__ import annotations

import json
import re
import sqlite3
import uuid

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request, Response

from . import auth as A
from . import readonly as RO
from .auth import Principal, current_user, get_conn, require, require_write_header
from .db import now_utc, transaction
from .services import analytics as AN
from .services import calendar as CAL
from .services import access as ACC
from .services import calibration as CB
from .services import comptrack as CT
from .services import laborcost as LC
from .services import scenarios as SC
from .services import execdash as XD
from .services import outlook as OL
from .services import report_email as RE
from .services import hcpace as HP
from .services import insight as INS
from .services import orgsize as OS
from .services import forecast as FC
from .services import fx as FX
from .services import recruiting as RC
from .services import certificates as CERT
from .services import corehr as CH
from .services import excel as XL
from .services import people as PE
from .services import records as REC
from .services import exits as EX
from .services import perfcomp as PC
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
    except sqlite3.IntegrityError as e:
        raise HTTPException(422, f"데이터 무결성 위반: {e}")
    except PermissionError as e:
        raise HTTPException(403, f"permission '{e}' required")
    except LookupError as e:
        raise HTTPException(404, f"not found: {e}")


# ------------------------------------------------------------------ auth / meta
@router.post("/auth/login")
def login(response: Response, body: dict = Body(...), conn=Depends(get_conn)):
    token = A.login(conn, str(body.get("login", "")), str(body.get("password", "")))
    if not token:
        raise HTTPException(401, "invalid credentials")
    response.set_cookie(A.COOKIE, token, httponly=True, samesite="strict", secure=RO.READONLY, max_age=A.SESSION_HOURS * 3600)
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
            "source": ("var/hris_synthetic_v2.db (seed: baseline + NEXORA_DATA_V2 + 현실화 오버레이)" if setting(conn, "seed_profile") == "synthetic_v2"
                       else "var/hris.db (seed: data/ + data_extension/)"), "seed_profile": setting(conn, "seed_profile"),
            "read_only": RO.READONLY, "open_view": RO.OPEN, "latest_quality": dict(q) if q else None,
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
    if user.can("cert.review") and "restricted" in A.ROLE_SECTIONS.get("HR_ADMIN", set()) and user.role_names & {"HR_ADMIN", "HR_LEAD"}:
        pend["visa_expiring_90d"] = [dict(r) for r in conn.execute("""SELECT r.employee_id, r.visa_type, r.visa_expiry FROM restricted_personal r
            JOIN employment_spells s ON s.employee_id=r.employee_id AND s.exit_date IS NULL WHERE r.visa_expiry < date(?, '+90 day')""", (d,))]
    if user.can("recruiting.edit"):
        pend["refund_reviews"] = [dict(r) for r in conn.execute("""SELECT f.refund_case_id, f.employee_id, e.display_name, f.status, f.estimated_refund_krw, f.notice_deadline
            FROM recruit_refund_cases f JOIN employees e USING(employee_id) WHERE f.status IN ('UNDER_REVIEW','REPLACEMENT_PENDING') ORDER BY f.exit_date""")]
    actions = [dict(r) for r in conn.execute("SELECT * FROM hr_actions WHERE status IN ('OPEN','IN_PROGRESS') ORDER BY due_date")]
    return {"business_date": d, "upcoming_events": ev, "pending": pend, "actions": actions}


@router.get("/calendar")
def calendar(d_from: str = Query(..., alias="from"), d_to: str = Query(..., alias="to"), user: Principal = Depends(current_user), conn=Depends(get_conn)):
    d_from, d_to = _date(conn, d_from), _date(conn, d_to)
    if d_to < d_from or (int(d_to[:4]) - int(d_from[:4])) > 2:
        raise HTTPException(422, "기간은 from ≤ to, 2년 이내")
    return CAL.events(conn, user, d_from, d_to, PE.business_date(conn))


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
              group: str | None = None, q: str | None = None, office: str | None = None, limit: int = Query(50, le=1000), offset: int = 0,
              user: Principal = Depends(require("directory")), conn=Depends(get_conn)):
    return PE.directory(conn, user, _date(conn, as_of), status, country, org_id, group, q, limit, offset, office=office)


@router.get("/search")
def search(q: str = "", user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return PE.search(conn, user, q[:60], PE.business_date(conn))


@router.get("/fx/reference")
def fx_reference(user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return FX.reference(conn)          # display-only "≈ ₩"; pay math uses the round's fixed rate


@router.get("/lookups")
def lookups(user: Principal = Depends(current_user), conn=Depends(get_conn)):
    d = PE.business_date(conn)
    col = lambda sql: [r[0] for r in conn.execute(sql) if r[0]]
    return {"business_date": d,
            "offices": col("SELECT DISTINCT office FROM work_location_history ORDER BY office"),
            "countries": ["KR", "US"], "currencies": {"KR": "KRW", "US": "USD"},
            "nationalities": col("SELECT DISTINCT nationality FROM employees ORDER BY nationality"),
            "job_titles": col("SELECT DISTINCT job_title FROM assignments ORDER BY job_title"),
            "exit_types": col("SELECT DISTINCT exit_type FROM employment_spells WHERE exit_type IS NOT NULL ORDER BY 1"),
            "exit_reasons": col("SELECT DISTINCT exit_reason FROM employment_spells WHERE exit_reason IS NOT NULL ORDER BY 1"),
            "leave_types": [dict(r) for r in conn.execute("SELECT leave_type, name_ko, name_en FROM leave_types ORDER BY leave_type")],
            "degrees": ["Bachelor", "Master", "PhD"], "employment_types": ["Regular", "Contract", "Intern"],
            "job_families": col("SELECT DISTINCT job_family FROM career_history ORDER BY 1"),
            "jurisdictions": col("SELECT DISTINCT jurisdiction FROM patents ORDER BY 1"),
            "comp_change_types": PC.comp_types(conn), "grades": PC.grades(conn), "achievement_types": PC.ACH_TYPES,
            "publication_types": col("SELECT DISTINCT type FROM publications ORDER BY 1"), "discipline_stages": PC.DISC_STAGES}


# ------------------------------------------------------------------ record edits (direct save + audit)
@router.put("/employees/{eid}/basic", dependencies=W)
def save_basic(eid: str, body: dict = Body(...), user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: REC.save_basic(conn, user, eid, body))


@router.put("/employees/{eid}/restricted", dependencies=W)
def save_restricted(eid: str, body: dict = Body(...), user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: REC.save_restricted(conn, user, eid, body))


@router.post("/employees/{eid}/records/{kind}", dependencies=W)
def add_record(eid: str, kind: str, body: dict = Body(...), user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: REC.save_record(conn, user, eid, kind, body))


@router.put("/employees/{eid}/records/{kind}/{rid}", dependencies=W)
def edit_record(eid: str, kind: str, rid: str, body: dict = Body(...), user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: REC.save_record(conn, user, eid, kind, body, rid))


@router.post("/employees/{eid}/records/{kind}/{rid}/delete", dependencies=W)
def delete_record(eid: str, kind: str, rid: str, body: dict = Body(...), user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: REC.delete_record(conn, user, eid, kind, rid, body.get("reason")))


@router.get("/employees/{eid}")
def employee(eid: str, as_of: str | None = None, user: Principal = Depends(current_user), conn=Depends(get_conn)):
    d = _date(conn, as_of)
    out = PE.employee_360(conn, user, eid, d)
    if out is None:
        raise HTTPException(404, "employee not found")
    if out.get("forbidden"):
        raise HTTPException(403, "no access to this employee")
    viewed = [s for s in ("restricted", "military") if s in out]
    if any(x.get("interview_access") == "FULL" and x.get("interview") for x in out.get("exits", [])):
        viewed.append("exit_interview")
    if viewed:
        with transaction(conn):
            audit(conn, user.user_id, "VIEW_RESTRICTED", "employees", eid, None, {"sections": viewed}, correlation_id=uuid.uuid4().hex)
    return out


@router.get("/orgs")
def orgs(as_of: str | None = None, user: Principal = Depends(require("org")), conn=Depends(get_conn)):
    return sorted(PE.org_versions(conn, _date(conn, as_of)).values(), key=lambda o: o["org_id"])


@router.get("/org/chart")
def org_chart(as_of: str | None = None, user: Principal = Depends(require("org")), conn=Depends(get_conn)):
    return PE.org_chart(conn, _date(conn, as_of))


@router.get("/org/compare")
def org_compare(date_from: str = Query(..., alias="from"), date_to: str = Query(..., alias="to"),
                user: Principal = Depends(require("org")), conn=Depends(get_conn)):
    return PE.compare_trees(PE.org_chart(conn, _date(conn, date_from)), PE.org_chart(conn, _date(conn, date_to)))


@router.get("/org/{org_id}")
def org_detail(org_id: str, as_of: str | None = None, user: Principal = Depends(require("org")), conn=Depends(get_conn)):
    out = PE.org_detail(conn, user, org_id, _date(conn, as_of))
    if out is None:
        raise HTTPException(404, "조직 없음")
    return out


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
    out = []
    for r in conn.execute(sql + " ORDER BY requested_at DESC", p):
        x = dict(r)
        x["summary"] = CH.describe(x["type"], json.loads(x["payload_json"]))
        e = x["employee_id"] and conn.execute("SELECT display_name FROM employees WHERE employee_id=?", (x["employee_id"],)).fetchone()
        x["employee_name"] = e[0] if e else None
        res = json.loads(x["result_json"]) if x["result_json"] else {}
        x["result_employee_id"] = res.get("employee_id")
        x["error"] = res.get("error")
        out.append(x)
    return out


@router.post("/corehr/preview", dependencies=W)
def hr_preview(body: dict = Body(...), user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: CH.preview(conn, user, body.get("type"), body.get("payload") or {}))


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


_CERT_REQ = """SELECT q.*, e.display_name, ur.display_name requester_name, uv.display_name reviewer_name FROM certificate_requests q
    LEFT JOIN employees e USING(employee_id) LEFT JOIN users ur ON ur.user_id=q.requester_user_id LEFT JOIN users uv ON uv.user_id=q.reviewer_user_id"""


@router.post("/certificates/preview", dependencies=W)
def cert_preview(body: dict = Body(...), user: Principal = Depends(current_user), conn=Depends(get_conn)):
    """Contents the certificate would have if issued today (same permission/eligibility checks). Writes nothing — allowed read-only."""
    return _errors(lambda: CERT.preview(conn, user, body))


@router.post("/certificates/preview/pdf", dependencies=W)
def cert_preview_pdf(body: dict = Body(...), user: Principal = Depends(current_user), conn=Depends(get_conn)):
    from .services.pdf import render
    p = _errors(lambda: CERT.preview(conn, user, body))
    return Response(render(CERT.canonical(p)), media_type="application/pdf",
                    headers={"Content-Disposition": 'inline; filename="certificate_preview.pdf"', "Cache-Control": "no-store"})


@router.get("/certificates/requests")
def cert_requests(user: Principal = Depends(current_user), conn=Depends(get_conn)):
    if user.can("cert.review") or user.can("cert.issue"):
        rows = conn.execute(_CERT_REQ + " ORDER BY q.requested_at DESC").fetchall()
    elif user.employee_id:
        rows = conn.execute(_CERT_REQ + " WHERE q.employee_id=? ORDER BY q.requested_at DESC", (user.employee_id,)).fetchall()
    else:
        raise HTTPException(403, "no certificate access")
    return [dict(r) for r in rows]


@router.post("/certificates/requests/{rid}/decision", dependencies=W)
def cert_decide(rid: str, body: dict = Body(...), user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: CERT.review(conn, user, rid, bool(body.get("approve")), body.get("reason")))


@router.get("/certificates/issues")
def cert_ledger(user: Principal = Depends(current_user), conn=Depends(get_conn)):
    base = """SELECT i.issue_id, i.request_id, i.certificate_no, i.issued_at, i.issuer_user_id, i.template_version, i.document_hash, i.status,
              i.replaces_issue_id, i.revoked_at, i.reason, q.employee_id, q.type, q.language, q.purpose, e.display_name, u.display_name issuer_name,
              (SELECT certificate_no FROM certificate_issues o WHERE o.issue_id=i.replaces_issue_id) replaces_no
              FROM certificate_issues i JOIN certificate_requests q USING(request_id) LEFT JOIN employees e ON e.employee_id=q.employee_id
              LEFT JOIN users u ON u.user_id=i.issuer_user_id"""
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
                 sheets: str = "assignments,education,career", office: str | None = None, ids: str | None = None,
                 user: Principal = Depends(require("excel.export")), conn=Depends(get_conn)):
    d = _date(conn, as_of)
    idset = {i for i in (ids or "").split(",") if re.fullmatch(r"NX\d{4}", i)} or None
    data, info = XL.export_workbook(conn, user, d, status, country, org_id, [s.strip() for s in sheets.split(",") if s.strip()],
                                    office=office, ids_filter=idset)
    with transaction(conn):
        audit(conn, user.user_id, "EXCEL_EXPORT", "employees", None, None, {"as_of": d, "status": status, "country": country, "org_id": org_id, **info},
              correlation_id=uuid.uuid4().hex)
    return Response(data, media_type=XLSX, headers={"Content-Disposition": f'attachment; filename="nexora_export_{d}.xlsx"', "Cache-Control": "no-store"})


@router.get("/excel/templates/compensation")
def excel_template(user: Principal = Depends(require("excel.import"))):
    return Response(XL.comp_template(), media_type=XLSX, headers={"Content-Disposition": 'attachment; filename="compensation_import_template.xlsx"'})


@router.get("/excel/templates/org")
def excel_org_template(user: Principal = Depends(require("org.request"))):
    return Response(XL.org_template(), media_type=XLSX, headers={"Content-Disposition": 'attachment; filename="org_reorg_template.xlsx"'})


@router.post("/excel/imports", dependencies=W)
async def excel_upload(request: Request, user: Principal = Depends(current_user), conn=Depends(get_conn)):
    data = await request.body()
    name = request.headers.get("X-Filename", "upload.xlsx")
    if request.headers.get("X-Module", "compensation") == "org_reorg":
        return _errors(lambda: XL.stage_org_import(conn, user, name, data))
    if not user.can("excel.import"):
        raise HTTPException(403, "permission 'excel.import' required")
    return _errors(lambda: XL.stage_comp_import(conn, user, name, data))


@router.post("/excel/imports/{bid}/submit", dependencies=W)
def excel_submit(bid: str, user: Principal = Depends(require("org.request")), conn=Depends(get_conn)):
    return _errors(lambda: XL.submit_org_import(conn, user, bid))


@router.get("/excel/imports/{bid}")
def excel_preview(bid: str, user: Principal = Depends(current_user), conn=Depends(get_conn)):
    if not (user.can("excel.import") or user.can("org.request")):
        raise HTTPException(403, "permission 'excel.import' required")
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
    if body["to"] == "FINAL" and grade not in PC.grades(conn):
        raise HTTPException(422, f"FINAL 확정에는 final_grade({'/'.join(PC.grades(conn))}) 필요")
    with transaction(conn):
        if body["to"] == "FINAL":
            PC.finalize_snapshot(conn, user, rid)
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
    if body.get("final_grade") not in PC.grades(conn) or not body.get("reason"):
        raise HTTPException(422, "final_grade와 reason 필수")
    n = r["revision_no"] + 1
    after = {**r, "final_grade": body["final_grade"], "revision_no": n}
    with transaction(conn):
        conn.execute("INSERT INTO performance_review_revisions VALUES (?,?,?,?,?,?,?)",
                     (rid, n, json.dumps(r, ensure_ascii=False), json.dumps(after, ensure_ascii=False), body["reason"], user.user_id, now_utc()))
        conn.execute("UPDATE performance_reviews SET final_grade=?, revision_no=? WHERE review_id=?", (body["final_grade"], n, rid))
        CB._step(conn, rid, "FINAL", body["final_grade"], f"확정 후 정정 {n}회: {body['reason']}", user.user_id, now_utc())
        audit(conn, user.user_id, "REVIEW_CORRECTION", "performance_reviews", rid, r, after, reason=body["reason"], correlation_id=rid)
    return row(conn, "performance_reviews", "review_id", rid)


@router.get("/performance/list")
def review_list(year: int, status: str | None = None, q: str | None = None, user: Principal = Depends(require("performance.view")), conn=Depends(get_conn)):
    return {"rows": PC.review_list(conn, user, year, status, q), "grades": PC.grades(conn),
            "total": conn.execute("SELECT COUNT(*) FROM performance_reviews WHERE year=?", (year,)).fetchone()[0],
            "years": [r[0] for r in conn.execute("SELECT DISTINCT year FROM performance_reviews ORDER BY year DESC")]}


@router.get("/performance/reviews/{rid}")
def review_detail(rid: str, user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: PC.review_detail(conn, user, rid))


@router.put("/performance/reviews/{rid}", dependencies=W)
def review_save(rid: str, body: dict = Body(...), user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: PC.save_review(conn, user, rid, body))


@router.post("/performance/reviews/{rid}/evidence", dependencies=W)
def review_evidence(rid: str, body: dict = Body(...), user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: PC.link_evidence(conn, user, rid, body))


# ------------------------------------------------------------------ compensation
@router.get("/comp/types")
def comp_types(user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return PC.comp_types(conn)


@router.get("/comp/changes/{comp_id}")
def comp_change(comp_id: str, user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: PC.comp_detail(conn, user, comp_id))


@router.post("/comp/bonus", dependencies=W)
def bonus_create(body: dict = Body(...), user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: PC.create_bonus(conn, user, body))


@router.post("/employees/{eid}/allowances", dependencies=W)
def allowance_add(eid: str, body: dict = Body(...), user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: PC.add_allowance(conn, user, eid, body))


@router.post("/allowances/{aid}/end", dependencies=W)
def allowance_end(aid: str, body: dict = Body(...), user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: PC.end_allowance(conn, user, aid, body))


@router.get("/comp/rounds")
def round_list(user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: PC.rounds(conn, user))


@router.post("/comp/rounds", dependencies=W)
def round_create(body: dict = Body(...), user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: PC.create_round(conn, user, body))


@router.get("/comp/rounds/{rid}")
def round_get(rid: str, user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: PC.round_view(conn, user, rid))


@router.put("/comp/rounds/{rid}/lines", dependencies=W)
def round_lines(rid: str, body: dict = Body(...), user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: PC.update_lines(conn, user, rid, body.get("lines") or []))


@router.post("/comp/rounds/{rid}/submit", dependencies=W)
def round_submit(rid: str, user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: PC.submit_round(conn, user, rid))


@router.post("/comp/rounds/{rid}/cancel", dependencies=W)
def round_cancel(rid: str, user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: PC.cancel_round(conn, user, rid))


@router.get("/comp/rounds/{rid}/excel")
def round_excel(rid: str, user: Principal = Depends(current_user), conn=Depends(get_conn)):
    data = _errors(lambda: PC.round_sheet(conn, user, rid))
    return Response(data, media_type=XLSX, headers={"Content-Disposition": f'attachment; filename="salary_round_{rid}.xlsx"', "Cache-Control": "no-store"})


@router.post("/comp/rounds/{rid}/excel", dependencies=W)
async def round_excel_upload(rid: str, request: Request, commit: int = 0, user: Principal = Depends(current_user), conn=Depends(get_conn)):
    data = await request.body()
    return _errors(lambda: PC.round_import(conn, user, rid, data, bool(commit)))


@router.get("/excel/templates/reviews")
def review_excel(year: int, user: Principal = Depends(require("performance.manage")), conn=Depends(get_conn)):
    return Response(PC.review_template(conn, user, year), media_type=XLSX, headers={"Content-Disposition": f'attachment; filename="reviews_{year}.xlsx"', "Cache-Control": "no-store"})


@router.post("/excel/reviews", dependencies=W)
async def review_excel_upload(request: Request, commit: int = 0, user: Principal = Depends(current_user), conn=Depends(get_conn)):
    data = await request.body()
    return _errors(lambda: PC.review_import(conn, user, data, bool(commit)))


@router.get("/analytics/headcount-pace")
def headcount_pace(year: int | None = None, as_of: str | None = None, user: Principal = Depends(require("analytics")), conn=Depends(get_conn)):
    d = _date(conn, as_of)
    if year is None:
        live = [r[0] for r in conn.execute("SELECT DISTINCT year FROM headcount_targets WHERE superseded_at IS NULL AND year >= ?", (int(d[:4]),))]
        year = min(live) if live else int(d[:4]) + (1 if d[5:7] == "12" else 0)
    return HP.build(conn, user, year, d)


@router.get("/analytics/headcount-targets/history")
def headcount_target_history(year: int, user: Principal = Depends(require("analytics")), conn=Depends(get_conn)):
    return HP.history(conn, year)


@router.put("/analytics/headcount-targets", dependencies=W)
def headcount_targets_save(body: dict = Body(...), user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: HP.save_targets(conn, user, body))


@router.put("/analytics/headcount-pace/settings", dependencies=W)
def headcount_pace_settings(body: dict = Body(...), user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: HP.save_settings(conn, user, body))


@router.get("/comp/tracking")
def comp_tracking(as_of: str | None = None, user: Principal = Depends(require("analytics.comp")), conn=Depends(get_conn)):
    return CT.build(conn, _date(conn, as_of))


YM = re.compile(r"^\d{4}-\d{2}$")


def _ym(v):
    if v is not None and not YM.match(v):
        raise HTTPException(422, "month must be YYYY-MM")
    return v


def _lc(fn):
    try:
        return fn()
    except ValueError as e:
        raise HTTPException(422, str(e))


@router.get("/analytics/laborcost")
def laborcost(date_from: str | None = Query(None, alias="from"), date_to: str | None = Query(None, alias="to"), by: str | None = None,
              level: str = "group", month: str | None = None, as_of: str | None = None,
              user: Principal = Depends(require("analytics.comp")), conn=Depends(get_conn)):
    d = _date(conn, as_of)
    if by:
        return _lc(lambda: LC.breakdown(conn, d, by, level, _ym(month)))
    return LC.monthly(conn, d, _ym(date_from), _ym(date_to))


@router.get("/analytics/laborcost/cross")
def laborcost_cross(row: str, col: str, month: str | None = None, level: str = "group", as_of: str | None = None,
                    user: Principal = Depends(require("analytics.comp")), conn=Depends(get_conn)):
    return _lc(lambda: LC.cross(conn, _date(conn, as_of), row, col, _ym(month), level))


@router.get("/analytics/laborcost/bridge")
def laborcost_bridge(month: str | None = None, as_of: str | None = None, user: Principal = Depends(require("analytics.comp")), conn=Depends(get_conn)):
    return LC.bridge(conn, _date(conn, as_of), _ym(month))


@router.get("/analytics/scenarios")
def analytics_scenarios(horizon: int = 12, raise_pct: float | None = Query(None, ge=-20, le=50), as_of: str | None = None,
                        user: Principal = Depends(require("analytics")), conn=Depends(get_conn)):
    return _lc(lambda: SC.build(conn, _date(conn, as_of), user.can("analytics.comp"), horizon, raise_pct))


# ------------------------------------------------------------------ Executive Dashboard / Report (same aggregator)
def _hr_lead(user: Principal):
    if "HR_LEAD" not in user.role_names:
        raise HTTPException(403, "인사팀장만 보고서를 만들거나 발송할 수 있습니다")


@router.get("/exec/dashboard")
def exec_dashboard(user: Principal = Depends(require("analytics")), conn=Depends(get_conn)):
    return XD.build(conn, user)


@router.get("/reports/exec/runs")
def exec_runs(user: Principal = Depends(require("analytics")), conn=Depends(get_conn)):
    return {"runs": XD.list_runs(conn), "can_create": "HR_LEAD" in user.role_names}


@router.post("/reports/exec/runs", dependencies=W)
def exec_run_create(user: Principal = Depends(require("analytics")), conn=Depends(get_conn)):
    _hr_lead(user)
    with transaction(conn):
        r = XD.create_run(conn, user)
        audit(conn, user.user_id, "REPORT_RUN", "report_runs", r["run_id"], after={"as_of": r["as_of"], "sha256": r["sha256"]})
    return {**r, "payload": XD.redact(r["payload"], user)}


@router.get("/reports/exec/runs/{run_id}")
def exec_run(run_id: str, user: Principal = Depends(require("analytics")), conn=Depends(get_conn)):
    r = XD.get_run(conn, run_id)
    if not r:
        raise HTTPException(404, "보고서 없음")
    return {**r, "payload": XD.redact(r["payload"], user)}


def _run(conn, run_id):
    r = XD.get_run(conn, run_id)
    if not r:
        raise HTTPException(404, "보고서 없음")
    return r


@router.get("/reports/exec/runs/{run_id}/email")
def exec_run_email(run_id: str, recipient_id: int | None = None, request: Request = None, user: Principal = Depends(require("analytics")), conn=Depends(get_conn)):
    rec = None
    if recipient_id is not None:
        _hr_lead(user)                                                    # previewing someone else's view is the HR lead's job
        rec = next((r for r in RE.recipients(conn) if r["recipient_id"] == recipient_id), None)
        if not rec:
            raise HTTPException(404, "수신자 없음")
    else:
        rec = {"user_id": user.user_id}                                     # default preview = what the viewer may see
    return Response(RE.render(conn, _run(conn, run_id), rec, str(request.base_url)), media_type="text/html; charset=utf-8")


@router.get("/reports/exec/email/settings")
def exec_email_settings(user: Principal = Depends(require("analytics")), conn=Depends(get_conn)):
    _hr_lead(user)
    return {"recipients": RE.recipients(conn), "eligible_users": RE.eligible_users(conn), "schedule": RE.schedule(conn), "weekdays": RE.WEEKDAYS,
            "sender": "DRY_RUN", "sender_note": "실제 발송 수단은 아직 정하지 않았습니다. 지금은 발송 기록(dry-run)만 남깁니다"}


@router.post("/reports/exec/email/recipients", dependencies=W)
def exec_email_recipient_add(body: dict = Body(...), user: Principal = Depends(require("analytics")), conn=Depends(get_conn)):
    _hr_lead(user)
    with transaction(conn):
        r = _lc(lambda: RE.add_recipient(conn, user, body, PE.business_date(conn)))
        audit(conn, user.user_id, "EMAIL_RECIPIENT_ADD", "email_recipients", str(r["recipient_id"]), after={"user_id": body.get("user_id"), "email_set": bool(body.get("email"))})
    return r


@router.post("/reports/exec/email/recipients/{rid}/deactivate", dependencies=W)
def exec_email_recipient_off(rid: int, user: Principal = Depends(require("analytics")), conn=Depends(get_conn)):
    _hr_lead(user)
    with transaction(conn):
        _lc(lambda: RE.deactivate(conn, rid, PE.business_date(conn)))
        audit(conn, user.user_id, "EMAIL_RECIPIENT_OFF", "email_recipients", str(rid))
    return {"ok": True}


@router.put("/reports/exec/email/schedule", dependencies=W)
def exec_email_schedule(body: dict = Body(...), user: Principal = Depends(require("analytics")), conn=Depends(get_conn)):
    _hr_lead(user)
    with transaction(conn):
        s = _lc(lambda: RE.set_schedule(conn, user, body))
        audit(conn, user.user_id, "EMAIL_SCHEDULE", "email_schedules", "EXEC_WEEKLY", after=s)
    return s


@router.post("/reports/exec/runs/{run_id}/send", dependencies=W)
def exec_run_send(run_id: str, dry_run: int = 1, request: Request = None, user: Principal = Depends(require("analytics")), conn=Depends(get_conn)):
    _hr_lead(user)
    with transaction(conn):
        out = _lc(lambda: RE.send(conn, user, _run(conn, run_id), bool(dry_run), str(request.base_url)))
        audit(conn, user.user_id, "REPORT_SEND", "report_runs", run_id, after=out)
    return out


@router.get("/reports/exec/runs/{run_id}/log")
def exec_run_log(run_id: str, user: Principal = Depends(require("analytics")), conn=Depends(get_conn)):
    _hr_lead(user)
    return RE.log(conn, run_id)


@router.get("/analytics/perfcomp")
def perfcomp_analytics(as_of: str | None = None, user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: PC.analytics(conn, user, _date(conn, as_of)))


# ------------------------------------------------------------------ evidence / awards / discipline
@router.post("/evidence/achievements", dependencies=W)
def achievement_create(body: dict = Body(...), user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: PC.create_achievement(conn, user, body))


@router.post("/research/publications", dependencies=W)
def publication_create(body: dict = Body(...), user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: PC.create_publication(conn, user, body))


@router.post("/employees/{eid}/awards", dependencies=W)
def award_create(eid: str, body: dict = Body(...), user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: PC.create_award(conn, user, eid, body))


@router.post("/awards/{aid}/cancel", dependencies=W)
def award_cancel(aid: str, body: dict = Body(...), user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: PC.cancel_award(conn, user, aid, body))


@router.post("/employees/{eid}/discipline", dependencies=W)
def discipline_create(eid: str, body: dict = Body(...), user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: PC.save_discipline(conn, user, eid, body))


@router.put("/employees/{eid}/discipline/{case_id}", dependencies=W)
def discipline_revise(eid: str, case_id: str, body: dict = Body(...), user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: PC.save_discipline(conn, user, eid, body, case_id))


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


# lightweight recruiting (V2_PRODUCT_SPEC §10)
@router.get("/recruiting/tos")
def rc_tos(view: str = "active", plan: str | None = None, user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: RC.to_list(conn, user, view, plan))


@router.get("/recruiting/tos/{gid}")
def rc_to(gid: str, user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: RC.to_detail(conn, user, gid))


@router.post("/recruiting/tos/{gid}/participants", dependencies=W)
def rc_participant(gid: str, body: dict = Body(...), user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: RC.set_participant(conn, user, gid, body))


@router.put("/recruiting/tos/{gid}/funnel", dependencies=W)
def rc_funnel(gid: str, body: dict = Body(...), user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: RC.save_funnel(conn, user, gid, body))


@router.post("/recruiting/requisitions/{rid}/status", dependencies=W)
def rc_status(rid: str, body: dict = Body(...), user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: RC.change_status(conn, user, rid, body))


@router.post("/recruiting/requisitions/{rid}/candidates", dependencies=W)
def rc_cand_add(rid: str, body: dict = Body(...), user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: RC.add_candidate(conn, user, rid, body))


@router.post("/recruiting/candidates/{cid}/stage", dependencies=W)
def rc_cand_stage(cid: str, body: dict = Body(...), user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: RC.move_candidate(conn, user, cid, body))


@router.post("/recruiting/requisitions/{rid}/offers", dependencies=W)
def rc_offer(rid: str, body: dict = Body(...), user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: RC.create_offer(conn, user, rid, body))


@router.post("/recruiting/offers/{oid}/response", dependencies=W)
def rc_offer_resp(oid: str, body: dict = Body(...), user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: RC.respond_offer(conn, user, oid, body))


@router.post("/recruiting/to-requests/validate", dependencies=W)
def rc_to_validate(body: dict = Body(...), user: Principal = Depends(current_user), conn=Depends(get_conn)):
    def go():
        if not user.can("recruiting.edit"):
            raise PermissionError("recruiting.edit")
        return RC.validate_to(conn, body)
    return _errors(go)


@router.get("/recruiting/channels")
def rc_channels(user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: RC.channels_view(conn, user))


@router.post("/recruiting/channels", dependencies=W)
def rc_channel_add(body: dict = Body(...), user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: RC.add_channel(conn, user, body))


@router.post("/recruiting/contracts", dependencies=W)
def rc_contract_add(body: dict = Body(...), user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: RC.add_contract(conn, user, body))


@router.post("/recruiting/costs", dependencies=W)
def rc_cost_add(body: dict = Body(...), user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: RC.add_cost(conn, user, body))


@router.post("/recruiting/costs/{cost}/cancel", dependencies=W)
def rc_cost_cancel(cost: str, body: dict = Body(...), user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: RC.cancel_cost(conn, user, cost, body.get("reason")))


@router.get("/recruiting/refunds")
def rc_refunds(user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: {"rows": RC.refund_cases(conn, user), "status_ko": RC.REFUND_STATUS_KO, "remedy_ko": RC.REMEDY_KO,
                            "can_edit": user.can("recruiting.edit"),
                            "note": "예상 환급은 검토용 계산값입니다. HR이 확정한 환급액만 순비용에서 차감합니다."})


@router.get("/recruiting/refund-estimate")
def rc_refund_estimate(contract_id: str, hire_date: str, exit_date: str, fee_krw: int, user: Principal = Depends(current_user), conn=Depends(get_conn)):
    from .services.refunds import estimate

    def go():
        RC._can_view(user)
        return estimate(conn, contract_id, hire_date, exit_date, fee_krw)
    return _errors(go)


@router.post("/recruiting/refunds/{case_id}/confirm", dependencies=W)
def rc_refund_confirm(case_id: str, body: dict = Body(...), user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: RC.confirm_refund(conn, user, case_id, body))


@router.get("/analytics/recruiting")
def rc_analytics(user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: RC.analytics(conn, user))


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


@router.get("/settings")
def settings_view(user: Principal = Depends(current_user), conn=Depends(get_conn)):
    if not (user.can("settings.edit") or user.can("comp.request")):
        raise HTTPException(403, "settings.edit")
    return {"settings": [dict(r) for r in conn.execute("SELECT key, value, description, source FROM app_settings ORDER BY source, key")],
            "grades": PC.grades(conn), "comp_change_types": PC.comp_types(conn),
            "exit_reasons": EX.categories(conn), "can_edit_exit_reasons": user.can("settings.edit")}


@router.get("/exit-reasons")
def exit_reasons(user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return EX.categories(conn)


@router.post("/exit-reasons", dependencies=W)
def exit_reason_add(body: dict = Body(...), user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: EX.add_category(conn, user, body.get("parent_code"), body.get("name")))


@router.put("/employees/{eid}/exit-interview/{spell_id}", dependencies=W)
def exit_interview_save(eid: str, spell_id: str, body: dict = Body(...), user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: EX.save_interview(conn, user, eid, spell_id, body))


@router.get("/analytics/attrition")
def attrition(user: Principal = Depends(require("analytics")), conn=Depends(get_conn)):
    return EX.attrition(conn, PE.business_date(conn), k=int(setting(conn, "min_group_size_sensitive")), early_months=int(setting(conn, "early_exit_months")))


@router.post("/research/patents", dependencies=W)
def patent_create(body: dict = Body(...), user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: REC.create_patent(conn, user, body))


@router.get("/leaves")
def leaves(status: str | None = None, user: Principal = Depends(require("corehr.request")), conn=Depends(get_conn)):
    d = PE.business_date(conn)
    sql = """SELECT l.*, e.display_name, t.name_ko, t.restricted FROM leave_records l JOIN employees e USING(employee_id) JOIN leave_types t USING(leave_type)"""
    rows = [dict(r) for r in conn.execute(sql + " ORDER BY l.start_date DESC")]
    pending = {json.loads(p["payload_json"]).get("leave_id") for p in conn.execute(
        "SELECT payload_json FROM hr_change_requests WHERE type='LEAVE_RETURN' AND status='PENDING'")}
    out = []
    for r in rows:
        # no processed return yet = still on leave, even past the planned date (shown as overdue, not dropped)
        r["current"] = r["status"] == "APPROVED" and r["start_date"] <= d and (r["actual_return_date"] is None or d < r["actual_return_date"])
        r["overdue"] = r["current"] and r["actual_return_date"] is None and r["planned_return_date"] <= d
        r["return_pending"] = r["leave_id"] in pending
        if status == "CURRENT" and not r["current"]:
            continue
        if status and status not in ("CURRENT",) and r["status"] != status:
            continue
        if r["restricted"] and "leave_medical" not in user.sections_for(conn, r["employee_id"], d):
            r["leave_type"], r["name_ko"] = "RESTRICTED", "제한(열람 권한 필요)"
        out.append(r)
    return {"as_of": d, "rows": out}


# ------------------------------------------------------------------ analytics
@router.get("/analytics/workforce")
def analytics_workforce(org_id: str | None = None, as_of: str | None = None, user: Principal = Depends(require("analytics")), conn=Depends(get_conn)):
    from .services.workforce import workforce
    return workforce(conn, as_of or PE.business_date(conn), org_id or None)


@router.get("/analytics/forecast")
def analytics_forecast(fill_pct: float | None = Query(None, ge=0, le=100), exit_pct: float | None = Query(None, ge=0, le=20),
                       raise_pct: float | None = Query(None, ge=-20, le=50), user: Principal = Depends(require("analytics")), conn=Depends(get_conn)):
    return FC.build(conn, PE.business_date(conn), user.can("analytics.comp"), fill_pct, exit_pct, raise_pct)


@router.get("/analytics/org-forecast")
def analytics_org_forecast(user: Principal = Depends(require("analytics")), conn=Depends(get_conn)):
    return OS.build(conn, PE.business_date(conn))


@router.get("/analytics/insights")
def analytics_insights(user: Principal = Depends(require("analytics")), conn=Depends(get_conn)):
    return INS.brief(conn, user)


@router.post("/analytics/insights/ai", dependencies=W)
def analytics_insights_ai(body: dict = Body(default={}), user: Principal = Depends(require("analytics")), conn=Depends(get_conn)):
    from google.genai import errors as GE
    import httpx
    import httpx2
    try:
        return INS.ai_brief(conn, user, (body or {}).get("question"))
    except PermissionError as e:
        raise HTTPException(503, str(e))
    except ValueError as e:
        raise HTTPException(422, str(e))
    except (GE.APIError, httpx.HTTPError, httpx2.HTTPError) as e:   # quota, key, model name, connection: say so, never a fake answer
        raise HTTPException(502, f"AI 호출 실패: {type(e).__name__} {getattr(e, 'code', '') or ''}".strip())


@router.get("/analytics/outlook")
def analytics_outlook(user: Principal = Depends(require("analytics")), conn=Depends(get_conn)):
    return OL.build(conn, user)


@router.post("/analytics/outlook/ai", dependencies=W)
def analytics_outlook_ai(user: Principal = Depends(require("analytics")), conn=Depends(get_conn)):
    from google.genai import errors as GE
    import httpx
    import httpx2
    try:
        return OL.ai(conn, user)
    except PermissionError as e:
        raise HTTPException(503, str(e))
    except ValueError as e:
        raise HTTPException(422, str(e))
    except (GE.APIError, httpx.HTTPError, httpx2.HTTPError) as e:
        raise HTTPException(502, f"AI 호출 실패: {type(e).__name__} {getattr(e, 'code', '') or ''}".strip())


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


# ------------------------------------------------------------------ access management (HR lead only)
@router.get("/admin/users")
def admin_users(user: Principal = Depends(require("access.manage")), conn=Depends(get_conn)):
    return ACC.users(conn, user)


@router.post("/admin/users/{uid}/roles", dependencies=W)
def admin_grant(uid: str, body: dict = Body(...), user: Principal = Depends(require("access.manage")), conn=Depends(get_conn)):
    return _errors(lambda: ACC.grant(conn, user, uid, body))


@router.post("/admin/users/{uid}/roles/revoke", dependencies=W)
def admin_revoke(uid: str, body: dict = Body(...), user: Principal = Depends(require("access.manage")), conn=Depends(get_conn)):
    return _errors(lambda: ACC.revoke(conn, user, uid, body))


@router.post("/admin/users/{uid}/active", dependencies=W)
def admin_active(uid: str, body: dict = Body(...), user: Principal = Depends(require("access.manage")), conn=Depends(get_conn)):
    return _errors(lambda: ACC.set_active(conn, user, uid, body))


# ------------------------------------------------------------------ review calibration + pay link
@router.get("/performance/calibration")
def calibration_board(year: int, user: Principal = Depends(require("performance.view")), conn=Depends(get_conn)):
    return _errors(lambda: CB.board(conn, user, year))


@router.put("/performance/calibration", dependencies=W)
def calibration_save(body: dict = Body(...), user: Principal = Depends(require("performance.manage")), conn=Depends(get_conn)):
    return _errors(lambda: CB.save(conn, user, body.get("items") or []))


@router.post("/performance/calibration/move", dependencies=W)
def calibration_move(body: dict = Body(...), user: Principal = Depends(require("performance.manage")), conn=Depends(get_conn)):
    return _errors(lambda: CB.move(conn, user, body.get("review_ids") or [], body.get("to")))


@router.post("/performance/calibration/next-round", dependencies=W)
def calibration_next_round(body: dict = Body(...), user: Principal = Depends(require("performance.manage")), conn=Depends(get_conn)):
    return _errors(lambda: CB.next_round(conn, user, body.get("review_ids") or [], body.get("note")))


@router.put("/performance/calibration/guide", dependencies=W)
def calibration_guide(body: dict = Body(...), user: Principal = Depends(require("performance.manage")), conn=Depends(get_conn)):
    return _errors(lambda: CB.save_guide(conn, user, int(body.get("year")), body.get("guide")))


@router.post("/performance/calibration/pay-preview")
def calibration_pay(body: dict = Body(...), user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: CB.pay_preview(conn, user, int(body.get("year")), body.get("guide") or {}))


@router.post("/comp/rounds/{rid}/grade-guide", dependencies=W)
def round_grade_guide(rid: str, body: dict = Body(...), user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: PC.apply_grade_guide(conn, user, rid, body))


@router.put("/comp/rounds/{rid}/plan", dependencies=W)
def round_plan(rid: str, body: dict = Body(...), user: Principal = Depends(current_user), conn=Depends(get_conn)):
    return _errors(lambda: PC.save_round_plan(conn, user, rid, body))
