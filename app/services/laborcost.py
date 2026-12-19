"""월별 인건비 (추정) — ANALYTICS_REPORT_DESIGN.md §3.

basis = ESTIMATE always: monthly cost = Σ (annual_base + annual_pbb_target) / 12 × fx valid on the month-end date, people employed on that date
(on-leave included). Fixed OT is already inside base (never added). PBB payments, allowances and payroll actuals are not mixed in:
there is no payroll table yet, so `actual` stays empty. The current month uses as_of (partial month, flagged).
Groups under min_group_size_sensitive show n only; totals include everyone. Org = PRIMARY assignment at the month-end and the
org tree valid then. Grade is not a dimension here: cost by grade needs explicit review links (see 평가·보상 분석).
"""
from __future__ import annotations

import calendar
import statistics
from collections import defaultdict
from datetime import date

from .metrics import ACTIVE, setting
from .workforce import DEGREE_KO, DEGREE_RANK, _months

DIMS = {"org": "조직", "function": "직군(조직 기능)", "position": "직책", "degree": "최종학력", "exp": "실무경력", "tenure": "근속기간", "country": "근무 국가"}
LEVELS = {"group": "GROUP", "team": "TEAM"}
EXP = ([3, 7, 12, 20], ["3년 미만", "3~7년", "7~12년", "12~20년", "20년 이상"])
TEN = ([1, 2, 3, 5], ["1년 미만", "1~2년", "2~3년", "3~5년", "5년 이상"])
NOTE = ("추정 인건비 = 월말 재직자의 (기본연봉 + 목표 PBB) ÷ 12 × 월말 유효 환율. 기본연봉에 주 12시간 고정 OT 포함(별도 합산 없음). "
        "PBB 실지급·수당·급여 실적은 포함하지 않음. 휴직자 포함. 실제 지급 인건비가 아님")


def _band(v, spec):
    edges, labels = spec
    return next(l for e, l in zip(edges + [float("inf")], labels) if v < e)


def _month_end(ym: str, as_of: str) -> tuple[str, bool]:
    y, m = map(int, ym.split("-"))
    d = date(y, m, calendar.monthrange(y, m)[1]).isoformat()
    return (as_of, True) if d > as_of else (d, False)


def _months_between(a: str, b: str) -> list[str]:
    y, m = map(int, a.split("-"))
    out = []
    while f"{y:04d}-{m:02d}" <= b:
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def _shift(ym: str, k: int) -> str:
    y, m = map(int, ym.split("-"))
    t = y * 12 + m - 1 + k
    return f"{t // 12:04d}-{t % 12 + 1:02d}"


def people(conn, d: str, attrs: bool = False) -> dict[str, dict]:
    """employee_id -> {annual_krw, base_krw, pbb_krw, currency, base, pbb, fx, (attributes)} for people employed on d."""
    fx = dict(conn.execute("SELECT currency, rate_to_krw FROM fx_rates WHERE valid_from <= ? AND (valid_to IS NULL OR ? < valid_to)", (d, d)).fetchall())
    out = {}
    for r in conn.execute(f"""SELECT employee_id, currency, annual_base, COALESCE(annual_pbb_target, 0) pbb FROM compensation_history
                              WHERE valid_from <= :d AND (valid_to IS NULL OR :d < valid_to) AND employee_id IN ({ACTIVE})""", {"d": d}):
        f = fx.get(r["currency"])
        if f is None:
            continue
        out[r["employee_id"]] = {"currency": r["currency"], "base": r["annual_base"], "pbb": r["pbb"], "fx": f,
                                 "base_krw": r["annual_base"] * f, "pbb_krw": r["pbb"] * f, "annual_krw": (r["annual_base"] + r["pbb"]) * f}
    if attrs and out:
        _attach(conn, d, out)
    return out


