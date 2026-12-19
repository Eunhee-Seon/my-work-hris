"""DB metric engine (SQL over core tables). Independent of the CSV reference engine in build_snapshot.py.

Definitions follow data/metric_definitions.csv: active on d  <=>  hire_date <= d < exit_date (NULL = open),
interval rows valid on d  <=>  valid_from <= d < valid_to. Concurrent assignments never add headcount.
"""
from __future__ import annotations

import calendar
import sqlite3
import statistics
from datetime import date, timedelta

ACTIVE = """SELECT DISTINCT employee_id FROM employment_spells
            WHERE hire_date <= :d AND (exit_date IS NULL OR :d < exit_date)"""


def setting(conn: sqlite3.Connection, key: str) -> str:
    row = conn.execute("SELECT value FROM app_settings WHERE key = ?", (key,)).fetchone()
    if row is None:
        raise KeyError(key)
    return row["value"]


def headcount(conn, d: str) -> int:
    return conn.execute(f"SELECT COUNT(*) FROM ({ACTIVE})", {"d": d}).fetchone()[0]


def by_group(conn, d: str) -> dict[str, int]:
    rows = conn.execute(f"""
        SELECT o.group_code g, COUNT(DISTINCT a.employee_id) c
        FROM assignments a JOIN organizations o ON o.org_id = a.org_id
        WHERE a.assignment_type = 'PRIMARY' AND a.valid_from <= :d AND (a.valid_to IS NULL OR :d < a.valid_to)
          AND a.employee_id IN ({ACTIVE})
        GROUP BY o.group_code""", {"d": d})
    return {r["g"]: r["c"] for r in rows}


def by_country(conn, d: str) -> dict[str, int]:
    rows = conn.execute(f"""
        SELECT w.work_country k, COUNT(DISTINCT w.employee_id) c FROM work_location_history w
        WHERE w.valid_from <= :d AND (w.valid_to IS NULL OR :d < w.valid_to) AND w.employee_id IN ({ACTIVE})
        GROUP BY w.work_country""", {"d": d})
    return {r["k"]: r["c"] for r in rows}


def pay_run_rate_krw(conn, d: str) -> dict[str, int]:
    """Annual base run-rate and target PBB in KRW at d (fx valid at d). Not cash payroll."""
    r = conn.execute(f"""
        SELECT COALESCE(SUM(c.annual_base * fx.rate_to_krw), 0) base,
               COALESCE(SUM(c.annual_pbb_target * fx.rate_to_krw), 0) pbb,
               COUNT(*) n
        FROM compensation_history c
        JOIN fx_rates fx ON fx.currency = c.currency AND fx.valid_from <= :d AND (fx.valid_to IS NULL OR :d < fx.valid_to)
        WHERE c.valid_from <= :d AND (c.valid_to IS NULL OR :d < c.valid_to) AND c.employee_id IN ({ACTIVE})""",
                     {"d": d}).fetchone()
    return {"base": int(round(r["base"])), "pbb": int(round(r["pbb"])), "rows": r["n"]}


def on_leave(conn, d: str) -> int:
    return conn.execute(f"""
        SELECT COUNT(DISTINCT employee_id) FROM leave_records
        WHERE status IN ('APPROVED','RETURNED') AND start_date <= :d
          AND :d < COALESCE(actual_return_date, planned_return_date) AND employee_id IN ({ACTIVE})""",
                        {"d": d}).fetchone()[0]


def stock_holders(conn, d: str) -> int:
    return conn.execute(f"""SELECT COUNT(DISTINCT employee_id) FROM stock_grants
        WHERE grant_status = 'ACTIVE' AND grant_date <= :d AND employee_id IN ({ACTIVE})""", {"d": d}).fetchone()[0]


def snapshot(conn, d: str) -> dict:
    pay = pay_run_rate_krw(conn, d)
    return {"as_of": d, "headcount": headcount(conn, d), "groups": by_group(conn, d), "countries": by_country(conn, d),
            "annual_base_run_rate_krw": pay["base"], "annual_pbb_target_krw": pay["pbb"], "on_leave": on_leave(conn, d)}


