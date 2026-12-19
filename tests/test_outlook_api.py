"""인사 전망 · 사전 대응: 13 checks from aggregates and confirmed schedules, value kinds, permissions, forecast log, AI input."""
import json
import re
import sqlite3
from datetime import date
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import db as dbm
from app.cli import build
from app.services import metrics as M

PW = "nexora-demo"
H = {"X-Requested-With": "nexora"}
KINDS = {"ACTUAL", "CONFIRMED", "FORECAST", "SIMULATION"}


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    p = tmp_path_factory.mktemp("ol") / "hris_synthetic_v2.db"
    build(p, reset=True, profile="synthetic_v2")
    mp = pytest.MonkeyPatch()
    mp.setenv("HRIS_DB", str(p))
    mp.delenv("GEMINI_API_KEY", raising=False)
    mp.delenv("GOOGLE_API_KEY", raising=False)
    from app.main import app
    cs = {}
    for login in ("hrlead", "hradmin", "exec", "employee"):
        c = TestClient(app)
        assert c.post("/api/auth/login", json={"login": login, "password": PW}).status_code == 200
        cs[login] = c
    yield cs, dbm.connect(p), mp
    mp.undo()


def test_o1_cards_kinds_sections_permissions(env):
    cs, conn, _ = env
    o = cs["hrlead"].get("/api/analytics/outlook").json()
    assert [c["no"] for c in o["cards"]] == list(range(1, 14))
    text = json.dumps(o, ensure_ascii=False)
    assert not re.search(r"NX\d{4}", text)                                            # aggregates only
    names = {r[0] for r in conn.execute("SELECT display_name FROM employees")}
    assert not [n for n in names if n in text]
    for c in o["cards"]:
        assert c["section"] in o["sections"] and {v["kind"] for v in c["values"]} <= KINDS
        assert all(c[k] for k in ("current", "change", "when", "basis", "action"))
        if c["section"] == "PRIORITY":                                                 # rule: a check fires within 90 days
            assert c["when_date"] and (date.fromisoformat(c["when_date"]) - date.fromisoformat(o["as_of"])).days <= 90
    assert 3 <= len(o["top"]) <= 5
    gaps = " ".join(g["need"] for g in o["gaps"])
    assert "인건비 예산" in gaps and "계약 종료일" in gaps and "승계" in gaps               # missing data is named, not invented
    hc = next(c for c in o["cards"] if c["id"] == "headcount")
    assert hc["values"][0]["value"] == M.headcount(conn, o["as_of"])
    ids = lambda u: {c["id"] for c in cs[u].get("/api/analytics/outlook").json()["cards"]}  # noqa: E731
    assert {"cost", "pay_equity", "grades"}.isdisjoint(ids("hradmin"))                 # no comp / performance for HR_ADMIN
    assert ids("exec") == ids("hrlead")                                                # HR lead and executives share one view
    assert cs["employee"].get("/api/analytics/outlook").status_code == 403


def test_o2_home_and_report_carry_the_same_outlook(env):
    cs, conn, _ = env
    d = cs["hrlead"].get("/api/exec/dashboard").json()
    o = cs["hrlead"].get("/api/analytics/outlook").json()
    assert d["outlook"]["top"] == o["top"] and [c["id"] for c in d["outlook"]["cards"]] == [c["id"] for c in o["cards"]]
    h = cs["hradmin"].get("/api/exec/dashboard").json()
    assert "cost" not in {c["id"] for c in h["outlook"]["cards"]}


