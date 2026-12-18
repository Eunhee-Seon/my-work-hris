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
    mp.delenv("ANTHROPIC_API_KEY", raising=False)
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
    import anthropic
    sent = {}

    class Fake:
        def __init__(self, *a, **k):
            self.beta = SimpleNamespace(messages=SimpleNamespace(create=self.create))

        def create(self, **kw):
            sent.update(kw)
            body = {"headline": "요약", "insights": [{"title": "t", "detail": "현재 180명, 2027년 말 전망", "numbers_used": ["180명"]}, {"title": "u", "detail": "퇴사율 37.7% 급증", "numbers_used": []}], "check_next": ["q"], "caveats": ["c"]}
            return SimpleNamespace(stop_reason="end_turn", model="claude-opus-5-5", content=[SimpleNamespace(type="text", text=json.dumps(body, ensure_ascii=False))],
                                   usage=SimpleNamespace(input_tokens=1, output_tokens=1))
    mp.setenv("ANTHROPIC_API_KEY", "test")
    mp.setattr(anthropic, "Anthropic", Fake)
    r = cs["hrlead"].post("/api/analytics/insights/ai", json={"question": "조기 퇴사?"}, headers=H)
    assert r.status_code == 200 and r.json()["headline"] == "요약"
    ins = r.json()["insights"]
    assert ins[0]["unverified_numbers"] == [] and ins[1]["unverified_numbers"] == ["37.7"]     # invented number flagged
    assert sent["model"] == "claude-opus-5-5" and sent["output_config"]["format"]["type"] == "json_schema"
    prompt = sent["messages"][0]["content"]
    assert "조기 퇴사?" in prompt and not re.search(r"NX\d{4}", prompt)
    names = [x[0] for x in conn.execute("SELECT display_name FROM employees")]
    assert not any(n in prompt for n in names)                                  # no person names in what is sent
    assert conn.execute("SELECT COUNT(*) FROM audit_logs WHERE action='AI_INSIGHT'").fetchone()[0] == 1
    assert cs["hrlead"].post("/api/analytics/insights/ai", json={"question": "NX0010 어때?"}, headers=H).status_code == 422
    mp.delenv("ANTHROPIC_API_KEY")
