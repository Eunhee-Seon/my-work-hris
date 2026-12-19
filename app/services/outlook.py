"""인사 전망 · 사전 대응 (Outlook). Thirteen workforce checks computed from the HRIS's own aggregates and confirmed schedules.

Every number carries one of four kinds and is shown with it:
  ACTUAL     실제값        recorded facts up to the as-of date (pay = contract-salary run-rate, not payroll)
  CONFIRMED  확정 일정     approved / scheduled future events already in the HRIS (exits, hires, leave returns, expiries)
  FORECAST   통계적 예측   arithmetic continuation of past data, with the method and its past error
  SIMULATION 가정 시뮬레이션 results that depend on a stated assumption (fill probabilities, fill / exit rates)
No individual likelihoods: nothing is predicted about a person (no exit or leave propensity); people appear only as counts of
organisation-level groups and of confirmed schedules. Groups smaller than min_group_size_sensitive are not broken out.
Leave, visa and service-end cards are counts only (no names, ids or leave types), so every analytics viewer sees them and HR lead and
executives share one view; the person-level lists stay on the restricted screens. Pay cards need analytics.comp, grade cards
analytics.comp or performance.manage.
Where the data cannot support an answer the card says so (status PARTIAL / UNAVAILABLE) and names the data that is missing.

Sections (rule, shown on the page): 우선 검토 = a stated check fires and its date is within 90 days; 사전 준비 = a check fires later
or without a date; 중장기 전망 = no check fires (trend and structure). The home shows the first 3-5 by section, then people affected.
Forecasts are logged append-only (forecast_log) when an Executive Report run is frozen, and compared with actuals once due.
"""
from __future__ import annotations

import re
import statistics
from collections import Counter, defaultdict
from datetime import date, timedelta

from ..auth import Principal
from ..db import now_utc
from . import exits as EX
from . import hcpace as HP
from . import laborcost as LC
from . import metrics as M
from . import orgsize as OS
from . import people as PE
from . import scenarios as SC
from .metrics import setting, won
from .refunds import add_months

KINDS = {"ACTUAL": "실제", "CONFIRMED": "확정 일정", "FORECAST": "통계적 예측", "SIMULATION": "가정 시뮬레이션"}
SECTIONS = {"PRIORITY": "우선 검토", "PREPARE": "사전 준비", "LONG_TERM": "중장기 전망"}
SOON = 90
OPEN = ("Sourcing", "Interview", "Offer", "Accepted")
RULES = ["우선 검토 = 아래 카드의 점검 기준에 해당하고 발생 시점이 90일 이내",
         "사전 준비 = 점검 기준에 해당하지만 90일 이후이거나 시점이 정해지지 않음",
         "중장기 전망 = 점검 기준에 해당하지 않는 추세·구조 정보",
         "홈에는 우선 검토 → 사전 준비 순서로, 같은 구역 안에서는 관련 인원·건수가 많은 순서로 최대 5건"]


def _plus(d: str, days: int) -> str:
    return (date.fromisoformat(d) + timedelta(days=days)).isoformat()


def _days(a: str, b: str) -> int:
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def _pct(n, t, nd=1):
    return round(n / t * 100, nd) if t else None


def V(label, value, unit, kind, note=None):
    return {"label": label, "value": value, "unit": unit, "kind": kind, **({"note": note} if note else {})}


def _card(no, cid, title, as_of, *, current, change, when, basis, action, values, flag=False, when_date=None, score=0,
          missing=(), rows=None, columns=None, href=None, perm="analytics", rule=None):
    if not flag:
        section = "LONG_TERM"
    elif when_date and _days(as_of, when_date) <= SOON:
        section = "PRIORITY"
    else:
        section = "PREPARE"
    return {"no": no, "id": cid, "title": title, "section": section, "status": "PARTIAL" if missing else "OK", "perm": perm,
            "current": current, "change": change, "when": when, "when_date": when_date, "basis": basis, "action": action,
            "rule": rule, "values": values, "score": score, "missing": list(missing), "rows": rows, "columns": columns, "href": href}


class _Pop:
    """Employment spells and primary assignments, read once."""

    def __init__(self, conn):
        self.spells = [dict(r) for r in conn.execute("SELECT employee_id, hire_date, exit_date FROM employment_spells")]
        self.asg = defaultdict(list)
        for r in conn.execute("SELECT employee_id, org_id, job_title, valid_from, valid_to FROM assignments WHERE assignment_type='PRIMARY' ORDER BY valid_from"):
            self.asg[r["employee_id"]].append(dict(r))
        self.tree = OS._Tree(conn)

    def active(self, d):
        return {s["employee_id"] for s in self.spells if s["hire_date"] <= d and (s["exit_date"] is None or d < s["exit_date"])}

    def asg_at(self, eid, d):
        rows = self.asg.get(eid, [])
        a = next((a for a in rows if a["valid_from"] <= d and (a["valid_to"] is None or d < a["valid_to"])), None)
        return a or next((a for a in reversed(rows) if a["valid_from"] <= d), rows[0] if rows else None)

    def unit(self, org, d):
        return self.tree.unit(org, d) if org else ("?", "미확인")


def _leaves(conn):
    return [dict(r) for r in conn.execute("""SELECT employee_id, start_date, COALESCE(actual_return_date, planned_return_date) ret, status
                                             FROM leave_records WHERE status IN ('APPROVED','RETURNED')""")]


def _on_leave(lv, eid_set, d):
    return {x["employee_id"] for x in lv if x["employee_id"] in eid_set and x["start_date"] <= d and (x["ret"] is None or d < x["ret"])}


def _future_moves(conn, pop: _Pop, d, end):
    """Confirmed exits and hires in (d, end]: [(date, unit, +1/-1)]; planned events and recorded future spells, one per person."""
    out, seen = [], set()
    for r in conn.execute("""SELECT event_type, effective_date, org_id, employee_id, headcount_delta FROM planned_events
                             WHERE certainty='Confirmed' AND status='Scheduled' AND effective_date > ? AND effective_date <= ?""", (d, end)):
        if r["employee_id"]:
            seen.add((r["employee_id"], r["headcount_delta"]))
        out.append((r["effective_date"], pop.unit(r["org_id"], d)[0], r["headcount_delta"], r["org_id"]))
    for s in pop.spells:
        for col, delta in (("hire_date", 1), ("exit_date", -1)):
            v = s[col]
            if v and d < v <= end and (s["employee_id"], delta) not in seen:
                a = pop.asg_at(s["employee_id"], d if delta < 0 else v)
                out.append((v, pop.unit(a and a["org_id"], d)[0], delta, a and a["org_id"]))
    return sorted(out)