def period(conn, start: str, end: str) -> dict:
    prior = (date.fromisoformat(start) - timedelta(days=1)).isoformat()
    opening, closing = headcount(conn, prior), headcount(conn, end)
    hires = conn.execute("SELECT COUNT(*) FROM employment_spells WHERE hire_date BETWEEN ? AND ?", (start, end)).fetchone()[0]
    exits = conn.execute("SELECT COUNT(*) FROM employment_spells WHERE exit_date BETWEEN ? AND ?", (start, end)).fetchone()[0]
    denom = (opening + closing) / 2
    return {**snapshot(conn, end), "start": start, "opening": opening, "hires": hires, "exits": exits,
            "turnover_pct": round(exits / denom * 100, 2) if denom else None,
            "partial": end != f"{end[:8]}{calendar.monthrange(int(end[:4]), int(end[5:7]))[1]:02}"}


def monthly(conn, first_year: int, cutoff: str) -> list[dict]:
    out = []
    for y in range(first_year, int(cutoff[:4]) + 1):
        for m in range(1, 13):
            start = f"{y}-{m:02}-01"
            if start > cutoff:
                break
            end = min(cutoff, f"{y}-{m:02}-{calendar.monthrange(y, m)[1]:02}")
            out.append(period(conn, start, end))
    return out


def recruitment(conn, plan_id: str, cutoff: str) -> dict:
    rows = conn.execute("SELECT status, COUNT(*) c FROM requisitions WHERE plan_id = ? AND approved_date <= ? GROUP BY status",
                        (plan_id, cutoff)).fetchall()
    counts = {r["status"]: r["c"] for r in rows}
    approved = sum(counts.values())
    filled = counts.get("Filled", 0)
    days = [r[0] for r in conn.execute("""
        SELECT julianday(e.event_date) - julianday(r.approved_date)
        FROM requisitions r JOIN candidate_stage_events e
          ON e.candidate_id = r.accepted_candidate_id AND e.stage = 'Accepted'""")]
    return {"plan_id": plan_id, "approved": approved, "status_counts": counts, "filled": filled,
            "fill_rate_pct": filled / approved * 100 if approved else None,
            "median_approval_to_acceptance_days": statistics.median(days) if days else None}


def forecast(conn, plan_id: str, cutoff: str) -> dict:
    horizon = setting(conn, "forecast_end")
    hc = headcount(conn, cutoff)
    ev = conn.execute("""SELECT event_type, SUM(headcount_delta) s FROM planned_events
        WHERE effective_date > ? AND effective_date <= ? AND certainty = 'Confirmed' AND status = 'Scheduled'
        GROUP BY event_type""", (cutoff, horizon)).fetchall()
    ev = {r["event_type"]: r["s"] for r in ev}
    hires, exits = ev.get("Planned hire", 0), -ev.get("Planned exit", 0)
    probs = {s: float(setting(conn, s.lower() + "_probability")) for s in ("Offer", "Interview", "Sourcing")}
    elig = conn.execute(f"""SELECT status, COUNT(*) c FROM requisitions WHERE plan_id = ? AND approved_date <= ?
        AND status IN ({','.join('?' * len(probs))}) AND target_start_date > ? AND target_start_date <= ? GROUP BY status""",
                        (plan_id, cutoff, *probs, cutoff, horizon)).fetchall()
    expected = sum(probs[r["status"]] * r["c"] for r in elig)
    n_elig = sum(r["c"] for r in elig)
    target = conn.execute("SELECT COUNT(*) FROM requisitions WHERE plan_id = ? AND approved_date <= ?",
                          (plan_id, cutoff)).fetchone()[0]
    return {"horizon": horizon, "target_hires": target, "target_headcount_if_all_hires_and_only_known_exits": hc + target - exits,
            "confirmed_hires": hires, "confirmed_exits": exits, "confirmed_headcount": hc + hires - exits,
            "expected_additional_hires": round(expected, 2), "expected_headcount": round(hc + hires - exits + expected, 2),
            "full_plan_headcount": hc + hires - exits + n_elig, "probability_assumptions": probs,
            "is_assumption": True}


def won(v, short=False, sign=False) -> str:
    """Same rules as App.wonText (web/assets/app.js): 5억 5,000만원 / 7,400만원 / 9,000원; short: 5.50억원; None → —, 0 → 0원."""
    if v is None:
        return "—"
    n = round(v); a = abs(n); s = "−" if n < 0 else "+" if sign and n > 0 else ""
    if a < 10_000:
        return f"{s}{a:,}원"
    man = round(a / 10_000)
    if short and man >= 10_000:
        return f"{s}{a / 1e8:,.2f}억원"
    eok, rest = divmod(man, 10_000)
    return f"{s}{eok:,}억{f' {rest:,}만' if rest else ''}원" if eok else f"{s}{rest:,}만원"
