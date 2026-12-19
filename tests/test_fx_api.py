"""Reference FX ("≈ ₩", display only): stored rate when live lookup is off or fails, live value when the source answers (mocked, no network)."""
import pytest
from fastapi.testclient import TestClient

from app.cli import build
from app.services import fx as FX

PW = "nexora-demo"


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    p = tmp_path_factory.mktemp("fx") / "hris_synthetic_v2.db"
    build(p, reset=True, profile="synthetic_v2")
    mp = pytest.MonkeyPatch()
    mp.setenv("HRIS_DB", str(p))
    from app.main import app
    c = TestClient(app)
    assert c.post("/api/auth/login", json={"login": "employee", "password": PW}).status_code == 200
    yield c, mp
    mp.undo()


def test_fx1_off_failure_live(client):
    c, mp = client
    assert TestClient(c.app).get("/api/fx/reference").status_code == 401          # login required
    r = c.get("/api/fx/reference").json()                                          # HRIS_FX_LIVE=0 in tests
    assert r["live"] is False and r["rates"]["USD"] == 1400.0 and r["rates"]["KRW"] == 1.0
    mp.setenv("HRIS_FX_LIVE", "1")
    FX._cache.clear()

    def boom():
        raise OSError("offline")
    mp.setattr(FX, "_fetch", boom)
    r = c.get("/api/fx/reference").json()
    assert r["live"] is False and r["rates"]["USD"] == 1400.0 and "실패" in r["note"]
    FX._cache.clear()
    mp.setattr(FX, "_fetch", lambda: {"rates": {"USD": 1345.05, "KRW": 1.0}, "as_of": "2026-12-18", "source": "ECB", "live": True})
    r = c.get("/api/fx/reference").json()
    assert r["live"] is True and r["rates"]["USD"] == 1345.05
    mp.setattr(FX, "_fetch", boom)                                                  # cached for an hour: no refetch
    assert c.get("/api/fx/reference").json()["rates"]["USD"] == 1345.05
    FX._cache.clear()
    mp.setenv("HRIS_FX_LIVE", "0")
