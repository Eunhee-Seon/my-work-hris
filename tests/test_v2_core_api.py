"""V2 Core HRIS scenarios through the HTTP API (fresh DB; tests run in file order).
Browser-level checks of the same scenarios live in tests/browser/ (Playwright, optional)."""
import io

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook

from app import db as dbm
from app.cli import build

PW = "nexora-demo"
H = {"X-Requested-With": "nexora"}
EFF = "2027-02-01"


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    p = tmp_path_factory.mktemp("v2") / "hris.db"
    build(p, reset=True)
    mp = pytest.MonkeyPatch()
    mp.setenv("HRIS_DB", str(p))
    from app.main import app
    clients = {}
    for login in ("hradmin", "hrops", "comphr", "manager", "employee", "exec"):
        c = TestClient(app)
        assert c.post("/api/auth/login", json={"login": login, "password": PW}).status_code == 200
        clients[login] = c
    yield clients, dbm.connect(p)
    mp.undo()


def ok(r, code=200):
    assert r.status_code == code, r.text
    return r.json() if "json" in r.headers.get("content-type", "") else r.content


def request_and_approve(c, rtype, payload, requester="hrops", approver="hradmin"):
    req = ok(c[requester].post("/api/corehr/requests", json={"type": rtype, "payload": payload}, headers=H))
    return ok(c[approver].post(f"/api/corehr/requests/{req['request_id']}/decision", json={"approve": True}, headers=H))


# 1. direct hire (no TO) -> approve -> directory -> record card
def test_direct_hire_flow(env):
    c, conn = env
    p = {"source": "DIRECT", "direct_reason": "경력 직접 채용(데모)", "display_name": "가상직원 신규", "name_en": "New Synthetic",
         "nationality": "KR", "hire_date": EFF, "org_id": "HWV", "job_title": "Verification Engineer", "work_country": "KR",
         "office": "KR-Seoul", "currency": "KRW", "annual_base": "80000000", "annual_pbb_target": "8000000",
         "education": [{"degree": "Master", "school_code": "SYN-UNI-A", "major": "EE", "lab_name": "SoC Lab", "start_date": "2019-03-01", "end_date": "2021-02-28"}],
         "career": [{"company_code": "SYN-EMP-A", "job_family": "Verification", "start_date": "2021-03-01", "end_date": "2027-01-15"}]}
    pv = ok(c["hrops"].post("/api/corehr/preview", json={"type": "HIRE", "payload": p}, headers=H))
    assert pv["ok"] and any(x["action"] == "HIRE" for x in pv["changes"])
    assert conn.execute("SELECT COUNT(*) FROM employees WHERE display_name='가상직원 신규'").fetchone()[0] == 0   # preview rolled back
    r = request_and_approve(c, "HIRE", p)
    assert r["status"] == "APPLIED"
    eid = conn.execute("SELECT employee_id FROM employees WHERE display_name='가상직원 신규'").fetchone()[0]
    d = ok(c["hradmin"].get(f"/api/employees?as_of={EFF}&q=New Synthetic"))
    assert d["total"] == 1 and d["rows"][0]["org_name"] == "Design Verification"
    card = ok(c["hradmin"].get(f"/api/employees/{eid}?as_of={EFF}"))
    assert card["basic"]["name_en"] == "New Synthetic" and len(card["education"]) == 1 and len(card["career"]) == 1
    env[0]["new_eid"] = eid


def test_direct_hire_needs_reason(env):
    c, _ = env
    pv = ok(c["hrops"].post("/api/corehr/preview", json={"type": "HIRE", "payload": {"source": "DIRECT", "display_name": "x", "nationality": "KR", "hire_date": EFF,
        "org_id": "HWV", "job_title": "x", "work_country": "KR", "office": "KR-Seoul", "currency": "KRW", "annual_base": "1"}}, headers=H))
    assert not pv["ok"] and "direct_reason" in pv["error"]


