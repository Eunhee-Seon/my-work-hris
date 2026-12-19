"""People Analytics insight: rule-based brief always; AI brief only with a server key, aggregates only (mocked client, no network)."""
import json
import re
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import db as dbm
from app.cli import build

H = {"X-Requested-With": "nexora"}
PW = "nexora-demo"


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    p = tmp_path_factory.mktemp("ins") / "hris_synthetic_v2.db"
    build(p, reset=True, profile="synthetic_v2")
    mp = pytest.MonkeyPatch()
    mp.setenv("HRIS_DB", str(p))
    mp.delenv("GEMINI_API_KEY", raising=False)
    mp.delenv("GOOGLE_API_KEY", raising=False)
    from app.main import app
    cs = {}
    for login in ("hrlead", "hradmin", "employee", "exec"):
        c = TestClient(app)
        assert c.post("/api/auth/login", json={"login": login, "password": PW}).status_code == 200
        cs[login] = c
    yield cs, dbm.connect(p), mp
    mp.undo()


def test_i1_rules_without_key(env):
    cs, conn, _ = env
    b = cs["hrlead"].get("/api/analytics/insights").json()
    assert b["rules"] and b["ai_available"] is False
    assert not re.search(r"NX\d{4}", json.dumps(b, ensure_ascii=False))
    assert "pay" in b["facts"] and "pay" not in cs["hradmin"].get("/api/analytics/insights").json()["facts"]   # comp numbers only with analytics.comp
    assert cs["employee"].get("/api/analytics/insights").status_code == 403
    assert cs["hrlead"].post("/api/analytics/insights/ai", json={}, headers=H).status_code == 503   # no key -> no AI, no fake answer


def test_i2_ai_with_mocked_client(env):
    cs, conn, mp = env
    from google import genai
    from app.services import insight as INS
    sent = {}

    class Fake:                                   # stands in for google.genai.Client (no network)
        def __init__(self, *a, **k):
            sent["api_key"] = k.get("api_key")
            self.models = SimpleNamespace(generate_content=self.generate_content)

        def generate_content(self, **kw):
            sent.update(kw)
            body = {"headline": "요약", "insights": [{"title": "t", "detail": "현재 180명, 2027년 말 전망", "numbers_used": ["180명"]}, {"title": "u", "detail": "퇴사율 37.7% 급증", "numbers_used": []}], "check_next": ["q"], "caveats": ["c"]}
            return SimpleNamespace(candidates=[SimpleNamespace(finish_reason=SimpleNamespace(name="STOP"))], text=json.dumps(body, ensure_ascii=False),
                                   model_version="gemini-test", usage_metadata=SimpleNamespace(prompt_token_count=1, candidates_token_count=1))
    mp.setenv("GEMINI_API_KEY", "test")
    mp.setattr(genai, "Client", Fake)
    r = cs["hrlead"].post("/api/analytics/insights/ai", json={"question": "조기 퇴사?"}, headers=H)
    assert r.status_code == 200 and r.json()["headline"] == "요약"
    ins = r.json()["insights"]
    assert ins[0]["unverified_numbers"] == [] and ins[1]["unverified_numbers"] == ["37.7"]     # invented number flagged
    assert sent["model"] == INS.MODEL and sent["api_key"] == "test"                      # key only from the server env
    cfg = sent["config"]
    assert cfg.response_mime_type == "application/json" and "additionalProperties" not in json.dumps(cfg.response_json_schema)
    prompt = sent["contents"]
    assert "조기 퇴사?" in prompt and not re.search(r"NX\d{4}", prompt)
    names = [x[0] for x in conn.execute("SELECT display_name FROM employees")]
    assert not any(n in prompt for n in names)                                  # no person names in what is sent
    assert conn.execute("SELECT COUNT(*) FROM audit_logs WHERE action='AI_INSIGHT'").fetchone()[0] == 1
    assert cs["hrlead"].post("/api/analytics/insights/ai", json={"question": "NX0010 어때?"}, headers=H).status_code == 422
    mp.setenv("HRIS_AI_DAILY_LIMIT", str(INS._CALLS["n"]))                       # daily cap reached -> refused, no call
    n = len(sent); sent.clear()
    assert cs["hrlead"].post("/api/analytics/insights/ai", json={}, headers=H).status_code == 422 and "model" not in sent
    mp.delenv("HRIS_AI_DAILY_LIMIT")
    mp.delenv("GEMINI_API_KEY")
