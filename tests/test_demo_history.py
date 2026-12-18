"""Opt-in demo history (app/demo_history.py): labelled example past rounds + grade paths, without touching seeded pay or grades."""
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
    before = {t: conn.execute(f"SELECT COUNT(*), TOTAL(rowid) FROM {t}").fetchone()[:] for t in ("compensation_history", "comp_change_details", "performance_reviews")}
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
    assert {t: conn.execute(f"SELECT COUNT(*), TOTAL(rowid) FROM {t}").fetchone()[:] for t in before} == before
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
    yrs = {y["year"]: y for y in c.get("/api/comp/tracking").json()["years"]}
    y = int(conn.execute("SELECT MIN(year) FROM salary_rounds WHERE round_id LIKE 'RD-DEMO-%'").fetchone()[0])
    assert yrs[y]["plans"] and yrs[y]["plans"][0]["status"] == "APPLIED"
