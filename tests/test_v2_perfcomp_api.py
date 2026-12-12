"""V2 performance <-> compensation integration through the HTTP API (fresh DB; tests run in file order).
Spec: V2_PERFORMANCE_COMPENSATION_SPEC.md. Browser checks of the same flows: tests/browser/test_v2_browser.py."""
import pytest
from fastapi.testclient import TestClient

from app import db as dbm
from app.cli import build

PW = "nexora-demo"
H = {"X-Requested-With": "nexora"}
S = {}


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    p = tmp_path_factory.mktemp("pc") / "hris.db"
    build(p, reset=True)
    mp = pytest.MonkeyPatch()
    mp.setenv("HRIS_DB", str(p))
    from app.main import app
    clients = {}
    for login in ("hradmin", "hrops", "comphr", "manager", "employee", "exec"):
        c = TestClient(app)
        assert c.post("/api/auth/login", json={"login": login, "password": PW}).status_code == 200
        clients[login] = c
    conn = dbm.connect(p)
    # subject: active KRW employee with an open 2026 review, not the demo employee, no leadership role
    S["eid"] = conn.execute("""SELECT r.employee_id FROM performance_reviews r JOIN compensation_history c ON c.employee_id=r.employee_id AND c.valid_to IS NULL AND c.currency='KRW'
        WHERE r.year=2026 AND r.status='IN_REVIEW' AND r.employee_id NOT IN ('NX0004','NX0095','NX0010')
        AND EXISTS (SELECT 1 FROM performance_reviews p WHERE p.employee_id=r.employee_id AND p.status='FINAL')
        AND EXISTS (SELECT 1 FROM patent_inventors i WHERE i.employee_id=r.employee_id) ORDER BY r.employee_id LIMIT 1""").fetchone()[0]
    S["rid"] = conn.execute("SELECT review_id FROM performance_reviews WHERE employee_id=? AND year=2026", (S["eid"],)).fetchone()[0]
    yield clients, conn
    mp.undo()


def ok(r, code=200):
    assert r.status_code == code, r.text
    return r.json()


def approve(c, req_id, who="hradmin"):
    return ok(c[who].post(f"/api/corehr/requests/{req_id}/decision", json={"approve": True}, headers=H))


def test_review_detail_snapshot_and_evidence(env):
    c, conn = env
    lst = ok(c["comphr"].get("/api/performance/list?year=2026&status=OPEN"))
    assert any(r["review_id"] == S["rid"] for r in lst["rows"]) and lst["grades"] == ["S", "A", "B", "C", "D"]
    d = ok(c["comphr"].get(f"/api/performance/reviews/{S['rid']}"))
    assert d["period_start"] == "2026-01-01" and d["snapshot"]["org_name"] and "현재 조직 아님" in d["snapshot"]["source"]
    assert any(e["type"] == "PATENT" for e in d["evidence"])
    assert "건수로 등급을 계산하지 않습니다" in d["evidence_note"]
    # scores, participants, comments
    mgr = conn.execute("SELECT employee_id FROM employees WHERE employee_id<>? AND employee_id IN (SELECT employee_id FROM org_leadership) LIMIT 1", (S["eid"],)).fetchone()[0]
    d = ok(c["comphr"].put(f"/api/performance/reviews/{S['rid']}", json={"performance_score": 4, "competency_score": 5, "comments": "핵심 과제 주도(가상)",
                                                                           "strengths": "설계 품질", "development": "리더십", "participants": [{"employee_id": mgr, "role": "EVALUATOR"}]}, headers=H))
    assert d["performance_score"] == 4 and d["participants"][0]["role"] == "EVALUATOR"
    assert c["comphr"].put(f"/api/performance/reviews/{S['rid']}", json={"participants": [{"employee_id": S["eid"], "role": "EVALUATOR"}]}, headers=H).status_code == 422
    ev = next(e for e in d["evidence"] if e["type"] == "PATENT")
    d = ok(c["comphr"].post(f"/api/performance/reviews/{S['rid']}/evidence", json={"evidence_type": "PATENT", "evidence_id": ev["id"]}, headers=H))
    assert any(e["linked"] for e in d["evidence"])
    other = conn.execute("SELECT patent_id FROM patents WHERE patent_id NOT IN (SELECT patent_id FROM patent_inventors WHERE employee_id=?) LIMIT 1", (S["eid"],)).fetchone()[0]
    assert c["comphr"].post(f"/api/performance/reviews/{S['rid']}/evidence", json={"evidence_type": "PATENT", "evidence_id": other}, headers=H).status_code == 422


