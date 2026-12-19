"""Executive Dashboard aggregator (Phase 8, ANALYTICS_REPORT_DESIGN.md §7). One function for the home page (live) and the
Executive Report (frozen in report_runs) so the web and the email show the same numbers.

Aggregates only: no employee names or ids, no individual pay. Values are numbers; formatting happens in the renderer.
Each block is computed with the user's permissions (comp figures only with analytics.comp); a block the user cannot see is None.
Risks are evidence-based checks with the rule stated, never a score.
"""
from __future__ import annotations

import hashlib
import json
import re
import uuid
from datetime import date, timedelta

from ..auth import Principal
from ..db import now_utc
from . import analytics as AN
from . import exits as EX
from . import hcpace as HP
from . import insight as INS
from . import laborcost as LC
from . import orgsize as OS
from . import outlook as OL
from . import people as PE
from . import perfcomp as PC
from .metrics import setting

KPI_KEYS = ("headcount", "hires_12m", "exits_12m", "attrition_pct", "early_exit_pct", "monthly_cost_krw", "per_head_monthly_krw", "open_to")


def _try(fn):
    try:
        return fn()
    except Exception:  # a block the user may not see (403-style errors) or that has no data stays empty
        return None


def build(conn, user: Principal) -> dict:
    d = PE.business_date(conn)
    ins = INS.brief(conn, user)
    f = ins["facts"]
    h = f["headcount"]
    cmp_ = h.get("compare") or {}
    cur, prev = cmp_.get("current") or {}, cmp_.get("previous") or {}
    by_year = f["attrition"]["by_year"]
    ly = next((y for y in reversed(by_year) if not y.get("partial")), None)
    ee = f["attrition"]["early_exit"] or {}
    comp = user.can("analytics.comp")
    lc = _try(lambda: LC.monthly(conn, d, to=d[:7])) if comp else None
    lrow = lc["rows"][-1] if lc and lc["rows"] else None
    year = h["target_year"]
    pace = _try(lambda: HP.build(conn, user, year, d))
    org_cost = {}
    if comp:
        b = _try(lambda: LC.breakdown(conn, d, "org", "group"))
        org_cost = {r["key"]: r for r in (b or {}).get("rows", [])}
    fc = _try(lambda: OS.build(conn, d))
    snap = _try(lambda: AN.latest(conn))
    sp = json.loads(snap["payload_json"]) if snap else None
    pc = _try(lambda: PC.analytics(conn, user, d))
    att = _try(lambda: EX.attrition(conn, d, k=int(setting(conn, "min_group_size_sensitive")), early_months=int(setting(conn, "early_exit_months"))))
    lim = (date.fromisoformat(d) + timedelta(days=30)).isoformat()
    names = dict(conn.execute("SELECT org_id, org_name FROM organization_versions WHERE valid_from <= ? AND (valid_to IS NULL OR ? < valid_to)", (d, d)).fetchall())
    ev = [dict(r) for r in conn.execute("""SELECT event_type, effective_date, org_id FROM planned_events
                                           WHERE effective_date > ? AND effective_date <= ? AND status = 'Scheduled' ORDER BY effective_date""", (d, lim))]
    open_to = conn.execute("SELECT COUNT(*) FROM requisitions WHERE status IN ('Sourcing','Interview','Offer','Accepted')").fetchone()[0]

    kpis = {"headcount": {"label": "재직 인원", "value": h["now"], "unit": "명", "target": h.get("target"), "target_year": year},
            "hires_12m": {"label": "최근 12개월 입사", "value": cur.get("hires"), "unit": "명", "prev": prev.get("hires")},
            "exits_12m": {"label": "최근 12개월 퇴사", "value": cur.get("exits"), "unit": "명", "prev": prev.get("exits")},
            "attrition_pct": ly and {"label": f"{ly['year']}년 퇴사율", "value": ly["rate_pct"], "unit": "%", "exits": ly["exits"]},
            "early_exit_pct": ee and {"label": "1년 미만 조기 퇴사 비중", "value": ee.get("share_of_exits_pct"), "unit": "%"},
            "monthly_cost_krw": lrow and {"label": "월간 총인건비 (추정)", "value": lrow["monthly_krw"], "unit": "KRW", "month": lrow["month"], "basis": "ESTIMATE"},
            "per_head_monthly_krw": lrow and lrow["n"] and {"label": "1인당 월 인건비 (추정)", "value": round(lrow["monthly_krw"] / lrow["n"]), "unit": "KRW", "basis": "ESTIMATE"},
            "open_to": {"label": "진행 중 TO", "value": open_to, "unit": "건"}}
    kpis = {k: v for k, v in kpis.items() if v}

    org = None
    if pace:
        org = [{"name": u["name"], "headcount": u["headcount"], "target": u.get("target"),
                "proj": (u["methods"].get("RECENT12") or {}).get("proj"),
                **({"monthly_cost_krw": (org_cost.get(u["name"]) or {}).get("monthly_krw"), "cost_hidden": bool((org_cost.get(u["name"]) or {}).get("suppressed"))} if comp else {})}
               for u in pace["units"] if u["headcount"] > 0]
    perf = None
    if pc:
        yrs = pc["performance"]["by_year"]
        y = yrs[-1]
        gy = next((x for x in reversed(yrs) if x.get("completion_pct") == 100), y)   # distribution of the latest fully finalised year
        rd = (pc.get("comp") or {}).get("rounds") or []
        perf = {"year": y["year"], "completion_pct": y["completion_pct"], "final": y["final"], "n": y["n"],
                "grade_year": gy["year"], "grades": {g: gy.get(g, 0) for g in pc["grades"]},
                "round": rd and {"name": rd[-1]["name"], "effective_date": rd[-1]["effective_date"], "applied_increase_krw": rd[-1].get("applied_increase_krw")} or None}
    rec = None
    if sp:
        r = sp["recruiting"]
        rec = {"plan_id": r["plan_id"], "approved": r["approved"], "filled": r["filled_and_started"], "fill_rate_pct": r["fill_rate_started_pct"],
               "status_counts": r["status_counts"], "median_days": r["median_approval_to_acceptance_days"], "snapshot_as_of": sp.get("as_of")}
    trend = None
    if fc:
        trend = {"history": [{"month": x["month"], "hc": x["hc"]} for x in fc["total"]["history"][-24:]],
                 "forecast": [{"month": r["date"][:7], "hc": round(r["trend_hc"])} for r in fc["total"]["rows"]]}
    fcv = [m["year_end"] for m in (h.get("forecast_by_method") or {}).values() if m.get("year_end") is not None]

    risks = []
    if h.get("target") is None:
        risks.append({"title": "인원 목표 미입력", "detail": f"{year}년 목표가 없어 목표 대비 진척을 볼 수 없습니다", "rule": "목표 없음", "href": "headcount.html"})
    if cur and prev and cur.get("exits", 0) > prev.get("exits", 0):
        risks.append({"title": "퇴사 증가", "detail": f"최근 12개월 퇴사 {cur['exits']}명 (이전 12개월 {prev['exits']}명)", "rule": "최근 12개월 > 이전 12개월", "href": "attrition.html"})
    if ee.get("share_of_exits_pct") is not None and ee["share_of_exits_pct"] >= 30:
        risks.append({"title": "조기 퇴사 비중", "detail": f"퇴사 중 1년 미만 {ee['share_of_exits_pct']}%", "rule": "30% 이상", "href": "attrition.html"})
    if rec and rec["approved"] and rec["fill_rate_pct"] is not None and rec["fill_rate_pct"] < 20:
        risks.append({"title": "채용 충원", "detail": f"승인 TO {rec['approved']}건 중 입사 완료 {rec['filled']}건", "rule": "충원율 20% 미만", "href": "recruiting.html"})
    if perf and perf["completion_pct"] is not None and perf["completion_pct"] < 100:
        risks.append({"title": "평가 진행", "detail": f"{perf['year']}년 평가 확정 {perf['completion_pct']}% ({perf['final']}/{perf['n']})", "rule": "확정률 100% 미만", "href": "performance.html"})
    # count only: action titles can name an employee, and this payload is frozen into reports and mail
    oa = conn.execute("SELECT COUNT(*) n, MIN(due_date) due FROM hr_actions WHERE status IN ('OPEN','IN_PROGRESS')").fetchone()
    if oa["n"]:
        risks.append({"title": "열린 후속 조치", "detail": f"{oa['n']}건" + (f" (가장 이른 기한 {oa['due']})" if oa["due"] else ""), "rule": "대응 과제 미완료", "href": None})

    out = {"as_of": d, "data_note": "100% 합성 데이터 (가상 회사)", "comp_visible": comp, "kpis": kpis, "trend": trend, "org": org,
           "recruiting": rec, "exits_monthly": [{"month": m["month"], "exits": m["exits"], "voluntary": m["voluntary"]} for m in att["monthly"][-12:]] if att else None,
           "perf": perf, "changes": {"hires": sum(e["event_type"] == "Planned hire" for e in ev), "exits": sum(e["event_type"] == "Planned exit" for e in ev),
                                     "events": [{"date": e["effective_date"], "type": "입사" if e["event_type"] == "Planned hire" else "퇴사" if e["event_type"] == "Planned exit" else e["event_type"],
                                                 "org": names.get(e["org_id"], e["org_id"])} for e in ev]},
           "forecast_range": {"year": year, "min": min(fcv), "max": max(fcv)} if fcv else None,
           "rules": ins["rules"], "ai_available": ins.get("ai_available", False), "risks": risks, "outlook": _try(lambda: OL.build(conn, user)),
           "notes": ["인건비는 연봉 기반 추정 (기본연봉 + 목표 PBB, 월말 재직자, 고정 OT는 기본연봉에 포함). 실제 지급액 아님",
                     "전망은 과거 흐름 지속 가정이며 확률·인과를 주장하지 않음", "검토 사항은 적힌 기준에 해당하는 것만 (점수 없음)"]}
    if re.search(r"NX\d{4}", json.dumps(out, ensure_ascii=False)):     # aggregates only: never an employee id
        raise RuntimeError("exec dashboard contains an employee id")
    return out


