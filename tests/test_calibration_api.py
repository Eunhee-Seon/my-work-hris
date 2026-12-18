"""Review calibration (proposed -> calibrated -> FINAL), the user-entered pay preview, and the round's grade guide."""
import pytest
from fastapi.testclient import TestClient

from app import db as dbm
from app.cli import build

PW = "nexora-demo"
H = {"X-Requested-With": "nexora"}


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    p = tmp_path_factory.mktemp("cal") / "hris_synthetic_v2.db"
    build(p, reset=True, profile="synthetic_v2")
    mp = pytest.MonkeyPatch()
    mp.setenv("HRIS_DB", str(p))
    from app.main import app
    cs = {}
    for login in ("hrlead", "hradmin", "comphr", "manager"):
        c = TestClient(app)
        assert c.post("/api/auth/login", json={"login": login, "password": PW}).status_code == 200
        cs[login] = c
    yield cs, dbm.connect(p)
    mp.undo()


def test_k1_list_no_self_rows(env):
    cs, conn = env
    # hradmin has no performance section; its own review (EMPLOYEE·SELF) must not appear on the management list
    assert cs["hradmin"].get("/api/performance/list?year=2026").json()["rows"] == []
    n = conn.execute("SELECT COUNT(*) FROM performance_reviews WHERE year=2026").fetchone()[0]
    assert len(cs["hrlead"].get("/api/performance/list?year=2026").json()["rows"]) == n
    b = cs["manager"].get("/api/performance/calibration?year=2026").json()
    assert 0 < len(b["rows"]) < n and not b["can_manage"]
    assert cs["manager"].put("/api/performance/calibration", json={"items": []}, headers=H).status_code == 403


def test_k2_flow(env):
    cs, conn = env
    c = cs["comphr"]
    b = c.get("/api/performance/calibration?year=2026").json()
    assert len(b["rows"]) == conn.execute("SELECT COUNT(*) FROM performance_reviews WHERE year=2026").fetchone()[0]
    r1, r2, r3 = [r["review_id"] for r in b["rows"][:3]]
    assert c.put("/api/performance/calibration", json={"items": [{"review_id": r1, "proposed_grade": "A"}, {"review_id": r2, "proposed_grade": "B"}]}, headers=H).json()["changed"] == 2
    # calibrated grade only during CALIBRATION
    assert c.put("/api/performance/calibration", json={"items": [{"review_id": r1, "calibrated_grade": "S"}]}, headers=H).status_code == 422
    assert c.put("/api/performance/calibration", json={"items": [{"review_id": r1, "proposed_grade": "Z"}]}, headers=H).status_code == 422
    assert c.post("/api/performance/calibration/move", json={"review_ids": [r1, r2, r3], "to": "CALIBRATION"}, headers=H).status_code == 200
    assert c.put("/api/performance/calibration", json={"items": [{"review_id": r1, "calibrated_grade": "S", "note": "회의 결과"}]}, headers=H).status_code == 200
    # r3 has no grade → the whole batch is refused (atomic)
    assert c.post("/api/performance/calibration/move", json={"review_ids": [r1, r3], "to": "FINAL"}, headers=H).status_code == 422
    assert conn.execute("SELECT status FROM performance_reviews WHERE review_id=?", (r1,)).fetchone()[0] == "CALIBRATION"
    assert c.post("/api/performance/calibration/move", json={"review_ids": [r1, r2], "to": "FINAL"}, headers=H).status_code == 200
    got = dict(conn.execute("SELECT review_id, final_grade FROM performance_reviews WHERE review_id IN (?,?)", (r1, r2)).fetchall())
    assert got == {r1: "S", r2: "B"}                                  # calibrated wins, else proposed
    assert c.put("/api/performance/calibration", json={"items": [{"review_id": r1, "proposed_grade": "C"}]}, headers=H).status_code == 422
    acts = {r[0] for r in conn.execute("SELECT action FROM audit_logs WHERE entity_id=?", (r1,))}
    assert {"REVIEW_CALIBRATE", "REVIEW_CALIBRATION", "REVIEW_FINAL"} <= acts