def test_finalize_locks_review(env):
    c, conn = env
    ok(c["comphr"].post(f"/api/performance/reviews/{S['rid']}/transition", json={"to": "CALIBRATION"}, headers=H))
    assert c["comphr"].post(f"/api/performance/reviews/{S['rid']}/transition", json={"to": "FINAL", "final_grade": "Z"}, headers=H).status_code == 422
    ok(c["comphr"].post(f"/api/performance/reviews/{S['rid']}/transition", json={"to": "FINAL", "final_grade": "A"}, headers=H))
    det = conn.execute("SELECT org_name_at_review FROM review_details WHERE review_id=?", (S["rid"],)).fetchone()
    assert det and det[0]                                                                     # snapshot frozen at finalisation
    assert c["comphr"].put(f"/api/performance/reviews/{S['rid']}", json={"comments": "x"}, headers=H).status_code == 422
    ev = ok(c["comphr"].get(f"/api/performance/reviews/{S['rid']}"))["evidence"]
    unl = next((e for e in ev if not e["linked"]), None)
    if unl:
        assert c["comphr"].post(f"/api/performance/reviews/{S['rid']}/evidence", json={"evidence_type": unl["type"], "evidence_id": unl["id"]}, headers=H).status_code == 422


def test_comp_change_with_review_link(env):
    c, conn = env
    eid = S["eid"]
    cur = conn.execute("SELECT comp_id, annual_base FROM compensation_history WHERE employee_id=? AND valid_to IS NULL", (eid,)).fetchone()
    base = {"employee_id": eid, "effective_date": "2027-03-01", "expected_comp_id": cur[0], "annual_base": str(cur[1] + 4_000_000)}
    pv = lambda p: ok(c["comphr"].post("/api/corehr/preview", json={"type": "COMP_CHANGE", "payload": p}, headers=H))
    assert not pv(base)["ok"]                                                                 # change type required
    other_rev = conn.execute("SELECT review_id FROM performance_reviews WHERE employee_id<>? AND status='FINAL' LIMIT 1", (eid,)).fetchone()[0]
    assert not pv({**base, "change_types": ["PERF_MERIT"], "review_id": other_rev})["ok"]      # other employee's review
    assert not pv({**base, "change_types": ["PERF_MERIT", "MARKET"], "reason_amounts": {"PERF_MERIT": 1_000_000, "MARKET": 1_000_000}})["ok"]  # sum != delta
    p = {**base, "change_types": ["PERF_MERIT", "MARKET"], "reason_amounts": {"PERF_MERIT": 3_000_000, "MARKET": 1_000_000},
         "review_id": S["rid"], "reason": "2026 평가 반영 + 시장 조정(가상)"}
    req = ok(c["comphr"].post("/api/corehr/requests", json={"type": "COMP_CHANGE", "payload": p}, headers=H))
    assert c["comphr"].post(f"/api/corehr/requests/{req['request_id']}/decision", json={"approve": True}, headers=H).status_code == 422   # 4-eyes
    approve(c, req["request_id"])
    new = conn.execute("SELECT comp_id FROM compensation_history WHERE employee_id=? AND valid_from='2027-03-01'", (eid,)).fetchone()[0]
    S["comp"] = new
    d = ok(c["comphr"].get(f"/api/comp/changes/{new}"))
    assert d["review_link"]["review_id"] == S["rid"] and d["pct"] == round(4_000_000 / cur[1] * 100, 2)
    assert d["detail"]["type_names"] == ["성과평가 인상", "시장 보상 조정"] and d["approved_by_name"] == "HR Admin (demo)"
    rv = ok(c["comphr"].get(f"/api/performance/reviews/{S['rid']}"))
    assert [x["comp_id"] for x in rv["comp_links"]] == [new]
    card = ok(c["comphr"].get(f"/api/employees/{eid}"))
    link = next(x for x in card["perf_comp_linkage"] if x["review_id"] == S["rid"])
    assert link["comp_status"] == "LINKED" and link["comp_changes"][0]["reflect_year"] == 2027
    seed_changes = [x for x in card["compensation"] if x["kind"] == "CHANGE" and x["comp_id"] != new]
    assert all(x["link_status"] == "UNKNOWN" for x in seed_changes)                          # never inferred from adjacent years
    assert c["manager"].get(f"/api/comp/changes/{new}").status_code == 403