def test_o3_forecasts_logged_append_only_and_checked(env):
    cs, conn, _ = env
    r = cs["hrlead"].post("/api/reports/exec/runs", headers=H).json()
    n = conn.execute("SELECT COUNT(*) FROM forecast_log WHERE run_id=?", (r["run_id"],)).fetchone()[0]
    assert n > 0
    cs["hrlead"].post("/api/reports/exec/runs", headers=H)                             # same as-of again: nothing new
    assert conn.execute("SELECT COUNT(*) FROM forecast_log").fetchone()[0] == n
    with pytest.raises(sqlite3.DatabaseError):
        conn.execute("UPDATE forecast_log SET value = value + 1")
    with pytest.raises(sqlite3.DatabaseError):
        conn.execute("DELETE FROM forecast_log")
    conn.execute("""INSERT INTO forecast_log(as_of_date, metric, scope, scope_name, horizon_months, target_date, method, value, low, high, created_by, created_at)
                    VALUES ('2025-06-30','HC','ALL','전사',6,'2025-12-31','TREND',100,95,105,'t','t')""")
    conn.commit()
    v = cs["hrlead"].get("/api/analytics/outlook").json()["validation"]
    row = next(x for x in v["rows"] if x["as_of"] == "2025-06-30")
    assert row["actual"] == M.headcount(conn, "2025-12-31") and row["error"] == round(row["actual"] - 100, 1)
    assert v["due"] >= 1 and v["next_due"] > "2025-12-31"


def test_o4_ai_gets_cards_only_and_numbers_checked(env):
    cs, conn, mp = env
    from google import genai
    sent = {}

    class Fake:
        def __init__(self, *a, **k):
            self.models = SimpleNamespace(generate_content=self.gen)

        def gen(self, **kw):
            sent.update(kw)
            body = {"summary": "요약 98765명", "caveats": [], "items": [
                {"id": "headcount", "interpretation": "현재 180명 (실제)", "actions": ["목표 입력"], "numbers_used": ["180"]},
                {"id": "nope", "interpretation": "x", "actions": [], "numbers_used": []}]}
            return SimpleNamespace(candidates=[SimpleNamespace(finish_reason=SimpleNamespace(name="STOP"))], text=json.dumps(body, ensure_ascii=False),
                                   model_version="gemini-test", usage_metadata=SimpleNamespace(prompt_token_count=1, candidates_token_count=1))
    assert cs["hrlead"].post("/api/analytics/outlook/ai", headers=H).status_code == 503     # no key → no AI, rule text stays
    mp.setenv("GEMINI_API_KEY", "test")
    mp.setattr(genai, "Client", Fake)
    r = cs["hrlead"].post("/api/analytics/outlook/ai", headers=H).json()
    assert not re.search(r"NX\d{4}", sent["contents"]) and '"rows"' not in sent["contents"]   # card text and values only
    assert [x["id"] for x in r["items"]] == ["headcount"]                                  # unknown card ids dropped
    assert r["summary_unverified"] == ["98765"]
    assert conn.execute("SELECT COUNT(*) FROM audit_logs WHERE action='AI_OUTLOOK'").fetchone()[0] == 1
    mp.delenv("GEMINI_API_KEY")


def test_o5_report_style_text(env):
    """Each item reads conclusion → situation → review items; no shorthand; head counts in sentences are whole people;
    red (PRIORITY) only for items that are both near and high-impact; several forecasts of one measure sit in one comparison table."""
    cs, conn, _ = env
    o = cs["hrlead"].get("/api/analytics/outlook").json()
    for c in o["cards"]:
        assert c["headline"].endswith(".") and len(c["situation"]) > 40 and c["checks"], c["id"]
        txt = c["headline"] + c["situation"] + " ".join(c["checks"])
        assert "인·월" not in txt and "run-rate" not in txt and "코호트" not in txt, c["id"]
        if c["id"] != "span":                                                         # span = a measured median (3.5명), not a forecast
            assert not re.search(r"\d+\.\d+명", txt), (c["id"], re.findall(r"\d+\.\d+명", txt))   # forecast head counts are whole people
        assert c["level"] == {"PRIORITY": "긴급", "PREPARE": "주의", "LONG_TERM": "참고"}[c["section"]]
        if c["section"] == "PRIORITY":
            assert c["impact"] == "HIGH"
    hc = next(c for c in o["cards"] if c["id"] == "headcount")
    assert len(hc["compare"]["rows"]) >= 4 and {r["kind"] for r in hc["compare"]["rows"]} >= {"CONFIRMED", "FORECAST", "SIMULATION"}
    assert all(c["visual"] is None or c["visual"]["type"] in ("line", "bars", "timeline", "table") for c in o["cards"])
