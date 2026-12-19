"""Weekly HR Report sending: preview by default, one send per week and address, retry then FAILED, showcase block, per-recipient view."""
import re
import smtplib

import pytest

from app import db as dbm
from app.cli import build
from app.services import execdash as XD, mailer as ML, report_email as RE


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    p = tmp_path_factory.mktemp("wm") / "hris_synthetic_v2.db"
    build(p, reset=True, profile="synthetic_v2")
    conn = dbm.connect(p)
    dbm.migrate(conn)
    lead = RE._viewer(conn, {"user_id": conn.execute("SELECT user_id FROM users WHERE login='hrlead'").fetchone()[0]})
    with dbm.transaction(conn):
        run = XD.create_run(conn, lead)
    yield conn, run, lead, p.parent


def _t(conn, login, addr="me@mail.test"):
    uid = conn.execute("SELECT user_id FROM users WHERE login=?", (login,)).fetchone()[0]
    return [{"address": addr, "rec": {"user_id": uid}, "recipient_id": None, "view_as": login}]


def test_w1_preview_default_and_permissions(env, monkeypatch):
    conn, run, lead, d = env
    monkeypatch.delenv("DRY_RUN", raising=False)
    sent = []
    r = ML.deliver(conn, run, _t(conn, "hrlead"), "TEST", lead.user_id, "", d / "ob1", sender=sent.append)
    assert r[0]["status"] == "PREVIEW" and not sent                          # nothing leaves without DRY_RUN=0
    assert conn.execute("SELECT count(*) FROM email_deliveries").fetchone()[0] == 0
    lead_html = (d / "ob1").glob("*.html").__next__().read_text(encoding="utf-8")
    ML.deliver(conn, run, _t(conn, "hradmin"), "TEST", lead.user_id, "", d / "ob2", sender=sent.append)
    admin_html = (d / "ob2").glob("*.html").__next__().read_text(encoding="utf-8")
    assert "월간 총인건비 (추정)" in lead_html and "월간 총인건비" not in admin_html   # recipient's own permissions
    assert not re.search(r"NX\d{4}", lead_html + admin_html)
    assert run["payload"]["weekly"]["subject"].startswith("[Weekly HR Report] ")


def test_w2_live_once_per_week_retry_and_resend(env, monkeypatch):
    conn, run, lead, d = env
    monkeypatch.setenv("DRY_RUN", "0")
    monkeypatch.setenv("SMTP_USER", "u@mail.test")
    monkeypatch.setenv("SMTP_PASSWORD", "x")
    monkeypatch.setattr(ML, "RETRIES", (0, 0, 0))
    sent = []
    with dbm.transaction(conn):
        assert ML.deliver(conn, run, _t(conn, "hrlead"), "TEST", lead.user_id, "", d / "ob3", sender=sent.append)[0]["status"] == "SENT"
    assert sent[0]["Subject"].startswith("[테스트] [Weekly HR Report]") and len(sent) == 1
    with dbm.transaction(conn):
        assert ML.deliver(conn, run, _t(conn, "hrlead", "ME@mail.test"), "TEST", lead.user_id, "", d / "ob3", sender=sent.append)[0]["status"] == "SKIPPED"
        assert ML.deliver(conn, run, _t(conn, "hrlead"), "LIVE", lead.user_id, "", d / "ob3", sender=sent.append)[0]["status"] == "SENT"   # test ≠ live
        r = ML.deliver(conn, run, _t(conn, "hrlead"), "TEST", lead.user_id, "", d / "ob3", resend="숫자 확인", sender=sent.append)
    assert r[0]["status"] == "SENT" and sent[-1]["Subject"].startswith("[정정] [테스트]") and "숫자 확인" in sent[-1].get_body(("html",)).get_content()

    def boom(m):
        raise smtplib.SMTPServerDisconnected("down")
    with dbm.transaction(conn):
        r = ML.deliver(conn, run, _t(conn, "hrlead", "other@mail.test"), "TEST", lead.user_id, "", d / "ob4", sender=boom)
    assert r[0]["status"] == "FAILED" and r[0]["attempts"] == 3
    rows = conn.execute("SELECT mode, status, to_hash FROM email_deliveries ORDER BY delivery_id").fetchall()
    assert [(x[0], x[1]) for x in rows] == [("TEST", "SENT"), ("LIVE", "SENT"), ("TEST", "SENT"), ("TEST", "FAILED")]
    assert all("@" not in x[2] for x in rows)                                 # only a hash of the address is kept
    with pytest.raises(Exception):
        conn.execute("DELETE FROM email_deliveries")


def test_w3_refusals(env, monkeypatch):
    conn, run, lead, d = env
    monkeypatch.setenv("DRY_RUN", "0")
    monkeypatch.delenv("SMTP_PASSWORD", raising=False)
    with pytest.raises(ML.SendRefused):
        ML.deliver(conn, run, _t(conn, "hrlead"), "TEST", lead.user_id, "", d / "ob5")
    monkeypatch.setenv("SMTP_USER", "u@mail.test")
    monkeypatch.setenv("SMTP_PASSWORD", "x")
    with pytest.raises(ML.SendRefused):
        ML.deliver(conn, run, _t(conn, "hrlead", "team@example.com"), "LIVE", lead.user_id, "", d / "ob5")
    with pytest.raises(ML.SendRefused):
        ML.deliver(conn, run, [], "LIVE", lead.user_id, "", d / "ob5")
    monkeypatch.setattr(ML.readonly, "READONLY", True)                        # public showcase
    with pytest.raises(ML.SendRefused):
        ML.deliver(conn, run, _t(conn, "hrlead"), "TEST", lead.user_id, "", d / "ob5")
