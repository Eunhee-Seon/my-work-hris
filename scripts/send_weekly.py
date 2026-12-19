"""Send the Weekly HR Report (every Monday 09:00 KST by a scheduler, or by hand).

    python scripts/send_weekly.py --test-to ADDRESS [--as hrlead]     # TEST: one address, rendered with that login's permissions
    python scripts/send_weekly.py --live                              # LIVE: active email_recipients that have an address
    add --run RUN_ID to reuse a frozen run (default: freeze a new one), --resend "이유" to send the same week again ([정정])

Preview unless DRY_RUN=0 (outbox: var/outbox/). Secrets only in env: SMTP_USER, SMTP_PASSWORD (values are never printed).
The address given to --test-to is not stored (only its hash) and does not belong in the repository.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import db  # noqa: E402
from app.services import execdash as XD, mailer as ML, report_email as RE  # noqa: E402
from app.services.audit import audit  # noqa: E402

LINK = os.environ.get("HRIS_LINK_BASE", "https://my-work-hris.vercel.app/")


def principal(conn, login: str):
    row = conn.execute("SELECT user_id FROM users WHERE login = ? AND is_active = 1", (login,)).fetchone()
    if not row:
        raise SystemExit(f"사용자 없음: {login}")
    return RE._viewer(conn, {"user_id": row["user_id"]})


def main() -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--test-to")
    g.add_argument("--live", action="store_true")
    ap.add_argument("--as", dest="as_login", default="hrlead")
    ap.add_argument("--run")
    ap.add_argument("--resend")
    a = ap.parse_args()

    lock = ROOT / "var" / "send_weekly.lock"
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        print("다른 발송이 실행 중입니다 (var/send_weekly.lock)")
        return 2
    try:
        conn = db.connect()
        db.migrate(conn)
        maker = principal(conn, "hrlead")                         # the report is frozen with the HR lead's (full) view
        if a.run:
            run = XD.get_run(conn, a.run)
            if not run or not run["payload"].get("weekly"):
                raise SystemExit("주간 보고가 들어 있는 보고서 run이 아닙니다")
        else:
            with db.transaction(conn):
                run = XD.create_run(conn, maker, with_ai=bool(os.environ.get("GEMINI_API_KEY")))
                audit(conn, maker.user_id, "REPORT_RUN", "report_runs", run["run_id"], after={"as_of": run["as_of"], "by": "send_weekly"})
        if a.test_to:
            v = principal(conn, a.as_login)
            mode, targets = "TEST", [{"address": a.test_to, "rec": {"user_id": v.user_id}, "recipient_id": None, "view_as": a.as_login}]
        else:
            mode, targets = "LIVE", [{"address": r["email"], "rec": r, "recipient_id": r["recipient_id"], "view_as": r.get("user_id") or "address-only"}
                                     for r in RE.recipients(conn) if r["active"] and r.get("email")]
        ai = (run["payload"]["weekly"].get("ai") or {})
        print(f"[주간 보고] run {run['run_id']} · {run['payload']['weekly']['subject']}")
        print(f"   모드 {mode} · {'실제 발송' if ML.live() else '미리보기만 (DRY_RUN=0 일 때만 발송)'} · 받는 곳 {len(targets)} · AI {ai.get('source', '-')}")
        try:
            with db.transaction(conn):
                res = ML.deliver(conn, run, targets, mode, maker.user_id, LINK, ROOT / "var" / "outbox", a.resend)
                audit(conn, maker.user_id, "REPORT_EMAIL", "report_runs", run["run_id"], after={"mode": mode, "live": ML.live(), "results": res})
        except ML.SendRefused as e:
            print(f"   멈춤: {e}")
            ML.notify_failure(f"단계: 발송 전 점검 · {e}")
            return 1
        for r in res:
            print("   " + json.dumps(r, ensure_ascii=False))
        failed = [r for r in res if r["status"] == "FAILED"]
        if failed:
            ML.notify_failure(f"단계: SMTP 발송 · 실패 {len(failed)}곳 · {failed[0]['error']}")
        return 1 if failed else 0
    finally:
        os.close(fd)
        lock.unlink(missing_ok=True)


if __name__ == "__main__":
    raise SystemExit(main())
