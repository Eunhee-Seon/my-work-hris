"""Workforce forecast (People Analytics 전망 확장). Plain arithmetic over existing monthly hires/exits; no ML.

Three layers are kept apart and labelled:
  1. 확정   = current HC + recorded future spells + Confirmed/Scheduled planned events up to the horizon.
  2. 데이터 = current HC + horizon × average monthly net change (hires − exits) of the last 3/6/12 complete months.
             Backtest: rolling origins over the complete-month history, MAE in people.
  3. 가정   = 확정 + fill% × open TOs due by the horizon − exits from a monthly exit rate beyond the already-known exits.
             Labour cost (comp permission only) = HC × current average base run-rate × (1 + raise%).
Defaults for the assumptions come from recent data and are shown as such; the user may override them.
"""
from __future__ import annotations

import statistics
from datetime import date, timedelta

from . import metrics as M
from .refunds import add_months

HORIZONS = (3, 6, 12)
WINDOWS = (3, 6, 12)
OPEN_TO = ("Sourcing", "Interview", "Offer")      # Accepted already has a Confirmed planned hire


def _avg(xs):
    return sum(xs) / len(xs) if xs else None


def history(conn, as_of: str) -> tuple[list[dict], list[dict]]:
    ms = M.monthly(conn, 2022, as_of)
    return [m for m in ms if not m["partial"]], ms


def backtest(complete: list[dict]) -> list[dict]:
    hc = [m["headcount"] for m in complete]
    net = [m["hires"] - m["exits"] for m in complete]
    out = []
    for H in HORIZONS:
        for w in (0, *WINDOWS):                          # 0 = 변화 없음 (naive reference)
            errs = []
            for t in range(max(w - 1, 0), len(hc) - H):
                slope = _avg(net[t - w + 1:t + 1]) if w else 0.0
                errs.append(abs(hc[t] + H * slope - hc[t + H]))
            out.append({"horizon": H, "window": w, "method": f"최근 {w}개월 평균" if w else "변화 없음 (기준선)",
                        "n_origins": len(errs), "mae": round(_avg(errs), 2) if errs else None})
    for H in HORIZONS:
        rows = [r for r in out if r["horizon"] == H and r["window"] and r["mae"] is not None]
        if rows:
            min(rows, key=lambda r: r["mae"])["best"] = True
    return out


def defaults(conn, as_of: str, complete: list[dict], with_comp: bool) -> dict:
    y1 = add_months(as_of, -12)
    tos = conn.execute("SELECT status FROM requisitions WHERE target_start_date > ? AND target_start_date <= ?", (y1, as_of)).fetchall()
    filled = sum(r["status"] == "Filled" for r in tos)
    last12 = [m["turnover_pct"] for m in complete[-12:] if m["turnover_pct"] is not None]
    d = {"fill_pct": {"value": round(filled / len(tos) * 100, 1) if tos else None, "n": len(tos),
                      "basis": f"목표 입사일이 최근 12개월({y1} 초과 ~ {as_of})인 TO 중 충원 완료 비율"},
         "exit_pct": {"value": round(_avg(last12), 2) if last12 else None, "n": len(last12),
                      "basis": "최근 12개 완결 월 월간 퇴사율 평균 (퇴사 / 평균 HC)"}}
    if with_comp:
        from .perfcomp import comp_history
        pcts = [h["pct"] for e in conn.execute("SELECT DISTINCT employee_id FROM compensation_history")
                for h in comp_history(conn, e[0]) if h["kind"] == "CHANGE" and h["delta"] and h["pct"] is not None and y1 < h["valid_from"] <= as_of]
        d["raise_pct"] = {"value": round(statistics.median(pcts), 2) if pcts else None, "n": len(pcts),
                          "basis": "최근 12개월 승인된 기본연봉 변경 인상률 중앙값 (동일 통화)"}
    return d