def _attach(conn, d: str, P: dict) -> None:
    ids = list(P)
    q = ",".join("?" * len(ids))
    vers = {r["org_id"]: dict(r) for r in conn.execute("""SELECT v.org_id, v.org_name, v.parent_org_id, o.org_type, o.function FROM organization_versions v
                                                          JOIN organizations o USING(org_id) WHERE v.valid_from <= ? AND (v.valid_to IS NULL OR ? < v.valid_to)""", (d, d))}

    def up(org, typ):
        seen = set()
        while org and org in vers and org not in seen:
            seen.add(org)
            if vers[org]["org_type"] == typ:
                return org
            org = vers[org]["parent_org_id"]
        return None
    for r in conn.execute(f"""SELECT a.employee_id, a.org_id, s.hire_date, w.work_country FROM assignments a
                              JOIN employment_spells s ON s.employee_id = a.employee_id AND s.hire_date <= ? AND (s.exit_date IS NULL OR ? < s.exit_date)
                              LEFT JOIN work_location_history w ON w.employee_id = a.employee_id AND w.valid_from <= ? AND (w.valid_to IS NULL OR ? < w.valid_to)
                              WHERE a.assignment_type = 'PRIMARY' AND a.valid_from <= ? AND (a.valid_to IS NULL OR ? < a.valid_to) AND a.employee_id IN ({q})""",
                         (d, d, d, d, d, d, *ids)):
        p = P[r["employee_id"]]
        if "org_id" in p:
            continue
        o = vers.get(r["org_id"], {})
        p.update(org_id=r["org_id"], function=o.get("function") or "미확인", hire_date=r["hire_date"], country=r["work_country"] or "미확인",
                 group=up(r["org_id"], "GROUP"), team=r["org_id"] if o.get("org_type") == "TEAM" else None)
    leaders = {r[0] for r in conn.execute(f"SELECT DISTINCT employee_id FROM org_leadership WHERE employee_id IN ({q}) AND valid_from <= ? AND (valid_to IS NULL OR ? < valid_to)", (*ids, d, d))}
    edu = {}
    for r in conn.execute(f"SELECT employee_id, degree FROM education WHERE employee_id IN ({q}) AND (end_date IS NULL OR end_date <= ?)", (*ids, d)):
        if DEGREE_RANK.get(r["degree"], 0) > DEGREE_RANK.get(edu.get(r["employee_id"]), 0):
            edu[r["employee_id"]] = r["degree"]
    prior = defaultdict(int)
    for r in conn.execute(f"SELECT employee_id, start_date, end_date FROM career_history WHERE employee_id IN ({q})", ids):
        h = P[r["employee_id"]].get("hire_date")
        if h and r["start_date"] < h:
            prior[r["employee_id"]] += _months(r["start_date"], min(r["end_date"] or h, h))
    ko = dict(DEGREE_KO)
    for e, p in P.items():
        ten = _months(p["hire_date"], d) if p.get("hire_date") else 0
        p.update(position="조직장" if e in leaders else "구성원", degree=ko.get(edu.get(e), "미확인"), exp_months=prior[e] + ten,
                 exp=_band((prior[e] + ten) / 12, EXP), tenure=_band(ten / 12, TEN), names={k: v["org_name"] for k, v in vers.items()})
        p.setdefault("function", "미확인")
        p.setdefault("country", "미확인")


def _key(p: dict, by: str, level: str) -> str:
    if by == "org":
        o = p.get("team" if level == "team" else "group")
        return p["names"].get(o, o) if o else ("팀 소속 아님" if level == "team" else "그룹 소속 아님")
    return p.get(by) or "미확인"


def _order(by: str) -> list[str] | None:
    return {"exp": EXP[1], "tenure": TEN[1], "degree": [ko for _, ko in DEGREE_KO] + ["미확인"], "position": ["조직장", "구성원"]}.get(by)


def _sorted(keys, by: str) -> list[str]:
    o = _order(by)
    return sorted(keys, key=lambda k: (o.index(k) if k in o else 99, k)) if o else sorted(keys)