def test_bonus_target_vs_actual(env):
    c, conn = env
    b = ok(c["comphr"].post("/api/comp/bonus", json={"review_id": S["rid"], "amount": "5000000", "payment_status": "SCHEDULED", "planned_date": "2027-03-31"}, headers=H))
    assert b["payment_status"] == "SCHEDULED"
    assert c["comphr"].post("/api/comp/bonus", json={"review_id": S["rid"], "amount": "1", "payment_status": "SCHEDULED", "planned_date": "2027-03-31"}, headers=H).status_code == 422
    rows = ok(c["comphr"].get(f"/api/employees/{S['eid']}"))["bonus"]
    r = next(x for x in rows if x["review_id"] == S["rid"])
    assert r["target_amount"] and r["rate_pct"] == round(5_000_000 / r["target_amount"] * 100, 1)
    assert c["hrops"].post("/api/comp/bonus", json={"review_id": S["rid"], "amount": "1", "payment_status": "PAID"}, headers=H).status_code == 403


def test_salary_round_draft_simulate_apply(env):
    c, conn = env
    r = ok(c["comphr"].post("/api/comp/rounds", json={"year": 2027, "name": "2027 정기 연봉조정(가상)", "effective_date": "2027-04-01", "review_year": 2026,
                                                     "budget_krw": "500000000", "fx_usd_krw": "1400", "fx_basis_date": "2027-03-01"}, headers=H))
    rid = r["round_id"]
    S["round"] = rid
    assert r["status"] == "DRAFT" and r["n_lines"] > 100
    me = next(l for l in r["lines"] if l["employee_id"] == S["eid"])
    assert me["review_id"] == S["rid"] and me["final_grade"] == "A" and me["base_comp_id"] == S["comp"]
    # inconsistent rate / new base
    bad = c["comphr"].put(f"/api/comp/rounds/{rid}/lines", json={"lines": [{"employee_id": S["eid"], "raise_pct": "5", "new_base": str(me["current_base"] + 1), "change_types": ["PERF_MERIT"]}]}, headers=H)
    assert bad.status_code == 422 and "불일치" in bad.json()["detail"]
    nb = round(me["current_base"] * 1.05)
    usd = next(l for l in r["lines"] if l["currency"] == "USD")
    v = ok(c["comphr"].put(f"/api/comp/rounds/{rid}/lines", json={"lines": [
        {"employee_id": S["eid"], "raise_pct": "5", "new_base": str(nb), "change_types": ["PERF_MERIT"], "link_review": 1, "comment": "평가 A 반영"},
        {"employee_id": usd["employee_id"], "raise_amount": "3000", "change_types": ["GENERAL"]}]}, headers=H))
    assert v["changed"] == 2
    sim = v["simulation"]
    krw = next(x for x in sim["by_currency"] if x["currency"] == "KRW")
    assert krw["increase"] == nb - me["current_base"]
    assert sim["total_krw"]["increase_krw"] == nb - me["current_base"] + 3000 * 1400
    assert sim["total_krw"]["budget_diff_krw"] == 500_000_000 - sim["total_krw"]["increase_krw"] and "1,400" in sim["total_krw"]["fx_basis"]
    # submit -> nothing changes before approval
    sub = ok(c["comphr"].post(f"/api/comp/rounds/{rid}/submit", headers=H))
    assert sub["status"] == "REVIEW"
    assert c["comphr"].put(f"/api/comp/rounds/{rid}/lines", json={"lines": [{"employee_id": S["eid"], "raise_pct": "6", "change_types": ["PERF_MERIT"]}]}, headers=H).status_code == 422
    assert conn.execute("SELECT COUNT(*) FROM compensation_history WHERE employee_id=? AND valid_from='2027-04-01'", (S["eid"],)).fetchone()[0] == 0
    approve(c, sub["request"]["request_id"])
    after = ok(c["comphr"].get(f"/api/comp/rounds/{rid}"))
    assert after["status"] == "APPLIED"
    row = conn.execute("SELECT comp_id, annual_base FROM compensation_history WHERE employee_id=? AND valid_from='2027-04-01'", (S["eid"],)).fetchone()
    assert row[1] == nb
    det = ok(c["comphr"].get(f"/api/comp/changes/{row[0]}"))
    assert det["round"]["round_id"] == rid and det["review_link"]["review_id"] == S["rid"]
    usd_det = conn.execute("SELECT review_id FROM comp_change_details d JOIN compensation_history h USING(comp_id) WHERE h.employee_id=? AND h.valid_from='2027-04-01'", (usd["employee_id"],)).fetchone()
    assert usd_det[0] is None                                                                 # no link unless HR states it
    # past as-of date still shows the old salary
    card = ok(c["comphr"].get(f"/api/employees/{S['eid']}?as_of=2027-03-15"))
    assert card["summary"]["comp"]["comp_id"] == S["comp"]
    card = ok(c["comphr"].get(f"/api/employees/{S['eid']}?as_of=2027-04-01"))
    assert card["summary"]["comp"]["annual_base"] == nb and card["summary"]["last_raise"]["pct"] == 5.0