# 2. education / career add + edit + re-read; audit before/after
def test_record_edit(env):
    c, conn = env
    e = ok(c["hrops"].post("/api/employees/NX0004/records/education", json={"degree": "PhD", "school_code": "SYN-UNI-B", "major": "CS",
                                                                             "start_date": "2015-03-01", "end_date": "2019-02-28"}, headers=H))
    ok(c["hrops"].put(f"/api/employees/NX0004/records/education/{e['education_id']}", json={"lab_name": "Compiler Lab"}, headers=H))
    card = ok(c["hradmin"].get("/api/employees/NX0004"))
    row = [x for x in card["education"] if x["education_id"] == e["education_id"]][0]
    assert row["lab_name"] == "Compiler Lab" and row["study_months"] == 47
    a = conn.execute("SELECT before_json, after_json FROM audit_logs WHERE action='RECORD_UPDATE' AND entity_id=?", (e["education_id"],)).fetchone()
    assert '"lab_name": null' in a[0] and "Compiler Lab" in a[1]
    bad = c["hrops"].post("/api/employees/NX0004/records/career", json={"company_code": "X", "job_family": "Y", "start_date": "2020-01-01", "end_date": "2019-01-01"}, headers=H)
    assert bad.status_code == 422
    assert c["employee"].post("/api/employees/NX0004/records/education", json={}, headers=H).status_code == 403     # self cannot edit
    assert c["manager"].put("/api/employees/NX0012/basic", json={"name_en": "x"}, headers=H).status_code == 403
    ok(c["hrops"].put("/api/employees/NX0004/basic", json={"name_en": "Employee Four"}, headers=H))
    assert c["hrops"].put("/api/employees/NX0004/restricted", json={"visa_type": "H-1B"}, headers=H).status_code == 403   # restricted = HR_ADMIN
    r = ok(c["hradmin"].put("/api/employees/NX0004/restricted", json={"visa_type": "N/A", "emergency_contact_name": "TEST"}, headers=H))
    assert r["visa_type"] is None


# 3. new org -> transfer an employee -> current chart reflects it; past chart doesn't
def test_org_create_and_transfer(env):
    c, conn = env
    r = request_and_approve(c, "ORG_REORG", {"effective_date": EFF, "ops": [
        {"op": "CREATE", "name": "AI Compiler", "parent": "AI", "org_type": "TEAM"},
        {"op": "ASSIGN", "employee_id": "NX0150", "org_id": "AI Compiler"},
        {"op": "LEADER", "org_id": "AI Compiler", "employee_id": "NX0150"}]})
    assert r["status"] == "APPLIED"
    oid = conn.execute("SELECT org_id FROM organization_versions WHERE org_name='AI Compiler'").fetchone()[0]
    after = ok(c["hradmin"].get(f"/api/org/{oid}?as_of={EFF}"))
    assert after["leader"]["employee_id"] == "NX0150" and [m["employee_id"] for m in after["members"]] == ["NX0150"]
    past = ok(c["hradmin"].get(f"/api/org/{oid}?as_of=2026-12-12"))
    assert past["exists"] is False
    chart = ok(c["hradmin"].get(f"/api/org/chart?as_of={EFF}"))
    assert chart["headcount_distinct"] == chart["sum_of_org_primary"]
    env[0]["new_org"] = oid


def test_org_rules(env):
    c, _ = env
    pv = lambda ops: ok(c["hrops"].post("/api/corehr/preview", json={"type": "ORG_REORG", "payload": {"effective_date": EFF, "ops": ops}}, headers=H))
    assert "순환" in pv([{"op": "MOVE", "org_id": "AI", "parent": "AIM"}])["error"]
    assert "남아 있음" in pv([{"op": "CLOSE", "org_id": "HWV"}])["error"]
    assert "하위 조직" in pv([{"op": "CLOSE", "org_id": "SW"}])["error"] or "존재하지" in pv([{"op": "CLOSE", "org_id": "SW"}])["error"]
    ok_ = pv([{"op": "RENAME", "org_id": "SWQ", "name": "Software Quality"}])
    assert ok_["ok"] and ok_["org_diff"]["rows"][0]["changes"] == ["명칭변경"]
    assert c["comphr"].post("/api/corehr/preview", json={"type": "ORG_REORG", "payload": {}}, headers=H).status_code == 403


