"""Real sending of the Weekly HR Report (W8 class method: Gmail SMTP + STARTTLS, preview by default).

- Secrets only in env: SMTP_USER, SMTP_PASSWORD (Gmail app password); optional SMTP_HOST/SMTP_PORT, HRIS_NOTIFY_TO. Never printed.
- Preview by default: unless DRY_RUN is exactly "0", messages are written to the outbox (.eml/.html) and nothing is sent.
- Refused on the read-only showcase (HRIS_READONLY=1 or VERCEL=1). Example domains are refused for real sends.
- One SENT per (week, mode, address) — email_deliveries' unique index; a resend needs a reason and gets a [정정] prefix.
- Each recipient's body is rendered with that recipient's permissions (report_email.render). SMTP errors are retried, then logged FAILED.
"""
from __future__ import annotations

import hashlib
import html
import os
import smtplib
import ssl
import time
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from pathlib import Path

from .. import readonly
from ..db import now_utc
from . import report_email as RE

BLOCK = ("example.com", "example.org", "example.net", "example.invalid")
RETRIES = (0, 5, 20)                # seconds before each attempt


class SendRefused(RuntimeError):
    pass


def _hash(addr: str) -> str:
    return hashlib.sha256(addr.strip().lower().encode()).hexdigest()


def live() -> bool:
    return os.environ.get("DRY_RUN") == "0"


def check_ready(targets: list[dict]) -> None:
    if readonly.READONLY:
        raise SendRefused("공개 데모(읽기 전용)에서는 메일을 보내지 않습니다")
    if not targets:
        raise SendRefused("받는 사람이 없습니다")
    if live():
        if not (os.environ.get("SMTP_USER") and os.environ.get("SMTP_PASSWORD")):
            raise SendRefused("SMTP_USER / SMTP_PASSWORD 환경 변수가 없습니다")
        bad = [t for t in targets if t["address"].rsplit("@", 1)[-1].lower() in BLOCK]
        if bad:
            raise SendRefused(f"예시 주소에는 보내지 않습니다 ({len(bad)}곳)")


def _message(subject: str, body_html: str, to: str) -> EmailMessage:
    m = EmailMessage()
    m["Subject"] = subject
    m["From"] = formataddr(("NEXORA HRIS 주간 보고", os.environ.get("SMTP_USER", "preview@localhost")))
    m["To"] = to
    m["Message-ID"] = make_msgid(domain="nexora-hris.local")
    m.set_content("HTML 메일입니다. HTML을 볼 수 있는 메일 앱에서 열어 주세요. 숫자는 합성 데이터입니다.")
    m.add_alternative(body_html, subtype="html")
    return m


def _smtp_send(m: EmailMessage) -> None:
    host, port = os.environ.get("SMTP_HOST", "smtp.gmail.com"), int(os.environ.get("SMTP_PORT", "587"))
    with smtplib.SMTP(host, port, timeout=30) as s:
        s.starttls(context=ssl.create_default_context())
        s.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
        s.send_message(m)


def deliver(conn, run: dict, targets: list[dict], mode: str, actor: str, link_base: str, outbox: Path,
            resend: str | None = None, sender=_smtp_send) -> list[dict]:
    """targets: [{address, rec (for render), recipient_id|None, view_as}]. Returns one result per target (address never included)."""
    check_ready(targets)
    wk = run["payload"]["weekly"]
    week = wk["week"]["start"]
    subject = ("[정정] " if resend else "") + ("[테스트] " if mode == "TEST" else "") + wk["subject"]
    outbox.mkdir(parents=True, exist_ok=True)
    out = []
    for i, t in enumerate(targets, 1):
        h = _hash(t["address"])
        if not resend and conn.execute("SELECT 1 FROM email_deliveries WHERE week_start=? AND mode=? AND to_hash=? AND status='SENT' AND resend_reason IS NULL",
                                       (week, mode, h)).fetchone():
            out.append({"n": i, "status": "SKIPPED", "note": "이번 주 이미 보냄 — 다시는 사유를 적어 재발송"})
            continue
        body = RE.render(conn, run, t["rec"], link_base)
        if resend and "<body" in body:                               # reason as the first line of the body
            at = body.index(">", body.index("<body")) + 1
            note = html.escape(resend)
            body = body[:at] + f"<div style='padding:10px 16px;background:#FFF4D6;font-size:13px'>[정정] 다시 보내는 이유: {note}</div>" + body[at:]
        m = _message(subject, body, t["address"])
        name = f"{week}_{mode}_{i}"
        (outbox / f"{name}.eml").write_bytes(bytes(m))
        (outbox / f"{name}.html").write_text(body, encoding="utf-8")
        if not live():
            out.append({"n": i, "status": "PREVIEW", "file": str(outbox / f"{name}.eml")})
            continue
        err, tries = None, 0
        for wait in RETRIES:
            time.sleep(wait)
            tries += 1
            try:
                sender(m)
                err = None
                break
            except (smtplib.SMTPException, OSError) as e:          # the message text never contains the password
                err = f"{type(e).__name__}: {str(e)[:200]}"
                if isinstance(e, smtplib.SMTPAuthenticationError):
                    break                                          # wrong credentials: retrying will not help
        status = "FAILED" if err else "SENT"
        conn.execute("""INSERT INTO email_deliveries(run_id, week_start, mode, recipient_id, to_hash, view_as, status, attempts, error, message_id, resend_reason, sent_by, sent_at)
                        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                     (run["run_id"], week, mode, t.get("recipient_id"), h, t.get("view_as"), status, tries, err, m["Message-ID"], resend, actor, now_utc()))
        out.append({"n": i, "status": status, "attempts": tries, "error": err})
    return out


def notify_failure(what: str) -> None:
    """A short stop notice (no numbers) to HRIS_NOTIFY_TO, only in live mode."""
    to = os.environ.get("HRIS_NOTIFY_TO")
    if not (to and live() and os.environ.get("SMTP_USER")):
        return
    m = EmailMessage()
    m["Subject"], m["From"], m["To"] = "[HRIS 주간 보고] 발송 멈춤", os.environ["SMTP_USER"], to
    m.set_content(f"주간 보고 발송이 멈췄습니다.\n{what}\n숫자와 첨부는 넣지 않았습니다.")
    try:
        _smtp_send(m)
    except (smtplib.SMTPException, OSError):
        pass
