"""People Analytics 전망 (GET /api/analytics/forecast): layers stay separate, backtest is reproducible from the monthly series."""
import pytest
from fastapi.testclient import TestClient

from app import db as dbm
from app.cli import build
from app.services import metrics as M

PW = "nexora-demo"


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    p = tmp_path_factory.mktemp("fc") / "hris_synthetic_v2.db"
    build(p, reset=True, profile="synthetic_v2")
    mp = pytest.MonkeyPatch()
    mp.setenv("HRIS_DB", str(p))
    from app.main import app
    cs = {}
    for login in ("comphr", "hradmin", "recruiter"):
        c = TestClient(app)
        assert c.post("/api/auth/login", json={"login": login, "password": PW}).status_code == 200
        cs[login] = c
    yield cs, dbm.connect(p)
    mp.undo()


def test_f1_layers_and_permissions(env):
    cs, conn = env
    d = cs["comphr"].get("/api/analytics/forecast").json()
    assert [r["horizon"] for r in d["rows"]] == [3, 6, 12] and d["headcount"] == M.headcount(conn, d["as_of"])
    assert "raise_pct" in d["assumptions_used"] and all("scenario_base_krw" in r for r in d["rows"])
    h = cs["hradmin"].get("/api/analytics/forecast").json()                    # no analytics.comp → no raise / labour cost
    assert "raise_pct" not in h["assumptions_used"] and not any("scenario_base_krw" in r for r in h["rows"]) and h["base_run_rate_krw"] is None
    assert cs["recruiter"].get("/api/analytics/forecast").status_code == 403


def test_f2_scenario_changes_only_assumption_layer(env):
    cs, conn = env
    a = cs["comphr"].get("/api/analytics/forecast").json()
    b = cs["comphr"].get("/api/analytics/forecast", params={"fill_pct": 0, "exit_pct": 0, "raise_pct": 0}).json()
    for ra, rb in zip(a["rows"], b["rows"]):
        assert ra["confirmed_hc"] == rb["confirmed_hc"] and ra["data_hc"] == rb["data_hc"]
        assert rb["scenario_hc"] == rb["confirmed_hc"]                           # 0% fill, 0% exits → exactly the confirmed layer
    assert b["defaults"] == a["defaults"] and b["assumptions_used"]["fill_pct"] == 0
    assert cs["comphr"].get("/api/analytics/forecast", params={"fill_pct": 150}).status_code == 422


def test_f3_backtest_reproducible(env):
    cs, conn = env
    d = cs["comphr"].get("/api/analytics/forecast").json()
    ms = [m for m in M.monthly(conn, 2022, d["as_of"]) if not m["partial"]]
    hc, net = [m["headcount"] for m in ms], [m["hires"] - m["exits"] for m in ms]
    for b in d["backtest"]:
        H, w = b["horizon"], b["window"]
        errs = [abs(hc[t] + H * ((sum(net[t - w + 1:t + 1]) / w) if w else 0) - hc[t + H]) for t in range(max(w - 1, 0), len(hc) - H)]
        assert b["n_origins"] == len(errs) and b["mae"] == round(sum(errs) / len(errs), 2)
    assert sum(1 for b in d["backtest"] if b.get("best")) == 3


def test_f4_org_forecast(env):
    cs, conn = env
    from app.services import orgsize as O
    d = cs["comphr"].get("/api/analytics/org-forecast").json()
    assert cs["recruiter"].get("/api/analytics/org-forecast").status_code == 403
    assert d["total"]["headcount"] == M.headcount(conn, d["as_of"]) == sum(u["headcount"] for u in d["units"])
    assert sum(t["headcount"] for t in d["teams"]) == d["total"]["headcount"]
    assert d["horizons"] == [3, 6, 12]                                          # 12 months max (user decision)
    # company trend = same arithmetic as the forecast tab's best data-based method
    fc = cs["comphr"].get("/api/analytics/forecast").json()
    for r in d["total"]["rows"]:
        best = next(b for b in fc["backtest"] if b["horizon"] == r["horizon"] and b.get("best"))
        assert r["window"] == best["window"] and abs(r["mae"] - best["mae"]) < 0.01
        assert r["trend_hc"] == fc["rows"][[3, 6, 12].index(r["horizon"])]["data_hc"][str(best["window"])]
    # month-end unit counts add up to the company count on every month
    tree = O._Tree(conn)
    dates = O._month_ends("2022-01-01", d["as_of"])[-6:]
    hc = O._headcounts(conn, tree, dates)
    for dt in dates:
        assert sum(hc[dt].values()) == M.headcount(conn, dt)
    for u in d["units"]:
        for r in u["rows"]:
            if r["trend_hc"] is not None:
                assert r["low"] <= r["trend_hc"] <= r["high"]
