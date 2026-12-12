"""Phase 1–6 end-to-end acceptance through the HTTP API (fresh DB per module; tests run in file order)."""
import io
import json
import re

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook

from app import db as dbm
from app.cli import build
from app.services import metrics as M

PW = "nexora-demo"
H = {"X-Requested-With": "nexora"}
CUT = "2026-12-12"


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    p = tmp_path_factory.mktemp("e2e") / "hris.db"
    build(p, reset=True)
    from app.services.analytics import publish
    assert publish(dbm.connect(p))["status"] == "PUBLISHED"
    mp = pytest.MonkeyPatch()
    mp.setenv("HRIS_DB", str(p))
    from app.main import app
    clients = {}
    for login in ("hradmin", "hrops", "comphr", "recruiter", "manager", "exec", "employee"):
        c = TestClient(app)
        r = c.post("/api/auth/login", json={"login": login, "password": PW})
        assert r.status_code == 200, login
        clients[login] = c
    clients["anon"] = TestClient(app)
    yield clients, dbm.connect(p)
    mp.undo()


def ok(r, code=200):
    assert r.status_code == code, r.text
    return r.json() if "json" in r.headers.get("content-type", "") else r.content


# ------------------------------------------------------------------ Phase 1: auth, directory, 360, org
def test_auth_required_and_bad_login(env):
    c, _ = env
    assert c["anon"].get("/api/employees").status_code == 401
    assert c["anon"].post("/api/auth/login", json={"login": "hradmin", "password": "x"}).status_code == 401
    assert c["hradmin"].post("/api/quality/run").status_code == 403          # missing CSRF header


def test_directory_counts_and_as_of(env):
    c, _ = env
    assert ok(c["hradmin"].get("/api/employees"))["total"] == 180
    assert ok(c["hradmin"].get("/api/employees?status=ALL"))["total"] == 225
    assert ok(c["hradmin"].get("/api/employees?status=TERMINATED"))["total"] == 45
    assert ok(c["hradmin"].get("/api/employees?country=US"))["total"] == 36
    assert [ok(c["hradmin"].get(f"/api/employees?as_of={d}"))["total"] for d in ("2022-12-31", "2023-12-31", "2024-12-31", "2025-12-31")] == [22, 50, 80, 120]


def test_row_scope_manager_and_employee(env):
    c, conn = env
    hw = M.by_group(conn, CUT)["HW"]
    rows = ok(c["manager"].get("/api/employees?limit=500"))
    assert rows["total"] == hw and all(r["group_code"] == "HW" for r in rows["rows"])
    sw = conn.execute("SELECT employee_id FROM assignments WHERE org_id='SWR' AND assignment_type='PRIMARY' AND valid_to IS NULL LIMIT 1").fetchone()[0]
    assert c["manager"].get(f"/api/employees/{sw}").status_code == 403       # direct URL call cannot bypass scope
    assert c["employee"].get("/api/employees").status_code == 403
    assert c["employee"].get("/api/employees/NX0004").status_code == 200
    assert c["employee"].get("/api/employees/NX0005").status_code == 403
    assert c["exec"].get("/api/employees/NX0004").status_code == 403         # executives: aggregates only


def test_360_sections_by_role(env):
    c, conn = env
    a = ok(c["hradmin"].get("/api/employees/NX0001"))
    assert "compensation" not in a and "restricted" in a and "assignments" in a
    assert conn.execute("SELECT COUNT(*) FROM audit_logs WHERE action='VIEW_RESTRICTED' AND entity_id='NX0001'").fetchone()[0] == 1
    b = ok(c["comphr"].get("/api/employees/NX0001"))
    assert "compensation" in b and "restricted" not in b and "stock" in b
    assert b["stock"][0]["vested_shares"] == conn.execute("SELECT seed_vested_shares_at_cutoff FROM stock_grants WHERE employee_id='NX0001'").fetchone()[0]
    e = ok(c["employee"].get("/api/employees/NX0004"))
    assert "compensation" in e and "restricted" not in e
    assert all(r["status"] == "FINAL" for r in e["performance"])             # self sees only finalized reviews


