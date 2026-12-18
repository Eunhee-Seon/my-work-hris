"""Yearly pay tracking (보상 관리 > 연도별 추적): per year, the plan HR set in salary rounds (position base rates, grade add-ons in %p,
extra pool, budget) next to what actually happened (approved base changes) and the labour-cost run-rate change.

Labour cost = annual base + target PBB run-rate in KRW (fx_rates valid on the date). Not cash payroll.
Bridge (arithmetic split, not causes): cost on Jan 1 -> + base change of stayers -> + target PBB change of stayers
-> + cost of people who joined -> - cost of people who left -> fx/other residual -> cost on Dec 31 (or as_of for the current year).
Grade-level actuals use explicitly linked changes only (comp_change_details.review_id); never adjacent-year matching.
Groups under K people show n only.
"""
from __future__ import annotations

import json
import statistics

from ..auth import Principal
from . import metrics as M
from . import perfcomp as PC

K = 5


def _fx(conn, d: str) -> dict[str, float]:
    return dict(conn.execute("SELECT currency, rate_to_krw FROM fx_rates WHERE valid_from <= ? AND (valid_to IS NULL OR ? < valid_to)", (d, d)).fetchall())


def _cost_at(conn, d: str) -> dict[str, tuple[float, float]]:
    """employee_id -> (base_krw, pbb_krw) for people employed on d."""
    fx = _fx(conn, d)
    out = {}
    for r in conn.execute(f"""SELECT employee_id, currency, annual_base, annual_pbb_target FROM compensation_history
                              WHERE valid_from <= :d AND (valid_to IS NULL OR :d < valid_to) AND employee_id IN ({M.ACTIVE})""", {"d": d}):
        f = fx.get(r["currency"])
        if f:
            out[r["employee_id"]] = (r["annual_base"] * f, (r["annual_pbb_target"] or 0) * f)
    return out


def _pct(a, b):
    return round((b - a) / a * 100, 2) if a else None


def _stats(ps: list[float]) -> dict:
    n = len(ps)
    if n < K:
        return {"n": n, "avg_pct": None, "median_pct": None, "suppressed": n > 0}
    return {"n": n, "avg_pct": round(statistics.mean(ps), 2), "median_pct": round(statistics.median(ps), 2), "suppressed": False}


def _bridge(conn, start: str, end: str) -> dict:
    a, b = _cost_at(conn, start), _cost_at(conn, end)
    stay = a.keys() & b.keys()
    joined, left = b.keys() - a.keys(), a.keys() - b.keys()
    c0 = sum(x + y for x, y in a.values())
    c1 = sum(x + y for x, y in b.values())
    base_d = sum(b[e][0] - a[e][0] for e in stay)
    pbb_d = sum(b[e][1] - a[e][1] for e in stay)
    hires = sum(sum(b[e]) for e in joined)
    exits = sum(sum(a[e]) for e in left)
    return {"start_krw": round(c0), "end_krw": round(c1), "change_krw": round(c1 - c0), "change_pct": _pct(c0, c1),
            "n_start": len(a), "n_end": len(b), "n_stay": len(stay), "n_joined": len(joined), "n_left": len(left),
            "stay_base_krw": round(base_d), "stay_pbb_krw": round(pbb_d), "joined_krw": round(hires), "left_krw": round(exits),
            "other_krw": round((c1 - c0) - (base_d + pbb_d + hires - exits)),
            "stay_base_pct": _pct(sum(a[e][0] for e in stay), sum(b[e][0] for e in stay))}


def _plans(conn, year: int) -> list[dict]:
    sysp = Principal("comptrack", "", "", None, [("COMP_HR", "ALL")])
    out = []
    for r in conn.execute("SELECT * FROM salary_rounds WHERE year=? AND status != 'CANCELLED' ORDER BY effective_date", (year,)):
        plan = json.loads(r["plan_json"]) if r["plan_json"] else {}
        sim = PC.round_view(conn, sysp, r["round_id"])["simulation"]
        t = sim["total_krw"] or {}
        out.append({"round_id": r["round_id"], "name": r["name"], "status": r["status"], "effective_date": r["effective_date"],
                    "position": plan.get("position") or {}, "grade_bonus": plan.get("grade_bonus") or {},
                    "extra_pool_krw": r["extra_pool_krw"], "budget_krw": r["budget_krw"],
                    "base_increase_pct": t.get("increase_pct"), "increase_krw": t.get("increase_krw"),
                    "comp_before_krw": t.get("comp_before_krw"), "comp_after_krw": t.get("comp_after_krw"),
                    "comp_change_pct": _pct(t["comp_before_krw"], t["comp_after_krw"]) if t.get("comp_before_krw") else None,
                    "avg_pct": sim["avg_pct"], "n_raised": sim["n_raised"],
                    "by_grade": [{"grade": g["grade"], "currency": g["currency"], "headcount": g["headcount"], "increase_pct": g["increase_pct"]} for g in sim["by_grade"]],
                    "total_note": sim["total_note"]})
    return out


