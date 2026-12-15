"""Organization size outlook (조직 규모 전망 리포트). Same arithmetic as forecast.py, per unit; no ML, nothing stored.

Unit = 본부(GROUP) level: an employee's primary org at each month end is walked up the org tree *valid on that date* to the
nearest GROUP; people sitting directly under an executive office (CEO / CTO / CFO, incl. teams placed there) count as
that office's 직속 unit. Teams are too small to project (5-10 people), so they get current headcount only.

Per unit and horizon (3/6/12 months):
  확정    = current HC + Confirmed planned hires/exits of the unit up to the horizon (open TOs listed apart).
  추세    = current HC + horizon × mean monthly change of the unit's month-end HC over the last N complete months; N (3/6/12)
            is the one with the lowest backtest MAE for that unit and horizon. Range = ± that MAE (past error, not a CI).
Month-end HC change includes transfers between units, so a unit's trend is its size trend, not only hires − exits.
"""
from __future__ import annotations

import calendar
from datetime import date

from .refunds import add_months

HORIZONS = (3, 6, 12)
WINDOWS = (3, 6, 12)
OPEN_TO = ("Sourcing", "Interview", "Offer")
SMALL = 10


def _avg(xs):
    return sum(xs) / len(xs) if xs else None


def _month_ends(first: str, as_of: str) -> list[str]:
    out, y, m = [], int(first[:4]), int(first[5:7])
    while True:
        d = f"{y}-{m:02}-{calendar.monthrange(y, m)[1]:02}"
        if d >= as_of:                                   # only complete months
            return out
        out.append(d)
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)


class _Tree:
    def __init__(self, conn):
        self.types = {r[0]: r[1] for r in conn.execute("SELECT org_id, org_type FROM organizations")}
        self.vers: dict[str, list] = {}
        for r in conn.execute("SELECT org_id, org_name, parent_org_id, valid_from, valid_to FROM organization_versions ORDER BY valid_from"):
            self.vers.setdefault(r[0], []).append(r)

    def at(self, org, d):
        for v in self.vers.get(org, []):
            if v[3] <= d and (v[4] is None or d < v[4]):
                return v
        vs = self.vers.get(org)
        return vs[-1] if vs else None                   # org closed before d: last known version

    def unit(self, org, d):
        """(unit_org_id, unit name at d)."""
        seen, cur = set(), org
        while cur and cur not in seen:
            seen.add(cur)
            v = self.at(cur, d)
            if not v:
                break
            if self.types.get(cur) == "GROUP":
                return cur, v[1]
            parent = v[2]
            if parent is None or self.types.get(cur) == "EXEC":
                return cur, f"{v[1]} 직속"
            if self.types.get(parent) == "EXEC":
                pv = self.at(parent, d)
                return parent, f"{pv[1] if pv else parent} 직속"
            cur = parent
        return org or "?", "미확인"


def _headcounts(conn, tree: _Tree, dates: list[str]) -> dict[str, dict[str, int]]:
    spells = conn.execute("SELECT employee_id, hire_date, exit_date FROM employment_spells").fetchall()
    asg: dict[str, list] = {}
    for r in conn.execute("SELECT employee_id, org_id, valid_from, valid_to FROM assignments WHERE assignment_type='PRIMARY' ORDER BY valid_from"):
        asg.setdefault(r[0], []).append(r)
    out = {}
    for d in dates:
        cnt: dict[str, int] = {}
        active = {s[0] for s in spells if s[1] <= d and (s[2] is None or d < s[2])}
        for eid in active:
            org = next((a[1] for a in asg.get(eid, []) if a[2] <= d and (a[3] is None or d < a[3])), None)
            if org is None:                              # no assignment row on d: last one before d
                prev = [a for a in asg.get(eid, []) if a[2] <= d]
                org = prev[-1][1] if prev else None
            u = tree.unit(org, d)[0] if org else "?"
            cnt[u] = cnt.get(u, 0) + 1
        out[d] = cnt
    return out


def _project(series: list[int], hc0: int) -> list[dict]:
    """series = complete month-end HC; returns per horizon the best window, projection and MAE range."""
    # net[t] = change in month t (month 0 counted from zero), origins as in forecast.backtest so the company row matches it
    net = [b - a for a, b in zip([0] + series, series)]
    out = []
    for H in HORIZONS:
        best = None
        naive_errs = [abs(series[t] - series[t + H]) for t in range(0, len(series) - H)]
        for w in WINDOWS:
            errs = []
            for t in range(w - 1, len(series) - H):
                errs.append(abs(series[t] + H * _avg(net[t - w + 1:t + 1]) - series[t + H]))
            if not errs or len(net) < w:
                continue
            mae = _avg(errs)
            if best is None or mae < best["mae"]:
                best = {"window": w, "mae": mae, "n_origins": len(errs)}
        if best is None:
            out.append({"horizon": H, "trend_hc": None, "window": None, "mae": None})
            continue
        slope = _avg(net[-best["window"]:])
        proj = hc0 + H * slope
        out.append({"horizon": H, "trend_hc": round(proj, 1), "low": round(max(0.0, proj - best["mae"]), 1), "high": round(proj + best["mae"], 1),
                    "window": best["window"], "mae": round(best["mae"], 2), "n_origins": best["n_origins"],
                    "naive_mae": round(_avg(naive_errs), 2) if naive_errs else None, "monthly_change": round(slope, 2)})
    return out


