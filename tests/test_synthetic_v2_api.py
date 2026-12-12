"""Synthetic V2 demo profile through the HTTP API: separate DB, integrity verification, refund estimate / HR confirmation, restricted fields.

Baseline expectations stay in the other test files (unchanged); V2 expectations live here and in verify/synthetic_v2.py.
"""
import csv
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import db as dbm
from app.cli import build

ROOT = Path(__file__).resolve().parents[1]
PW = "nexora-demo"
H = {"X-Requested-With": "nexora"}


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    p = tmp_path_factory.mktemp("v2") / "hris_synthetic_v2.db"
    out = build(p, reset=True, profile="synthetic_v2")
    mp = pytest.MonkeyPatch()
    mp.setenv("HRIS_DB", str(p))
    from app.main import app
    clients = {}
    for login in ("hradmin", "recruiter", "manager", "employee"):
        c = TestClient(app)
        assert c.post("/api/auth/login", json={"login": login, "password": PW}).status_code == 200
        clients[login] = c
    yield clients, dbm.connect(p), p, out
    mp.undo()


def ok(r, code=200):
    assert r.status_code == code, r.text
    return r.json()


def test_v1_profile_and_invariants(env):
    _, conn, p, out = env
    assert out["profile"] == "synthetic_v2"
    one = lambda s: conn.execute(s).fetchone()[0]  # noqa: E731
    assert one("SELECT value FROM app_settings WHERE key='seed_profile'") == "synthetic_v2"
    assert one("SELECT COUNT(*) FROM employees") == 225
    from verify.synthetic_v2 import run
    v = run(conn, write=False)
    assert v["failed"] == 0, [c for c in v["items"] if not c["pass"]][:5]


def test_v2_loader_refuses_twice_and_guards(env, tmp_path):
    _, conn, p, _ = env
    from app.seed_v2 import load_synthetic_v2
    n = conn.execute("SELECT COUNT(*) FROM offers").fetchone()[0]
    assert load_synthetic_v2(conn) == {"status": "already-loaded"}   # never double-loaded (no-op)
    assert conn.execute("SELECT COUNT(*) FROM offers").fetchone()[0] == n
    with pytest.raises(SystemExit):
        build(p, reset=False, profile="baseline")                    # a v2 DB is not silently treated as baseline
    with pytest.raises(SystemExit):
        build(dbm.DEFAULT_DB, profile="synthetic_v2")                # never into var/hris.db


def test_v3_refund_estimate_fixtures(env):
    """The 6 contract fixtures (calendar months from hire, upper bound exclusive). Estimate only — fixtures are never loaded as cases."""
    cl, conn, _, _ = env
    k = conn.execute("""SELECT c.contract_id FROM channel_contracts c WHERE c.remedy='REFUND' AND c.guarantee_months=3 AND
                        (SELECT group_concat(from_month_inclusive||'-'||to_month_exclusive||':'||refund_pct) FROM contract_refund_bands b WHERE b.contract_id=c.contract_id)
                        = '0-1:100.0,1-2:70.0,2-3:50.0' LIMIT 1""").fetchone()
    k = k or conn.execute("SELECT contract_id FROM channel_contracts WHERE remedy='REFUND' AND guarantee_months=3 LIMIT 1").fetchone()
    rep = conn.execute("SELECT contract_id FROM channel_contracts WHERE remedy='REPLACEMENT' AND guarantee_months=3 LIMIT 1").fetchone()
    rows = list(csv.DictReader(open(ROOT / "NEXORA_DATA_V2" / "enrichment" / "refund_test_fixtures.csv", encoding="utf-8-sig")))
    assert len(rows) == 6
    for f in rows:
        cid = rep[0] if f["remedy"] == "REPLACEMENT" else k[0]
        e = ok(cl["recruiter"].get("/api/recruiting/refund-estimate", params={"contract_id": cid, "hire_date": f["hire_date"], "exit_date": f["exit_date"], "fee_krw": f["fee_krw"]}))
        assert e["guarantee_end_exclusive"] == f["guarantee_end_exclusive"], f["fixture_id"]
        assert e["nominal_rate_pct"] == float(f["nominal_rate_pct"]), f["fixture_id"]
        assert e["estimated_refund_krw"] == round(int(f["fee_krw"]) * float(f["nominal_rate_pct"]) / 100), f["fixture_id"]
    assert conn.execute("SELECT COUNT(*) FROM recruit_refund_cases WHERE refund_case_id LIKE 'FX%'").fetchone()[0] == 0