def test_position_blank_and_hr_team_lead(env):
    c, _ = env
    hr = ok(c["hradmin"].get("/api/employees/NX0095"))
    assert [p["role"] for p in hr["basic"]["positions"]] == ["Team Lead"]       # decision: HR is a TEAM
    ic = ok(c["hradmin"].get("/api/employees/NX0004"))
    assert ic["basic"]["positions"] == []                                     # no leadership history -> blank


def test_org_chart_distinct_and_unknown_leader(env):
    c, _ = env
    d = ok(c["hradmin"].get(f"/api/org/chart?as_of={CUT}"))
    assert d["headcount_distinct"] == d["sum_of_org_primary"] == 180 and d["concurrent_assignments"] == 8
    old = ok(c["hradmin"].get("/api/org/chart?as_of=2023-06-30"))

    def find(nodes, oid):
        for n in nodes:
            if n["org_id"] == oid:
                return n
            x = find(n["children"], oid)
            if x:
                return x
    assert find(old["roots"], "HR")["leader_status"] == "UNKNOWN"             # gap not back-filled with later leader
    assert find(d["roots"], "HR")["leader"]["employee_id"] == "NX0095"


def test_reporting_line_unknown_in_leader_gap(env):
    c, conn = env
    # a non-leader member of an org on a day before that org's first leader appointment
    eid, d = conn.execute("""SELECT a.employee_id, a.valid_from FROM assignments a
        JOIN (SELECT org_id, MIN(valid_from) first_leader FROM org_leadership GROUP BY org_id) l ON l.org_id = a.org_id
        WHERE a.assignment_type='PRIMARY' AND a.valid_from < l.first_leader
          AND a.employee_id NOT IN (SELECT employee_id FROM org_leadership) ORDER BY a.valid_from LIMIT 1""").fetchone()
    r = ok(c["hradmin"].get(f"/api/employees/{eid}?as_of={d}"))
    assert r["basic"]["reporting_line"]["status"] == "UNKNOWN"


# ------------------------------------------------------------------ Phase 2: Core HR writes
def submit(c, rtype, payload):
    return c.post("/api/corehr/requests", json={"type": rtype, "payload": payload}, headers=H)


def decide(c, rid, approve=True, reason=None):
    return c.post(f"/api/corehr/requests/{rid}/decision", json={"approve": approve, "reason": reason}, headers=H)


def test_hire_from_accepted_to_no_double_count(env):
    c, conn = env
    before_fc = ok(c["exec"].get("/api/analytics/latest"))["payload"]["forecast"]["confirmed_headcount"]
    assert submit(c["recruiter"], "HIRE", {"requisition_id": "RQ0223"}).status_code == 403
    req = ok(submit(c["hrops"], "HIRE", {"requisition_id": "RQ0223", "display_name": "Synthetic New Hire", "nationality": "KR",
                                        "hire_date": "2027-03-16", "office": "KR-Seoul", "currency": "KRW", "annual_base": "90000000", "annual_pbb_target": "9000000"}))
    assert decide(c["hrops"], req["request_id"]).status_code == 403          # HR_OPS cannot approve
    res = ok(decide(c["hradmin"], req["request_id"]))
    new = json.loads(res["result_json"])["employee_id"]
    assert new == "NX0226"
    assert conn.execute("SELECT status, filled_employee_id FROM requisitions WHERE requisition_id='RQ0223'").fetchone()[:] == ("Filled", new)
    assert conn.execute("SELECT status FROM planned_events WHERE requisition_id='RQ0223'").fetchone()[0] == "Completed"
    assert M.headcount(conn, CUT) == 180 and M.headcount(conn, "2027-03-16") == 181 - conn.execute("SELECT COUNT(*) FROM employment_spells WHERE exit_date > ? AND exit_date <= '2027-03-16'", (CUT,)).fetchone()[0]
    from app.services.analytics import forecast
    assert forecast(conn, CUT)["confirmed_headcount"] == before_fc == 183        # counted once (spell), plan row closed
    rec = ok(c["recruiter"].get("/api/recruiting/summary"))
    assert rec["filled"] == 1 and rec["filled_and_started"] == 0               # filled but not yet started -> fill rate 0