def build(conn, as_of: str) -> dict:
    hist = {e[0]: PC.comp_history(conn, e[0]) for e in conn.execute("SELECT DISTINCT employee_id FROM compensation_history")}
    changes = [h for hs in hist.values() for h in hs if h["kind"] == "CHANGE" and h["pct"] is not None and h["delta"]]
    first = min((hs[0]["valid_from"] for hs in hist.values() if hs), default=as_of)
    last_plan = conn.execute("SELECT MAX(year) FROM salary_rounds WHERE status != 'CANCELLED'").fetchone()[0] or 0
    gs = PC.grades(conn)
    pos_cache: dict[str, dict] = {}
    years = []
    for y in range(int(first[:4]), max(int(as_of[:4]), last_plan) + 1):
        start, end = f"{y}-01-01", min(f"{y}-12-31", as_of)
        row = {"year": y, "period_start": start, "period_end": end, "partial": start <= as_of < f"{y}-12-31", "future": start > as_of, "plans": _plans(conn, y)}
        if not row["future"]:
            row["cost"] = _bridge(conn, start, end)
            ys = [h for h in changes if h["valid_from"][:4] == str(y) and h["valid_from"] <= as_of]
            fx = _fx(conn, end)
            prev_k = sum(h["prev_base"] * fx.get(h["currency"], 0) for h in ys)
            delta_k = sum(h["delta"] * fx.get(h["currency"], 0) for h in ys)
            by_pos: dict[str, list] = {}
            for h in ys:
                d = h["valid_from"]
                if d not in pos_cache:
                    pos_cache[d] = PC.positions_at(conn, d)
                by_pos.setdefault(pos_cache[d].get(h["employee_id"], "MEMBER"), []).append(h["pct"])
            linked = [h for h in ys if h["review"] and h["review"].get("final_grade")]
            by_grade = {g: [h["pct"] for h in linked if h["review"]["final_grade"] == g] for g in gs}
            row["actual"] = {**_stats([h["pct"] for h in ys]), "weighted_pct": round(delta_k / prev_k * 100, 2) if prev_k else None,
                             "scheduled": sum(1 for h in changes if h["valid_from"][:4] == str(y) and h["valid_from"] > as_of),
                             "by_position": [{"position": p, "position_ko": PC.POSITIONS[p], **_stats(by_pos.get(p, []))} for p in PC.POSITIONS],
                             "linked_n": len(linked), "by_grade": [{"grade": g, **_stats(v)} for g, v in by_grade.items()]}
        years.append(row)
    return {"as_of": as_of, "years": years, "grades": gs, "positions": PC.POSITIONS, "k": K,
            "notes": ["인건비 = 기본연봉 + 목표 PBB run-rate (원화 환산, 해당일 환율). 실지급 인건비 아님. 기본연봉에 주 12시간 한도 고정 OT 포함",
                      "인건비 변화 분해는 산술 분해: 계속 재직자 기본연봉 변화 + 목표 PBB 변화 + 입사자 인건비 − 퇴사자 인건비 + 환율·기타. 원인 판정이 아님",
                      "실제 인상률 = 그해 효력이 시작된 승인된 기본연봉 변경(같은 통화). 승진·조정 포함, 효력일이 기준일 이후인 예정 변경은 제외",
                      "등급별 실제 인상률은 평가와 명시 연결된 변경만 집계. 인접 연도 평가로 추정 연결하지 않음",
                      f"{K}명 미만 집단은 인상률을 표시하지 않음(n만 표시)",
                      "계획 = 연봉조정 라운드에 HR이 입력한 직책 기본률·등급 가산(%p)·추가 재원·예산. 라운드가 없는 해는 정책 기록 없음",
                      "인과·유의성 주장 없음. 100% 합성 데이터"]}
