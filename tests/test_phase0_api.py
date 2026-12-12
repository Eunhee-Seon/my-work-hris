from fastapi.testclient import TestClient


def test_health(db_file, monkeypatch):
    monkeypatch.setenv("HRIS_DB", str(db_file))
    from app.main import app
    r = TestClient(app).get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["synthetic"] is True and body["seed_files"] == 42 and body["schema_version"] == "0011_profile_gender.sql"