def test_k3_guide_and_pay_preview(env):
    cs, conn = env
    c = cs["comphr"]
    assert c.put("/api/performance/calibration/guide", json={"year": 2026, "guide": {"S": 10, "A": 20}}, headers=H).status_code == 422
    g = c.put("/api/performance/calibration/guide", json={"year": 2026, "guide": {"S": 10, "A": 20, "B": 50, "C": 15, "D": 5}}, headers=H).json()
    assert g["guide"]["B"] == 50
    assert cs["hradmin"].post("/api/performance/calibration/pay-preview", json={"year": 2025, "guide": {"A": 5}}).status_code == 403
    p = c.post("/api/performance/calibration/pay-preview", json={"year": 2025, "guide": {"A": 5, "B": 3}}).json()
    d = p["as_of"]
    exp = {}
    for eid, grade in conn.execute("SELECT employee_id, final_grade FROM performance_reviews WHERE year=2025 AND final_grade IN ('A','B')"):
        cur = conn.execute("""SELECT h.annual_base, h.currency FROM compensation_history h JOIN employment_spells s USING(employee_id)
                              WHERE h.employee_id=? AND h.valid_from<=? AND (h.valid_to IS NULL OR ?<h.valid_to) AND s.hire_date<=? AND (s.exit_date IS NULL OR ?<s.exit_date)""",
                           (eid, d, d, d, d)).fetchone()
        if cur:
            exp[cur[1]] = exp.get(cur[1], 0) + round(cur[0] * {"A": 5, "B": 3}[grade] / 100)
    got = {b["currency"]: b["increase"] for b in p["rows"] if b["division"] == "전체" and b["grade"] == "합계"}
    assert got == exp and "가정" in p["assumption"]


def test_k4_round_grade_guide(env):
    cs, conn = env
    c = cs["comphr"]
    r = c.post("/api/comp/rounds", json={"year": 2027, "name": "가이드 테스트", "effective_date": "2027-04-01", "review_year": 2025}, headers=H).json()
    rid = r["round_id"]
    assert c.post(f"/api/comp/rounds/{rid}/grade-guide", json={"guide": {"A": 5}}, headers=H).status_code == 422          # change type required
    v = c.post(f"/api/comp/rounds/{rid}/grade-guide", json={"guide": {"A": 5}, "change_type": "PERF_MERIT"}, headers=H).json()
    a_lines = [l for l in v["lines"] if l["final_grade"] == "A"]
    assert a_lines and v["changed"] == len(a_lines)
    assert all(l["new_base"] == round(l["current_base"] * 1.05) and l["link_review"] == 1 for l in a_lines)
    assert all(l["new_base"] is None for l in v["lines"] if l["final_grade"] != "A")
    by = {(g["grade"], g["currency"]): g for g in v["simulation"]["by_grade"]}
    assert sum(g["raised"] for (gr, _), g in by.items() if gr == "A") == len(a_lines)
    # only_blank keeps earlier input
    v2 = c.post(f"/api/comp/rounds/{rid}/grade-guide", json={"guide": {"A": 9, "B": 2}, "change_type": "PERF_MERIT"}, headers=H).json()
    assert all(l["new_base"] == round(l["current_base"] * 1.05) for l in v2["lines"] if l["final_grade"] == "A")


def test_k5_round_plan_position_grade_pool(env):
    cs, conn = env
    c = cs["comphr"]
    r = c.post("/api/comp/rounds", json={"year": 2027, "name": "직책 기준 테스트", "effective_date": "2027-04-01", "review_year": 2025,
                                          "fx_usd_krw": 1400, "fx_basis_date": "2026-12-01"}, headers=H).json()
    rid = r["round_id"]
    plan = {"position": {"EXEC": 2, "GROUP_LEAD": 3, "TEAM_LEAD": 3.5, "MEMBER": 4}, "grade_bonus": {"S": 3, "A": 2, "B": 1}, "extra_pool_krw": 50000000}
    v = c.put(f"/api/comp/rounds/{rid}/plan", json={**plan, "apply": False}, headers=H).json()
    assert v["plan"]["position"]["MEMBER"] == 4 and v["extra_pool_krw"] == 50000000 and all(l["base_pct"] is None for l in v["lines"])
    assert c.put(f"/api/comp/rounds/{rid}/plan", json={**plan, "apply": True}, headers=H).status_code == 422           # change type required
    v = c.put(f"/api/comp/rounds/{rid}/plan", json={**plan, "apply": True, "change_type": "PERF_MERIT"}, headers=H).json()
    from app.services import perfcomp as PC
    pos = PC.positions_at(conn, "2026-12-12")
    pmap = {"EXEC": 2, "GROUP_LEAD": 3, "TEAM_LEAD": 3.5, "MEMBER": 4}
    for l in v["lines"]:
        exp = pmap[pos.get(l["employee_id"], "MEMBER")] + {"S": 3, "A": 2, "B": 1}.get(l["final_grade"], 0)
        assert abs(l["base_pct"] - exp) < 1e-9 and l["new_base"] == round(l["current_base"] * (1 + exp / 100))
        assert l["current_total"] == l["current_base"] + l["current_pbb"]
    assert {l["position"] for l in v["lines"]} >= {"TEAM_LEAD", "MEMBER"}
    # extra pool shares: KRW + USD line, remaining = pool - used (USD at the round's fx)
    krw = next(l for l in v["lines"] if l["currency"] == "KRW"); usd = next(l for l in v["lines"] if l["currency"] == "USD")
    v = c.put(f"/api/comp/rounds/{rid}/lines", json={"lines": [{"employee_id": krw["employee_id"], "extra_amount": 3000000},
                                                              {"employee_id": usd["employee_id"], "extra_amount": 1000}]}, headers=H).json()
    k2 = next(l for l in v["lines"] if l["employee_id"] == krw["employee_id"])
    assert k2["new_base"] == round(k2["current_base"] * (1 + k2["base_pct"] / 100)) + 3000000 and k2["base_pct"] == krw["base_pct"]
    ep = v["simulation"]["extra_pool"]
    assert ep["used_krw"] == 3000000 + 1000 * 1400 and ep["remaining_krw"] == 50000000 - ep["used_krw"]
    t = v["simulation"]["total_krw"]
    assert t["increase_krw"] == t["base_raise_krw"] + t["extra_krw"] + t["other_raise_krw"]
    # only_blank keeps lines that already have a base rate; extra shares survive a full re-apply
    v = c.put(f"/api/comp/rounds/{rid}/plan", json={**plan, "position": {"MEMBER": 9}, "apply": True, "change_type": "PERF_MERIT", "only_blank": False}, headers=H).json()
    k3 = next(l for l in v["lines"] if l["employee_id"] == krw["employee_id"])
    assert k3["extra_amount"] == 3000000
    assert c.put(f"/api/comp/rounds/{rid}/lines", json={"lines": [{"employee_id": krw["employee_id"], "extra_amount": -1}]}, headers=H).status_code == 422