def _agg(vals: list[float], k: int) -> dict:
    n = len(vals)
    if n and n < k:
        return {"n": n, "monthly_krw": None, "avg_annual_krw": None, "median_annual_krw": None, "suppressed": True}
    return {"n": n, "monthly_krw": round(sum(vals) / 12) if n else 0, "avg_annual_krw": round(statistics.mean(vals)) if n else None,
            "median_annual_krw": round(statistics.median(vals)) if n >= k else None, "suppressed": False}


def _on_leave(conn, d: str) -> int:
    return conn.execute(f"""SELECT COUNT(DISTINCT employee_id) FROM leave_records WHERE status IN ('APPROVED','RETURNED') AND start_date <= :d
                            AND :d < COALESCE(actual_return_date, planned_return_date) AND employee_id IN ({ACTIVE})""", {"d": d}).fetchone()[0]


def monthly(conn, as_of: str, frm: str | None = None, to: str | None = None) -> dict:
    to = min(to or as_of[:7], as_of[:7])
    frm = frm or _shift(to, -23)
    k = int(setting(conn, "min_group_size_sensitive"))
    months = _months_between(min(_shift(frm, -12), frm[:4] + "-01"), to)
    cache = {}
    for ym in months:
        d, partial = _month_end(ym, as_of)
        P = people(conn, d)
        v = [p["annual_krw"] for p in P.values()]
        cache[ym] = {"month": ym, "date": d, "partial": partial, "n": len(v), "on_leave": _on_leave(conn, d),
                     "monthly_krw": round(sum(v) / 12), "base_monthly_krw": round(sum(p["base_krw"] for p in P.values()) / 12),
                     "pbb_monthly_krw": round(sum(p["pbb_krw"] for p in P.values()) / 12),
                     "avg_annual_krw": round(statistics.mean(v)) if v else None, "median_annual_krw": round(statistics.median(v)) if len(v) >= k else None}
    rows = []
    for ym in _months_between(frm, to):
        r = dict(cache[ym])
        r["ytd_krw"] = sum(cache[m]["monthly_krw"] for m in _months_between(ym[:4] + "-01", ym))
        pm, py = cache.get(_shift(ym, -1)), cache.get(_shift(ym, -12))
        r["mom_pct"] = round((r["monthly_krw"] - pm["monthly_krw"]) / pm["monthly_krw"] * 100, 2) if pm and pm["monthly_krw"] else None
        r["yoy_pct"] = round((r["monthly_krw"] - py["monthly_krw"]) / py["monthly_krw"] * 100, 2) if py and py["monthly_krw"] else None
        rows.append(r)
    return {"basis": "ESTIMATE", "as_of": as_of, "from": frm, "to": to, "rows": rows, "k": k, "note": NOTE,
            "actual": None, "actual_note": "급여 실적 데이터 없음 — 회사 급여 데이터 가져오기가 필요합니다 (추정치와 섞지 않음)",
            "budget": None, "budget_note": "인건비 예산 데이터 없음 (연봉조정 재원과 다름)"}


def breakdown(conn, as_of: str, by: str = "org", level: str = "group", month: str | None = None) -> dict:
    if by not in DIMS or level not in LEVELS:
        raise ValueError("by/level 값이 올바르지 않습니다")
    ym = min(month or as_of[:7], as_of[:7])
    d, partial = _month_end(ym, as_of)
    k = int(setting(conn, "min_group_size_sensitive"))
    P = people(conn, d, attrs=True)
    prev = people(conn, _month_end(_shift(ym, -12), as_of)[0], attrs=True)
    g, gp = defaultdict(list), defaultdict(list)
    for p in P.values():
        g[_key(p, by, level)].append(p["annual_krw"])
    for p in prev.values():
        gp[_key(p, by, level)].append(p["annual_krw"])
    rows = []
    for name, v in g.items():
        a, b = _agg(v, k), _agg(gp.get(name, []), k)
        a["yoy_pct"] = round((a["monthly_krw"] - b["monthly_krw"]) / b["monthly_krw"] * 100, 2) if a["monthly_krw"] and b.get("monthly_krw") else None
        rows.append({"key": name, **a})
    order = _order(by)
    rows.sort(key=(lambda r: order.index(r["key"]) if r["key"] in order else 99) if order else (lambda r: -(r["monthly_krw"] or 0)))
    tot = _agg([p["annual_krw"] for p in P.values()], 1)
    return {"basis": "ESTIMATE", "month": ym, "date": d, "partial": partial, "by": by, "by_label": DIMS[by], "level": level, "k": k,
            "rows": rows, "total": tot, "suppressed_groups": sum(r["suppressed"] for r in rows), "note": NOTE, "dims": DIMS}