def build(conn, as_of: str) -> dict:
    tree = _Tree(conn)
    first = conn.execute("SELECT MIN(hire_date) FROM employment_spells").fetchone()[0]
    dates = _month_ends(first, as_of)
    hcs = _headcounts(conn, tree, dates + [as_of])
    now = hcs[as_of]
    names = {}
    for u in set(now) | {u for d in dates for u in hcs[d]}:
        names[u] = tree.unit(u, as_of)[1] if u in tree.vers else u
    current_units = {u for u in now}

    # confirmed changes per unit
    conf: dict[str, dict] = {}
    for r in conn.execute("""SELECT event_type, effective_date, org_id, headcount_delta FROM planned_events
                             WHERE certainty='Confirmed' AND status='Scheduled' AND effective_date > ?""", (as_of,)):
        u = tree.unit(r["org_id"], as_of)[0] if r["org_id"] else "?"
        conf.setdefault(u, []).append((r["effective_date"], r["headcount_delta"]))
    open_to: dict[str, list] = {}
    for r in conn.execute(f"SELECT org_id, target_start_date FROM requisitions WHERE status IN ({','.join('?' * len(OPEN_TO))})", OPEN_TO):
        u = tree.unit(r["org_id"], as_of)[0] if r["org_id"] else "?"
        open_to.setdefault(u, []).append(r["target_start_date"])

    def unit_rows(key, series, hc0, conf_ev, tos):
        proj = _project(series, hc0)
        for p in proj:
            hd = add_months(as_of, p["horizon"])
            delta = sum(x for d, x in conf_ev if d <= hd)
            p["date"] = hd
            p["confirmed_hc"] = hc0 + delta
            p["confirmed_change"] = delta
            p["open_to"] = sum(1 for d in tos if d and d <= hd)
        return proj

    units = []
    for u in sorted(set(now) | set(conf) | set(open_to), key=lambda x: (-now.get(x, 0), names.get(x, x))):
        if u == "?":
            continue
        series = [hcs[d].get(u, 0) for d in dates]
        hc0 = now.get(u, 0)
        start = next((i for i, v in enumerate(series) if v), None)
        rows = unit_rows(u, series[start:] if start is not None else [], hc0, conf.get(u, []), open_to.get(u, []))
        units.append({"unit": u, "name": names.get(u, u), "headcount": hc0, "small": hc0 < SMALL, "current": u in current_units,
                      "history_months": len(series) - (start or 0) if start is not None else 0,
                      "history": [{"month": d[:7], "hc": v} for d, v in zip(dates[-24:], series[-24:])], "rows": rows})
    total_series = [sum(hcs[d].values()) for d in dates]
    hc_total = sum(now.values())
    total = {"headcount": hc_total, "rows": unit_rows("total", total_series, hc_total, [e for v in conf.values() for e in v], [d for v in open_to.values() for d in v]),
             "history": [{"month": d[:7], "hc": v} for d, v in zip(dates[-24:], total_series[-24:])]}
    teams = []
    for r in conn.execute("""SELECT a.org_id, COUNT(*) n FROM assignments a JOIN employment_spells s ON s.employee_id=a.employee_id
                             AND s.hire_date <= :d AND (s.exit_date IS NULL OR :d < s.exit_date)
                             WHERE a.assignment_type='PRIMARY' AND a.valid_from <= :d AND (a.valid_to IS NULL OR :d < a.valid_to) GROUP BY a.org_id""", {"d": as_of}):
        v = tree.at(r["org_id"], as_of)
        teams.append({"org_id": r["org_id"], "org_name": v[1] if v else r["org_id"], "unit": tree.unit(r["org_id"], as_of)[0], "headcount": r["n"]})
    reorg = conn.execute("SELECT COUNT(*) FROM organization_versions WHERE valid_from > ? AND valid_from <= ?", (dates[0] if dates else as_of, as_of)).fetchone()[0]
    return {"as_of": as_of, "complete_months": len(dates), "horizons": list(HORIZONS), "total": total, "units": units,
            "teams": sorted(teams, key=lambda t: (t["unit"], -t["headcount"])),
            "notes": [
                "단위: 본부(GROUP). 경영진 조직 바로 아래 인원·팀은 'OO 직속'으로 묶음. 팀은 인원이 적어 예측하지 않고 현재 인원만 표시",
                f"과거 소속은 그 시점의 조직 구조로 본부를 정함 (기간 내 조직 변경 {reorg}건 반영). 본부 간 발령도 본부 인원 변화에 포함",
                "추세 = 본부 월말 인원의 최근 N개월 평균 변화를 그대로 연장. N(3·6·12)은 본부·기간별 백테스트 오차(MAE)가 가장 작은 값",
                "범위 = ± 과거 백테스트 MAE. 통계적 신뢰구간이 아니며 미래 정확도를 보장하지 않음",
                f"인원 {SMALL}명 미만 본부는 오차가 큼(표시). 확정 = Confirmed 예정 입·퇴사만, 미충원 TO는 별도 표기",
                "인과·유의성 주장 없음. 100% 합성 데이터"]}
