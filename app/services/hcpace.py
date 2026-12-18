"""Headcount target pace (인원 목표 페이스): will we reach the year-end target at the current pace, where does the gap come from,
and how many more TOs would close it. Plain arithmetic over month-end headcount; nothing predicted is stored.

Per scope (company, and each 본부/직속 unit of orgsize):
  ① 평소대로   RECENT12 = now + months_left × mean monthly change of the last 12 complete months
               SEASONAL = now + Σ over the remaining months of the mean change of the same calendar month in past years
               Backtest: every past origin with the same horizon (months_left); seasonal means use data before the origin only.
               The team pins one as its meeting basis (headcount_pace_settings); the lower-MAE one is only marked.
  ② 지금 속도   now + months_left × this year's mean monthly change so far (complete months of the target year only)
  ③ 필요 순증   (target − now − confirmed change) ÷ months_left; compared with the best past run of the same length
Bridge (company): Jan-1 HC + hires − exits = now; + confirmed + open TOs × fill rate − extra exits = scenario; gap ÷ fill rate = TOs to add.
Units use the company fill / exit rates (labelled). Unit month-end change includes transfers.
"""
from __future__ import annotations

import calendar

from ..auth import Principal
from ..db import now_utc, transaction
from . import forecast as FC
from . import metrics as M
from . import orgsize as OS
from .audit import audit
from .corehr import HRValidationError

METHODS = {"RECENT12": "최근 12개월 평균", "SEASONAL": "과거 같은 달 평균"}
OPEN_TO = OS.OPEN_TO


def _avg(xs):
    return sum(xs) / len(xs) if xs else None


def _month_ends_between(a: str, b: str) -> list[str]:
    """month-ends m with a < m <= b."""
    out, y, m = [], int(a[:4]), int(a[5:7])
    while True:
        d = f"{y}-{m:02}-{calendar.monthrange(y, m)[1]:02}"
        if d > b:
            return out
        if d > a:
            out.append(d)
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)


def _methods(dates: list[str], series: list[int], hc0: int, remaining: list[str]) -> dict:
    """Projections + backtest MAE for both methods. series[i] = HC at dates[i] (complete month-ends)."""
    L = len(remaining)
    net = [b - a for a, b in zip(series, series[1:])]          # net[i] = change during month dates[i+1]
    nmon = [int(d[5:7]) for d in dates[1:]]

    def seasonal(upto: int, months: list[int]):
        """sum of mean change per calendar month using net[:upto] only; None if a month has no history."""
        tot = 0.0
        for mo in months:
            xs = [net[i] for i in range(upto) if nmon[i] == mo]
            if not xs:
                return None
            tot += _avg(xs)
        return tot

    out = {}
    for key in METHODS:
        if key == "RECENT12":
            proj = hc0 + L * _avg(net[-12:]) if len(net) >= 12 else None
        else:
            s = seasonal(len(net), [int(d[5:7]) for d in remaining])
            proj = hc0 + s if s is not None else None
        errs = []
        for t in range(len(series) - L):                       # origin = dates[t], actual = series[t + L]
            if key == "RECENT12":
                if t < 12:
                    continue
                p = series[t] + L * _avg(net[t - 12:t])
            else:
                if t < 12:
                    continue
                s = seasonal(t, [int(d[5:7]) for d in dates[t + 1:t + L + 1]])
                if s is None:
                    continue
                p = series[t] + s
            errs.append(abs(p - series[t + L]))
        out[key] = {"method": key, "label": METHODS[key], "proj": round(proj, 1) if proj is not None else None,
                    "mae": round(_avg(errs), 2) if errs else None, "n_origins": len(errs)}
    ok = [m for m in out.values() if m["mae"] is not None and m["proj"] is not None]
    if ok:
        min(ok, key=lambda m: m["mae"])["lowest_mae"] = True
    return out


