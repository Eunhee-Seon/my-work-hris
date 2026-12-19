"""인원·인건비 시나리오 (Phase 7, ANALYTICS_REPORT_DESIGN.md §5). Arithmetic only; no probabilities, no causal claims.

Monthly rates come from complete months (hires ÷ opening HC, exits ÷ opening HC):
  기준 = mean of the last 12 months;  낙관 = hire-rate P75 + exit-rate P25 of the last 24;  보수 = hire P25 + exit P75.
Path: HC(t) = HC(t−1) × (1 + hire rate − exit rate), from the as_of headcount. Confirmed schedule (registered future spells and
Confirmed planned events) is shown next to it as a reference, not added (the rates already contain hiring and exits).
Cost (analytics.comp only) = HC(t) × current average (base + target PBB) ÷ 12 × (1 + raise%). The raise has no default: without it the
cost is at today's pay and says so. Budget comparison only when budget data exists (none in the demo).
"""
from __future__ import annotations

import statistics

from . import forecast as FC
from . import laborcost as LC
from . import metrics as M
from .refunds import add_months

NAMES = {"base": "기준", "optimistic": "낙관", "conservative": "보수"}


def _q(xs, p):
    return statistics.quantiles(xs, n=4, method="inclusive")[{25: 0, 75: 2}[p]] if len(xs) >= 2 else (xs[0] if xs else 0.0)


def rates(complete: list[dict]) -> dict:
    hr = [m["hires"] / m["opening"] for m in complete if m["opening"]]
    xr = [m["exits"] / m["opening"] for m in complete if m["opening"]]
    h12, x12, h24, x24 = hr[-12:], xr[-12:], hr[-24:], xr[-24:]
    pct = lambda v: round(v * 100, 3)  # noqa: E731
    return {
        "base": {"hire": pct(statistics.mean(h12)), "exit": pct(statistics.mean(x12)), "basis": f"최근 {len(h12)}개 완결 월 평균"},
        "optimistic": {"hire": pct(_q(h24, 75)), "exit": pct(_q(x24, 25)), "basis": f"최근 {len(h24)}개월 입사율 75분위 · 퇴사율 25분위"},
        "conservative": {"hire": pct(_q(h24, 25)), "exit": pct(_q(x24, 75)), "basis": f"최근 {len(h24)}개월 입사율 25분위 · 퇴사율 75분위"},
    }


def build(conn, as_of: str, with_comp: bool, horizon: int = 12, raise_pct: float | None = None) -> dict:
    if horizon not in (3, 6, 12):
        raise ValueError("horizon은 3, 6, 12 중 하나입니다")
    complete, _ = FC.history(conn, as_of)
    R = rates(complete)
    hc0 = M.headcount(conn, as_of)
    months = [add_months(as_of, i)[:7] for i in range(1, horizon + 1)]
    out = {"as_of": as_of, "horizon": horizon, "headcount": hc0, "months": months, "rates": R, "names": NAMES,
           "raise_pct": raise_pct, "raise_note": None if raise_pct is not None else "인상률 가정 입력 필요 — 입력 전에는 현재 보상 수준으로 계산",
           "budget": None, "budget_note": "인건비 예산 데이터 없음 — 예산 초과 여부는 표시하지 않음"}
    conf = []
    for m in months:
        c = FC.confirmed(conn, as_of, add_months(as_of, months.index(m) + 1))
        conf.append(hc0 + c["hires"] - c["exits"])
    out["confirmed_hc"] = conf
    per = None
    if with_comp:
        P = LC.people(conn, as_of)
        per = sum(p["annual_krw"] for p in P.values()) / len(P) / 12 if P else None
        out["current_monthly_krw"] = round(sum(p["annual_krw"] for p in P.values()) / 12)
        out["avg_monthly_per_head_krw"] = round(per) if per else None
    S = {}
    for k, r in R.items():
        hc, path = float(hc0), []
        for _ in months:
            hc *= 1 + (r["hire"] - r["exit"]) / 100
            path.append(round(hc, 1))
        s = {"name": NAMES[k], "hc": path, **r}
        if per is not None:
            f = 1 + (raise_pct or 0) / 100
            s["monthly_krw"] = [round(h * per * f) for h in path]
            s["cumulative_krw"] = round(sum(s["monthly_krw"]))
        S[k] = s
    out["scenarios"] = S
    out["notes"] = ["월별 입사율·퇴사율 = 그 달 입사(퇴사) ÷ 월초 인원. 완결 월만 사용",
                    "기준 = 최근 12개월 평균, 낙관·보수 = 최근 24개월 분포의 25·75분위 조합 (임의 계수 없음)",
                    "확정 일정(등록된 미래 입·퇴사 + 확정 예정 이벤트)은 참고선이며 시나리오에 더하지 않음",
                    "인건비 = 시나리오 인원 × 현재 1인당 평균(기본연봉 + 목표 PBB) ÷ 12 × (1 + 인상률). 추정치이며 실지급 아님",
                    "확률·인과를 주장하지 않음. 100% 합성 데이터"]
    return out


def facts(conn, as_of: str, with_comp: bool) -> dict:
    """Aggregates for the AI brief: rates and 12-month end points only (no people, no ids)."""
    b = build(conn, as_of, with_comp, 12)
    return {k: {"monthly_hire_rate_pct": s["hire"], "monthly_exit_rate_pct": s["exit"], "hc_in_12m": s["hc"][-1],
                **({"monthly_cost_in_12m_krw_at_current_pay": s["monthly_krw"][-1]} if "monthly_krw" in s else {})} for k, s in b["scenarios"].items()}
