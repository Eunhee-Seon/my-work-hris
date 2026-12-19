"""Reference FX for display only ("≈ ₩"). Outbound request carries only the currency pair (no HR data).
Never used for pay/budget math: salary rounds keep their own fixed rate. Not written to the DB (Vercel FS is read-only).
Falls back to the stored fx_rates row when disabled (HRIS_FX_LIVE=0) or the source is unreachable."""
import json
import os
import time
import urllib.request

URL = os.environ.get("HRIS_FX_URL", "https://api.frankfurter.dev/v1/latest?base=USD&symbols=KRW")
TTL = 3600
_cache: dict = {}


def _fetch() -> dict:
    with urllib.request.urlopen(urllib.request.Request(URL, headers={"User-Agent": "hris-fx"}), timeout=3) as r:
        d = json.load(r)
    rate = float(d["rates"]["KRW"])
    if not 100 < rate < 10000:
        raise ValueError("rate out of range")
    return {"rates": {"USD": rate, "KRW": 1.0}, "as_of": d.get("date"), "source": "ECB 기준환율 (영업일 1회 고시)", "live": True}


def _stored(conn) -> dict:
    r = conn.execute("SELECT rate_to_krw, valid_from, data_source FROM fx_rates WHERE currency='USD' ORDER BY valid_from DESC LIMIT 1").fetchone()
    return {"rates": {"USD": r[0], "KRW": 1.0} if r else {"KRW": 1.0}, "as_of": r and r[1], "source": "시스템 고정 환율 (" + (r[2] if r else "없음") + ")", "live": False}


def reference(conn) -> dict:
    if os.environ.get("HRIS_FX_LIVE", "1") == "0":
        return {**_stored(conn), "note": "실시간 조회 꺼짐"}
    now = time.time()
    if _cache.get("at", 0) + TTL > now:
        return _cache["v"]
    try:
        v = _fetch()
        _cache.update(at=now, v=v)
        return v
    except Exception:  # network/format error -> stored rate; retry after 5 minutes
        v = {**_stored(conn), "note": "실시간 조회 실패 — 시스템 환율 표시"}
        _cache.update(at=now - TTL + 300, v=v)
        return v