def _best_run(series: list[int], L: int) -> dict:
    runs = [(series[t + L] - series[t]) / L for t in range(len(series) - L)] if L else []
    return {"max_monthly": round(max(runs), 2) if runs else None, "n_windows": len(runs)}


def _scope(dates, series, hc0, as_of, year, target, conf_ev, tos, fill_pct, exit_pct, basis):
    tdate = f"{year}-12-31"
    remaining = _month_ends_between(as_of, tdate)
    L = len(remaining)
    meth = _methods(dates, series, hc0, remaining) if L else {}
    # ② this year's pace: complete months of the target year
    ys = [i for i, d in enumerate(dates) if d[:4] == str(year)]
    base_i = ys[0] - 1 if ys and ys[0] > 0 else None
    ytd = None
    if ys and base_i is not None:
        k = len(ys)
        ytd = {"months": k, "monthly": round((series[ys[-1]] - series[base_i]) / k, 2), "from": dates[base_i], "to": dates[ys[-1]]}
    pace = round(hc0 + L * ytd["monthly"], 1) if ytd and L else None
    conf = sum(x for d, x in conf_ev if as_of < d <= tdate)
    open_to = sum(1 for d in tos if d and d <= tdate)
    fill = (fill_pct or 0) / 100 * open_to
    rate_exits = (exit_pct or 0) / 100 * hc0 * L
    known_exits = -sum(x for d, x in conf_ev if as_of < d <= tdate and x < 0)
    extra_exits = max(0.0, rate_exits - known_exits)
    scen = hc0 + conf + fill - extra_exits
    row = {"months_left": L, "target_date": tdate, "headcount": hc0, "target": target, "methods": meth, "basis": basis,
           "ytd": ytd, "pace_hc": pace, "confirmed_change": conf, "open_to": open_to,
           "bridge": {"confirmed": conf, "to_fill": round(fill, 1), "extra_exits": round(extra_exits, 1), "scenario_hc": round(scen, 1)},
           "best_run": _best_run(series, L)}
    if target is not None and L:
        need = (target - hc0 - conf) / L
        row["need_monthly"] = round(need, 2)
        row["need_total_monthly"] = round((target - hc0) / L, 2)
        br = row["best_run"]["max_monthly"]
        row["need_seen_before"] = None if br is None else (target - hc0) / L <= br
        b = meth.get(basis) or next((m for m in meth.values() if m.get("lowest_mae")), {})   # pinned basis, else lowest past error
        if b.get("proj") is not None:
            gap = target - b["proj"]
            row["basis_gap"] = round(gap, 1)
            row["verdict"] = "REACH" if gap <= 0 else ("IN_RANGE" if b["mae"] is not None and gap <= b["mae"] else "SHORT")
        sg = target - scen
        row["scenario_gap"] = round(sg, 1)
        row["to_needed"] = round(sg / (fill_pct / 100), 1) if sg > 0 and fill_pct else (0 if sg <= 0 else None)
        row["exit_equiv"] = round(sg, 1) if sg > 0 else 0
    return row


def _period_counts(conn, a: str, b: str) -> dict:
    q = lambda sql: conn.execute(sql, (a, b)).fetchone()[0] or 0
    opened = q("SELECT COUNT(*) FROM requisitions WHERE approved_date > ? AND approved_date <= ?")
    due = conn.execute("SELECT status FROM requisitions WHERE target_start_date > ? AND target_start_date <= ?", (a, b)).fetchall()
    filled = sum(r[0] == "Filled" for r in due)
    return {"from": a, "to": b, "hires": q("SELECT COUNT(*) FROM employment_spells WHERE hire_date > ? AND hire_date <= ?"),
            "exits": q("SELECT COUNT(*) FROM employment_spells WHERE exit_date > ? AND exit_date <= ?"),
            "to_opened": opened, "to_due": len(due), "to_filled": filled, "fill_pct": round(filled / len(due) * 100, 1) if due else None,
            "avg_hc": round((M.headcount(conn, a) + M.headcount(conn, b)) / 2, 1)}


