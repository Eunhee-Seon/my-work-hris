"""Early-exit refund estimate for agency / job-board hires (NEXORA_DATA_V2 README rules).

- Elapsed months are CALENDAR months from the hire date; a band [from, to) excludes its upper bound.
- The guarantee window ends at hire + guarantee_months (exclusive): an exit ON that date is outside.
- The estimate is for review only. Only an HR-confirmed refund (recruit_refund_cases.confirmed_refund_krw,
  booked as a recruit_costs REFUND row) reduces net cost. Eligibility (exit type, notice deadline) is HR judgement.
"""
from __future__ import annotations

from datetime import date


def add_months(d: str, n: int) -> str:
    x = date.fromisoformat(d)
    y, m = divmod(x.month - 1 + n, 12)
    y, m = x.year + y, m + 1
    import calendar
    return date(y, m, min(x.day, calendar.monthrange(y, m)[1])).isoformat()


def months_elapsed(hire: str, exit_: str) -> int:
    """Whole calendar months completed between hire and exit (exit day not yet reaching the hire day -> not complete)."""
    a, b = date.fromisoformat(hire), date.fromisoformat(exit_)
    return (b.year - a.year) * 12 + b.month - a.month - (1 if b.day < a.day else 0)


def nominal_rate(bands: list[dict], hire: str, exit_: str, remedy: str, guarantee_months: int | None) -> float:
    """Contract rate (%) that would apply; 0 outside the guarantee or when the remedy is not a cash refund."""
    if not guarantee_months or exit_ >= add_months(hire, guarantee_months):
        return 0.0
    if remedy not in ("REFUND", "FIXED"):
        return 0.0
    m = months_elapsed(hire, exit_)
    for b in bands:
        if b["from_month_inclusive"] <= m < b["to_month_exclusive"]:
            return float(b["refund_pct"])
    return 0.0


def estimate(conn, contract_id: str, hire: str, exit_: str, fee_krw: int) -> dict:
    c = conn.execute("SELECT * FROM channel_contracts WHERE contract_id=?", (contract_id,)).fetchone()
    bands = [dict(r) for r in conn.execute(
        "SELECT from_month_inclusive, to_month_exclusive, refund_pct FROM contract_refund_bands WHERE contract_id=? ORDER BY from_month_inclusive",
        (contract_id,))]
    gm = c["guarantee_months"]
    g_end = add_months(hire, gm) if gm else hire
    rate = nominal_rate(bands, hire, exit_, c["remedy"], gm)
    inside = bool(gm) and exit_ < g_end
    if not inside:
        suggested = "OUTSIDE_GUARANTEE"
    elif c["remedy"] == "REPLACEMENT":
        suggested = "REPLACEMENT_PENDING"
    elif rate > 0:
        suggested = "UNDER_REVIEW"
    else:
        suggested = "NO_REFUND"
    return {"contract_id": contract_id, "remedy": c["remedy"], "guarantee_months": gm, "guarantee_end_exclusive": g_end,
            "months_elapsed": months_elapsed(hire, exit_), "inside_guarantee": inside, "nominal_rate_pct": rate,
            "estimated_refund_krw": round(fee_krw * rate / 100), "suggested_status": suggested, "bands": bands,
            "note": "자동 계산값은 검토용입니다. 실제 환급액은 HR 확정 후에만 순비용에 반영됩니다."}