def diff(cur: dict, prev: dict | None) -> dict:
    """Week-over-week change of each KPI against the previous frozen run (None on the first run)."""
    if not prev:
        return {}
    out = {}
    for k, v in cur["kpis"].items():
        p = (prev.get("kpis") or {}).get(k)
        if p and isinstance(v.get("value"), (int, float)) and isinstance(p.get("value"), (int, float)):
            out[k] = round(v["value"] - p["value"], 2)
    return out


def create_run(conn, user: Principal, with_ai: bool = False, monthly_part: bool | None = None) -> dict:
    from . import weekly as WK
    payload = build(conn, user)
    prev = conn.execute("SELECT run_id, as_of_date, payload_json FROM report_runs WHERE kind='EXEC_WEEKLY' ORDER BY created_at DESC, rowid DESC LIMIT 1").fetchone()
    pj = json.loads(prev["payload_json"]) if prev else None
    if payload.get("outlook"):                     # the weekly email block, frozen with the same numbers
        payload["weekly"] = WK.build(conn, user, payload["as_of"], payload["outlook"], monthly_part)
        payload["weekly"]["ai"] = WK.ai_block(conn, user, payload["outlook"], (pj or {}).get("outlook"), with_ai)
    payload["previous"] = {"run_id": prev["run_id"], "as_of": prev["as_of_date"]} if prev else None
    payload["wow"] = diff(payload, pj)
    text = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    run_id = "RR-" + uuid.uuid4().hex[:10]
    conn.execute("INSERT INTO report_runs VALUES (?,?,?,?,?,?,?)",
                 (run_id, "EXEC_WEEKLY", payload["as_of"], text, hashlib.sha256(text.encode()).hexdigest(), user.user_id, now_utc()))
    OL.log_forecasts(conn, OS.build(conn, payload["as_of"]), payload["as_of"], run_id, user.user_id)   # kept to compare with actuals later
    return get_run(conn, run_id)