def _shift_year(d: str, n: int) -> str:
    y = int(d[:4]) + n
    return f"{y}{d[4:]}" if d[5:] != "02-29" else f"{y}-02-28"


def targets(conn, year: int) -> dict:
    return {r["org_id"]: dict(r) for r in conn.execute("SELECT * FROM headcount_targets WHERE year=? AND superseded_at IS NULL", (year,))}


def build(conn, user: Principal, year: int, as_of: str) -> dict:
    tree = OS._Tree(conn)
    first = conn.execute("SELECT MIN(hire_date) FROM employment_spells").fetchone()[0]
    dates = OS._month_ends(first, as_of)
    hcs = OS._headcounts(conn, tree, dates + [as_of])
    now = hcs[as_of]
    complete, _ = FC.history(conn, as_of)
    dflt = FC.defaults(conn, as_of, complete, False)
    fill_pct, exit_pct = dflt["fill_pct"]["value"], dflt["exit_pct"]["value"]
    tg = targets(conn, year)
    st = conn.execute("SELECT * FROM headcount_pace_settings WHERE year=?", (year,)).fetchone()
    basis = st["basis_method"] if st else None

    conf: dict[str, list] = {}
    for r in conn.execute("""SELECT effective_date, org_id, headcount_delta FROM planned_events
                             WHERE certainty='Confirmed' AND status='Scheduled' AND effective_date > ?""", (as_of,)):
        conf.setdefault(tree.unit(r["org_id"], as_of)[0] if r["org_id"] else "?", []).append((r["effective_date"], r["headcount_delta"]))
    # future hires / exits already on employment_spells count as confirmed, as in the forecast tab
    for r in conn.execute("SELECT employee_id, hire_date, exit_date FROM employment_spells WHERE hire_date > ? OR exit_date > ?", (as_of, as_of)):
        if r["hire_date"] > as_of:
            a = conn.execute("SELECT org_id FROM assignments WHERE employee_id=? AND assignment_type='PRIMARY' ORDER BY valid_from LIMIT 1", (r["employee_id"],)).fetchone()
            conf.setdefault(tree.unit(a[0], r["hire_date"])[0] if a else "?", []).append((r["hire_date"], 1))
        if r["exit_date"] and r["exit_date"] > as_of:
            a = conn.execute("""SELECT org_id FROM assignments WHERE employee_id=? AND assignment_type='PRIMARY' AND valid_from <= ?
                                ORDER BY valid_from DESC LIMIT 1""", (r["employee_id"], as_of)).fetchone()
            conf.setdefault(tree.unit(a[0], as_of)[0] if a else "?", []).append((r["exit_date"], -1))
    tos: dict[str, list] = {}
    for r in conn.execute(f"SELECT org_id, target_start_date FROM requisitions WHERE status IN ({','.join('?' * len(OPEN_TO))})", OPEN_TO):
        tos.setdefault(tree.unit(r["org_id"], as_of)[0] if r["org_id"] else "?", []).append(r["target_start_date"])

    total_series = [sum(hcs[d].values()) for d in dates]
    hc_total = sum(now.values())
    t0 = tg.get(None)
    total = _scope(dates, total_series, hc_total, as_of, year, t0 and t0["target_hc"], [e for v in conf.values() for e in v],
                   [d for v in tos.values() for d in v], fill_pct, exit_pct, basis)
    total["target_row"] = t0

    units = []
    names = {u: (tree.unit(u, as_of)[1] if u in tree.vers else u) for u in set(now) | {k for k in tg if k}}
    for u in sorted(set(now) | {k for k in tg if k}, key=lambda x: (-now.get(x, 0), names.get(x, x))):
        if u == "?":
            continue
        series = [hcs[d].get(u, 0) for d in dates]
        s0 = next((i for i, v in enumerate(series) if v), len(series))
        t = tg.get(u)
        r = _scope(dates[s0:], series[s0:], now.get(u, 0), as_of, year, t and t["target_hc"], conf.get(u, []), tos.get(u, []), fill_pct, exit_pct, basis)
        v = tree.at(u, as_of)
        live = bool(v) and v[3] <= as_of and (v[4] is None or as_of < v[4])
        r.update({"unit": u, "name": names.get(u, u), "org_type": tree.types.get(u), "small": now.get(u, 0) < OS.SMALL,
                  "target_row": t, "org_closed": t is not None and not live, "targetable": tree.types.get(u) in ("GROUP", "EXEC")})
        units.append(r)
    unit_sum = sum(t["target_hc"] for k, t in tg.items() if k)
    # why short: this year so far vs the same period a year earlier (or last 12 months vs the 12 before, before the year starts)
    if as_of >= f"{year}-01-01":
        cur = _period_counts(conn, f"{year - 1}-12-31", as_of)
        prev = _period_counts(conn, f"{year - 2}-12-31", _shift_year(as_of, -1))
        cmp_label = f"{year}년 1/1 ~ {as_of} vs 전년 같은 기간"
    else:
        a12 = _shift_year(as_of, -1)
        cur = _period_counts(conn, a12, as_of)
        prev = _period_counts(conn, _shift_year(as_of, -2), a12)
        cmp_label = f"최근 12개월 ({a12} 초과 ~ {as_of}) vs 그 전 12개월 — 목표 연도 시작 전"
    out = {"year": year, "as_of": as_of, "target_date": f"{year}-12-31", "methods": METHODS, "basis": basis, "basis_set_by": st and dict(st),
           "fill_pct": dflt["fill_pct"], "exit_pct": dflt["exit_pct"], "total": total, "units": units,
           "unit_target_sum": unit_sum if any(k for k in tg) else None,
           "history": [{"month": d[:7], "hc": v} for d, v in zip(dates[-24:], total_series[-24:])],
           "compare": {"label": cmp_label, "current": cur, "previous": prev},
           "can_edit": user.can("target.manage"),
           "years": sorted({year, int(as_of[:4]), int(as_of[:4]) + 1} | {r[0] for r in conn.execute("SELECT DISTINCT year FROM headcount_targets")}),
           "notes": [
               "목표는 인사팀장이 입력한 값. 기본값 없음. 수정 시 사유가 필요하고 이전 값은 이력으로 남음",
               "평소대로 = 최근 12개월 평균 또는 과거 같은 달 평균을 남은 달에 적용. 회의 기준은 팀이 고름(과거 오차 최소는 표시만)",
               "과거 오차(MAE) = 과거 각 시점에서 같은 남은 개월 수로 예측했을 때 실제 인원과의 평균 차이(명). '지난 해들처럼 흘러가면'의 범위이며 신뢰구간이 아님",
               "지금 속도 = 목표 연도의 완결된 달들의 월평균 변화. 목표 연도가 아직 시작되지 않았으면 계산하지 않음",
               "필요 순증 = (목표 − 현재 − 확정 일정) ÷ 남은 달. '과거 최고'는 같은 길이의 과거 구간 중 가장 큰 월평균 순증",
               f"브리지의 충원율·퇴사율은 전사 최근 데이터 값(충원율 {fill_pct}% · 월 퇴사율 {exit_pct}%). 본부에도 같은 값을 적용",
               "본부 월말 인원 변화에는 본부 간 발령이 포함됨. 분해는 산술 분해이며 원인 판정이 아님",
               "인과·유의성 주장 없음. 100% 합성 데이터"]}
    if user.can("analytics.comp"):
        pay = M.pay_run_rate_krw(conn, as_of)
        per = (pay["base"] + pay["pbb"]) / hc_total if hc_total else None
        out["cost"] = {"per_head_krw": round(per) if per else None, "now_krw": pay["base"] + pay["pbb"],
                       "at_target_krw": round(per * t0["target_hc"]) if per and t0 else None,
                       "basis": "현재 1인 평균 인건비(기본연봉 + 목표 PBB run-rate) × 목표 인원. 인상·직군 구성 변화 미반영"}
    return out