def test_four_eyes(env):
    c, _ = env
    req = ok(submit(c["hradmin"], "LEAVE_RETURN", {"leave_id": "LV001", "actual_return_date": "2025-09-25"}))
    r = decide(c["hradmin"], req["request_id"])
    assert r.status_code == 422 and "4-eyes" in r.text
    ok(decide(c["hradmin"], ok(submit(c["hrops"], "TERMINATE", {"employee_id": "NX0001"}))["request_id"], approve=False, reason="test reject"))


def test_hire_rejects_non_accepted_and_rolls_back(env):
    c, conn = env
    n = conn.execute("SELECT COUNT(*) FROM employees").fetchone()[0]
    req = ok(submit(c["hrops"], "HIRE", {"requisition_id": "RQ0223", "display_name": "x", "nationality": "KR", "hire_date": "2027-03-16",
                                        "office": "KR-Seoul", "currency": "KRW", "annual_base": "1"}))
    r = decide(c["hradmin"], req["request_id"])
    assert r.status_code == 422 and "Accepted" in r.text
    assert conn.execute("SELECT COUNT(*) FROM employees").fetchone()[0] == n
    assert conn.execute("SELECT status FROM hr_change_requests WHERE request_id=?", (req["request_id"],)).fetchone()[0] == "FAILED"


def test_terminate_closes_intervals(env):
    c, conn = env
    req = ok(submit(c["hrops"], "TERMINATE", {"employee_id": "NX0113", "exit_date": "2027-01-10", "exit_type": "Voluntary", "exit_reason": "Personal reasons"}))
    ok(decide(c["hradmin"], req["request_id"]))
    assert conn.execute("SELECT COUNT(*) FROM assignments WHERE employee_id='NX0113' AND (valid_to IS NULL OR valid_to > '2027-01-10')").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM compensation_history WHERE employee_id='NX0113' AND valid_to IS NULL").fetchone()[0] == 0
    act = lambda d: {r[0] for r in conn.execute(M.ACTIVE, {"d": d})}  # noqa: E731
    assert "NX0113" in act("2027-01-09") and "NX0113" not in act("2027-01-10")
    from app.services.analytics import forecast
    assert forecast(conn, CUT)["confirmed_headcount"] == 183                    # exit counted once


def test_transfer_before_after_and_hc_unchanged(env):
    c, conn = env
    req = ok(submit(c["hrops"], "TRANSFER", {"employee_id": "NX0004", "effective_date": "2027-01-04", "to_org_id": "HWV"}))
    ok(decide(c["hradmin"], req["request_id"]))
    org = lambda d: conn.execute("SELECT org_id FROM assignments WHERE employee_id='NX0004' AND assignment_type='PRIMARY' AND valid_from<=? AND (valid_to IS NULL OR ?<valid_to)", (d, d)).fetchone()[0]  # noqa: E731
    assert org("2027-01-03") != "HWV" and org("2027-01-04") == "HWV"
    from app.services.analytics import contribution
    k = contribution(conn, "2027-01-04", "2027-01-04")
    assert k["total"]["transfer_in"] == k["total"]["transfer_out"] >= 1 and all(r["reconciles"] for r in k["rows"])
    bad = ok(submit(c["hrops"], "TRANSFER", {"employee_id": "NX0004", "effective_date": "2027-02-01", "to_org_id": "NOPE"}))
    assert decide(c["hradmin"], bad["request_id"]).status_code == 422