# 4. reorg via Excel: upload -> validate -> submit -> approve -> compare
def _xlsx(rows):
    wb = Workbook()
    ws = wb.active
    ws.title = "reorg"
    ws.append(["작업", "효력일", "조직코드", "조직명", "상위조직", "조직유형", "사번", "직무", "비고"])
    for r in rows:
        ws.append(r)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def test_org_excel_reorg(env):
    c, conn = env
    up = lambda data: c["hrops"].post("/api/excel/imports", content=data, headers={**H, "X-Filename": "reorg.xlsx", "X-Module": "org_reorg"})
    bad = ok(up(_xlsx([["폐지", "2027-03-01", "SWQ", "", "", "", "", "", ""]])))
    assert bad["status"] == "FAILED" and "남아 있음" in bad["rows"][0]["errors"][-1]
    data = _xlsx([["신설", "2027-03-01", "", "Platform QA", "SW", "팀", "", "", ""],
                  ["명칭변경", "2027-03-01", "SWR", "Runtime", "", "", "", "", ""],
                  ["조직장변경", "2027-03-01", "", "Platform QA", "", "", "", "", "공석"]])
    b = ok(up(data))
    assert b["status"] == "VALIDATED" and b["counts"] == {"NEW": 1, "UPDATE": 2}
    assert {r["org_id"] for r in b["org_diff"]["rows"]} >= {"SWR"}
    req = ok(c["hrops"].post(f"/api/excel/imports/{b['batch_id']}/submit", headers=H))
    assert c["hrops"].post(f"/api/excel/imports/{b['batch_id']}/submit", headers=H).status_code == 422   # no double submit
    ok(c["hradmin"].post(f"/api/corehr/requests/{req['request_id']}/decision", json={"approve": True}, headers=H))
    assert conn.execute("SELECT status FROM import_batches WHERE batch_id=?", (b["batch_id"],)).fetchone()[0] == "COMMITTED"
    cmp_ = ok(c["hradmin"].get("/api/org/compare?from=2027-02-28&to=2027-03-01"))
    ch = {r["org_id"]: r["changes"] for r in cmp_["rows"]}
    assert ch["SWR"] == ["명칭변경"] and any(v == ["신설"] for v in ch.values())
    assert up(data).status_code == 422                       # same file cannot be applied twice


# 5. termination with impact preview -> leaves active list, shows in terminated list, history kept
def test_termination(env):
    c, conn = env
    p = {"employee_id": "NX0012", "exit_date": "2027-01-15", "exit_type": "Voluntary", "exit_reason": "Career opportunity"}
    pv = ok(c["hrops"].post("/api/corehr/preview", json={"type": "TERMINATE", "payload": p}, headers=H))
    acts = {x["action"] for x in pv["changes"]}
    assert pv["ok"] and "TERMINATE" in acts and "CLOSE_ON_EXIT" in acts
    request_and_approve(c, "TERMINATE", p)
    act = ok(c["hradmin"].get("/api/employees?as_of=2027-01-15&q=NX0012"))
    term = ok(c["hradmin"].get("/api/employees?as_of=2027-01-15&status=TERMINATED&q=NX0012"))
    assert act["total"] == 0 and term["total"] == 1 and term["rows"][0]["org_name"]
    card = ok(c["hradmin"].get("/api/employees/NX0012?as_of=2027-01-15"))
    assert card["basic"]["status"] == "TERMINATED" and card["assignments"]         # history kept
    assert conn.execute("SELECT COUNT(*) FROM employees WHERE employee_id='NX0012'").fetchone()[0] == 1


def test_exit_details_and_interview(env):
    c, conn = env
    bad = ok(c["hrops"].post("/api/corehr/preview", json={"type": "TERMINATE", "payload": {"employee_id": "NX0025", "exit_date": "2027-01-15",
        "exit_type": "Voluntary", "exit_reason": "x", "last_working_day": "2027-01-20"}}, headers=H))
    assert not bad["ok"] and "최종 근무일" in bad["error"]
    request_and_approve(c, "TERMINATE", {"employee_id": "NX0025", "exit_date": "2027-01-16", "exit_type": "Other", "exit_reason": "Relocation",
                                         "notice_date": "2026-12-15", "last_working_day": "2027-01-10"})
    sp = conn.execute("SELECT spell_id, notice_date, last_working_day FROM employment_spells WHERE employee_id='NX0025'").fetchone()
    assert tuple(sp[1:]) == ("2026-12-15", "2027-01-10")
    card = ok(c["hradmin"].get("/api/employees/NX0025?as_of=2027-01-16"))
    ex = card["exits"][-1]
    assert ex["notice_date"] == "2026-12-15" and ex["org_at_exit"] and ex["settlement_review"] and ex["interview"] is None
    # no content without an interview; then a conducted interview
    assert c["hradmin"].put(f"/api/employees/NX0025/exit-interview/{sp[0]}", json={"status": "DECLINED", "detail_notes": "x"}, headers=H).status_code == 422
    body = {"status": "CONDUCTED", "interview_date": "2027-01-12", "interviewer_id": "NX0095", "primary_reason": "GROWTH", "secondary_reasons": ["COMP", "LEADERSHIP"],
            "stated_reason": "더 큰 역할", "detail_notes": "면담 상세(가상)", "hr_review_note": "성장 경로 부족으로 해석", "retention_attempted": "1",
            "retention_offer": "직무 전환 제안", "retention_result": "DECLINED", "regrettable": "1", "regrettable_basis": "핵심 검증 인력", "rehire_eligible": "YES"}
    ok(c["hradmin"].put(f"/api/employees/NX0025/exit-interview/{sp[0]}", json=body, headers=H))
    full = ok(c["hradmin"].get("/api/employees/NX0025"))["exits"][-1]["interview"]
    assert full["detail_notes"] == "면담 상세(가상)" and full["secondary_reasons"] == ["COMP", "LEADERSHIP"]
    summ = ok(c["hrops"].get("/api/employees/NX0025"))["exits"][-1]
    assert summ["interview_access"] == "SUMMARY" and "detail_notes" not in summ["interview"] and summ["interview"]["primary_reason"] == "GROWTH"
    assert c["hrops"].put(f"/api/employees/NX0025/exit-interview/{sp[0]}", json=body, headers=H).status_code == 403
    assert "exits" not in ok(c["manager"].get("/api/employees/NX0010"))
    assert conn.execute("SELECT COUNT(*) FROM audit_logs WHERE action='VIEW_RESTRICTED' AND entity_id='NX0025' AND after_json LIKE '%exit_interview%'").fetchone()[0] >= 1
    # taxonomy: admin adds a detail reason
    r = ok(c["hradmin"].post("/api/exit-reasons", json={"parent_code": "COMP", "name": "주식 보상 불만"}, headers=H))
    assert r["parent_code"] == "COMP"
    assert c["hrops"].post("/api/exit-reasons", json={"parent_code": "COMP", "name": "x"}, headers=H).status_code == 403
    a = ok(c["exec"].get("/api/analytics/attrition"))
    assert a["total_exits"] >= 45 and a["interviews"]["conducted"] == 0       # as_of = cutoff, interview exit is in 2027
    assert any(x["reason"].startswith("미확인") for x in a["interview_primary_reasons"])


