"""Phase 8–9 Executive Dashboard / Report: one aggregator for home and report, frozen runs, comp redaction, aggregates only."""
import json
import re

import pytest
from fastapi.testclient import TestClient

from app import db as dbm
from app.cli import build

PW = "nexora-demo"
H = {"X-Requested-With": "nexora"}


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    p = tmp_path_factory.mktemp("xr") / "hris_synthetic_v2.db"
    build(p, reset=True, profile="synthetic_v2")
    mp = pytest.MonkeyPatch()
    mp.setenv("HRIS_DB", str(p))
    from app.main import app
    cs = {}
    for login in ("hrlead", "hradmin", "exec", "comphr", "employee"):
        c = TestClient(app)
        assert c.post("/api/auth/login", json={"login": login, "password": PW}).status_code == 200
        cs[login] = c
    yield cs, dbm.connect(p)
    mp.undo()


def test_x1_dashboard_same_for_lead_and_exec(env):
    cs, conn = env
    nm = conn.execute("SELECT display_name FROM employees LIMIT 1").fetchone()[0]       # an action title that names a person
    conn.execute("INSERT INTO hr_actions(action_id, title, due_date, status, created_at) VALUES ('ACT-X1', ?, '2027-01-15', 'OPEN', '2026-12-01')", (f"조기퇴사 환급 검토 — {nm}",))
    conn.commit()
    names = {r[0] for r in conn.execute("SELECT display_name FROM employees")}
    d = json.dumps(cs["hrlead"].get("/api/exec/dashboard").json(), ensure_ascii=False)
    assert not [n for n in names if n in d] and "열린 후속 조치" in d                # counted, never named
    assert cs["hrlead"].post("/api/analytics/publish", headers=H).status_code == 200      # with a published snapshot (recruiting block)
    a, b = cs["hrlead"].get("/api/exec/dashboard").json(), cs["exec"].get("/api/exec/dashboard").json()
    assert a == b                                                             # one shared view (decision #2)
    assert a["recruiting"]["snapshot_as_of"] == a["as_of"]
    assert a["kpis"]["monthly_cost_krw"]["basis"] == "ESTIMATE"
    assert not re.search(r"NX\d{4}", json.dumps(a, ensure_ascii=False))       # aggregates only
    lc = cs["hrlead"].get("/api/analytics/laborcost").json()["rows"][-1]
    assert a["kpis"]["monthly_cost_krw"]["value"] == lc["monthly_krw"]        # same number as the 인건비 tab
    assert cs["employee"].get("/api/exec/dashboard").status_code == 403
    h = cs["hradmin"].get("/api/exec/dashboard").json()                       # analytics without comp: no pay figures
    assert "monthly_cost_krw" not in h["kpis"] and all("monthly_cost_krw" not in o for o in h["org"] or [])


def test_x2_runs_frozen_and_redacted(env):
    cs, conn = env
    assert cs["hradmin"].post("/api/reports/exec/runs", headers=H).status_code == 403   # HR lead only
    r1 = cs["hrlead"].post("/api/reports/exec/runs", headers=H).json()
    assert r1["payload"]["previous"] is None and r1["payload"]["wow"] == {}
    r2 = cs["hrlead"].post("/api/reports/exec/runs", headers=H).json()
    assert r2["payload"]["previous"]["run_id"] == r1["run_id"] and set(r2["payload"]["wow"]) <= set(r2["payload"]["kpis"])
    g = cs["exec"].get(f"/api/reports/exec/runs/{r1['run_id']}").json()
    assert g["sha256"] == r1["sha256"] and g["payload"]["kpis"] == r1["payload"]["kpis"]
    x = cs["hradmin"].get(f"/api/reports/exec/runs/{r1['run_id']}").json()
    assert "monthly_cost_krw" not in x["payload"]["kpis"] and not x["payload"]["comp_visible"]
    with pytest.raises(Exception):
        conn.execute("UPDATE report_runs SET as_of_date='2000-01-01'")
    runs = cs["exec"].get("/api/reports/exec/runs").json()
    assert [r["run_id"] for r in runs["runs"][:2]] == [r2["run_id"], r1["run_id"]] and runs["can_create"] is False


def test_x3_email_preview_recipients_dry_run(env):
    cs, conn = env
    lead = cs["hrlead"]
    run = lead.post("/api/reports/exec/runs", headers=H).json()
    html = lead.get(f"/api/reports/exec/runs/{run['run_id']}/email").text
    assert "월간 총인건비 (추정)" in html and "report.html?run=" + run["run_id"] in html
    assert not re.search(r"NX\d{4}", html)                                    # aggregates only
    s = lead.get("/api/reports/exec/email/settings").json()
    users = {u["user_id"] for u in s["eligible_users"]}
    assert s["sender"] == "DRY_RUN" and users
    emp = conn.execute("SELECT user_id FROM users WHERE login='employee'").fetchone()[0]
    assert lead.post("/api/reports/exec/email/recipients", json={"user_id": emp}, headers=H).status_code == 422   # no analytics permission
    assert lead.post("/api/reports/exec/email/recipients", json={"email": "not-an-address"}, headers=H).status_code == 422
    hra = conn.execute("SELECT user_id FROM users WHERE login='hradmin'").fetchone()[0]
    r1 = lead.post("/api/reports/exec/email/recipients", json={"user_id": hra}, headers=H).json()["recipient_id"]
    r2 = lead.post("/api/reports/exec/email/recipients", json={"email": "exec.team@example.invalid"}, headers=H).json()["recipient_id"]
    for rid in (r1, r2):                                                      # neither may see pay → the email has none
        h = lead.get(f"/api/reports/exec/runs/{run['run_id']}/email?recipient_id={rid}").text
        assert "월간 총인건비" not in h
    assert lead.post(f"/api/reports/exec/runs/{run['run_id']}/send?dry_run=0", headers=H).status_code == 422   # no real sender
    a = lead.post(f"/api/reports/exec/runs/{run['run_id']}/send", headers=H).json()
    assert a == {"sender": "DRY_RUN", "logged": 2, "skipped_already_logged": 0}
    b = lead.post(f"/api/reports/exec/runs/{run['run_id']}/send", headers=H).json()
    assert b["logged"] == 0 and b["skipped_already_logged"] == 2               # UNIQUE(run, recipient): no double send
    assert [x["status"] for x in lead.get(f"/api/reports/exec/runs/{run['run_id']}/log").json()] == ["DRY_RUN", "DRY_RUN"]
    assert lead.put("/api/reports/exec/email/schedule", json={"weekday": 0, "hhmm": "08:30", "enabled": True}, headers=H).json()["hhmm"] == "08:30"
    assert lead.put("/api/reports/exec/email/schedule", json={"weekday": 9, "hhmm": "8:30"}, headers=H).status_code == 422
    assert lead.post(f"/api/reports/exec/email/recipients/{r2}/deactivate", headers=H).status_code == 200
    assert cs["exec"].get("/api/reports/exec/email/settings").status_code == 403   # executives read reports, the HR lead manages mail