def test_salary_round_reject_returns_to_draft(env):
    c, conn = env
    r = ok(c["comphr"].post("/api/comp/rounds", json={"year": 2027, "name": "수시 조정(가상)", "effective_date": "2027-06-01", "org_id": "HW"}, headers=H))
    e = r["lines"][0]
    ok(c["comphr"].put(f"/api/comp/rounds/{r['round_id']}/lines", json={"lines": [{"employee_id": e["employee_id"], "raise_pct": "2", "change_types": ["EQUITY"]}]}, headers=H))
    sub = ok(c["comphr"].post(f"/api/comp/rounds/{r['round_id']}/submit", headers=H))
    ok(c["hradmin"].post(f"/api/corehr/requests/{sub['request']['request_id']}/decision", json={"approve": False, "reason": "예산 재검토"}, headers=H))
    assert ok(c["comphr"].get(f"/api/comp/rounds/{r['round_id']}"))["status"] == "DRAFT"
    ok(c["comphr"].post(f"/api/comp/rounds/{r['round_id']}/cancel", headers=H))
    assert c["employee"].get("/api/comp/rounds").status_code == 403


def test_awards_discipline_timeline(env):
    c, conn = env
    eid = S["eid"]
    a = ok(c["hrops"].post(f"/api/employees/{eid}/awards", json={"award_date": "2026-11-30", "award_type": "특별포상", "reason": "주요 프로젝트 기여(가상)", "amount": "1000000"}, headers=H))
    assert a["currency"] == "KRW"
    dc = ok(c["hradmin"].post(f"/api/employees/{eid}/discipline", json={"stage": "INVESTIGATION", "opened_date": "2026-11-01", "reason": "가상 사안"}, headers=H))
    assert c["hradmin"].put(f"/api/employees/{eid}/discipline/{dc['case_id']}", json={"stage": "CONFIRMED"}, headers=H).status_code == 422          # reason + fields required
    assert c["hradmin"].put(f"/api/employees/{eid}/discipline/{dc['case_id']}", json={"stage": "CONFIRMED", "change_reason": "의결"}, headers=H).status_code == 422  # CONFIRMED needs decision fields
    ok(c["hradmin"].put(f"/api/employees/{eid}/discipline/{dc['case_id']}", json={"stage": "CONFIRMED", "action_type": "견책", "decision_date": "2026-11-20", "effective_date": "2026-11-21",
                                                                                     "decided_by": "가상 결정권자", "change_reason": "의결 확정"}, headers=H))
    assert conn.execute("SELECT COUNT(*) FROM disciplinary_revisions WHERE case_id=?", (dc["case_id"],)).fetchone()[0] == 1
    adm = ok(c["hradmin"].get(f"/api/employees/{eid}"))
    kinds = {e["kind"] for e in adm["timeline"]}
    assert {"입사", "포상", "징계"} <= kinds and not {"평가", "보상"} & kinds and adm["discipline"][0]["stage"] == "CONFIRMED"
    comp = ok(c["comphr"].get(f"/api/employees/{eid}?as_of=2027-04-01"))
    ck = {e["kind"] for e in comp["timeline"]}
    assert {"입사", "평가", "보상", "PBB", "포상"} <= ck and "징계" not in ck and "discipline" not in comp
    comp_ev = next(e for e in comp["timeline"] if e["ref"] == S["comp"])
    assert comp_ev["tab"] == "comp" and comp_ev["date"] == "2027-03-01"
    ops = ok(c["hrops"].get(f"/api/employees/{eid}"))
    assert "discipline" not in ops and not any(e["kind"] in ("징계", "보상", "평가") for e in ops["timeline"])
    assert c["hrops"].post(f"/api/employees/{eid}/discipline", json={"stage": "CONSULTATION", "opened_date": "2026-11-01", "reason": "x"}, headers=H).status_code == 403
    assert conn.execute("SELECT COUNT(*) FROM audit_logs WHERE action='VIEW_DISCIPLINE'").fetchone()[0] >= 1