def test_v4_refund_permissions_and_confirm(env):
    cl, conn, _, _ = env
    assert cl["employee"].get("/api/recruiting/refunds").status_code == 403
    assert cl["manager"].post("/api/recruiting/refunds/RF-NX0046/confirm", json={"status": "NO_REFUND", "note": "x"}, headers=H).status_code == 403
    rows = ok(cl["recruiter"].get("/api/recruiting/refunds"))["rows"]
    case = next(r for r in rows if r["refund_case_id"] == "RF-NX0046")
    assert case["status"] == "UNDER_REVIEW" and case["confirmed_refund_krw"] is None and case["net_cost_krw"] == case["fee_krw"]   # estimate never reduces cost
    ws = ok(cl["recruiter"].get("/api/workspace"))["pending"]["refund_reviews"]
    assert [r["refund_case_id"] for r in ws] == ["RF-NX0046"]
    r = cl["recruiter"].post("/api/recruiting/refunds/RF-NX0046/confirm", json={"status": "REFUNDED", "confirmed_refund_krw": 5000000}, headers=H)
    assert r.status_code == 422                                                       # note required
    r = cl["recruiter"].post("/api/recruiting/refunds/RF-NX0046/confirm", json={"status": "REFUNDED", "confirmed_refund_krw": case["fee_krw"] + 1, "note": "x"}, headers=H)
    assert r.status_code == 422                                                       # not above the fee
    done = ok(cl["recruiter"].post("/api/recruiting/refunds/RF-NX0046/confirm", json={"status": "REFUNDED", "confirmed_refund_krw": 5000000, "note": "업체 회신 (가상)"}, headers=H))
    assert done["status"] == "PARTIAL_REFUNDED" and done["confirmed_refund_krw"] == 5000000
    after = next(r for r in ok(cl["recruiter"].get("/api/recruiting/refunds"))["rows"] if r["refund_case_id"] == "RF-NX0046")
    assert after["net_cost_krw"] == case["fee_krw"] - 5000000
    assert not ok(cl["recruiter"].get("/api/workspace"))["pending"]["refund_reviews"]
    assert conn.execute("SELECT status FROM hr_actions WHERE evidence='RF-NX0046'").fetchone()[0] == "DONE"
    assert conn.execute("SELECT COUNT(*) FROM audit_logs WHERE action='REFUND_CONFIRM' AND entity_id='RF-NX0046'").fetchone()[0] == 1
    assert cl["recruiter"].post("/api/recruiting/refunds/RF-NX0046/confirm", json={"status": "NO_REFUND", "note": "x"}, headers=H).status_code == 422   # closed


def test_v5_employee_card_v2_fields_by_role(env):
    cl, _, _, _ = env
    d = ok(cl["hradmin"].get("/api/employees/NX0007"))
    assert any(e.get("lab_name") and "(가상)" in e["lab_name"] for e in d["education"])
    assert "birth_date" in str(d.get("restricted", ""))
    m = cl["manager"].get("/api/employees/NX0010")
    if m.status_code == 200:
        assert "birth_date" not in str(m.json().get("restricted", ""))               # restricted personal fields hidden from managers
    hc = ok(cl["hradmin"].get("/api/employees/NX0008"))
    s = str(hc)
    assert "VC-AG1-2022" in s and "13532400" in s                                     # contract version valid at hire + confirmed partial refund


def test_v6_workforce_composition(env):
    """인력 구성 (요약 대시보드): 사번 distinct, 휴직 포함, org filter = subtree, missing fields = 미확인."""
    cl, conn, _, _ = env
    w = ok(cl["hradmin"].get("/api/analytics/workforce"))
    assert w["headcount"] == 180 and w["status"]["on_leave"] == 4                  # on-leave counted inside the 180
    assert sum(b["n"] for b in w["degrees"]) == 180 and sum(b["n"] for b in w["tenure"]["bands"]) == 180
    assert w["tech"]["tech"] + w["tech"]["non_tech"] == 180
    assert w["gender"]["status"] == "OK" and w["gender"]["female"] + w["gender"]["male"] == 180   # fictional, name-consistent (V2 overlay)
    assert {c["name"]: c["n"] for c in w["country"]} == {"KR": 144, "US": 36}
    assert w["research_adv"]["pct"] >= 70
    hw = ok(cl["hradmin"].get("/api/analytics/workforce", params={"org_id": "HW"}))
    assert 0 < hw["headcount"] < 180
    assert cl["employee"].get("/api/analytics/workforce").status_code == 403