def save_targets(conn, user: Principal, body: dict) -> dict:
    if not user.can("target.manage"):
        raise PermissionError("target.manage")
    try:
        year = int(body.get("year"))
    except (TypeError, ValueError):
        raise HRValidationError("연도 필요")
    rows = body.get("targets") or []
    reason = (body.get("reason") or "").strip() or None
    types = dict(conn.execute("SELECT org_id, org_type FROM organizations").fetchall())
    live = targets(conn, year)
    ts = now_utc()
    changed = 0
    with transaction(conn):
        for t in rows:
            org = t.get("org_id") or None
            if org is not None and types.get(org) not in ("GROUP", "EXEC"):
                raise HRValidationError(f"{org}: 본부(그룹) 또는 경영 조직(직속)만 목표 지정 가능")
            v = t.get("target_hc")
            v = None if v in (None, "") else v
            if v is not None:
                try:
                    v = int(v)
                except (TypeError, ValueError):
                    raise HRValidationError("목표 인원은 정수")
                if v < 0:
                    raise HRValidationError("목표 인원은 0 이상")
            cur = live.get(org)
            if cur and cur["target_hc"] == v and (t.get("note") or None) == cur["note"]:
                continue
            if cur is None and v is None:
                continue
            if cur and not reason:
                raise HRValidationError("이미 입력된 목표를 바꾸거나 지우려면 사유가 필요")
            if cur:
                conn.execute("UPDATE headcount_targets SET superseded_at=? WHERE target_id=?", (ts, cur["target_id"]))
            new = None
            if v is not None:
                cid = conn.execute("INSERT INTO headcount_targets(year, org_id, target_hc, note, change_reason, set_by, set_at) VALUES (?,?,?,?,?,?,?)",
                                   (year, org, v, (t.get("note") or "").strip() or None, reason if cur else None, user.user_id, ts)).lastrowid
                new = dict(conn.execute("SELECT * FROM headcount_targets WHERE target_id=?", (cid,)).fetchone())
            audit(conn, user.user_id, "TARGET_SET" if not cur else ("TARGET_REMOVE" if v is None else "TARGET_CHANGE"), "headcount_targets",
                  f"{year}:{org or 'ALL'}", cur, new, reason=reason, correlation_id=f"HCT-{year}")
            changed += 1
    return {"year": year, "changed": changed, "targets": list(targets(conn, year).values())}