# ------------------------------------------------------------------ cards
def c_headcount(conn, user, d, ctx):
    os_, year = ctx["os"], int(d[:4]) + 1
    hp = HP.build(conn, user, year, d)
    t = hp["total"]
    rows = os_["total"]["rows"]
    vals = [V("현재 재직", t["headcount"], "명", "ACTUAL")]
    for r in rows:
        vals.append(V(f"{r['horizon']}개월 후 · 확정 일정만", r["confirmed_hc"], "명", "CONFIRMED", f"확정 입·퇴사 {r['confirmed_change']:+d}명"))
    for r in rows:
        if r["trend_hc"] is not None:
            vals.append(V(f"{r['horizon']}개월 후 · 추세", r["trend_hc"], "명", "FORECAST",
                          f"범위 {r['low']:g}~{r['high']:g}명 (최근 {r['window']}개월 평균, 과거 오차 ±{r['mae']:g}명)"))
    meth = [m for m in t["methods"].values() if m["proj"] is not None]
    lo = min(m["proj"] for m in meth) if meth else None
    hi = max(m["proj"] for m in meth) if meth else None
    if meth:
        vals.append(V(f"{year}년 말 · 두 방식", [round(lo), round(hi)], "명", "FORECAST",
                      " · ".join(f"{m['label']} {m['proj']:g}명(과거 오차 ±{m['mae']:g})" for m in meth)))
    b = t["bridge"]
    vals.append(V(f"{year}년 말 · 충원·퇴사율 가정", b["scenario_hc"], "명", "SIMULATION",
                  f"확정 {b['confirmed']:+g} + 진행 TO × 충원율 {hp['fill_pct']['value']}% − 추가 퇴사(월 {hp['exit_pct']['value']}%)"
                  + (" · 과거 TO가 모두 충원으로 기록되어 충원율이 100%로 나옴(과대 가능)" if hp["fill_pct"]["value"] == 100 else "")))
    target, missing = t.get("target"), []
    short = target is not None and t.get("verdict") == "SHORT"
    if target is None:
        missing.append({"reason": f"{year}년 인원 목표 미입력", "need": "인원 목표 화면에서 전사·본부 목표 입력 (목표 없이는 달성 여부를 판단하지 않음)"})
        vals.append(V(f"{year}년 목표", None, "명", "ACTUAL", "미입력"))
    else:
        vals.append(V(f"{year}년 목표", target, "명", "ACTUAL"))
    r12 = rows[-1]
    action = (f"목표 대비 {t['scenario_gap']:g}명 부족 예상 → 추가 TO 약 {t['to_needed']:g}건 또는 목표 재검토 (충원율 {hp['fill_pct']['value']}% 가정)"
              if short and t.get("to_needed") is not None else
              "분기마다 실제 인원을 이 전망과 비교 (아래 '예측 검증')" if target is not None else "내년 인원 목표를 입력해 달성 가능성 점검을 켬")
    return _card(1, "headcount", "인력 규모 전망", d,
                 current=f"재직 {t['headcount']}명", rule="목표가 있고, 회의 기준 방식(또는 과거 오차가 작은 방식)의 연말 전망이 목표에 과거 오차보다 더 못 미침",
                 change=(f"12개월 후 추세 {r12['trend_hc']:g}명 (범위 {r12['low']:g}~{r12['high']:g}), " if r12["trend_hc"] is not None else "")
                 + (f"{year}년 말 {round(lo)}~{round(hi)}명" if meth else f"{year}년 말 전망 불가"),
                 when=f"3·6·12개월 후, {year}-12-31", when_date=f"{year}-12-31", flag=short, score=abs(round(t.get("scenario_gap") or 0)),
                 basis="월말 인원 추세(본부별 최근 3·6·12개월 중 과거 오차 최소) · 연말은 최근 12개월 평균과 과거 같은 달 평균 · 확정 일정은 따로 표시",
                 action=action, values=vals, missing=missing, href="headcount.html",
                 rows=[{"horizon": f"{r['horizon']}개월 ({r['date']})", "confirmed": r["confirmed_hc"], "trend": r["trend_hc"],
                        "range": f"{r['low']:g}~{r['high']:g}" if r["trend_hc"] is not None else None, "open_to": r["open_to"]} for r in rows],
                 columns=[["horizon", "시점"], ["confirmed", "확정 일정만 (확정)"], ["trend", "추세 (예측)"], ["range", "범위 (± 과거 오차)"], ["open_to", "기한 내 진행 TO"]])