def test_evidence_records(env):
    c, conn = env
    co = conn.execute("SELECT employee_id FROM employment_spells WHERE exit_date IS NULL AND employee_id<>? LIMIT 1", (S["eid"],)).fetchone()[0]
    a = ok(c["hrops"].post("/api/evidence/achievements", json={"type": "BUSINESS", "title": "가상 고객 수주 기여", "occurred_date": "2026-10-01", "status": "COMPLETED",
                                                              "members": [{"employee_id": S["eid"], "role": "리드"}, {"employee_id": co, "role": "지원"}]}, headers=H))
    assert a["members"] == [S["eid"], co]
    ev = ok(c["comphr"].get(f"/api/employees/{co}"))["evidence"]
    assert any(e["id"] == a["achievement_id"] for e in ev)
    p = {"title": "가상 논문 (중복 확인)", "venue": "SYN-CONF", "published_date": "2026-09-01", "type": "Conference", "authors": [S["eid"], co]}
    ok(c["hrops"].post("/api/research/publications", json=p, headers=H))
    assert c["hrops"].post("/api/research/publications", json={**p, "authors": [co]}, headers=H).status_code == 422


def test_permissions(env):
    c, conn = env
    assert c["employee"].get(f"/api/performance/reviews/{S['rid']}").status_code == 403
    own_open = conn.execute("SELECT review_id FROM performance_reviews WHERE employee_id='NX0004' AND status<>'FINAL' LIMIT 1").fetchone()
    if own_open:
        assert c["employee"].get(f"/api/performance/reviews/{own_open[0]}").status_code == 403
    own_final = conn.execute("SELECT review_id FROM performance_reviews WHERE employee_id='NX0004' AND status='FINAL' LIMIT 1").fetchone()
    if own_final:
        assert ok(c["employee"].get(f"/api/performance/reviews/{own_final[0]}"))["employee_id"] == "NX0004"
    assert c["exec"].get(f"/api/comp/changes/{S['comp']}").status_code == 403
    assert c["hrops"].put(f"/api/performance/reviews/{S['rid']}", json={}, headers=H).status_code == 403


def test_perfcomp_analytics_and_settings(env):
    c, conn = env
    a = ok(c["comphr"].get("/api/analytics/perfcomp"))
    assert a["grades"] == ["S", "A", "B", "C", "D"] and a["as_of"]
    # linkage counts only explicit links: earlier tests created exactly the linked changes that exist in comp_change_details
    n_linked = conn.execute("SELECT COUNT(*) FROM comp_change_details WHERE review_id IS NOT NULL").fetchone()[0]
    assert a["link"]["n_linked"] == n_linked
    assert sum(r["n"] for r in a["link"]["by_grade_raise"]) <= n_linked
    # small groups suppressed
    assert all(g["n"] >= a["k"] for g in a["performance"]["by_group"] + a["comp"]["cost_by_group"] + a["comp"]["job_dist"])
    # completion matches the DB
    for y in a["performance"]["by_year"]:
        n, f = conn.execute("SELECT COUNT(*), SUM(status='FINAL') FROM performance_reviews WHERE year=?", (y["year"],)).fetchone()
        assert (y["n"], y["final"]) == (n, f or 0)
    assert any("인과" in n for n in a["notes"])
    ok(c["manager"].get("/api/analytics/perfcomp"), 403)
    ok(c["employee"].get("/api/analytics/perfcomp"), 403)
    s = ok(c["hradmin"].get("/api/settings"))
    assert s["can_edit_exit_reasons"] and len(s["comp_change_types"]) == 9
    assert {"grade_to_comp_policy", "salary_round_approval", "discipline_access"} <= {r["key"] for r in s["settings"]}
    assert not ok(c["comphr"].get("/api/settings"))["can_edit_exit_reasons"]
    ok(c["employee"].get("/api/settings"), 403)
    ok(c["manager"].get("/api/settings"), 403)


def test_quality_still_clean(env):
    c, conn = env
    from verify.quality import run_quality
    res = run_quality(conn)
    fails = [r for r in res["results"] if r["status"] == "FAIL"]
    assert not fails, fails
