"""Phase 6 월별 인건비 (추정): reconciles with the run-rate, groups add up, small groups hidden, bridge closes, permissions unchanged."""
import pytest
from fastapi.testclient import TestClient

from app import db as dbm
from app.cli import build
from app.services import metrics as M

PW = "nexora-demo"


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    p = tmp_path_factory.mktemp("lc") / "hris_synthetic_v2.db"
    build(p, reset=True, profile="synthetic_v2")
    mp = pytest.MonkeyPatch()
    mp.setenv("HRIS_DB", str(p))
    from app.main import app
    cs = {}
    for login in ("hrlead", "hradmin", "comphr", "exec"):
        c = TestClient(app)
        assert c.post("/api/auth/login", json={"login": login, "password": PW}).status_code == 200
        cs[login] = c
    yield cs, dbm.connect(p)
    mp.undo()


def test_lc1_monthly_matches_run_rate(env):
    cs, conn = env
    d = cs["comphr"].get("/api/analytics/laborcost").json()
    assert d["basis"] == "ESTIMATE" and d["actual"] is None and len(d["rows"]) == 24
    for r in d["rows"]:
        pay = M.pay_run_rate_krw(conn, r["date"])
        assert r["monthly_krw"] == pytest.approx((pay["base"] + pay["pbb"]) / 12, abs=2)   # same definition as every other run-rate screen
        assert r["n"] == M.headcount(conn, r["date"])
    last = d["rows"][-1]
    assert last["partial"] and last["date"] == d["as_of"]
    jan = next(r for r in d["rows"] if r["month"].endswith("-01"))
    assert jan["ytd_krw"] == jan["monthly_krw"]


@pytest.mark.parametrize("by", ["org", "function", "position", "degree", "exp", "tenure", "country"])
def test_lc2_breakdown_adds_up_and_hides_small_groups(env, by):
    cs, _ = env
    d = cs["comphr"].get(f"/api/analytics/laborcost?by={by}").json()
    k = d["k"]
    assert sum(r["n"] for r in d["rows"]) == d["total"]["n"]
    for r in d["rows"]:
        if r["n"] < k:
            assert r["suppressed"] and r["monthly_krw"] is None and r["avg_annual_krw"] is None
    if not d["suppressed_groups"]:
        assert sum(r["monthly_krw"] for r in d["rows"]) == pytest.approx(d["total"]["monthly_krw"], abs=len(d["rows"]))


def test_lc3_team_level_and_cross_suppression(env):
    cs, _ = env
    t = cs["comphr"].get("/api/analytics/laborcost?by=org&level=team").json()
    assert t["suppressed_groups"] > 0                                          # most teams are under k
    x = cs["comphr"].get("/api/analytics/laborcost/cross?row=function&col=position").json()
    assert all(c["monthly_krw"] is None for c in x["cells"] if c["n"] < x["k"])
    assert cs["comphr"].get("/api/analytics/laborcost/cross?row=function&col=function").status_code == 422
    assert cs["comphr"].get("/api/analytics/laborcost?by=salary").status_code == 422


def test_lc4_bridge_closes(env):
    cs, _ = env
    for m in ("2026-04", "2026-11"):
        b = cs["comphr"].get(f"/api/analytics/laborcost/bridge?month={m}").json()
        assert b["start_krw"] + sum(s["krw"] for s in b["steps"]) == pytest.approx(b["end_krw"], abs=1)
    assert cs["comphr"].get("/api/analytics/laborcost/bridge?month=2026-4").status_code == 422


def test_lc5_permissions_unchanged(env):
    cs, _ = env
    assert cs["hradmin"].get("/api/analytics/laborcost").status_code == 403    # HR_ADMIN: no comp analytics
    for u in ("hrlead", "exec"):
        assert cs[u].get("/api/analytics/laborcost").status_code == 200


def test_lc6_scenarios(env):
    cs, conn = env
    d = cs["comphr"].get("/api/analytics/scenarios?horizon=12").json()
    S, R = d["scenarios"], d["rates"]
    assert len(d["months"]) == 12 and d["raise_note"] and d["budget"] is None
    assert R["optimistic"]["hire"] >= R["conservative"]["hire"] and R["optimistic"]["exit"] <= R["conservative"]["exit"]
    assert S["optimistic"]["hc"][-1] >= S["conservative"]["hc"][-1]
    hc = d["headcount"]                                                           # path follows the stated rates
    for s in S.values():
        assert s["hc"][0] == pytest.approx(hc * (1 + (s["hire"] - s["exit"]) / 100), abs=0.06)
        assert s["monthly_krw"][0] == pytest.approx(s["hc"][0] * d["avg_monthly_per_head_krw"], rel=1e-3)
    r = cs["comphr"].get("/api/analytics/scenarios?horizon=12&raise_pct=4").json()
    assert r["scenarios"]["base"]["monthly_krw"][-1] == pytest.approx(S["base"]["monthly_krw"][-1] * 1.04, rel=1e-6, abs=2)
    assert cs["comphr"].get("/api/analytics/scenarios?horizon=5").status_code == 422
    h = cs["hradmin"].get("/api/analytics/scenarios?horizon=6").json()          # analytics without comp: people only
    assert "monthly_krw" not in h["scenarios"]["base"] and "current_monthly_krw" not in h


def test_lc7_insight_facts_carry_scenarios_without_ids(env):
    cs, _ = env
    f = cs["comphr"].get("/api/analytics/insights").json()
    import json, re
    txt = json.dumps(f, ensure_ascii=False)
    assert not re.search(r"NX\d{4}", txt)
