"""HR lead (인사팀장) role and access management: the lead sees every section; other roles are unchanged."""
import pytest
from fastapi.testclient import TestClient

from app import auth as A
from app import db as dbm
from app.cli import build

PW = "nexora-demo"
H = {"X-Requested-With": "nexora"}


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    p = tmp_path_factory.mktemp("acc") / "hris_synthetic_v2.db"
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


def test_a1_lead_sees_everything(env):
    cs, conn = env
    assert A.ROLE_SECTIONS["HR_LEAD"] == set(A.SECTIONS)
    others = set().union(*(a for r, a in A.ROLE_ACTIONS.items() if r not in ("HR_LEAD", "EMPLOYEE", "PUBLIC")))
    assert others | {"access.manage"} == A.ROLE_ACTIONS["HR_LEAD"]
    assert not any("access.manage" in a for r, a in A.ROLE_ACTIONS.items() if r != "HR_LEAD")
    n = conn.execute("SELECT COUNT(*) FROM performance_reviews WHERE year=2025").fetchone()[0]
    assert len(cs["hrlead"].get("/api/performance/list?year=2025").json()["rows"]) == n
    fc = cs["hrlead"].get("/api/analytics/forecast").json()
    assert all("scenario_base_krw" in r for r in fc["rows"])


def test_a2_other_roles_unchanged(env):
    cs, _ = env
    assert "compensation" not in A.ROLE_SECTIONS["HR_ADMIN"] and "performance" not in A.ROLE_SECTIONS["HR_ADMIN"]
    assert cs["hradmin"].get("/api/analytics/forecast").json()["base_run_rate_krw"] is None