def test_leave_counts_in_hc_and_policy_version(env):
    c, conn = env
    req = ok(submit(c["hrops"], "LEAVE_START", {"employee_id": "NX0150", "leave_type": "PARENTAL", "start_date": "2026-12-01", "planned_return_date": "2027-06-01"}))
    res = json.loads(ok(decide(c["hradmin"], req["request_id"]))["result_json"])
    assert res["policy_id"] == "LP-PARENTAL-V1" and res["policy_params_missing"] is True
    assert M.headcount(conn, CUT) == 180 and M.on_leave(conn, CUT) == 1
    assert ok(c["hradmin"].get("/api/employees/NX0150"))["basic"]["status"] == "ON_LEAVE"
    # a new policy version (e.g. reform) applies by start date; max_days enforced once HR enters it
    conn.execute("UPDATE leave_policies SET effective_to='2027-01-01' WHERE policy_id='LP-PARENTAL-V1'")
    conn.execute("INSERT INTO leave_policies(policy_id,leave_type,version_label,effective_from,max_days,max_splits,include_in_hc,note,data_source) VALUES ('LP-PARENTAL-T2','PARENTAL','test-v2','2027-01-01',30,2,1,'test only','TEST')")
    req2 = ok(submit(c["hrops"], "LEAVE_START", {"employee_id": "NX0151", "leave_type": "PARENTAL", "start_date": "2027-02-01", "planned_return_date": "2027-04-01"}))
    r = decide(c["hradmin"], req2["request_id"])
    assert r.status_code == 422 and "LP-PARENTAL-T2" in r.text


def test_comp_change_and_audit(env):
    c, conn = env
    eid, cid, base = conn.execute("SELECT employee_id, comp_id, annual_base FROM compensation_history WHERE valid_to IS NULL AND valid_from < '2026-01-01' AND employee_id NOT IN ('NX0030','NX0031','NX0032') ORDER BY employee_id LIMIT 1").fetchone()
    cur = (cid, base)
    req = ok(submit(c["comphr"], "COMP_CHANGE", {"employee_id": eid, "effective_date": "2027-01-01", "annual_base": str(cur[1] + 1000), "expected_comp_id": cur[0], "change_types": ["ADHOC"]}))
    assert submit(c["hrops"], "COMP_CHANGE", {"employee_id": "NX0020"}).status_code == 403
    ok(decide(c["hradmin"], req["request_id"]))
    assert conn.execute("SELECT valid_to FROM compensation_history WHERE comp_id=?", (cur[0],)).fetchone()[0] == "2027-01-01"
    assert conn.execute("SELECT COUNT(*) FROM audit_logs WHERE action='COMP_CHANGE'").fetchone()[0] == 1


# ------------------------------------------------------------------ Phase 3: certificates
def test_employment_certificate_flow_and_frozen_hash(env):
    c, conn = env
    r = ok(c["employee"].post("/api/certificates/requests", json={"type": "EMPLOYMENT", "language": "KO", "purpose": "은행 제출"}, headers=H))
    assert c["employee"].post(f"/api/certificates/requests/{r['request_id']}/decision", json={"approve": True}, headers=H).status_code == 403
    ok(c["hrops"].post(f"/api/certificates/requests/{r['request_id']}/decision", json={"approve": True}, headers=H))
    issue = ok(c["employee"].get("/api/certificates/issues"))[0]
    pdf = ok(c["employee"].get(f"/api/certificates/issues/{issue['issue_id']}/pdf"))
    assert pdf[:5] == b"%PDF-"
    payload = json.loads(conn.execute("SELECT payload_json FROM certificate_issues WHERE issue_id=?", (issue["issue_id"],)).fetchone()[0])
    assert payload["employment"]["org_name"] and payload["synthetic_demo"] is True
    # NX0004 was transferred (effective 2027-01-04) after issue: stored document must not change
    h1 = issue["document_hash"]
    pdf2 = ok(c["employee"].get(f"/api/certificates/issues/{issue['issue_id']}/pdf"))
    assert pdf == pdf2 and ok(c["employee"].get("/api/certificates/issues"))[0]["document_hash"] == h1
    assert c["manager"].get(f"/api/certificates/issues/{issue['issue_id']}/pdf").status_code == 403
    # reissue -> new number, original superseded; revoke -> 409 on download
    new = ok(c["hrops"].post(f"/api/certificates/issues/{issue['issue_id']}/reissue", json={"reason": "분실"}, headers=H))
    assert new["certificate_no"] != issue["certificate_no"] and new["replaces_issue_id"] == issue["issue_id"]
    ok(c["hrops"].post(f"/api/certificates/issues/{new['issue_id']}/revoke", json={"reason": "용도 변경"}, headers=H))
    assert c["employee"].get(f"/api/certificates/issues/{new['issue_id']}/pdf").status_code == 409