# 6. compensation change -> before/after history
def test_comp_change_history(env):
    c, conn = env
    eid = env[0]["new_eid"]
    cur = conn.execute("SELECT comp_id FROM compensation_history WHERE employee_id=? AND valid_to IS NULL", (eid,)).fetchone()[0]
    request_and_approve(c, "COMP_CHANGE", {"employee_id": eid, "effective_date": "2027-04-01", "annual_base": "85000000", "expected_comp_id": cur, "change_types": ["MARKET"]},
                        requester="comphr", approver="hradmin")
    hist = ok(c["comphr"].get(f"/api/employees/{eid}"))["compensation"]
    assert [h["annual_base"] for h in hist] == [80000000, 85000000] and hist[0]["valid_to"] == "2027-04-01"


# 7. patent with co-inventors -> visible on both record cards
def test_patent_create(env):
    c, _ = env
    p = ok(c["hrops"].post("/api/research/patents", json={"title": "가상 검증 가속 방법", "jurisdiction": "KR", "filed_date": "2026-11-02",
                                                           "status": "PENDING", "inventors": ["NX0004", "NX0010"]}, headers=H))
    for eid, order in (("NX0004", 1), ("NX0010", 2)):
        pats = ok(c["hradmin"].get(f"/api/employees/{eid}"))["patents"]
        assert any(x["patent_id"] == p["patent_id"] and x["inventor_order"] == order and x["n_inventors"] == 2 for x in pats)
    assert c["hrops"].post("/api/research/patents", json={"title": "x", "jurisdiction": "KR", "filed_date": "2026-11-02", "status": "PENDING",
                                                          "inventors": ["NX0004", "NX0004"]}, headers=H).status_code == 422
    assert c["manager"].post("/api/research/patents", json={}, headers=H).status_code == 403


# 10. server-side blocks
def test_server_side_blocks(env):
    c, _ = env
    assert c["employee"].get("/api/employees/NX0012").status_code == 403
    assert c["employee"].post("/api/corehr/preview", json={"type": "TERMINATE", "payload": {}}, headers=H).status_code == 403
    assert c["manager"].get("/api/org/HW").status_code == 200
    m = ok(c["manager"].get("/api/org/SAL"))
    assert m["members"] == []                                   # outside ORG:HW scope -> no member list
    assert c["exec"].get("/api/employees").status_code == 403
    assert ok(c["employee"].get("/api/search?q=NX"))["employees"] in ([], [{"employee_id": "NX0004", "display_name": ok(c["employee"].get("/api/employees/NX0004"))["basic"]["display_name"], "name_en": "Employee Four"}])
    assert c["hrops"].post("/api/corehr/requests/x/decision", json={"approve": True}, headers=H).status_code in (403, 422)


def test_quality_still_clean(env):
    _, conn = env
    from verify.quality import run_quality
    res = run_quality(conn, persist=False)
    fails = [(r["rule_id"], r.get("sample")) for r in res["results"] if r["status"] == "FAIL"]
    assert res["summary"]["fail"] == 0, fails
