"""Weekly HR report block (주간 Executive Report 메일). Aggregates for the week Monday..as_of (the scheduler runs on Monday with
as_of = the Sunday before, so the week is the previous Monday-Sunday), frozen into the report run next to the exec dashboard
and the outlook, so the web report and the email read the same numbers. Counts only: no names, no ids, no individual pay.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, timedelta

from . import laborcost as LC
from . import outlook as OL
from .metrics import setting

LONG_OPEN_DAYS = 90          # 장기 미충원: approved more than this many days ago and still open (stated on the email)


def week_of(as_of: str) -> dict:
    d = date.fromisoformat(as_of)
    mon = d - timedelta(days=d.weekday())
    sun = mon + timedelta(days=6)
    thu = mon + timedelta(days=3)                 # the week belongs to the month of its Thursday (ISO-style)
    send = sun + timedelta(days=1)                # sent the Monday after; the first Monday of a month adds the monthly part
    return {"start": mon.isoformat(), "end": sun.isoformat(), "data_to": as_of, "partial": d < sun, "send_date": send.isoformat(),
            "year": thu.year, "month": thu.month, "nth": (thu.day - 1) // 7 + 1, "monthly": send.day <= 7}


def subject(w: dict) -> str:
    return f"[Weekly HR Report] {w['year']}년 {w['month']:02d}월 {w['nth']}주차 인력 현황 및 주요 검토 사항"


def build(conn, user, as_of: str, outlook: dict | None, monthly_part: bool | None = None) -> dict:
    w = week_of(as_of)
    if monthly_part is not None:
        w["monthly"] = monthly_part
    a, b = w["start"], as_of
    prev = (date.fromisoformat(a) - timedelta(days=1)).isoformat()     # the Sunday before the week
    pop = OL._Pop(conn)
    k = int(setting(conn, "min_group_size_sensitive"))
    act_now, act_prev = pop.active(b), pop.active(prev)
    q1 = lambda sql: conn.execute(sql, (prev, b)).fetchone()[0] or 0  # noqa: E731  (prev, b] = the week
    lv = OL._leaves(conn)
    kpi = {"headcount": len(act_now), "headcount_prev": len(act_prev),
           "hires": q1("SELECT COUNT(*) FROM employment_spells WHERE hire_date > ? AND hire_date <= ?"),
           "exits": q1("SELECT COUNT(*) FROM employment_spells WHERE exit_date > ? AND exit_date <= ?"),
           "leave_starts": sum(prev < x["start_date"] <= b for x in lv),
           "returns": q1("SELECT COUNT(*) FROM leave_records WHERE actual_return_date > ? AND actual_return_date <= ?"),
           "on_leave": len(OL._on_leave(lv, act_now, b))}

    def units(act, d):
        u = Counter()
        t = Counter()
        for e in act:
            x = pop.asg_at(e, d)
            org = x and x["org_id"]
            u[pop.unit(org, d)[1]] += 1
            if org and pop.tree.types.get(org) == "TEAM":
                t[(pop.tree.at(org, d) or [None, org])[1]] += 1
        return u, t
    u1, t1 = units(act_now, b)
    u0, t0 = units(act_prev, prev)
    org = [{"unit": n, "now": u1.get(n, 0), "prev": u0.get(n, 0), "change": u1.get(n, 0) - u0.get(n, 0)} for n in sorted(set(u1) | set(u0), key=lambda x: -u1.get(x, 0))]
    teams = [{"team": n, "now": t1.get(n, 0), "change": t1.get(n, 0) - t0.get(n, 0)} for n in sorted(set(t1) | set(t0)) if t1.get(n, 0) != t0.get(n, 0)]
    comp = user.can("analytics.comp")
    if comp:
        def cost(d):
            c = defaultdict(float)
            n = Counter()
            for p in LC.people(conn, d, attrs=True).values():
                g = p["names"].get(p.get("group"), "그룹 소속 아님") if p.get("group") else "그룹 소속 아님"
                c[g] += p["annual_krw"] / 12
                n[g] += 1
            return c, n
        c1, n1 = cost(b)
        c0, _ = cost(prev)
        cost_rows = [{"group": g, "monthly_krw": round(c1[g]) if n1[g] >= k else None, "change_krw": round(c1[g] - c0.get(g, 0)) if n1[g] >= k else None,
                      "n": n1[g]} for g in sorted(c1, key=lambda x: -c1[x])]
    tr = Counter()
    for r in conn.execute("SELECT event_type, from_org_id, to_org_id, effective_date FROM transfer_events WHERE effective_date > ? AND effective_date <= ?", (prev, b)):
        tr[(r["event_type"], pop.unit(r["from_org_id"], prev)[1] if r["from_org_id"] else "-", pop.unit(r["to_org_id"], b)[1] if r["to_org_id"] else "-")] += 1
    # next 30 days (confirmed only)
    end = (date.fromisoformat(b) + timedelta(days=30)).isoformat()
    mv = OL._future_moves(conn, pop, b, end)
    rounds = [dict(r) for r in conn.execute("SELECT name, effective_date FROM salary_rounds WHERE effective_date > ? AND effective_date <= ?", (b, end))]
    review = [dict(r) for r in conn.execute("""SELECT r.year, d.period_end, COUNT(*) n, SUM(r.status='FINAL') final FROM performance_reviews r JOIN review_details d USING(review_id)
                                               WHERE d.period_end > ? AND d.period_end <= ? GROUP BY 1,2""", (b, end))]
    nxt = {"from": b, "to": end, "hires": sum(m[2] > 0 for m in mv), "exits": sum(m[2] < 0 for m in mv),
           "leave_starts": sum(b < x["start_date"] <= end for x in lv if x["employee_id"] in act_now),
           "returns": sum(1 for x in lv if x["employee_id"] in act_now and x["ret"] and b < x["ret"] <= end and x["start_date"] <= b),
           "visa": sum(1 for r in conn.execute("SELECT employee_id, visa_expiry FROM restricted_personal WHERE visa_expiry > ? AND visa_expiry <= ?", (b, end)) if r[0] in act_now),
           "service_end": sum(1 for r in conn.execute("SELECT employee_id FROM military_service WHERE planned_end_date > ? AND planned_end_date <= ?", (b, end)) if r[0] in act_now),
           "contract": None, "contract_note": "계약 종료일 데이터 없음",
           "schedule": [f"연봉조정 '{r['name']}' 효력 {r['effective_date']}" for r in rounds]
           + [f"{r['year']}년 평가 기간 종료 {r['period_end']} (대상 {r['n']}건, 확정 {r['final']}건)" for r in review]}
    # action items (counts and rules only)
    long_open = conn.execute("""SELECT COUNT(*) n, MIN(approved_date) oldest FROM requisitions WHERE status IN ('Sourcing','Interview','Offer')
                                AND approved_date <= ?""", ((date.fromisoformat(b) - timedelta(days=LONG_OPEN_DAYS)).isoformat(),)).fetchone()
    due7 = (date.fromisoformat(b) + timedelta(days=7)).isoformat()
    acts = conn.execute("SELECT COUNT(*) n, SUM(due_date < ?) overdue, SUM(due_date >= ? AND due_date <= ?) soon FROM hr_actions WHERE status IN ('OPEN','IN_PROGRESS')",
                        (b, b, due7)).fetchone()
    pend = {"hr_change_requests": conn.execute("SELECT COUNT(*) FROM hr_change_requests WHERE status='PENDING'").fetchone()[0],
            "certificate_requests": conn.execute("SELECT COUNT(*) FROM certificate_requests WHERE status IN ('REQUESTED','PENDING')").fetchone()[0]}
    cards = (outlook or {}).get("cards", [])
    decisions = [g for g in (outlook or {}).get("gaps", []) if any(w_ in g["need"] for w_ in ("목표", "예산", "가이드"))]
    out = {"week": w, "subject": subject(w), "kpi": kpi, "org": org, "teams": teams, "transfers": [{"type": t, "from": f, "to": to, "n": n} for (t, f, to), n in tr.items()],
           "next30": nxt, "actions": {"priority": [{"title": c["title"], "action": (c.get("checks") or [c["action"]])[0], "when": c["when"], "headline": c.get("headline") or c["current"]}
                                                 for c in cards if c["section"] == "PRIORITY"],
                                      "long_open_to": {"n": long_open["n"], "oldest": long_open["oldest"], "rule": f"승인 후 {LONG_OPEN_DAYS}일 넘게 미충원(소싱·면접·오퍼)"},
                                      "hr_actions": {"open": acts["n"], "overdue": acts["overdue"] or 0, "due_7d": acts["soon"] or 0}, "pending": pend,
                                      "decisions": [{"title": g["card"], "need": g["need"]} for g in decisions]},
           "comp_visible": comp}
    if comp:
        out["org_cost"] = cost_rows
    if w["monthly"]:
        out["monthly"] = monthly(conn, user, b, outlook)
    return out


def monthly(conn, user, as_of: str, outlook: dict | None) -> dict:
    """First Monday of the month: 경력연차별 인건비, 조직별 보상 편차, 인력 구성 추이, 예측 대비 실적."""
    cards = {c["id"]: c for c in (outlook or {}).get("cards", [])}
    out = {"composition": (cards.get("composition") or {}).get("rows"), "validation": (outlook or {}).get("validation")}
    if user.can("analytics.comp"):
        b = LC.breakdown(conn, as_of, "exp", "group")
        out["cost_by_exp"] = [{"band": r["key"], "n": r["n"], "monthly_krw": r.get("monthly_krw"), "per_head_krw": r.get("avg_monthly_krw")} for r in b["rows"]]
        out["pay_equity"] = (cards.get("pay_equity") or {}).get("rows")
    return out


def redact(week: dict, user) -> dict:
    if user.can("analytics.comp") or not week:
        return week
    w = {k: v for k, v in week.items() if k != "org_cost"}
    if w.get("monthly"):
        w["monthly"] = {k: v for k, v in w["monthly"].items() if k not in ("cost_by_exp", "pay_equity")}
    w["comp_visible"] = False
    return w


PREF = ["headcount", "exit_timing", "org_gap", "cost", "composition", "leave", "recruit", "early", "expiry"]


def ai_block(conn, user, outlook: dict, prev_outlook: dict | None, use_ai: bool) -> dict:
    """Section 5: at most five cards: changed since the previous run first, then 긴급 → 주의 → 참고, then PREF. Gemini interprets them when
    asked and available; on any failure the rule text is used and the error is noted (the report is still sent)."""
    cards = {c["id"]: c for c in outlook.get("cards", [])}
    pv = {c["id"]: [v["value"] for v in c["values"]] for c in (prev_outlook or {}).get("cards", [])}
    changed = {i for i, c in cards.items() if i in pv and pv[i] != [v["value"] for v in c["values"]]}
    sec = {"PRIORITY": 0, "PREPARE": 1, "LONG_TERM": 2}
    order = sorted(cards, key=lambda i: (i not in changed, sec.get(cards[i]["section"], 2), PREF.index(i) if i in PREF else 99))[:5]
    rule = {i: {"id": i, "title": cards[i]["title"], "level": cards[i].get("level"),
                "text": cards[i].get("headline") or f"{cards[i]['current']} → {cards[i]['change']} ({cards[i]['when']})",
                "detail": cards[i].get("situation", ""), "actions": (cards[i].get("checks") or [cards[i]["action"]])[:2], "changed": i in changed} for i in order}
    if not use_ai:
        return {"source": "RULE", "items": list(rule.values()), "error": None}
    try:
        r = OL.ai(conn, user)
    except Exception as x:  # noqa: BLE001 — AI is optional: never block the report
        return {"source": "RULE", "items": list(rule.values()), "error": f"{type(x).__name__}: {str(x)[:80]}"}
    by = {x["id"]: x for x in r["items"]}
    items = [{**rule[i], "detail": by[i]["interpretation"], "actions": by[i]["actions"][:2] or rule[i]["actions"], "unverified": by[i]["unverified_numbers"]} if i in by else rule[i] for i in order]
    return {"source": "AI", "model": r["model"], "summary": r["summary"], "items": items}
