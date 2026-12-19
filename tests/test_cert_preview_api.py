"""Certificate preview: same contents and checks as a real issue, but nothing is stored — so it also works on the read-only showcase."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import db as dbm
from app.cli import build

PW = "nexora-demo"
H = {"X-Requested-With": "nexora"}
ROOT = Path(__file__).resolve().parents[1]
TABLES = ("certificate_requests", "certificate_issues", "audit_logs")


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    p = tmp_path_factory.mktemp("cp") / "hris_synthetic_v2.db"
    build(p, reset=True, profile="synthetic_v2")
    mp = pytest.MonkeyPatch()
    mp.setenv("HRIS_DB", str(p))
    from app.main import app
    cs = {}
    for login in ("hradmin", "employee"):
        c = TestClient(app)
        assert c.post("/api/auth/login", json={"login": login, "password": PW}).status_code == 200
        cs[login] = c
    yield cs, dbm.connect(p)
    mp.undo()


def _counts(conn):
    return {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in TABLES}


def test_cp1_preview_matches_issue_contents_and_writes_nothing(env):
    cs, conn = env
    eid = conn.execute("SELECT employee_id FROM employees e WHERE EXISTS (SELECT 1 FROM employment_spells s WHERE s.employee_id=e.employee_id AND s.exit_date IS NULL) LIMIT 1").fetchone()[0]
    body = {"employee_id": eid, "type": "EMPLOYMENT", "language": "KO", "purpose": "금융기관 제출"}
    before = _counts(conn)
    p = cs["hradmin"].post("/api/certificates/preview", json=body, headers=H)
    assert p.status_code == 200, p.text
    p = p.json()
    assert p["preview"] is True and p["certificate_no"] == "미리보기" and p["employee"]["employee_id"] == eid
    assert p["employment"]["org_name"] and p["employment"]["hire_date"]              # real record, not placeholders
    pdf = cs["hradmin"].post("/api/certificates/preview/pdf", json=body, headers=H)
    assert pdf.status_code == 200 and pdf.headers["content-type"] == "application/pdf" and pdf.content[:5] == b"%PDF-"
    assert _counts(conn) == before                                                   # no request, no issue, no audit row
    # the issued certificate later carries the same contents (only number/preview flag differ)
    r = cs["hradmin"].post("/api/certificates/requests", json=body, headers=H).json()
    from app.services import certificates as CERT
    from app.services.people import business_date
    issued = CERT.build_payload(conn, dict(conn.execute("SELECT * FROM certificate_requests WHERE request_id=?", (r["request_id"],)).fetchone()), business_date(conn))
    assert {k: v for k, v in p.items() if k not in ("certificate_no", "preview")} == issued


def test_cp2_preview_keeps_request_rules(env):
    cs, conn = env
    other = conn.execute("SELECT employee_id FROM employees WHERE employee_id <> (SELECT employee_id FROM users WHERE login='employee') LIMIT 1").fetchone()[0]
    r = cs["employee"].post("/api/certificates/preview", json={"employee_id": other, "type": "EMPLOYMENT", "language": "KO", "purpose": "x"}, headers=H)
    assert r.status_code == 403                                                      # cannot preview someone else's certificate
    r = cs["hradmin"].post("/api/certificates/preview", json={"type": "EMPLOYMENT", "language": "KO"}, headers=H)
    assert r.status_code == 422                                                      # purpose required, as for a request


RO_SCRIPT = r"""
import json, sys
from fastapi.testclient import TestClient
from app.main import app
H = {"X-Requested-With": "nexora"}
c = TestClient(app, base_url="https://testserver")
assert c.post("/api/auth/login", json={"login": "hradmin", "password": "x"}, headers=H).status_code == 200
eid = c.get("/api/employees?status=ACTIVE").json()
eid = (eid.get("rows") or eid.get("items") or eid)[0]["employee_id"] if isinstance(eid, dict) else eid[0]["employee_id"]
body = {"employee_id": eid, "type": "EMPLOYMENT", "language": "KO", "purpose": "x"}
pdf = c.post("/api/certificates/preview/pdf", json=body, headers=H)
req = c.post("/api/certificates/requests", json=body, headers=H)
print(json.dumps({"pdf": pdf.status_code, "magic": pdf.content[:5].decode("latin1"), "request": req.status_code}))
"""


def test_cp3_preview_allowed_on_read_only_showcase(tmp_path):
    e = {**os.environ, "HRIS_READONLY": "1", "HRIS_OPEN_VIEW": "1", "TMPDIR": str(tmp_path), "PYTHONIOENCODING": "utf-8"}
    e.pop("HRIS_DB", None)
    out = subprocess.run([sys.executable, "-c", RO_SCRIPT], cwd=ROOT, env=e, capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr[-2000:]
    r = json.loads(out.stdout.strip().splitlines()[-1])
    assert r == {"pdf": 200, "magic": "%PDF-", "request": 403}                       # preview works, saving stays blocked
