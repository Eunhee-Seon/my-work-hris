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