def c_exit_timing(conn, user, d, ctx):
    k, pop = ctx["k"], ctx["pop"]
    ex = [r["exit_date"] for r in conn.execute("SELECT exit_date FROM employment_spells WHERE exit_date IS NOT NULL AND exit_date <= ?", (d,))]
    n = len(ex)
    by_m, by_q = Counter(int(x[5:7]) for x in ex), Counter((int(x[5:7]) - 1) // 3 + 1 for x in ex)
    a12 = add_months(d, -12)
    last12 = sum(a12 < x <= d for x in ex)
    avg = (M.headcount(conn, a12) + M.headcount(conn, d)) / 2
    rate = _pct(last12, avg)
    hc = M.headcount(conn, d)
    yrs = [y for y in ctx["att"]["by_year"] if not y["partial"] and y["rate_pct"] is not None]
    moves = _future_moves(conn, pop, d, add_months(d, 12))
    conf = [m for m in moves if m[2] < 0]
    conf90 = [m for m in conf if m[0] <= _plus(d, SOON)]
    vals = [V("최근 12개월 퇴사", last12, "명", "ACTUAL"), V("최근 12개월 퇴사율", rate, "%", "ACTUAL", "퇴사 ÷ 평균 인원"),
            V("향후 12개월 확정 퇴사", len(conf), "명", "CONFIRMED")]
    if rate is not None:
        rng = [round(min(y["rate_pct"] for y in yrs) / 100 * hc), round(max(y["rate_pct"] for y in yrs) / 100 * hc)] if yrs else None
        vals.append(V("향후 12개월 예상 퇴사", round(rate / 100 * hc), "명", "FORECAST",
                      f"최근 12개월 퇴사율 {rate}% 유지 가정 × 현재 {hc}명" + (f" · 과거 연도 퇴사율 적용 시 {rng[0]}~{rng[1]}명" if rng else "")))
    enough = n / 12 >= k
    missing = [] if enough else [{"reason": f"퇴사 기록 {n}건 (달마다 평균 {n / 12:.1f}건)이라 특정 달·분기에 몰린다고 판단할 수 없음",
                                  "need": f"달마다 평균 {k}건 이상(최소 집단 크기 기준)이 되는 더 긴 퇴사 이력"}]
    qmax = max(by_q, key=by_q.get) if by_q else None
    action = (f"확정 퇴사 {len(conf90)}명: 인수인계 일정과 후임 TO 승인 여부 확인 (조직별은 '조직별 인력 공백')" if conf90 else
              "확정된 퇴사 일정 없음 · 월별 분포는 참고용")
    return _card(2, "exit_timing", "퇴사 시기 · 예상 퇴사율", d,
                 current=f"최근 12개월 퇴사 {last12}명 · 퇴사율 {rate}%",
                 change=f"향후 12개월 확정 퇴사 {len(conf)}명" + (f", 퇴사율 유지 시 약 {round(rate / 100 * hc)}명" if rate is not None else ""),
                 when=(f"첫 확정 퇴사 {conf[0][0]}" if conf else "확정 일정 없음"), when_date=conf90[0][0] if conf90 else None,
                 flag=bool(conf90), score=len(conf90), rule="90일 안에 확정된 퇴사가 있음",
                 basis=f"전체 퇴사 {n}건의 달·분기 분포(실제) · 확정 퇴사 일정 · 최근 12개월 퇴사율" + (f" · 가장 많은 분기 {qmax}분기 {by_q[qmax]}건" if qmax and enough else ""),
                 action=action, values=vals, missing=missing, href="attrition.html",
                 rows=[{"period": f"{q}분기", "exits": by_q.get(q, 0), "share": _pct(by_q.get(q, 0), n),
                        "months": " · ".join(f"{m}월 {by_m.get(m, 0)}" for m in range(q * 3 - 2, q * 3 + 1))} for q in range(1, 5)],
                 columns=[["period", "분기"], ["exits", "퇴사 (실제, 누적)"], ["share", "비중 %"], ["months", "월별"]])


def c_early(conn, user, d, ctx):
    a, pop, months = ctx["att"], ctx["pop"], ctx["early_months"]
    e = a["early"]
    ex = [dict(r) for r in conn.execute("SELECT hire_date, exit_date FROM employment_spells WHERE exit_date IS NOT NULL AND exit_date <= ?", (d,))]
    yrs = sorted({x["exit_date"][:4] for x in ex})
    by_y = []
    for y in yrs:
        ys = [x for x in ex if x["exit_date"][:4] == y]
        early = sum(EX._months(x["hire_date"], x["exit_date"]) < months for x in ys)
        by_y.append({"year": y, "exits": len(ys), "early": early, "share": _pct(early, len(ys))})
    act = pop.active(d)
    newbies = sum(1 for s in pop.spells if s["employee_id"] in act and EX._months(s["hire_date"], d) < months)
    share = e["share_of_exits_pct"]
    flag = share is not None and share >= 30
    vals = [V("퇴사 중 조기 퇴사 비중", share, "%", "ACTUAL", f"{months}개월 미만 {e['exits_under']} / 전체 {a['total_exits']}명"),
            V("입사 코호트 조기 퇴사율", e["cohort_rate_pct"], "%", "ACTUAL", f"{e['cohort_early_exits']} / {e['cohort_hires']}명"),
            V(f"현재 입사 {months}개월 미만 재직자", newbies, "명", "ACTUAL", "조기 퇴사가 일어나는 구간에 있는 인원 (개인 예측 아님)")]
    return _card(3, "early", "조기 퇴사 · 근속연수별 퇴사", d,
                 current=f"퇴사 중 {months}개월 미만 {share}% · 코호트 기준 {e['cohort_rate_pct']}%",
                 change=" → ".join(f"{b['year']} {b['share']}%" for b in by_y[-3:] if b["share"] is not None) + " (연도별 조기 퇴사 비중)",
                 when="상시 (현재 입사 1년 미만 인원 대상)", flag=flag, score=newbies, rule="퇴사 중 조기 퇴사 비중 30% 이상 (홈 리스크와 같은 기준)",
                 basis=f"조기 퇴사 = 입사 후 {months}개월 미만 퇴사 · 근속 구간별 퇴사 수 · 표본 수 함께 표시",
                 action=(f"입사 {months}개월 미만 {newbies}명 구간의 온보딩·수습 운영 점검 (개인별 위험 판정이 아닌 제도 점검)" if flag else "현 수준 모니터링"),
                 values=vals, href="attrition.html",
                 rows=[{"bucket": t["bucket"], "exits": t["exits"], "share": _pct(t["exits"], a["total_exits"])} for t in a["tenure"]]
                 + [{"bucket": f"{b['year']}년 퇴사", "exits": b["exits"], "share": b["share"], "note": f"조기 {b['early']}명"} for b in by_y],
                 columns=[["bucket", "근속 구간 / 연도"], ["exits", "퇴사 (실제)"], ["share", "비중 % (연도 행 = 조기 비중)"], ["note", "비고"]])


def c_org_gap(conn, user, d, ctx):
    pop, k, lv = ctx["pop"], ctx["k"], ctx["leaves"]
    end = _plus(d, SOON)
    act = pop.active(d)
    u_of = {e: pop.unit(a and a["org_id"], d) for e in act for a in [pop.asg_at(e, d)]}
    hc = Counter(u for u, _ in u_of.values())
    names = {u: n for u, n in u_of.values()}
    moves = _future_moves(conn, pop, d, end)
    ex90, hi90 = Counter(), Counter()
    for _, u, delta, _o in moves:
        (ex90 if delta < 0 else hi90)[u] += 1
    on_now = _on_leave(lv, act, d)
    on_end = _on_leave(lv, act, end)
    lv_now, lv_end = Counter(u_of[e][0] for e in on_now), Counter(u_of[e][0] for e in on_end)
    over, open90 = Counter(), Counter()
    for r in conn.execute(f"SELECT org_id, target_start_date FROM requisitions WHERE status IN ({','.join('?' * len(OPEN))})", OPEN):
        u = pop.unit(r["org_id"], d)[0]
        if r["target_start_date"] and r["target_start_date"] <= d:
            over[u] += 1
        elif r["target_start_date"] and r["target_start_date"] <= end:
            open90[u] += 1
    proj = {u["unit"]: u["rows"][-1] for u in ctx["os"]["units"]}
    rows, flagged = [], []
    for u in sorted(hc, key=lambda x: -hc[x]):
        small = hc[u] < k
        avail_now = hc[u] - lv_now[u]
        avail_end = hc[u] - ex90[u] + hi90[u] - lv_end[u]
        drop = avail_now - avail_end
        f = drop >= 2 or (hc[u] and drop / hc[u] >= 0.10 and drop >= 1)
        p = proj.get(u) or {}
        row = {"unit": names[u], "hc": hc[u], "exits90": ex90[u], "hires90": hi90[u],
               "leave_now": "n<%d" % k if small else lv_now[u],
               "leave_end": "n<%d" % k if small else lv_end[u],
               "avail": "소규모" if small else avail_end, "drop": "소규모" if small else drop,
               "overdue_to": over[u], "open_to90": open90[u], "trend12": p.get("trend_hc")}
        rows.append(row)
        if f and not small:
            flagged.append((names[u], drop))
    tot_drop = sum(x for _, x in flagged)
    vals = [V("90일 내 확정 퇴사", sum(ex90.values()), "명", "CONFIRMED"), V("90일 내 확정 입사", sum(hi90.values()), "명", "CONFIRMED"),
            V("가용 인원 감소 조직", len(flagged), "개", "CONFIRMED", "확정 일정 기준")]
    vals.insert(0, V("현재 휴직 중", len(on_now), "명", "ACTUAL"))
    vals.append(V("목표일이 지난 미충원 TO", sum(over.values()), "건", "ACTUAL"))
    return _card(4, "org_gap", "조직별 인력 공백 · 구성 변화", d,
                 current=f"본부 {len(hc)}개 · 현재 휴직 {len(on_now)}명",
                 change=("90일 후 가용 인원 감소: " + ", ".join(f"{n} −{x}명" for n, x in flagged[:4])) if flagged else "90일 내 가용 인원이 크게 줄어드는 본부 없음",
                 when=f"{d} ~ {end}", when_date=end if flagged else None, flag=bool(flagged), score=tot_drop,
                 rule="90일 후 가용 인원(확정 퇴사·입사, 승인된 휴직 반영)이 지금보다 2명 이상 또는 10% 이상 줄어듦",
                 basis="가용 인원 = 재직 − 휴직 중, 90일 후 = 재직 − 확정 퇴사 + 확정 입사 − 그날 휴직 중 (승인된 휴직만, 새 휴직은 예측하지 않음)",
                 action=("감소 본부: 업무 재배분, 후임 TO 승인, 복귀 일정 확인" if flagged else "분기별 본부 인원과 진행 TO 점검"),
                 values=vals, href="headcount.html", rows=rows,
                 columns=[["unit", "본부"], ["hc", "재직 (실제)"], ["leave_now", "휴직 중 (실제)"], ["exits90", "90일 퇴사 (확정)"], ["hires90", "90일 입사 (확정)"],
                          ["leave_end", "90일 후 휴직 (확정)"], ["avail", "90일 후 가용 (확정)"], ["drop", "가용 감소"], ["overdue_to", "기한 지난 TO"],
                          ["open_to90", "90일 내 목표 TO"], ["trend12", "12개월 후 추세 (예측)"]])


AGE = [("30세 미만", 0, 30), ("30대", 30, 40), ("40대", 40, 50), ("50세 이상", 50, 200)]
TEN = [("1년 미만", 0, 12), ("1–3년", 12, 36), ("3–5년", 36, 60), ("5년 이상", 60, 10**6)]
DEG = {"Bachelor": 1, "Master": 2, "PhD": 3}
DEG_KO = {1: "학사", 2: "석사", 3: "박사", 0: "미확인"}


def c_composition(conn, user, d, ctx):
    pop, k = ctx["pop"], ctx["k"]
    prof = {r["employee_id"]: dict(r) for r in conn.execute("SELECT employee_id, gender, birth_date FROM employee_profiles")}
    edu = defaultdict(int)
    edu_rows = [dict(r) for r in conn.execute("SELECT employee_id, degree, end_date FROM education")]
    hire = {s["employee_id"]: s["hire_date"] for s in pop.spells}
    points = [add_months(d, -24), add_months(d, -12), d]

    def dist(at):
        act = pop.active(at)
        ed = defaultdict(int)
        for r in edu_rows:
            if r["employee_id"] in act and (r["end_date"] is None or r["end_date"] <= at):
                ed[r["employee_id"]] = max(ed[r["employee_id"]], DEG.get(r["degree"], 0))
        out = {"n": len(act), "성별": Counter(), "연령": Counter(), "학력": Counter(), "근속": Counter()}
        for e in act:
            p = prof.get(e) or {}
            out["성별"]["여성" if p.get("gender") == "F" else "남성" if p.get("gender") == "M" else "미확인"] += 1
            b = p.get("birth_date")
            age = EX._months(b, at) / 12 if b else None
            out["연령"][next((n for n, lo, hi in AGE if lo <= age < hi), "미확인") if age is not None else "미확인"] += 1
            out["학력"][DEG_KO[ed.get(e, 0)]] += 1
            t = EX._months(hire[e], at)
            out["근속"][next(n for n, lo, hi in TEN if lo <= t < hi)] += 1
        return out
    D = [dist(p) for p in points]
    order = {"성별": ["여성", "남성", "미확인"], "연령": [a[0] for a in AGE] + ["미확인"], "학력": ["학사", "석사", "박사", "미확인"], "근속": [t[0] for t in TEN]}
    rows, moves = [], []
    for dim, cats in order.items():
        for c in cats:
            ns = [x[dim].get(c, 0) for x in D]
            if not any(ns):
                continue
            sh = [None if n < k else _pct(n, x["n"]) for n, x in zip(ns, D)]
            rows.append({"dim": dim, "cat": c, "p24": sh[0], "p12": sh[1], "now": sh[2], "n": ns[2] if ns[2] >= k else f"n<{k}",
                         "chg": round(sh[2] - sh[1], 1) if sh[2] is not None and sh[1] is not None else None})
            if rows[-1]["chg"] is not None and c != "미확인":
                moves.append((abs(rows[-1]["chg"]), dim, c, rows[-1]["chg"]))
    moves.sort(reverse=True)
    fem = next((r for r in rows if r["cat"] == "여성"), None)
    vals = [V("재직 인원", D[2]["n"], "명", "ACTUAL"), V("여성 비중", fem and fem["now"], "%", "ACTUAL", f"12개월 전 {fem and fem['p12']}%")]
    vals += [V(f"{dim} · {c} (12개월 변화)", ch, "%p", "ACTUAL") for _, dim, c, ch in moves[:3]]
    return _card(5, "composition", "성비 · 연령 · 학력 · 근속 구성 변화", d,
                 current=f"여성 {fem and fem['now']}% · 재직 {D[2]['n']}명",
                 change=("12개월 사이 가장 큰 변화: " + ", ".join(f"{dim} {c} {ch:+.1f}%p" for _, dim, c, ch in moves[:3])) if moves else "변화 없음",
                 when=f"{points[0]} · {points[1]} · {d} 비교", flag=False,
                 basis=f"각 시점 재직자 구성비 (실제). {k}명 미만 칸은 비율 비공개. 입사 예정자의 성별·연령은 추정하지 않음",
                 action="채용 계획·근속 구성을 연 1회 경영진과 검토 (구성 변화는 원인 판정이 아님)", values=vals, href="summary.html", rows=rows,
                 columns=[["dim", "구분"], ["cat", "항목"], ["p24", f"{points[0]} %"], ["p12", f"{points[1]} %"], ["now", f"{d} %"], ["n", "현재 인원"], ["chg", "12개월 변화 %p"]])


def c_leave(conn, user, d, ctx):
    pop, lv, k = ctx["pop"], ctx["leaves"], ctx["k"]
    act = pop.active(d)
    end = _plus(d, SOON)
    now = _on_leave(lv, act, d)
    ret90 = sorted(x["ret"] for x in lv if x["employee_id"] in now and x["ret"] and x["ret"] <= end and x["start_date"] <= d)
    st90 = sorted(x["start_date"] for x in lv if x["employee_id"] in act and d < x["start_date"] <= end)
    pm = 0.0
    horizon = add_months(d, 12)
    for x in lv:
        if x["employee_id"] in act and (x["ret"] is None or x["ret"] > d) and x["start_date"] < horizon:
            a, b = max(x["start_date"], d), min(x["ret"] or horizon, horizon)
            pm += max(0, _days(a, b)) / 30.4
    months = [add_months(d, i)[:7] for i in range(0, 7)]
    rows = []
    for m in months[1:]:
        me = add_months(d, months.index(m))
        rows.append({"month": m, "on_leave": len(_on_leave(lv, act, me)),
                     "returns": sum(x["ret"][:7] == m for x in lv if x["employee_id"] in act and x["ret"] and x["ret"] > d),
                     "starts": sum(x["start_date"][:7] == m for x in lv if x["employee_id"] in act and x["start_date"] > d)})
    first = min(ret90 + st90) if ret90 or st90 else None
    vals = [V("현재 휴직 중", len(now), "명", "ACTUAL"), V("90일 내 복귀 예정", len(ret90), "명", "CONFIRMED"),
            V("90일 내 휴직 시작 예정", len(st90), "명", "CONFIRMED"), V("향후 12개월 휴직 인원·월", round(pm, 1), "인·월", "CONFIRMED", "승인된 일정 기준 업무 공백 규모")]
    return _card(6, "leave", "휴직 · 복직 일정에 따른 업무 공백", d,
                 current=f"휴직 중 {len(now)}명", change=f"90일 내 복귀 {len(ret90)}명 · 휴직 시작 {len(st90)}명 · 12개월 공백 {pm:.1f}인·월",
                 when=f"첫 일정 {first}" if first else "90일 내 일정 없음", when_date=first, flag=bool(first), score=len(ret90) + len(st90),
                 rule="90일 안에 승인된 복귀 또는 휴직 시작이 있음",
                 basis="승인된 휴직 기록(시작일, 복귀 예정일)만 사용 · 휴직 종류는 표시하지 않음 · 새 휴직 발생은 예측하지 않음",
                 action=("복귀 예정자: 2주 전 배치·업무 인계 계획 확인 / 휴직 시작: 대체 인력 또는 업무 분장 확정" if first else "일정 변동 시 갱신"),
                 values=vals, href="leave.html", rows=rows,
                 columns=[["month", "월"], ["on_leave", "월말 휴직 중 (확정)"], ["returns", "복귀 (확정)"], ["starts", "휴직 시작 (확정)"]])


def c_recruit(conn, user, d, ctx):
    prob = {}
    for st, key in (("Offer", "offer_probability"), ("Interview", "interview_probability"), ("Sourcing", "sourcing_probability")):
        try:
            prob[st] = float(setting(conn, key))
        except KeyError:
            prob[st] = None
    reach = {}
    for r in conn.execute("SELECT requisition_id, stage, MIN(event_date) dt FROM candidate_stage_events WHERE stage IN ('Interview','Offer','Accepted') GROUP BY 1,2"):
        reach[(r["requisition_id"], r["stage"])] = r["dt"]
    det = {r["requisition_id"]: dict(r) for r in conn.execute("SELECT requisition_id, recruiting_started_date, actual_start_date FROM requisition_details")}
    reqs = [dict(r) for r in conn.execute("SELECT requisition_id, status, target_start_date, expected_start_date FROM requisitions")]

    def at(rid, st):
        return det.get(rid, {}).get("recruiting_started_date") if st == "Sourcing" else reach.get((rid, st))
    med = {}
    for st in ("Sourcing", "Interview", "Offer", "Accepted"):
        xs = [_days(at(r["requisition_id"], st), det[r["requisition_id"]]["actual_start_date"]) for r in reqs
              if r["status"] == "Filled" and at(r["requisition_id"], st) and (det.get(r["requisition_id"]) or {}).get("actual_start_date")]
        med[st] = (statistics.median(xs), len(xs)) if xs else (None, 0)
    open_ = [r for r in reqs if r["status"] in OPEN]
    cnt = Counter(r["status"] for r in open_)
    late, overdue, past, exp_by_m = 0, 0, 0, Counter()
    first_late = None
    for r in open_:
        if r["target_start_date"] and r["target_start_date"] <= d:
            overdue += 1
        if r["status"] == "Accepted":
            e = r["expected_start_date"] or r["target_start_date"]
        else:
            s, (m, _) = at(r["requisition_id"], r["status"]), med[r["status"]]
            e = _plus(s, int(m)) if s and m is not None else None
            if e and e < d:                      # already past the usual time for its stage
                past += 1
                e = d
        if e:
            exp_by_m[e[:7]] += 1
        if e and r["target_start_date"] and e > r["target_start_date"]:
            late += 1
            first_late = min(first_late or r["target_start_date"], r["target_start_date"])
    accepted = cnt.get("Accepted", 0)
    sim = accepted + sum((prob.get(s) or 0) * cnt.get(s, 0) for s in ("Offer", "Interview", "Sourcing")) if all(prob.values()) else None
    vals = [V("진행 중 TO", len(open_), "건", "ACTUAL", " · ".join(f"{s} {cnt.get(s, 0)}" for s in OPEN)),
            V("수락 완료 (입사 예정)", accepted, "명", "CONFIRMED"),
            V("목표일보다 늦을 것으로 보이는 TO", late, "건", "FORECAST", "과거 충원 TO의 단계별 '도달 → 입사' 중앙값 일수 기준"),
            V("목표일이 지난 미충원 TO", overdue, "건", "ACTUAL"),
            V("단계별 평소 소요일을 이미 넘긴 TO", past, "건", "ACTUAL", "현재 단계 도달일 + 과거 중앙값 일수 < 기준일")]
    if sim is not None:
        vals.append(V("예상 충원 (가정 확률)", round(sim, 1), "명", "SIMULATION",
                      "수락 + 오퍼×" + str(prob["Offer"]) + " + 면접×" + str(prob["Interview"]) + " + 소싱×" + str(prob["Sourcing"]) + " (설정된 가정값)"))
    missing = [{"reason": "과거 TO가 모두 '충원 완료'로만 기록되어 있어(중단·취소 이력 없음) 실제 충원 확률을 데이터로 계산할 수 없음",
                "need": "중단·취소·보류된 TO 이력 (상태 변경 이력)"}]
    return _card(7, "recruit", "채용 목표 달성 · 예상 충원 시점", d,
                 current=f"진행 중 TO {len(open_)}건 (수락 {accepted})",
                 change=(f"가정 확률 적용 시 약 {sim:.1f}명 충원" if sim is not None else "충원 확률 가정 없음") + f" · 목표일보다 늦을 TO {late}건",
                 when=f"가장 이른 지연 예상 TO 목표일 {first_late}" if first_late else "지연 예상 없음", when_date=first_late,
                 flag=late > 0 or overdue > 0, score=late + overdue, rule="목표 입사일이 지났거나, 과거 소요기간으로 보아 목표일보다 늦을 TO가 있음",
                 basis="단계별 소요일 중앙값: " + ", ".join(f"{s} {m:.0f}일(n={n})" for s, (m, n) in med.items() if m is not None)
                 + " · 수락 건은 입사 예정일(확정)",
                 action=(f"지연 예상 {late}건: 목표일 조정 또는 채널 추가를 채용 회의에서 결정" if late else "진행 단계별 주간 점검"),
                 values=vals, missing=missing, href="recruiting.html",
                 rows=[{"month": m, "n": n} for m, n in sorted(exp_by_m.items())], columns=[["month", "예상 입사 월 (예측·확정)"], ["n", "TO 수"]])


def c_cost(conn, user, d, ctx):
    s = SC.build(conn, d, True, 12)
    cur = s.get("current_monthly_krw")
    b, o, c = (s["scenarios"][x]["monthly_krw"] for x in ("base", "optimistic", "conservative"))
    vals = [V("현재 월 인건비 (연봉 기반)", cur, "KRW", "ACTUAL", "기본연봉 + 목표 PBB ÷ 12, 실지급액 아님"),
            V("1인당 월 인건비", s.get("avg_monthly_per_head_krw"), "KRW", "ACTUAL")]
    for i in (2, 5, 11):
        vals.append(V(f"{i + 1}개월 후 월 인건비 · 기준", b[i], "KRW", "FORECAST",
                      f"범위 {won(min(o[i], c[i]), short=True)}~{won(max(o[i], c[i]), short=True)} (낙관·보수 입·퇴사율), 현재 보상 수준·인상 없음"))
    chg = _pct(b[-1] - cur, cur) if cur else None
    return _card(8, "cost", "인건비 전망 · 예산 초과 가능성", d, perm="analytics.comp",
                 current=f"월 인건비(연봉 기반) {won(cur)}", change=f"12개월 후 기준 시나리오 {won(b[-1])} ({chg:+.1f}%)" if chg is not None else "",
                 when="3·6·12개월 후", flag=False, basis="시나리오 인원(최근 입·퇴사율) × 현재 1인당 평균 보상 · 인상률은 가정 입력 시에만 반영(인건비 탭)",
                 action="재무와 연간·조직별 인건비 예산 입력 경로를 정해 초과 여부 점검을 켬", values=vals, href="laborcost.html",
                 missing=[{"reason": "인건비 예산(연간·조직별)이 없어 예산 초과 가능성을 판단하지 않음", "need": "연간·조직별 인건비 예산"},
                          {"reason": "급여 실지급 데이터가 없어 연봉 기반 추정만 가능", "need": "월별 급여 지급액(급여대장 집계)"}])


EXP = [("3년 미만", 0, 36), ("3–7년", 36, 84), ("7–12년", 84, 144), ("12년 이상", 144, 10**6)]


def c_pay_equity(conn, user, d, ctx):
    k = ctx["k"]
    P = LC.people(conn, d, attrs=True)
    grp = defaultdict(list)
    for p in P.values():
        grp[(p["function"], p["position"])].append(p)
    rows, pairs_all, involved, spreads = [], 0, 0, []
    for (fn, pos), ps in sorted(grp.items()):
        if len(ps) < k:
            rows.append({"group": f"{fn} · {pos}", "n": f"n<{k}", "pairs": None, "people": None, "spread": None})
            continue
        inv, who = 0, set()
        for i, a in enumerate(ps):
            for j, b in enumerate(ps):
                if a["exp_months"] - b["exp_months"] >= 24 and a["base_krw"] < b["base_krw"]:
                    inv += 1
                    who |= {i, j}
        bands = defaultdict(list)
        for p in ps:
            bands[next(n for n, lo, hi in EXP if lo <= p["exp_months"] < hi)].append(p["base_krw"])
        sp = [((max(v) - min(v)) / statistics.median(v) * 100) for v in bands.values() if len(v) >= k]
        spreads += sp
        pairs_all += inv
        involved += len(who)
        rows.append({"group": f"{fn} · {pos}", "n": len(ps), "pairs": inv, "people": len(who), "spread": round(max(sp), 1) if sp else None})
    flag = pairs_all > 0
    vals = [V("비교 집단 (n≥%d)" % k, sum(1 for r in rows if r["pairs"] is not None), "개", "ACTUAL"),
            V("연봉 역전 쌍", pairs_all, "쌍", "ACTUAL", "같은 기능·직책에서 경력 2년 이상 많은데 기본연봉이 낮은 경우"),
            V("역전에 포함된 인원", involved, "명", "ACTUAL"),
            V("같은 경력 구간 내 최대 편차", round(max(spreads), 1) if spreads else None, "%", "ACTUAL", "(최대 − 최소) ÷ 중앙값, 구간 n≥%d" % k)]
    return _card(9, "pay_equity", "동일 직군·경력 보상 편차 · 연봉 역전", d, perm="analytics.comp",
                 current=f"역전 {pairs_all}쌍 · 포함 인원 {involved}명", change="다음 연봉 조정에서 검토할 대상 규모",
                 when="다음 연봉 조정 전 (일정 미등록)", flag=flag, score=involved,
                 rule="같은 기능·직책 집단(n≥%d)에서 경력이 2년 이상 많은 사람이 기본연봉이 더 낮은 쌍이 있음" % k,
                 basis="재직자 기본연봉(원화 환산) · 경력 = 입사 전 경력 + 재직기간 · 기능 = 소속 조직 기능, 직책 = 조직장/구성원 · 개인 이름·금액은 표시하지 않음",
                 action="보상 담당이 역전 집단을 연봉 조정 검토 목록에 올리고 사유(직무·성과)를 확인", values=vals, href="perfcomp.html", rows=rows,
                 columns=[["group", "기능 · 직책"], ["n", "인원"], ["pairs", "역전 쌍"], ["people", "포함 인원"], ["spread", "경력 구간 내 최대 편차 %"]],
                 missing=[{"reason": "공식 직군·레벨 체계가 없어 '기능 + 직책'으로 비교 집단을 근사함", "need": "직군·직무 레벨(Job family / level) 체계"}])


def c_grades(conn, user, d, ctx):
    k, pop = ctx["k"], ctx["pop"]
    gs = setting(conn, "review_grade_scale").split(",")
    revs = [dict(r) for r in conn.execute("""SELECT p.year, p.status, p.final_grade, r.org_id_at_review, r.period_end FROM performance_reviews p
                                             LEFT JOIN review_details r USING(review_id)""")]
    years = sorted({r["year"] for r in revs})
    done = [y for y in years if all(r["status"] == "FINAL" for r in revs if r["year"] == y)]
    if not done:
        return None
    Y = done[-1]
    prev = done[-2] if len(done) > 1 else None

    def dist(y):
        xs = [r["final_grade"] for r in revs if r["year"] == y and r["final_grade"]]
        return Counter(xs), len(xs)
    cy, ny = dist(Y)
    top = gs[:2]
    top_y = _pct(sum(cy[g] for g in top), ny)
    cp, npv = dist(prev) if prev else (Counter(), 0)
    top_p = _pct(sum(cp[g] for g in top), npv) if prev else None
    by_u = defaultdict(list)
    for r in revs:
        if r["year"] == Y and r["final_grade"]:
            by_u[pop.unit(r["org_id_at_review"], r["period_end"] or f"{Y}-12-31")[1]].append(r["final_grade"])
    rows = []
    for u, xs in sorted(by_u.items(), key=lambda x: -len(x[1])):
        sh = _pct(sum(g in top for g in xs), len(xs)) if len(xs) >= k else None
        rows.append({"unit": u, "n": len(xs) if len(xs) >= k else f"n<{k}", "top": sh, "diff": round(sh - top_y, 1) if sh is not None else None,
                     **{g: (_pct(xs.count(g), len(xs)) if len(xs) >= k else None) for g in gs}})
    dev = max((r for r in rows if r["diff"] is not None), key=lambda r: abs(r["diff"]), default=None)
    cur = [r for r in revs if r["year"] == years[-1]]
    comp = _pct(sum(r["status"] == "FINAL" for r in cur), len(cur)) if years[-1] != Y else 100.0
    guide = conn.execute("SELECT 1 FROM review_calibration_guides WHERE year=?", (years[-1],)).fetchone()
    ongoing = years[-1] != Y
    vals = [V(f"{Y}년 {'+'.join(top)} 비중", top_y, "%", "ACTUAL", f"확정 {ny}건")]
    if top_p is not None:
        vals.append(V(f"{prev}년 {'+'.join(top)} 비중", top_p, "%", "ACTUAL"))
    vals += [V(f"{Y}년 {g} 비중", _pct(cy[g], ny), "%", "ACTUAL") for g in gs]
    if dev:
        vals.append(V("회사 평균과 가장 큰 차이 (본부)", dev["diff"], "%p", "ACTUAL", dev["unit"]))
    if ongoing:
        vals.append(V(f"{years[-1]}년 평가 확정률", comp, "%", "ACTUAL"))
    missing = [] if guide else [{"reason": f"{years[-1]}년 등급 배분 가이드가 없어 '쏠림' 여부를 판정하지 않음 (분포·조직 간 차이만 표시)",
                                 "need": "평가 연도별 등급 배분 가이드 (캘리브레이션 화면)"}]
    return _card(10, "grades", "평가 등급 쏠림 · 조직별 편차", d, perm="analytics.comp|performance.manage",
                 current=f"{Y}년 {'+'.join(top)} {top_y}%" + (f" (전년 {top_p}%)" if top_p is not None else ""),
                 change=(f"조직 간 최대 차이 {dev['unit']} {dev['diff']:+.1f}%p" if dev else "비교 가능한 본부 없음"),
                 when=(f"{years[-1]}년 평가 확정 전 (현재 {comp}%)" if ongoing else "다음 평가 주기"), flag=ongoing,
                 score=sum(1 for r in rows if r["diff"] is not None and abs(r["diff"]) >= 15), rule=f"{years[-1]}년 평가가 진행 중 (확정 전 캘리브레이션에서 분포 확인)",
                 basis=f"최근 전원 확정 연도({Y}) 확정 등급 · 본부 = 평가 당시 소속 · {k}명 미만 본부 비공개 · 등급과 보상의 연결 규칙은 만들지 않음",
                 action=("캘리브레이션 회의에 본부별 분포 차이를 사전 공유 (차이가 곧 문제라는 뜻은 아님)" if ongoing else "다음 주기 캘리브레이션 자료로 보관"),
                 values=vals, missing=missing, href="perfcomp.html", rows=rows,
                 columns=[["unit", "본부"], ["n", "확정 인원"], ["top", f"{'+'.join(top)} %"], ["diff", "회사 대비 %p"], *[[g, f"{g} %"] for g in gs]])


def c_span(conn, user, d, ctx):
    pop = ctx["pop"]
    tree = pop.tree
    types = tree.types

    def spans(at):
        act = pop.active(at)
        orgc = Counter(a["org_id"] for e in act for a in [pop.asg_at(e, at)] if a)
        lead = [dict(r) for r in conn.execute("""SELECT org_id, employee_id, role FROM org_leadership WHERE role IN ('Team Lead','Group Lead')
                                                 AND valid_from <= ? AND (valid_to IS NULL OR ? < valid_to)""", (at, at))]
        led = {r["org_id"] for r in lead}
        out = {}
        for r in lead:
            if r["employee_id"] not in act:
                continue
            n = orgc.get(r["org_id"], 0) - (1 if (pop.asg_at(r["employee_id"], at) or {}).get("org_id") == r["org_id"] else 0)
            if r["role"] == "Group Lead":
                kids = [o for o, vs in tree.vers.items() if (tree.at(o, at) or [None] * 3)[2] == r["org_id"] and o in led]
                n += len(kids)
            out[r["org_id"]] = n
        empty = [o for o, c in orgc.items() if c and types.get(o) == "TEAM" and o not in led]
        return out, empty
    now, empty = spans(d)
    then, _ = spans(add_months(d, -12))
    moves = _future_moves(conn, pop, d, _plus(d, SOON))
    after = dict(now)
    for _, _, delta, org in moves:
        if org in after:
            after[org] += delta
    xs = list(now.values())
    rows = [{"org": (tree.at(o, d) or [None, o])[1], "type": "본부" if types.get(o) == "GROUP" else "팀", "now": n, "then": then.get(o), "after": after.get(o)}
            for o, n in sorted(now.items(), key=lambda x: -x[1])]
    vals = [V("조직장 1인당 구성원 (중앙값)", statistics.median(xs) if xs else None, "명", "ACTUAL", f"조직장 {len(xs)}명"),
            V("최대", max(xs) if xs else None, "명", "ACTUAL"),
            V("12개월 전 중앙값", statistics.median(list(then.values())) if then else None, "명", "ACTUAL"),
            V("조직장 없는 팀", len(empty), "개", "ACTUAL")]
    return _card(11, "span", "관리자 1인당 구성원 수", d,
                 current=f"중앙값 {vals[0]['value']}명 · 최대 {vals[1]['value']}명", change=f"12개월 전 중앙값 {vals[2]['value']}명 · 90일 확정 일정 반영 후 표 참조",
                 when="상시", flag=bool(empty), score=len(empty), rule="구성원이 있는데 조직장이 지정되지 않은 팀이 있음",
                 basis="조직장(팀장·본부장) 기준: 팀장 = 팀 소속 인원 − 본인, 본부장 = 본부 직속 인원 + 산하 팀장 · 직속 상사(보고 라인) 정보는 없음",
                 action=(f"조직장 없는 팀 {len(empty)}개: 조직장 지정 또는 조직 통합 검토" if empty else "구성원 수가 큰 조직은 조직 설계 회의에서 확인"),
                 values=vals, href="org.html", rows=rows, columns=[["org", "조직"], ["type", "구분"], ["now", "현재 (실제)"], ["then", "12개월 전 (실제)"], ["after", "90일 후 (확정 반영)"]],
                 missing=[{"reason": "직원별 직속 상사 기록과 조직장 교체 이력이 없어 실제 보고 라인 기준 관리 폭과 그 변화는 계산하지 않음",
                           "need": "직원별 직속 상사(보고 라인) 이력"}])


def c_jobs(conn, user, d, ctx):
    pop, lv, k = ctx["pop"], ctx["leaves"], ctx["k"]
    act = pop.active(d)
    job = {e: (pop.asg_at(e, d) or {}).get("job_title") or "미확인" for e in act}
    cnt = Counter(job.values())
    end = _plus(d, SOON)
    leaving = {s["employee_id"] for s in pop.spells if s["exit_date"] and d < s["exit_date"] <= end}
    leaving |= {r[0] for r in conn.execute("""SELECT employee_id FROM planned_events WHERE event_type='Planned exit' AND certainty='Confirmed'
                                              AND status='Scheduled' AND effective_date > ? AND effective_date <= ?""", (d, end)) if r[0]}
    away = leaving | _on_leave(lv, act, end)
    zero = [j for j, n in cnt.items() if all(e in away for e in act if job[e] == j)]
    single = [j for j, n in cnt.items() if n == 1]
    sk = Counter(r[0] for r in conn.execute("SELECT skill, employee_id FROM employee_skills WHERE level >= 3") if r[1] in act)
    allsk = {r[0] for r in conn.execute("SELECT DISTINCT skill FROM employee_skills")}
    thin = [s for s in allsk if sk.get(s, 0) <= 1]
    verified = conn.execute("SELECT COUNT(*) FROM employee_skills WHERE verified=1").fetchone()[0]
    top = cnt.most_common(1)[0] if cnt else ("-", 0)
    vals = [V("직무명 수", len(cnt), "개", "ACTUAL"), V("가장 많은 직무 비중", _pct(top[1], len(act)), "%", "ACTUAL", f"{top[1]}명"),
            V("1인 직무", len(single), "개", "ACTUAL", "그 직무를 맡은 재직자가 1명"),
            V("90일 내 담당자가 0명이 되는 직무", len(zero), "개", "CONFIRMED", "확정 퇴사 · 승인된 휴직 기준"),
            V("숙련(3단계 이상) 보유자 1명 이하 기술", len(thin), "개", "ACTUAL", f"전체 기술 {len(allsk)}개 · 자기 기재" + ("" if verified else ", 검증 기록 없음"))]
    by_n = Counter(min(n, 5) for n in cnt.values())
    return _card(12, "jobs", "직무별 인력 집중도 · 1인 직무", d,
                 current=f"직무 {len(cnt)}개 중 1인 직무 {len(single)}개", change=f"90일 내 담당자 0명 직무 {len(zero)}개 (확정 일정)",
                 when=f"{d} ~ {end}", when_date=end if zero else None, flag=bool(zero), score=len(zero),
                 rule="확정 퇴사(·승인 휴직)로 90일 안에 담당자가 없어지는 직무가 있음",
                 basis="현재 주소속 직무명 기준 · 기술은 숙련 3단계 이상 보유 기록 · 직무명은 표시하지 않음(1인 직무는 개인을 특정함)",
                 action=("담당자가 없어지는 직무: 인수인계 대상과 임시 담당자 지정" if zero else "1인 직무의 업무 문서화·백업 담당 지정 여부 점검"),
                 values=vals, href="employees.html",
                 rows=[{"holders": f"{n}명" if n < 5 else "5명 이상", "jobs": by_n[n]} for n in sorted(by_n)], columns=[["holders", "직무당 담당 인원"], ["jobs", "직무 수 (실제)"]],
                 missing=[{"reason": "핵심 직무 지정과 승계 후보 정보가 없어 '대체 인력 부족' 여부는 판단하지 않음 (1인 직무 수까지만)",
                           "need": "핵심 직무 목록, 직무별 승계(대체) 후보"}] + ([] if verified else [{"reason": "기술 보유 기록이 모두 미검증(자기 기재)", "need": "기술 검증(관리자 확인) 기록"}]))


def c_expiry(conn, user, d, ctx):
    pop = ctx["pop"]
    act = pop.active(d)
    end90, horizon = _plus(d, SOON), add_months(d, 24)
    parts, vals, first = {}, [], []
    v = sorted(r[1] for r in conn.execute("SELECT employee_id, visa_expiry FROM restricted_personal WHERE visa_expiry IS NOT NULL") if r[0] in act and r[1] > d)
    parts["비자"] = v
    vals += [V("비자 90일 내 만료", sum(x <= end90 for x in v), "명", "CONFIRMED"), V("비자 24개월 내 만료", sum(x <= horizon for x in v), "명", "CONFIRMED")]
    first += [x for x in v if x <= end90]
    m = sorted(r[1] for r in conn.execute("SELECT employee_id, planned_end_date FROM military_service WHERE planned_end_date IS NOT NULL") if r[0] in act and r[1] > d)
    parts["전문연구요원 등 복무"] = m
    vals += [V("복무 90일 내 만료", sum(x <= end90 for x in m), "명", "CONFIRMED")]
    first += [x for x in m if x <= end90]
    qs = []
    y, q = int(d[:4]), (int(d[5:7]) - 1) // 3 + 1
    for _ in range(8):
        qs.append((y, q))
        y, q = (y + 1, 1) if q == 4 else (y, q + 1)
    rows = [{"q": f"{y}년 {q}분기", **{k_: sum(int(x[:4]) == y and (int(x[5:7]) - 1) // 3 + 1 == q for x in xs) for k_, xs in parts.items()}} for y, q in qs]
    w = min(first) if first else None
    n90 = sum(v["value"] for v in vals if "90일" in v["label"])
    missing = [{"reason": "전원 정규직이며 계약 종료일 칸이 없어 계약 만료 일정은 표시할 수 없음", "need": "계약직 여부와 계약 종료일"}]
    missing.append({"reason": "복무 유형(전문연구요원·산업기능요원)과 복무 상태가 비어 있어 유형 구분 없이 종료 예정일만 표시", "need": "복무 유형·상태, 편입 가능 인원(TO)"})
    return _card(13, "expiry", "계약 · 비자 · 전문연구요원 복무 만료", d,
                 current=" · ".join(f"{k_} 만료 예정 {len(xs)}명" for k_, xs in parts.items()), change=f"90일 내 만료 {n90}명",
                 when=f"첫 만료 {w}" if w else "90일 내 만료 없음", when_date=w, flag=bool(w), score=n90, rule="90일 안에 만료되는 비자·복무가 있음",
                 basis="재직자의 비자 만료일 · 복무 종료 예정일 (제한 정보라 인원 수만 표시, 개인별 목록은 제한 화면) · 법적 판단 아님",
                 action=("만료 예정자: 연장·전환 서류 일정과 대체 인력 계획 확인 (담당자 화면에서 개인별 처리)" if w else "분기별 만료 예정 점검"),
                 values=vals, missing=missing, href="employees.html", rows=rows, columns=[["q", "분기"], *[[k_, f"{k_} (확정)"] for k_ in parts]])


CARDS = [c_headcount, c_exit_timing, c_early, c_org_gap, c_composition, c_leave, c_recruit, c_cost, c_pay_equity, c_grades, c_span, c_jobs, c_expiry]


def _allowed(user: Principal, perm: str) -> bool:
    return any(user.can(p) for p in perm.split("|"))


def build(conn, user: Principal) -> dict:
    d = PE.business_date(conn)
    k = int(setting(conn, "min_group_size_sensitive"))
    em = int(setting(conn, "early_exit_months"))
    ctx = {"k": k, "early_months": em, "pop": _Pop(conn), "os": OS.build(conn, d), "leaves": _leaves(conn),
           "att": EX.attrition(conn, d, k=k, early_months=em)}
    perms = {c_cost: "analytics.comp", c_pay_equity: "analytics.comp", c_grades: "analytics.comp|performance.manage"}
    cards = []
    for fn in CARDS:
        if fn in perms and not _allowed(user, perms[fn]):
            continue
        c = fn(conn, user, d, ctx)
        if c:
            cards.append(c)
    order = {"PRIORITY": 0, "PREPARE": 1, "LONG_TERM": 2}
    ranked = sorted(cards, key=lambda c: (order[c["section"]], -c["score"], c["no"]))
    top = [c for c in ranked if c["section"] != "LONG_TERM"][:5]
    if len(top) < 3:
        top += [c for c in ranked if c["section"] == "LONG_TERM"][:3 - len(top)]
    out = {"as_of": d, "kinds": KINDS, "sections": SECTIONS, "rules": RULES, "min_group": k, "cards": cards, "top": [c["id"] for c in top],
           "gaps": [{"card": c["title"], **m} for c in cards for m in c["missing"]],
           "validation": validation(conn, d), "data_note": "100% 합성 데이터 (가상 회사)", "ai_available": _ai_on(),
           "notes": ["개인별 퇴사·휴직 가능성은 추측하지 않음: 조직 단위 집계와 확정된 일정만 사용",
                     "예측은 과거 흐름이 이어진다는 가정이며 인과·통계적 유의성을 주장하지 않음",
                     f"{k}명 미만 집단은 비율을 공개하지 않음"]}
    import json
    if re.search(r"NX\d{4}", json.dumps(out, ensure_ascii=False)):
        raise RuntimeError("outlook contains an employee id")
    return out


def _ai_on() -> bool:
    from . import insight as INS
    return INS.ai_available()


def redact(payload: dict, user: Principal) -> dict:
    """A frozen outlook carries its creator's view; drop the cards this viewer may not see."""
    keep = [c for c in payload.get("cards", []) if c["perm"] == "analytics" or _allowed(user, c["perm"])]   # report readers (incl. bare addresses) see the base cards
    ids = {c["id"] for c in keep}
    return {**payload, "cards": keep, "top": [i for i in payload.get("top", []) if i in ids],
            "gaps": [g for g in payload.get("gaps", []) if any(c["title"] == g["card"] for c in keep)]}


# ------------------------------------------------------------------ forecast log (예측 보존 · 검증)
def log_forecasts(conn, payload_os: dict, as_of: str, run_id: str | None, user_id: str) -> int:
    """Append the headcount forecasts of this as-of date (company + 본부, 3/6/12 months). Same date again → ignored."""
    n = 0
    for scope, name, rows in [("ALL", "전사", payload_os["total"]["rows"])] + [(u["unit"], u["name"], u["rows"]) for u in payload_os["units"] if u["current"]]:
        for r in rows:
            for method, val, lo, hi in (("TREND", r["trend_hc"], r.get("low"), r.get("high")), ("CONFIRMED", r["confirmed_hc"], None, None)):
                if val is None:
                    continue
                cur = conn.execute("""INSERT OR IGNORE INTO forecast_log(run_id, as_of_date, metric, scope, scope_name, horizon_months, target_date, method, value, low, high,
                                      created_by, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                                   (run_id, as_of, "HC", scope, name, r["horizon"], r["date"], method, val, lo, hi, user_id, now_utc()))
                n += cur.rowcount
    return n


def validation(conn, as_of: str) -> dict:
    try:
        rows = [dict(r) for r in conn.execute("SELECT * FROM forecast_log WHERE metric='HC' ORDER BY target_date, scope, method")]
    except Exception:  # table not migrated yet
        return {"logged": 0, "due": 0, "rows": [], "note": "예측 기록 표 없음"}
    due = [r for r in rows if r["target_date"] <= as_of]
    out = []
    if due:
        pop = _Pop(conn)
        cache = {}
        for r in due:
            t = r["target_date"]
            if t not in cache:
                act = pop.active(t)
                cache[t] = Counter(pop.unit((pop.asg_at(e, t) or {}).get("org_id"), t)[0] for e in act)
                cache[t]["ALL"] = len(act)
            actual = cache[t].get(r["scope"], 0)
            out.append({"as_of": r["as_of_date"], "scope": r["scope_name"], "horizon": r["horizon_months"], "target_date": t, "method": r["method"],
                        "forecast": r["value"], "low": r["low"], "high": r["high"], "actual": actual, "error": round(actual - r["value"], 1),
                        "in_range": None if r["low"] is None else r["low"] <= actual <= r["high"]})
    mae = {}
    for m in ("TREND", "CONFIRMED"):
        es = [abs(x["error"]) for x in out if x["method"] == m and x["scope"] == "전사"]
        mae[m] = round(sum(es) / len(es), 2) if es else None
    pending = [r for r in rows if r["target_date"] > as_of]
    return {"logged": len(rows), "due": len(due), "rows": out[-60:], "mae_company": mae,
            "next_due": min((r["target_date"] for r in pending), default=None), "as_of_dates": sorted({r["as_of_date"] for r in rows})[-12:],
            "note": "Executive Report 스냅샷을 만들 때 그 기준일의 인원 예측(전사·본부, 3·6·12개월)을 고쳐 쓸 수 없게 기록하고, 목표일이 지나면 실제 인원과 비교"}


# ------------------------------------------------------------------ AI interpretation (Gemini)
AI_SYSTEM = """당신은 인사팀을 돕는 People Analytics 분석가입니다. 아래 JSON은 HRIS가 이미 계산한 인력 전망 카드입니다(100% 합성 데이터).
각 값의 kind는 ACTUAL(실제값), CONFIRMED(확정된 일정), FORECAST(통계적 예측, 과거 흐름 지속 가정), SIMULATION(사용자·설정 가정에 따른 결과)입니다.
규칙:
- 카드에 있는 숫자만 인용하세요. 새 숫자를 만들거나 계산해 내지 마세요.
- 인용할 때 그 숫자가 실제값인지, 확정 일정인지, 예측인지, 가정인지 문장에서 구분하세요.
- 인과관계나 통계적 유의성을 주장하지 마세요.
- 특정 개인에 대한 추측·판단·조치를 쓰지 마세요(퇴사·휴직 가능성 포함). 조직·제도 수준의 대응만 제안하세요.
- missing에 적힌 항목은 분석할 수 없다고 그대로 밝히고, 대신 추정하지 마세요.
- 한국어로, 짧고 구체적으로 쓰세요."""

AI_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["summary", "items", "caveats"],
             "properties": {
                 "summary": {"type": "string"},
                 "items": {"type": "array", "items": {"type": "object", "additionalProperties": False,
                                                      "required": ["id", "interpretation", "actions", "numbers_used"],
                                                      "properties": {"id": {"type": "string"}, "interpretation": {"type": "string"},
                                                                     "actions": {"type": "array", "items": {"type": "string"}},
                                                                     "numbers_used": {"type": "array", "items": {"type": "string"}}}}},
                 "caveats": {"type": "array", "items": {"type": "string"}}}}


def ai_facts(o: dict) -> dict:
    """What the AI sees: card texts and values, no detail tables."""
    keep = ("id", "no", "title", "section", "status", "current", "change", "when", "basis", "action", "rule", "values", "missing")
    return {"as_of": o["as_of"], "data": o["data_note"], "kinds": o["kinds"], "cards": [{k: c[k] for k in keep} for c in o["cards"]]}


def ai(conn, user: Principal) -> dict:
    import hashlib
    import json
    from . import insight as INS
    o = build(conn, user)
    f = ai_facts(o)
    ids = {c["id"] for c in o["cards"]}
    prompt = (f"<cards>\n{json.dumps(f, ensure_ascii=False)}\n</cards>\n\n"
              "우선 검토(PRIORITY)·사전 준비(PREPARE) 카드부터, 카드마다 해석 한두 문장과 조직 단위 대응 방안 1~3개를 써 주세요. "
              "summary는 경영진이 읽을 세 문장 이내 요약입니다.")
    out, model, usage = INS.gemini(AI_SYSTEM, prompt, AI_SCHEMA, lambda x: isinstance(x.get("items"), list) and isinstance(x.get("summary"), str))
    out.setdefault("caveats", [])
    known = INS._known_numbers(f)
    items = []
    for x in out["items"]:
        if x.get("id") not in ids:
            continue
        x.setdefault("actions", []); x.setdefault("numbers_used", []); x.setdefault("interpretation", "")
        x["unverified_numbers"] = INS.unverified(" ".join([x["interpretation"], *x["actions"], *x["numbers_used"]]), known)
        if re.search(r"NX\d{4}", json.dumps(x, ensure_ascii=False)):
            continue
        items.append(x)
    out["items"] = items
    out["summary_unverified"] = INS.unverified(out["summary"], known)
    INS.record(conn, user, "AI_OUTLOOK", {"model": model, "facts_sha256": hashlib.sha256(json.dumps(f, ensure_ascii=False, sort_keys=True).encode()).hexdigest(), **usage})
    return {**out, "model": model, "generated_at": now_utc(), "as_of": o["as_of"]}