def confirmed(conn, as_of: str, horizon_date: str) -> dict:
    q = lambda sql: conn.execute(sql, (as_of, horizon_date)).fetchone()[0] or 0
    fut_h = q("SELECT COUNT(*) FROM employment_spells WHERE hire_date > ? AND hire_date <= ?")
    fut_x = q("SELECT COUNT(*) FROM employment_spells WHERE exit_date > ? AND exit_date <= ?")
    ph = q("""SELECT SUM(headcount_delta) FROM planned_events WHERE event_type='Planned hire' AND certainty='Confirmed' AND status='Scheduled'
              AND effective_date > ? AND effective_date <= ?""")
    px = -q("""SELECT SUM(headcount_delta) FROM planned_events WHERE event_type='Planned exit' AND certainty='Confirmed' AND status='Scheduled'
               AND effective_date > ? AND effective_date <= ?""")
    open_to = conn.execute(f"SELECT COUNT(*) FROM requisitions WHERE status IN ({','.join('?' * len(OPEN_TO))}) AND target_start_date <= ?",
                           (*OPEN_TO, horizon_date)).fetchone()[0]
    return {"hires": fut_h + ph, "exits": fut_x + px, "open_to": open_to}


def build(conn, as_of: str, with_comp: bool, fill_pct=None, exit_pct=None, raise_pct=None) -> dict:
    complete, allm = history(conn, as_of)
    hc0 = M.headcount(conn, as_of)
    net = [m["hires"] - m["exits"] for m in complete]
    dflt = defaults(conn, as_of, complete, with_comp)
    used = {"fill_pct": fill_pct if fill_pct is not None else dflt["fill_pct"]["value"],
            "exit_pct": exit_pct if exit_pct is not None else dflt["exit_pct"]["value"]}
    if with_comp:
        used["raise_pct"] = raise_pct if raise_pct is not None else dflt["raise_pct"]["value"]
    pay = M.pay_run_rate_krw(conn, as_of) if with_comp else None
    avg_base = pay["base"] / hc0 if pay and hc0 else None
    rows = []
    for H in HORIZONS:
        hd = add_months(as_of, H)
        c = confirmed(conn, as_of, hd)
        conf = hc0 + c["hires"] - c["exits"]
        data = {w: round(hc0 + H * _avg(net[-w:]), 1) if len(net) >= w else None for w in WINDOWS}
        fill = (used["fill_pct"] or 0) / 100 * c["open_to"]
        rate_exits = (used["exit_pct"] or 0) / 100 * hc0 * H
        extra_exits = max(0.0, rate_exits - c["exits"])
        scen = conf + fill - extra_exits
        r = {"horizon": H, "date": hd, "confirmed_hc": conf, "confirmed_hires": c["hires"], "confirmed_exits": c["exits"],
             "data_hc": data, "open_to": c["open_to"], "scenario_fill": round(fill, 1), "scenario_rate_exits": round(rate_exits, 1),
             "scenario_extra_exits": round(extra_exits, 1), "scenario_hc": round(scen, 1)}
        if avg_base is not None:
            r["scenario_base_krw"] = round(scen * avg_base * (1 + (used["raise_pct"] or 0) / 100))
        rows.append(r)
    return {"as_of": as_of, "headcount": hc0, "complete_months": len(complete),
            "history": [{"month": m["start"][:7], "headcount": m["headcount"], "hires": m["hires"], "exits": m["exits"], "partial": m["partial"]} for m in allm],
            "recent_net": {w: round(_avg(net[-w:]), 2) if len(net) >= w else None for w in WINDOWS},
            "rows": rows, "backtest": backtest(complete), "defaults": dflt, "assumptions_used": used,
            "base_run_rate_krw": pay["base"] if pay else None, "avg_base_krw": round(avg_base) if avg_base else None,
            "notes": ["확정 = 등록된 미래 입·퇴사 + Confirmed 예정 이벤트. 미확정 TO·미래 퇴사는 포함하지 않음",
                      "데이터 기반 = 최근 N개월 월평균 순증(입사−퇴사)을 그대로 연장. 확정 일정은 반영하지 않는 추세선",
                      "사용자 가정 = 확정 + 충원율 × 기한 내 미충원 TO − 퇴사율로 계산한 퇴사 중 이미 확정된 퇴사를 넘는 부분",
                      "인건비 = 가정 HC × 현재 평균 기본연봉 run-rate × (1 + 인상률), 인상률을 전원에 한 번 적용. 실지급 인건비 아님",
                      "MAE = 과거 각 시점에서 같은 방법으로 예측했을 때 실제 월말 HC와의 평균 절대 오차(명). 미래 정확도를 보장하지 않음",
                      "인과·유의성 주장 없음. 100% 합성 데이터"]}