def test_k9_grade_path_history(env):
    """본인 -> 조직장 -> 캘리브레이션 1차, 2차 -> 확정 is kept append-only and shown to reviewers, not the reviewee."""
    import sqlite3
    cs, conn = env
    c = cs["hrlead"]
    rows = [r for r in c.get("/api/performance/calibration?year=2026").json()["rows"] if r["status"] == "IN_REVIEW" and r["employee_id"] != "NX0004"]
    rid = rows[-1]["review_id"]
    put = lambda it: c.put("/api/performance/calibration", json={"items": [{"review_id": rid, **it}]}, headers=H)
    assert put({"self_grade": "S"}).status_code == 200 and put({"proposed_grade": "A"}).status_code == 200
    assert c.post("/api/performance/calibration/move", json={"review_ids": [rid], "to": "CALIBRATION"}, headers=H).status_code == 200
    assert put({"self_grade": "A"}).status_code == 422                       # self grade closes after the review stage
    assert put({"proposed_grade": "B"}).status_code == 200                  # correction of the leader grade: kept, not lost
    assert put({"calibrated_grade": "A", "note": "본부 회의"}).status_code == 200
    assert put({"calibrated_grade": "B", "note": "본부 회의 (오입력 수정)"}).status_code == 200   # same round -> correction
    assert c.post("/api/performance/calibration/next-round", json={"review_ids": [rid], "note": "전사 2차 회의"}, headers=H).status_code == 200
    assert put({"calibrated_grade": "C", "note": "전사 2차 회의"}).status_code == 200
    b = [x for x in c.get("/api/performance/calibration?year=2026").json()["rows"] if x["review_id"] == rid][0]
    assert b["cal_round"] == 2 and b["calibrated_grade"] == "C"
    assert c.post("/api/performance/calibration/move", json={"review_ids": [rid], "to": "FINAL"}, headers=H).status_code == 200
    assert c.post(f"/api/performance/reviews/{rid}/correction", json={"final_grade": "B", "reason": "이의 신청 인용"}, headers=H).status_code == 200
    d = c.get(f"/api/performance/reviews/{rid}").json()
    assert [(s["stage"], s["round_no"], s["grade"]) for s in d["grade_steps"]] == [
        ("SELF", 1, "S"), ("LEADER", 1, "A"), ("LEADER", 1, "B"), ("CALIBRATION", 1, "A"), ("CALIBRATION", 1, "B"),
        ("CALIBRATION", 2, "B"), ("CALIBRATION", 2, "C"), ("FINAL", 1, "C"), ("FINAL", 1, "B")]
    assert d["final_grade"] == "B" and "이의 신청 인용" in d["grade_steps"][-1]["note"]
    with pytest.raises(sqlite3.DatabaseError):
        conn.execute("DELETE FROM review_grade_steps WHERE review_id=?", (rid,))
    # the reviewee never gets the path (employee = NX0004, own FINAL review); a reviewer does
    own = conn.execute("SELECT review_id FROM performance_reviews WHERE employee_id='NX0004' AND status='FINAL' ORDER BY year DESC").fetchone()[0]
    e = TestClient(c.app)
    assert e.post("/api/auth/login", json={"login": "employee", "password": PW}).status_code == 200
    me = e.get(f"/api/performance/reviews/{own}")
    assert me.status_code == 200 and "grade_steps" not in me.json()
    assert c.get(f"/api/performance/reviews/{own}").json()["grade_steps"] == []
