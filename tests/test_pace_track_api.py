"""Headcount target pace, yearly comp tracking, and the screen fixes (leave return, review nav/evidence, certificate names)."""
import pytest
from fastapi.testclient import TestClient

from app import db as dbm
from app.cli import build
from app.services import metrics as M

PW = "nexora-demo"
H = {"X-Requested-With": "nexora"}


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    p = tmp_path_factory.mktemp("pace") / "hris_synthetic_v2.db"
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


def test_t1_comp_tracking_bridge_and_links(env):
    cs, conn = env
    assert cs["hradmin"].get("/api/comp/tracking").status_code == 403          # no analytics.comp
    d = cs["comphr"].get("/api/comp/tracking").json()
    assert cs["hrlead"].get("/api/comp/tracking").status_code == 200
    for y in d["years"]:
        c = y.get("cost")
        if not c:
            continue
        # arithmetic bridge closes, and the end value is the run-rate on that date
        assert c["start_krw"] + c["stay_base_krw"] + c["stay_pbb_krw"] + c["joined_krw"] - c["left_krw"] + c["other_krw"] == pytest.approx(c["end_krw"], abs=3)
        pay = M.pay_run_rate_krw(conn, y["period_end"])
        assert c["end_krw"] == pytest.approx(pay["base"] + pay["pbb"], abs=2)
        a = y["actual"]
        # grade rows only count explicitly linked changes; small groups show n only
        assert sum(g["n"] for g in a["by_grade"]) <= a["linked_n"]
        assert all(g["avg_pct"] is None for g in a["by_grade"] + a["by_position"] if 0 < g["n"] < d["k"])
        assert sum(p["n"] for p in a["by_position"]) == a["n"]


def test_t2_pace_numbers_and_permissions(env):
    cs, conn = env
    d = cs["hradmin"].get("/api/analytics/headcount-pace?year=2027").json()
    assert d["can_edit"] is False and "cost" not in d                          # HR admin: view only, no pay
    t = d["total"]
    assert t["headcount"] == M.headcount(conn, d["as_of"]) == sum(u["headcount"] for u in d["units"])
    assert t["target"] is None and "need_monthly" not in t                    # no default target
    fc = cs["hrlead"].get("/api/analytics/forecast").json()
    r12 = t["methods"]["RECENT12"]
    assert r12["proj"] == pytest.approx(t["headcount"] + t["months_left"] * fc["recent_net"]["12"], abs=0.01 * t["months_left"] + 0.1)
    assert r12["n_origins"] > 0 and t["methods"]["SEASONAL"]["n_origins"] > 0
    assert t["pace_hc"] is None if d["as_of"] < "2027-01-01" else True        # target year not started: no "current pace"
    assert cs["hradmin"].put("/api/analytics/headcount-targets", json={"year": 2027, "targets": [{"org_id": None, "target_hc": 200}]}, headers=H).status_code == 403
    assert cs["comphr"].put("/api/analytics/headcount-pace/settings", json={"year": 2027, "basis_method": "SEASONAL"}, headers=H).status_code == 403


def test_t3_targets_history_reason_and_need(env):
    cs, conn = env
    c = cs["hrlead"]
    team = conn.execute("SELECT org_id FROM organizations WHERE org_type='TEAM' LIMIT 1").fetchone()[0]
    assert c.put("/api/analytics/headcount-targets", json={"year": 2027, "targets": [{"org_id": team, "target_hc": 9}]}, headers=H).status_code == 422
    grp = conn.execute("SELECT org_id FROM organizations WHERE org_type='GROUP' LIMIT 1").fetchone()[0]
    r = c.put("/api/analytics/headcount-targets", json={"year": 2027, "targets": [{"org_id": None, "target_hc": 230}, {"org_id": grp, "target_hc": 40}]}, headers=H)
    assert r.status_code == 200 and r.json()["changed"] == 2
    assert c.put("/api/analytics/headcount-targets", json={"year": 2027, "targets": [{"org_id": None, "target_hc": 240}]}, headers=H).status_code == 422   # reason
    assert c.put("/api/analytics/headcount-targets", json={"year": 2027, "targets": [{"org_id": None, "target_hc": 240}], "reason": "계획 상향"}, headers=H).json()["changed"] == 1
    h = c.get("/api/analytics/headcount-targets/history?year=2027").json()
    comp = [x for x in h if x["org_id"] is None]
    assert len(comp) == 2 and sum(x["superseded_at"] is None for x in comp) == 1 and any(x["change_reason"] == "계획 상향" for x in comp)
    assert conn.execute("SELECT COUNT(*) FROM audit_logs WHERE action IN ('TARGET_SET','TARGET_CHANGE')").fetchone()[0] >= 3
    d = c.get("/api/analytics/headcount-pace?year=2027").json()
    t = d["total"]
    assert t["target"] == 240 and d["unit_target_sum"] == 40
    assert t["need_monthly"] == pytest.approx((240 - t["headcount"] - t["confirmed_change"]) / t["months_left"], abs=0.01)
    assert t["verdict"] in ("REACH", "IN_RANGE", "SHORT") and d["cost"]["at_target_krw"] > 0
    assert c.put("/api/analytics/headcount-pace/settings", json={"year": 2027, "basis_method": "X"}, headers=H).status_code == 422
    assert c.put("/api/analytics/headcount-pace/settings", json={"year": 2027, "basis_method": "SEASONAL"}, headers=H).status_code == 200
    assert c.get("/api/analytics/headcount-pace?year=2027").json()["basis"] == "SEASONAL"


def test_t4_screen_fixes(env):
    cs, conn = env
    c = cs["hrlead"]
    cur = c.get("/api/leaves?status=CURRENT").json()["rows"]
    assert cur and all("overdue" in r and r["return_pending"] is False for r in cur)
    lv = cur[0]
    r = c.post("/api/corehr/requests", json={"type": "LEAVE_RETURN", "payload": {"leave_id": lv["leave_id"], "actual_return_date": lv["planned_return_date"]}}, headers=H)
    assert r.status_code == 200
    assert next(x for x in c.get("/api/leaves?status=CURRENT").json()["rows"] if x["leave_id"] == lv["leave_id"])["return_pending"] is True
    rv = c.get("/api/performance/reviews?year=2025").json()[0]["review_id"]
    d = c.get(f"/api/performance/reviews/{rv}").json()
    assert d["nav"]["n"] > 1 and d["nav"]["pos"] == 1 and d["nav"]["next"]
    assert all("members" in e for e in d["evidence"]) and any(e.get("description") for e in d["evidence"] if e["type"] == "ACHIEVEMENT")
    assert c.post("/api/certificates/requests", json={"type": "EMPLOYMENT", "language": "EN", "purpose": "visa"}, headers=H).status_code == 200
    q = c.get("/api/certificates/requests").json()
    assert q[0]["display_name"] and q[0]["language"] == "EN"
