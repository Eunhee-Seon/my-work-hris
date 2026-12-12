"""Compensation helpers: stock vesting from schedule + transaction ledger, OT cap check. Share counts are not money."""
from __future__ import annotations

import calendar
from datetime import date


def months_between(a: str, b: str) -> int:
    x, y = date.fromisoformat(a), date.fromisoformat(b)
    return (y.year - x.year) * 12 + y.month - x.month - (y.day < x.day)


def vesting(conn, grant_id: str, d: str) -> dict:
    """Monthly vesting after cliff, stops at employment end (exit effective date). Matches seed vested_shares_at_cutoff."""
    g = conn.execute("SELECT * FROM stock_grants WHERE grant_id=?", (grant_id,)).fetchone()
    sp = conn.execute("""SELECT exit_date FROM employment_spells WHERE employee_id=? AND hire_date <= ?
                         ORDER BY hire_date DESC LIMIT 1""", (g["employee_id"], g["grant_date"])).fetchone()
    end = d
    if sp and sp["exit_date"] and sp["exit_date"] < end:
        end = sp["exit_date"]
    m = max(0, months_between(g["grant_date"], end)) if end >= g["grant_date"] else 0
    vested = 0 if m < g["cliff_months"] else min(g["shares_granted"], g["shares_granted"] * m // g["vesting_months"])
    led = {r["type"]: r["s"] for r in conn.execute(
        "SELECT type, SUM(shares) s FROM stock_transactions WHERE grant_id=? AND transaction_date <= ? GROUP BY type", (grant_id, d))}
    exercised, cancelled, adjusted = led.get("EXERCISE", 0), led.get("CANCEL", 0), led.get("ADJUST", 0)
    return {"as_of": d, "months_elapsed": m, "vested_shares": vested, "exercised_shares": exercised,
            "cancelled_shares": cancelled, "adjusted_shares": adjusted,
            "outstanding_shares": g["shares_granted"] + adjusted - exercised - cancelled,
            "vested_unexercised_shares": vested - exercised,
            "unit": "shares (not a valuation)"}


def monthly_ot_cap(conn, month: str) -> float:
    """Fixed OT included in base pay: weekly hours x weeks in month (scheduled weekdays / 5)."""
    per_week = float(conn.execute("SELECT value FROM app_settings WHERE key='base_includes_fixed_ot_hours_per_week'").fetchone()[0])
    y, m = int(month[:4]), int(month[5:7])
    weekdays = sum(1 for day in range(1, calendar.monthrange(y, m)[1] + 1) if date(y, m, day).weekday() < 5)
    return per_week * weekdays / 5
