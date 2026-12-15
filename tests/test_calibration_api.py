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