def history(conn, year: int) -> list[dict]:
    return [dict(r) for r in conn.execute("""SELECT t.*, u.display_name set_by_name FROM headcount_targets t LEFT JOIN users u ON u.user_id=t.set_by
                                             WHERE year=? ORDER BY t.set_at DESC, t.target_id DESC""", (year,))]


def save_settings(conn, user: Principal, body: dict) -> dict:
    if not user.can("target.manage"):
        raise PermissionError("target.manage")
    year, m = int(body.get("year")), body.get("basis_method")
    if m not in METHODS:
        raise HRValidationError("회의 기준 방법: RECENT12 또는 SEASONAL")
    before = conn.execute("SELECT * FROM headcount_pace_settings WHERE year=?", (year,)).fetchone()
    with transaction(conn):
        conn.execute("INSERT INTO headcount_pace_settings(year, basis_method, updated_by, updated_at) VALUES (?,?,?,?) "
                     "ON CONFLICT(year) DO UPDATE SET basis_method=excluded.basis_method, updated_by=excluded.updated_by, updated_at=excluded.updated_at",
                     (year, m, user.user_id, now_utc()))
        audit(conn, user.user_id, "PACE_BASIS", "headcount_pace_settings", str(year), before and dict(before), {"basis_method": m}, correlation_id=f"HCT-{year}")
    return {"year": year, "basis_method": m}
