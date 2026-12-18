"""HR Calendar API (GET /api/calendar): dates come only from existing rows, visibility follows the record-section permissions."""
import pytest
from fastapi.testclient import TestClient

from app import auth as A
from app import db as dbm
from app.cli import build

PW = "nexora-demo"
RNG = {"from": "2026-01-01", "to": "2027-12-31"}


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    p = tmp_path_factory.mktemp("cal") / "hris_synthetic_v2.db"
    build(p, reset=True, profile="synthetic_v2")
    mp = pytest.MonkeyPatch()
    mp.setenv("HRIS_DB", str(p))
    from app.main import app
    out = {}
    for login in ("hradmin", "comphr", "manager", "employee", "exec"):
        c = TestClient(app)
        assert c.post("/api/auth/login", json={"login": login, "password": PW}).status_code == 200
        r = c.get("/api/calendar", params=RNG)
        assert r.status_code == 200, r.text
        out[login] = r.json()
    out["_client"] = c
    yield out, dbm.connect(p)
    mp.undo()


def types(d):
    return {e["type"] for e in d["events"]}


def test_c1_range_and_no_invented_types(env):
    cal, conn = env
    for login in ("hradmin", "comphr", "manager", "employee"):
        d = cal[login]
        assert all(RNG["from"] <= e["date"] <= RNG["to"] for e in d["events"])
        assert "PROBATION_END" not in types(d)                                  # no probation data in the DB → never generated
        assert next(t for t in d["types"] if t["type"] == "PROBATION_END")["unavailable"]


def test_c2_counts_match_source_rows(env):
    cal, conn = env
    d = cal["hradmin"]
    visa = conn.execute("""SELECT COUNT(*) FROM restricted_personal p JOIN employment_spells s ON s.employee_id=p.employee_id
                           AND (s.exit_date IS NULL OR s.exit_date > p.visa_expiry) WHERE p.visa_expiry BETWEEN ? AND ?""", (RNG["from"], RNG["to"])).fetchone()[0]
    assert sum(e["type"] == "VISA_EXPIRY" for e in d["events"]) == visa
    hires = conn.execute("SELECT COUNT(*) FROM employment_spells WHERE hire_date BETWEEN ? AND ?", (RNG["from"], RNG["to"])).fetchone()[0]
    assert sum(e["type"] == "HIRE" for e in d["events"]) == hires
    reqs = conn.execute("""SELECT COUNT(*) FROM requisitions WHERE status NOT IN ('Filled','Cancelled','Closed')
                           AND target_start_date BETWEEN ? AND ?""", (RNG["from"], RNG["to"])).fetchone()[0]
    assert sum(e["type"] == "REQ_TARGET" for e in d["events"]) == reqs


def test_c3_permissions(env):
    cal, conn = env
    # HR_ADMIN has no comp/stock sections; hradmin sees pay events only for their own record (EMPLOYEE·SELF = NX0095)
    pay = {"COMP_CHANGE", "BONUS_PAID"}
    assert {e["employee_id"] for e in cal["hradmin"]["events"] if e["type"] in pay} <= {"NX0095"}
    assert "COMP_CHANGE" in types(cal["comphr"]) and "VISA_EXPIRY" not in types(cal["comphr"])
    # stock options are accounting's, not HR calendar events (user decision)
    assert not any(e["type"].startswith("STOCK") or e["group"] == "stock" for k, c in cal.items() if k != "_client" for e in c["events"])
    hw = A.org_subtree(conn, "HW", "2026-12-12")
    for e in cal["manager"]["events"]:
        if e["employee_id"]:
            assert A.primary_org(conn, e["employee_id"], "2026-12-12") in hw, e
    assert {e["employee_id"] for e in cal["employee"]["events"]} <= {"NX0004", None}
    # exec: action items + company-level org changes (no employee rows)
    assert all(e["type"] == "ACTION_DUE" or e["group"] == "org" for e in cal["exec"]["events"])
    assert not any(e["employee_id"] for e in cal["exec"]["events"])


def test_c4_links_and_validation(env):
    cal, conn = env
    assert all(e["link"] for e in cal["hradmin"]["events"] if e["employee_id"])
    c = cal["_client"]
    assert c.get("/api/calendar", params={"from": "2027-02-01", "to": "2027-01-01"}).status_code == 422
    assert c.get("/api/calendar", params={"from": "2027-01-01", "to": "bad"}).status_code == 422


def test_c5_org_reorg_events_from_versions(env):
    cal, conn = env
    later = conn.execute("""SELECT COUNT(*) FROM organization_versions v WHERE v.valid_from BETWEEN :f AND :t
                            AND EXISTS (SELECT 1 FROM organization_versions p WHERE p.org_id=v.org_id AND p.valid_from < v.valid_from)""", {"f": RNG["from"], "t": RNG["to"]}).fetchone()[0]
    first = conn.execute("""SELECT COUNT(*) FROM (SELECT org_id, MIN(valid_from) d FROM organization_versions GROUP BY org_id) WHERE d BETWEEN :f AND :t""", {"f": RNG["from"], "t": RNG["to"]}).fetchone()[0]
    ev = [e for e in cal["hradmin"]["events"] if e["group"] == "org"]
    assert sum(e["type"] == "ORG_CHANGE" for e in ev) == later and sum(e["type"] == "ORG_CREATE" for e in ev) == first
    assert all(e["link"].startswith("org.html?focus=") for e in ev)
    assert not [e for e in cal["employee"]["events"] if e["group"] == "org"]          # needs the org action