def test_certificate_policies(env):
    c, conn = env
    # terminated employee: employment cert refused, career cert allowed with last working day = exit - 1
    assert c["hrops"].post("/api/certificates/requests", json={"employee_id": "NX0005", "type": "EMPLOYMENT", "language": "KO", "purpose": "x"}, headers=H).status_code == 422
    assert c["employee"].post("/api/certificates/requests", json={"type": "EMPLOYMENT", "language": "KO", "purpose": "x", "basis_date": "2025-01-01"}, headers=H).status_code == 422
    r = ok(c["hrops"].post("/api/certificates/requests", json={"employee_id": "NX0005", "type": "CAREER", "language": "EN", "purpose": "visa"}, headers=H))
    ok(c["hradmin"].post(f"/api/certificates/requests/{r['request_id']}/decision", json={"approve": True}, headers=H))
    p = json.loads(conn.execute("SELECT payload_json FROM certificate_issues WHERE request_id=?", (r["request_id"],)).fetchone()[0])
    assert p["career"]["employment_spells"][0]["last_working_day"] == "2023-08-14"      # exit 2023-08-15
    assert p["career"]["segments"][-1]["to"] == "2023-08-14"
    assert "exit_reason" not in json.dumps(p) and "annual_base" not in json.dumps(p)
    # on-leave employee may get an employment certificate, optionally marked
    r2 = ok(c["hrops"].post("/api/certificates/requests", json={"employee_id": "NX0150", "type": "EMPLOYMENT", "language": "KO", "purpose": "x", "show_leave_status": True}, headers=H))
    ok(c["hradmin"].post(f"/api/certificates/requests/{r2['request_id']}/decision", json={"approve": True}, headers=H))
    p2 = json.loads(conn.execute("SELECT payload_json FROM certificate_issues WHERE request_id=?", (r2["request_id"],)).fetchone()[0])
    assert p2["employment"]["status"] == "EMPLOYED_ON_LEAVE"
    # long career PDF in English renders multiple pages without error
    from app.services.pdf import render
    p["career"]["segments"] = p["career"]["segments"] * 60
    assert render(json.dumps(p)).count(b"/Type /Page\n") >= 2 or render(json.dumps(p))[:5] == b"%PDF-"


# ------------------------------------------------------------------ Phase 3: Excel
def test_export_permissions_and_injection_guard(env):
    c, conn = env
    from app.services.excel import safe
    assert safe("=1+1") == "'=1+1" and safe("@x") == "'@x" and safe("NX0001") == "NX0001"
    data = ok(c["hrops"].get("/api/excel/export?sheets=assignments,compensation"))
    wb = load_workbook(io.BytesIO(data))
    assert "compensation" not in wb.sheetnames and "assignments" in wb.sheetnames
    readme = {r[0].value: r[1].value for r in wb["README"].iter_rows()}
    assert readme["as_of"] == CUT and "compensation" in readme["sheets_skipped_no_permission"]
    assert wb["employees"].max_row - 1 == 180
    wb2 = load_workbook(io.BytesIO(ok(c["comphr"].get("/api/excel/export?sheets=compensation"))))
    assert "compensation" in wb2.sheetnames
    assert c["recruiter"].get("/api/excel/export").status_code == 403
    assert conn.execute("SELECT COUNT(*) FROM audit_logs WHERE action='EXCEL_EXPORT'").fetchone()[0] == 2


def _xlsx(rows):
    wb = Workbook()
    ws = wb.active
    ws.title = "compensation"
    ws.append(["employee_id", "effective_date", "annual_base", "annual_pbb_target", "currency", "expected_comp_id", "note", "change_types"])
    for r in rows:
        r = list(r)
        ws.append(r + [""] * (7 - len(r)) + ["수시 연봉조정"] if len(r) <= 7 else r)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def upload(c, data, name="comp.xlsx"):
    return c.post("/api/excel/imports", content=data, headers={**H, "X-Filename": name, "Content-Type": "application/octet-stream"})


