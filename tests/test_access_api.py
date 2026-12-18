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
    lead_only = {"access.manage", "target.manage"}                      # role management, headcount targets
    assert others | lead_only == A.ROLE_ACTIONS["HR_LEAD"]
    assert not any(lead_only & a for r, a in A.ROLE_ACTIONS.items() if r != "HR_LEAD")
    n = conn.execute("SELECT COUNT(*) FROM performance_reviews WHERE year=2025").fetchone()[0]
    assert len(cs["hrlead"].get("/api/performance/list?year=2025").json()["rows"]) == n
    fc = cs["hrlead"].get("/api/analytics/forecast").json()
    assert all("scenario_base_krw" in r for r in fc["rows"])


def test_a2_other_roles_unchanged(env):
    cs, _ = env
    assert "compensation" not in A.ROLE_SECTIONS["HR_ADMIN"] and "performance" not in A.ROLE_SECTIONS["HR_ADMIN"]
    assert cs["hradmin"].get("/api/analytics/forecast").json()["base_run_rate_krw"] is None


def test_a3_access_management(env):
    cs, conn = env
    for who in ("hradmin", "comphr", "manager"):
        assert cs[who].get("/api/admin/users").status_code == 403
        assert cs[who].post("/api/admin/users/U-RECRUIT/roles", json={"role": "HR_LEAD", "scope": "ALL", "reason": "x"}, headers=H).status_code == 403
    lead = cs["hrlead"]
    d = lead.get("/api/admin/users").json()
    assert {u["login"] for u in d["users"]} >= {"hrlead", "hradmin", "comphr"}
    # grant manager EXEC_FINANCE → analytics opens on the next request; revoke → closed again
    assert cs["manager"].get("/api/analytics/forecast").status_code == 403
    r = lead.post("/api/admin/users/U-MANAGER/roles", json={"role": "EXEC_FINANCE", "scope": "ALL", "reason": "test"}, headers=H)
    assert r.status_code == 200
    assert cs["manager"].get("/api/analytics/forecast").status_code == 200          # effective on the next request
    assert lead.post("/api/admin/users/U-MANAGER/roles", json={"role": "EXEC_FINANCE", "scope": "ALL", "reason": "dup"}, headers=H).status_code == 422
    assert lead.post("/api/admin/users/U-MANAGER/roles/revoke", json={"role": "EXEC_FINANCE", "scope": "ALL", "reason": "test"}, headers=H).status_code == 200
    assert cs["manager"].get("/api/analytics/forecast").status_code == 403
    # validation
    bad = [{"role": "PUBLIC", "scope": "ALL"}, {"role": "HR_OPS", "scope": "SELF"}, {"role": "EMPLOYEE", "scope": "ALL"}, {"role": "HR_OPS", "scope": "ORG:NOPE"}]
    for b in bad:
        assert lead.post("/api/admin/users/U-RECRUIT/roles", json={**b, "reason": "x"}, headers=H).status_code == 422
    # self-protection
    assert lead.post("/api/admin/users/U-HRLEAD/roles/revoke", json={"role": "HR_LEAD", "scope": "ALL", "reason": "x"}, headers=H).status_code == 422
    assert lead.post("/api/admin/users/U-HRLEAD/active", json={"active": False, "reason": "x"}, headers=H).status_code == 422
    # audited
    acts = [r[0] for r in conn.execute("SELECT action FROM audit_logs WHERE entity='role_assignments' AND entity_id='U-MANAGER' ORDER BY audit_id")]
    assert acts[-2:] == ["ROLE_GRANT", "ROLE_REVOKE"]


def test_a4_deactivate_ends_sessions(env):
    cs, conn = env
    lead = cs["hrlead"]
    assert lead.post("/api/admin/users/U-COMP/active", json={"active": False, "reason": "test"}, headers=H).status_code == 200
    assert cs["comphr"].get("/api/meta").status_code == 401
    assert lead.post("/api/admin/users/U-COMP/active", json={"active": True, "reason": "test"}, headers=H).status_code == 200
    sysu = conn.execute("SELECT user_id FROM users WHERE login LIKE 'system-%'").fetchone()[0]
    assert lead.post(f"/api/admin/users/{sysu}/active", json={"active": True, "reason": "x"}, headers=H).status_code == 422
