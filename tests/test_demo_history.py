"""Opt-in demo history (app/demo_history.py): annual raises regenerated from a labelled yearly policy table, matching rounds, grade paths.
Hire offers, row counts and grades stay as seeded."""
import pytest
from fastapi.testclient import TestClient

from app import db as dbm
from app.cli import build
from app.demo_history import load

H = {"X-Requested-With": "nexora"}


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    p = tmp_path_factory.mktemp("dh") / "hris_synthetic_v2.db"
    build(p, reset=True, profile="synthetic_v2")
    conn = dbm.connect(p)
    before = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("compensation_history", "performance_reviews")}
    before["hire"] = conn.execute("SELECT employee_id, MIN(valid_from), annual_base FROM compensation_history GROUP BY employee_id").fetchall()
    grades = dict(conn.execute("SELECT review_id, final_grade FROM performance_reviews").fetchall())
    out = load(conn)
    mp = pytest.MonkeyPatch()
    mp.setenv("HRIS_DB", str(p))
    from app.main import app
    c = TestClient(app)
    assert c.post("/api/auth/login", json={"login": "hrlead", "password": "nexora-demo"}).status_code == 200
    yield conn, out, before, grades, c
    mp.undo()


def test_d1_seed_untouched_and_idempotent(env):
    conn, out, before, grades, _ = env
    assert out["rounds"] >= 1 and out["grade_paths"] >= 1
    assert {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("compensation_history", "performance_reviews")} == {k: before[k] for k in ("compensation_history", "performance_reviews")}
    assert [tuple(r) for r in conn.execute("SELECT employee_id, MIN(valid_from), annual_base FROM compensation_history GROUP BY employee_id")] == [tuple(r) for r in before["hire"]]
    assert dict(conn.execute("SELECT review_id, final_grade FROM performance_reviews").fetchall()) == grades
    assert load(conn) == {"status": "already-loaded"}


def test_d2_rounds_and_paths_consistent(env):
    conn, _, _, _, c = env
    for r in conn.execute("SELECT * FROM salary_rounds WHERE round_id LIKE 'RD-DEMO-%'"):
        assert r["status"] == "APPLIED" and "합성 예시" in r["note"]
        # every line points at the existing comp row it describes
        bad = conn.execute("""SELECT COUNT(*) FROM salary_round_lines l JOIN compensation_history h ON h.comp_id=l.result_comp_id
                              WHERE l.round_id=? AND (h.annual_base<>l.new_base OR h.employee_id<>l.employee_id OR h.valid_from<>?)""", (r["round_id"], r["effective_date"])).fetchone()[0]
        assert bad == 0
    # each path ends at the stored final grade
    assert conn.execute("""SELECT COUNT(*) FROM performance_reviews r WHERE status='FINAL' AND final_grade IS NOT
                           (SELECT grade FROM review_grade_steps s WHERE s.review_id=r.review_id AND stage='FINAL' ORDER BY step_id DESC LIMIT 1)""").fetchone()[0] == 0
    # each round line follows its year's policy: base (exec −1) + grade add-on of the linked grade, ±noise, floor 0
    from app.demo_history import POLICY, EXEC_ADJ, NOISE
    for l in conn.execute("SELECT l.*, s.year, r.final_grade FROM salary_round_lines l JOIN salary_rounds s USING(round_id) LEFT JOIN performance_reviews r ON r.review_id=l.review_id AND l.link_review=1 WHERE s.round_id LIKE 'RD-DEMO-%'"):
        base, add, _ = POLICY[l["year"]]
        want = base + (add[l["final_grade"]] if l["final_grade"] else 0)
        assert want + EXEC_ADJ - NOISE - 0.06 <= l["base_pct"] <= want + NOISE + 0.06 or l["base_pct"] == 0, dict(l)
        assert abs(l["new_base"] / l["current_base"] - 1 - l["base_pct"] / 100) < 0.002
    yrs = {y["year"]: y for y in c.get("/api/comp/tracking").json()["years"]}
    y = int(conn.execute("SELECT MIN(year) FROM salary_rounds WHERE round_id LIKE 'RD-DEMO-%'").fetchone()[0])
    assert yrs[y]["plans"] and yrs[y]["plans"][0]["status"] == "APPLIED"