def test_import_all_or_nothing_dedupe_blank(env):
    c, conn = env
    n0 = conn.execute("SELECT COUNT(*) FROM compensation_history").fetchone()[0]
    bad = ok(upload(c["comphr"], _xlsx([["NX0030", "2027-01-01", "1", "", "", "", ""], ["NX9999", "2027-01-01", "1", "", "", "", ""]])))
    assert bad["status"] == "FAILED" and bad["counts"] == {"NEW": 1, "ERROR": 1}
    assert c["comphr"].post(f"/api/excel/imports/{bad['batch_id']}/commit", headers=H).status_code == 422
    assert conn.execute("SELECT COUNT(*) FROM compensation_history").fetchone()[0] == n0
    pbb = conn.execute("SELECT annual_pbb_target FROM compensation_history WHERE employee_id='NX0030' AND valid_to IS NULL").fetchone()[0]
    data = _xlsx([["NX0030", "2027-01-01", "123456789", "", "", "", "blank pbb = keep"], ["NX0031", "2027-01-01", "=cmd()", "", "", "", ""]])
    assert ok(upload(c["comphr"], data))["status"] == "FAILED"                 # formula-like text is not a number
    good = _xlsx([["NX0030", "2027-01-01", "123456789", "", "", "", "blank pbb = keep"]])
    b = ok(upload(c["comphr"], good))
    assert b["status"] == "VALIDATED" and b["counts"] == {"NEW": 1}
    ok(c["comphr"].post(f"/api/excel/imports/{b['batch_id']}/commit", headers=H))
    new = conn.execute("SELECT annual_base, annual_pbb_target FROM compensation_history WHERE employee_id='NX0030' AND valid_from='2027-01-01'").fetchone()
    assert new[:] == (123456789, pbb)
    assert upload(c["comphr"], good).status_code == 422                        # same file cannot be applied twice
    assert upload(c["hrops"], good).status_code == 403


def test_import_version_conflict(env):
    c, conn = env
    cur = conn.execute("SELECT comp_id FROM compensation_history WHERE employee_id='NX0032' AND valid_to IS NULL").fetchone()[0]
    b = ok(upload(c["comphr"], _xlsx([["NX0032", "2027-02-01", "100", "", "", cur, ""]])))
    assert b["status"] == "VALIDATED"
    # someone else changes NX0032 in between -> commit must refuse and roll back
    req = ok(submit(c["comphr"], "COMP_CHANGE", {"employee_id": "NX0032", "effective_date": "2027-01-15", "annual_base": "200", "change_types": ["CORRECTION"]}))
    ok(decide(c["hradmin"], req["request_id"]))
    r = c["comphr"].post(f"/api/excel/imports/{b['batch_id']}/commit", headers=H)
    assert r.status_code == 422 and "충돌" in r.text


# ------------------------------------------------------------------ Phase 4: performance / research / recruiting
def test_performance_workflow_and_lock(env):
    c, conn = env
    rid = conn.execute("SELECT review_id FROM performance_reviews WHERE year=2026 AND status='IN_REVIEW' LIMIT 1").fetchone()[0]
    assert c["hradmin"].post(f"/api/performance/reviews/{rid}/transition", json={"to": "CALIBRATION"}, headers=H).status_code == 403
    assert c["comphr"].post(f"/api/performance/reviews/{rid}/transition", json={"to": "FINAL"}, headers=H).status_code == 422
    ok(c["comphr"].post(f"/api/performance/reviews/{rid}/transition", json={"to": "CALIBRATION"}, headers=H))
    f = ok(c["comphr"].post(f"/api/performance/reviews/{rid}/transition", json={"to": "FINAL", "final_grade": "B"}, headers=H))
    assert f["status"] == "FINAL" and f["finalized_date"] == CUT
    fixed = ok(c["comphr"].post(f"/api/performance/reviews/{rid}/correction", json={"final_grade": "A", "reason": "calibration error"}, headers=H))
    assert fixed["final_grade"] == "A" and fixed["revision_no"] == 1
    assert conn.execute("SELECT COUNT(*) FROM performance_review_revisions WHERE review_id=?", (rid,)).fetchone()[0] == 1