def get_run(conn, run_id: str) -> dict | None:
    r = conn.execute("SELECT * FROM report_runs WHERE run_id = ?", (run_id,)).fetchone()
    if not r:
        return None
    return {"run_id": r["run_id"], "as_of": r["as_of_date"], "sha256": r["sha256"], "created_at": r["created_at"], "created_by": r["created_by"],
            "payload": json.loads(r["payload_json"])}


def list_runs(conn) -> list[dict]:
    return [dict(r) for r in conn.execute("SELECT run_id, as_of_date, sha256, created_by, created_at FROM report_runs WHERE kind='EXEC_WEEKLY' ORDER BY created_at DESC, rowid DESC LIMIT 52")]


def redact(payload: dict, user: Principal) -> dict:
    """A frozen run carries its creator's view; viewers without comp analytics get it without pay figures."""
    if payload.get("outlook"):                     # cards are filtered by the viewer's own permissions (comp, leave, restricted ...)
        payload = {**payload, "outlook": OL.redact(payload["outlook"], user)}
    if user.can("analytics.comp"):
        return payload
    p = json.loads(json.dumps(payload))
    for k in ("monthly_cost_krw", "per_head_monthly_krw"):
        p["kpis"].pop(k, None)
        (p.get("wow") or {}).pop(k, None)
    for o in p.get("org") or []:
        o.pop("monthly_cost_krw", None)
        o.pop("cost_hidden", None)
    if p.get("perf") and p["perf"].get("round"):
        p["perf"]["round"].pop("applied_increase_krw", None)
    p["comp_visible"] = False
    return p