def cross(conn, as_of: str, row: str, col: str, month: str | None = None, level: str = "group") -> dict:
    if row not in DIMS or col not in DIMS or row == col:
        raise ValueError("row/col 값이 올바르지 않습니다")
    ym = min(month or as_of[:7], as_of[:7])
    d, partial = _month_end(ym, as_of)
    k = int(setting(conn, "min_group_size_sensitive"))
    P = people(conn, d, attrs=True)
    cells = defaultdict(list)
    for p in P.values():
        cells[(_key(p, row, level), _key(p, col, level))].append(p["annual_krw"])
    rk = _sorted({a for a, _ in cells}, row)
    ck = _sorted({b for _, b in cells}, col)
    return {"basis": "ESTIMATE", "month": ym, "date": d, "partial": partial, "row": row, "col": col, "k": k, "rows": rk, "cols": ck,
            "cells": [{"row": a, "col": b, **_agg(v, k)} for (a, b), v in cells.items()], "note": NOTE}


def bridge(conn, as_of: str, month: str | None = None) -> dict:
    """Arithmetic split of the change from the previous month-end (not causes): hires, exits, pay change of stayers (at the earlier fx), fx effect."""
    ym = min(month or as_of[:7], as_of[:7])
    d1, partial = _month_end(ym, as_of)
    d0, _ = _month_end(_shift(ym, -1), as_of)
    a, b = people(conn, d0), people(conn, d1)
    stay, joined, left = a.keys() & b.keys(), b.keys() - a.keys(), a.keys() - b.keys()
    pay = sum((b[e]["base"] + b[e]["pbb"]) * a[e]["fx"] - a[e]["annual_krw"] for e in stay if a[e]["currency"] == b[e]["currency"])
    fxe = sum(b[e]["annual_krw"] - (b[e]["base"] + b[e]["pbb"]) * a[e]["fx"] for e in stay if a[e]["currency"] == b[e]["currency"])
    other = sum(b[e]["annual_krw"] - a[e]["annual_krw"] for e in stay if a[e]["currency"] != b[e]["currency"])
    m = lambda x: round(x / 12)  # noqa: E731
    start, end = m(sum(p["annual_krw"] for p in a.values())), m(sum(p["annual_krw"] for p in b.values()))
    steps = [{"key": "hires", "label": f"입사 {len(joined)}명", "krw": m(sum(b[e]["annual_krw"] for e in joined))},
             {"key": "exits", "label": f"퇴사 {len(left)}명", "krw": -m(sum(a[e]["annual_krw"] for e in left))},
             {"key": "pay", "label": "재직자 보상 변경", "krw": m(pay)},
             {"key": "fx", "label": "환율 변동", "krw": m(fxe)}]
    resid = end - start - sum(s["krw"] for s in steps)
    if other or abs(resid) > 1:
        steps.append({"key": "other", "label": "통화 변경·반올림", "krw": resid})
    return {"basis": "ESTIMATE", "month": ym, "from_date": d0, "to_date": d1, "partial": partial, "start_krw": start, "end_krw": end,
            "steps": steps, "note": "산술 분해이며 원인 판정이 아닙니다. 조직 이동은 전체 합계에 영향이 없습니다. " + NOTE}