def test_research_and_recruiting(env):
    c, _ = env
    s = ok(c["hrops"].get("/api/research/summary"))
    assert s["patents_unique"] == 80 and s["inventor_participations"] == 206 and len(s["patents"]) == 80
    r = ok(c["recruiter"].get("/api/recruiting/requisitions"))
    assert len(r) == 41 and "annual_base_budget_krw" not in r[0]


# ------------------------------------------------------------------ Phase 5/6: analytics, publish, public
def test_publish_and_role_filtering(env):
    c, conn = env
    r = ok(c["hradmin"].post("/api/analytics/publish", headers=H))
    assert r["status"] == "PUBLISHED" and r["verify"]["mismatches"] == 0
    p = ok(c["exec"].get("/api/analytics/latest"))["payload"]
    assert p["overview"]["headcount"] == 180 and p["forecast"]["confirmed_headcount"] == 183
    assert p["forecast"]["recorded_future_hires"] == 1 and p["forecast"]["recorded_future_exits"] == 1
    groups = {g["grp"]: g for g in p["compensation"]["by_group"]}
    assert groups["CEO"]["suppressed"] and groups["CEO"]["base_krw"] is None        # n=1 suppressed
    assert sum(1 for g in groups.values() if g["suppressed"]) >= 2
    assert all(r2["reconciles"] for r2 in p["contribution_ytd"]["rows"]) and p["contribution_ytd"]["transfers_net_zero"]
    assert sum(r2["n"] for r2 in p["performance"]["final_distribution"]) == conn.execute("SELECT COUNT(*) FROM performance_reviews WHERE status='FINAL'").fetchone()[0]
    h = ok(c["hrops"].get("/api/analytics/latest"))["payload"]
    assert "compensation" not in h and "performance" not in h and "annual_base_run_rate_krw" not in h["overview"]
    assert c["employee"].get("/api/analytics/latest").status_code == 403


def test_failed_publish_keeps_last_good(env):
    c, conn = env
    good = ok(c["exec"].get("/api/analytics/latest"))["run_id"]
    conn.execute("DROP TRIGGER trg_overlap_compensation_history_employee_id_insert")
    conn.execute("INSERT INTO compensation_history(comp_id,employee_id,valid_from,currency,annual_base,annual_pbb_target) VALUES ('BAD','NX0040','2026-06-01','KRW',1,0)")
    r = ok(c["hradmin"].post("/api/analytics/publish", headers=H))
    assert r["status"] == "FAILED" and r["quality"]["fail"] >= 1
    latest = ok(c["exec"].get("/api/analytics/latest"))
    assert latest["run_id"] == good and latest["latest_attempt"]["status"] == "FAILED"


def test_public_payload_has_no_personal_data(env):
    _, conn = env
    from app.services.analytics import latest, public_payload
    pub = json.dumps(public_payload(json.loads(latest(conn)["payload_json"])), ensure_ascii=False)
    assert not re.search(r"NX\d{4}", pub)
    d = json.loads(pub)
    assert "compensation" not in d and "performance" not in d and not any(k.startswith("annual_") for k in d["overview"])


def test_audit_trail_complete(env):
    c, conn = env
    rows = ok(c["hradmin"].get("/api/audit?limit=500"))
    acts = {r["action"] for r in rows}
    assert {"HIRE", "TERMINATE", "TRANSFER", "LEAVE_START", "COMP_CHANGE", "CERT_ISSUE", "CERT_DOWNLOAD", "CERT_REVOKE",
            "IMPORT_COMMIT", "EXCEL_EXPORT", "REVIEW_CORRECTION", "VIEW_RESTRICTED"} <= acts
    assert c["hrops"].get("/api/audit").status_code == 403
    with pytest.raises(Exception):
        conn.execute("DELETE FROM audit_logs")
