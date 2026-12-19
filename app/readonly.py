"""Read-only showcase mode (HRIS_READONLY=1), e.g. a Vercel deployment shown to third parties.

- The DB is a committed synthetic snapshot (deploy/hris_demo.db) copied to /tmp at cold start; nothing is a system of record.
- Every mutating request except login/logout is refused (middleware in main.py), so viewers cannot change what others see.
- Sessions are stateless signed cookies: serverless instances do not share a filesystem, so DB-stored sessions would not survive.
- Login accepts only the password in env HRIS_DEMO_PASSWORD (never the committed demo default). If it is unset, nobody can log in.
Local mode (variable unset) behaves exactly as before.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import shutil
import time
from pathlib import Path

# On Vercel (VERCEL=1, set by the platform) the filesystem is read-only, so the app is always read-only there.
READONLY = os.environ.get("HRIS_READONLY") == "1" or os.environ.get("VERCEL") == "1"
# Open view (HRIS_OPEN_VIEW=1, read-only only): no login wall. Visitors see the app as HRIS_VIEW_AS (default hradmin);
# the login page can still switch to another demo account (any password) to show role differences. Writes stay blocked.
OPEN = READONLY and (os.environ.get("HRIS_OPEN_VIEW") == "1"
                     or (os.environ.get("VERCEL") == "1" and not os.environ.get("HRIS_DEMO_PASSWORD")))   # Vercel default: open view
VIEW_AS = os.environ.get("HRIS_VIEW_AS", "hradmin")
BUNDLE = Path(__file__).resolve().parents[1] / "deploy" / "hris_demo.db"
RUNTIME = Path(os.environ.get("TMPDIR", "/tmp")) / "hris_demo.db"
# compute-only POSTs (write nothing here): calibration pay preview, certificate preview (JSON + PDF), AI brief (read-only: the
# call is logged to the server log, not the DB, and capped per instance — see services/insight.py)
ALLOWED_WRITES = ("/api/auth/login", "/api/auth/logout", "/api/performance/calibration/pay-preview",
                  "/api/certificates/preview", "/api/certificates/preview/pdf", "/api/analytics/insights/ai", "/api/analytics/outlook/ai")
MESSAGE = "조회 전용 데모입니다. 저장·변경 기능은 로컬 환경에서만 동작합니다."


def db_path() -> Path:
    if not RUNTIME.exists():
        RUNTIME.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(BUNDLE, RUNTIME)
    return RUNTIME


def _password() -> str | None:
    return os.environ.get("HRIS_DEMO_PASSWORD") or None


def _secret() -> bytes:
    s = os.environ.get("HRIS_SESSION_SECRET") or ("nexora-ro-session:" + (_password() or ""))
    return hashlib.sha256(s.encode()).digest()


def check_password(password: str) -> bool:
    if OPEN:
        return True
    pw = _password()
    return bool(pw) and hmac.compare_digest(password.encode(), pw.encode())


def make_token(user_id: str, hours: int) -> str:
    body = f"{user_id}|{int(time.time()) + hours * 3600}"
    sig = hmac.new(_secret(), body.encode(), hashlib.sha256).hexdigest()
    return "ro." + base64.urlsafe_b64encode(body.encode()).decode().rstrip("=") + "." + sig


def read_token(token: str) -> str | None:
    try:
        _, b, sig = token.split(".")
        body = base64.urlsafe_b64decode((b + "=" * (-len(b) % 4)).encode()).decode()
        if not hmac.compare_digest(sig, hmac.new(_secret(), body.encode(), hashlib.sha256).hexdigest()):
            return None
        uid, exp = body.split("|")
        return uid if int(exp) > time.time() else None
    except Exception:
        return None
