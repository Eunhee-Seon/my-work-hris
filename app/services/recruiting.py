"""Recruiting, lightweight (V2_PRODUCT_SPEC §10). Not an ATS: TOs, channels/costs, analytics.

Principles kept in code:
- Seed requisitions/candidates are not rewritten except through the same status moves the app already made (HIRE -> Filled).
- One requisition = one headcount. A TO request for N people creates N requisitions in one to_group; seed TOs are groups of one.
- Group status is derived (never stored): all filled/cancelled -> completed. Hold/resume and status moves are append-only events.
- Offer amounts are recorded as offered; nothing is suggested from a grade, a market table or a budget.
- Costs are tracked, not accounted: shared costs are allocated only in analytics (by hires in the period), never stored.
"""
from __future__ import annotations

import json
import statistics
import uuid
from datetime import date

from ..auth import Principal
from ..db import now_utc, transaction
from .audit import audit, row
from .corehr import HRValidationError, _need, _next_id, _org_valid

BOTTLENECK_KO = {"INTERVIEW_SCHEDULING": "면접 일정 조율", "REQUIREMENT_CHANGE": "요건 변경", "DECISION_DELAY": "의사결정 지연", "HM_REVIEW": "HM 서류 검토 지연",
                 "SOURCING": "후보자 수급", "OTHER": "기타"}
# candidate belongs to a channel row: by specific vendor id when known, else by the channel label (seed rows)
IN_CH = "(x.channel_id = :cid OR (x.channel_id IS NULL AND x.channel = :nm))"
STATUS_KO = {"Sourcing": "오픈", "Interview": "진행 중", "Offer": "오퍼", "Accepted": "오퍼 수락", "Filled": "충원 완료", "Cancelled": "취소"}
GROUP_STATUS_KO = {"OPEN": "오픈", "IN_PROGRESS": "진행 중", "OFFER": "오퍼", "ACCEPTED": "오퍼 수락", "ON_HOLD": "보류", "COMPLETED": "완료", "CANCELLED": "취소"}
STAGE_ORDER = ["Applied", "Screen", "Interview", "Offer", "Accepted", "Joined"]
OPEN_STATUSES = ("Sourcing", "Interview", "Offer", "Accepted")
FEE_BASIS_KO = {"PCT_OF_BASE": "입사자 기본연봉의 %", "FIXED_PER_HIRE": "입사 1명당 고정액", "SUBSCRIPTION": "기간 구독료", "PREPAID_PACK": "선급 TO 패키지 (N명분 일괄 선급)", "OTHER": "기타"}
VAT_KO = {"EXCLUDED": "VAT 별도", "INCLUDED": "VAT 포함", "NOT_APPLICABLE": "VAT 해당 없음"}   # VAT 별도 = 실지급 = 수수료 × 1.1
COST_TYPE_KO = {"DIRECT": "직접 비용 (TO 귀속)", "SHARED": "공통 비용", "REFUND": "환불 (TO 귀속)"}
COST_CATEGORY_KO = {"AGENCY_FEE": "헤드헌팅 수수료", "PLATFORM_FEE": "채용 플랫폼 이용료·성공보수", "JOB_AD": "채용 공고·광고",
                    "SUBSCRIPTION": "인재 검색·구독", "EVENT": "채용 행사·캠페인", "REFERRAL_BONUS": "사내추천 보상", "UNIVERSITY": "산학·대학 연계", "OTHER": "기타"}
CHANNEL_TYPE_KO = {"AGENCY": "서치펌·에이전시", "JOB_BOARD": "채용 사이트", "REFERRAL": "추천", "DIRECT": "다이렉트 소싱", "UNIVERSITY": "대학", "OTHER": "기타"}


def _today(conn):
    from .people import business_date
    return business_date(conn)


def _can_view(user: Principal):
    if not (user.can("recruiting") or user.can("recruiting.edit")):
        raise PermissionError("recruiting")


def _can_edit(user: Principal):
    if not user.can("recruiting.edit"):
        raise PermissionError("recruiting.edit")


def _date(v, label):
    try:
        return date.fromisoformat(v).isoformat()
    except (TypeError, ValueError):
        raise HRValidationError(f"{label}: 날짜 형식(YYYY-MM-DD)")


def _int(v, label, allow_none=True, minimum=0):
    if v in (None, ""):
        if allow_none:
            return None
        raise HRValidationError(f"{label} 필수")
    try:
        n = int(str(v).replace(",", ""))
    except ValueError:
        raise HRValidationError(f"{label}: 정수")
    if n < minimum:
        raise HRValidationError(f"{label}: {minimum} 이상")
    return n


def _org_name(conn, org_id, d):
    r = conn.execute("SELECT org_name FROM organization_versions WHERE org_id=? AND valid_from<=? ORDER BY valid_from DESC LIMIT 1", (org_id, d)).fetchone()
    return r[0] if r else org_id


def _name(conn, eid):
    r = conn.execute("SELECT display_name FROM employees WHERE employee_id=?", (eid,)).fetchone() if eid else None
    return r[0] if r else None


def _group_id(conn, rid):
    r = conn.execute("SELECT group_id FROM req_group_members WHERE requisition_id=?", (rid,)).fetchone()
    return r[0] if r else rid


def _group_reqs(conn, gid):
    ids = [r[0] for r in conn.execute("SELECT requisition_id FROM req_group_members WHERE group_id=? ORDER BY seq", (gid,))]
    if not ids and conn.execute("SELECT 1 FROM requisitions WHERE requisition_id=?", (gid,)).fetchone():
        ids = [gid]
    if not ids:
        raise LookupError("TO 없음")
    return ids


def _holds(conn, d):
    """Per requisition: currently on hold?, since when, total hold days up to d (from append-only events)."""
    out = {}
    for e in conn.execute("SELECT requisition_id, event, event_date FROM req_status_events WHERE event IN ('HOLD','RESUME') AND event_date<=? ORDER BY event_date, changed_at", (d,)):
        h = out.setdefault(e["requisition_id"], {"on_hold": False, "since": None, "days": 0})
        if e["event"] == "HOLD" and not h["on_hold"]:
            h.update(on_hold=True, since=e["event_date"])
        elif e["event"] == "RESUME" and h["on_hold"]:
            h["days"] += (date.fromisoformat(e["event_date"]) - date.fromisoformat(h["since"])).days
            h.update(on_hold=False, since=None)
    for h in out.values():
        if h["on_hold"]:
            h["days"] += (date.fromisoformat(d) - date.fromisoformat(h["since"])).days
    return out


def _group_status(reqs, holds):
    live = [r for r in reqs if r["status"] in OPEN_STATUSES]
    if not live:
        return "COMPLETED" if any(r["status"] == "Filled" for r in reqs) else "CANCELLED"
    if all(holds.get(r["requisition_id"], {}).get("on_hold") for r in live):
        return "ON_HOLD"
    best = max(live, key=lambda r: OPEN_STATUSES.index(r["status"]))["status"]
    return {"Sourcing": "OPEN", "Interview": "IN_PROGRESS", "Offer": "OFFER", "Accepted": "ACCEPTED"}[best]


def _event(conn, rid, event, frm, to, d, reason, actor, cid):
    eid = "RSE-" + uuid.uuid4().hex[:10]
    conn.execute("INSERT INTO req_status_events VALUES (?,?,?,?,?,?,?,?,?)", (eid, rid, event, frm, to, d, reason, actor, now_utc()))
    audit(conn, actor, "REQ_" + event, "requisitions", rid, {"status": frm}, {"status": to, "date": d}, reason=reason, correlation_id=cid)


def _set_req_status(conn, req, to, d, reason, actor, cid, **extra):
    sets = ", ".join(f"{k}=?" for k in extra)
    conn.execute(f"UPDATE requisitions SET status=?{', ' + sets if sets else ''}, row_version=row_version+1 WHERE requisition_id=? AND row_version=?",
                 (to, *extra.values(), req["requisition_id"], req["row_version"]))
    if conn.execute("SELECT changes()").fetchone()[0] != 1:
        raise HRValidationError("TO가 동시에 변경됨(버전 충돌) — 새로고침 후 다시 시도")
    _event(conn, req["requisition_id"], "STATUS", req["status"], to, d, reason, actor, cid)


# ------------------------------------------------------------------ TO list / detail
def _all_rows(conn):
    return [dict(r) for r in conn.execute("""SELECT r.*, COALESCE(m.group_id, r.requisition_id) group_id, m.seq,
        (SELECT COUNT(*) FROM candidates c WHERE c.requisition_id=r.requisition_id) n_candidates
        FROM requisitions r LEFT JOIN req_group_members m USING(requisition_id) ORDER BY r.requisition_id""")]


def _group_summary(conn, gid, reqs, g, holds, d):
    first = reqs[0]
    st = _group_status(reqs, holds)
    filled = [r for r in reqs if r["status"] == "Filled"]
    started = [r for r in filled if conn.execute("SELECT 1 FROM employment_spells WHERE employee_id=? AND hire_date<=?", (r["filled_employee_id"], d)).fetchone()]
    cancelled = sum(r["status"] == "Cancelled" for r in reqs)
    live = [r for r in reqs if r["status"] in OPEN_STATUSES]
    target = min((r["target_start_date"] for r in live), default=first["target_start_date"])
    rd = None if g else conn.execute("SELECT * FROM requisition_details WHERE requisition_id=?", (first["requisition_id"],)).fetchone()
    hm = (g and g["hiring_manager_id"]) or (rd and rd["hiring_manager_id"])
    return {"group_id": gid, "plan_id": first["plan_id"], "org_id": first["org_id"], "org_name": _org_name(conn, first["org_id"], d),
            "job_title": first["job_title"], "work_country": first["work_country"], "priority": first["priority"],
            "requested": g["requested_count"] if g else 1, "approved": g["approved_count"] if g else len(reqs),
            "filled": len(filled), "started": len(started), "cancelled": cancelled, "open": len(live),
            "status": st, "status_ko": GROUP_STATUS_KO[st], "approved_date": g["approved_date"] if g else first["approved_date"],
            "target_start_date": target, "overdue": bool(live) and target < d,
            "days_open": (date.fromisoformat(d) - date.fromisoformat(g["approved_date"] if g else first["approved_date"])).days if live else None,
            "hold_days": sum(holds.get(r["requisition_id"], {}).get("days", 0) for r in reqs),
            "hiring_manager_id": hm, "hiring_manager": _name(conn, hm), "hr_owner": g and g["hr_owner"],
            "req_type": (g and g["req_type"]) or (rd and {"GROWTH": "NEW", "REPLACEMENT": "REPLACEMENT"}[rd["purpose"]]),
            "candidates": sum(r["n_candidates"] for r in reqs), "source": "APP" if g else "SEED",
            "requisition_ids": [r["requisition_id"] for r in reqs]}


def to_list(conn, user: Principal, view: str = "active", plan: str | None = None) -> dict:
    _can_view(user)
    d = _today(conn)
    holds = _holds(conn, d)
    groups = {}
    for r in _all_rows(conn):
        groups.setdefault(r["group_id"], []).append(r)
    gmeta = {g["group_id"]: dict(g) for g in conn.execute("SELECT * FROM to_groups")}
    out = []
    for gid, reqs in groups.items():
        s = _group_summary(conn, gid, reqs, gmeta.get(gid), holds, d)
        if plan and s["plan_id"] != plan:
            continue
        done = s["status"] in ("COMPLETED", "CANCELLED")
        if (view == "active" and done) or (view == "completed" and not done):
            continue
        out.append(s)
    out.sort(key=lambda s: (s["status"] in ("COMPLETED", "CANCELLED"), s["target_start_date"], s["group_id"]), reverse=False)
    if view == "completed":
        out.sort(key=lambda s: s["approved_date"], reverse=True)
    plans = sorted({r["plan_id"] for r in _all_rows(conn)}, reverse=True)
    counts = {}
    for gid, reqs in groups.items():
        st = _group_status(reqs, holds)
        counts[st] = counts.get(st, 0) + 1
    return {"as_of": d, "rows": out, "plans": plans, "status_counts": counts, "status_ko": GROUP_STATUS_KO,
            "can_edit": user.can("recruiting.edit"), "pending_requests": [
                {"request_id": r["request_id"], "requested_at": r["requested_at"], "summary": describe(json.loads(r["payload_json"]))}
                for r in conn.execute("SELECT * FROM hr_change_requests WHERE type='TO_OPEN' AND status='PENDING' ORDER BY requested_at")]}


def to_detail(conn, user: Principal, gid: str) -> dict:
    _can_view(user)
    d = _today(conn)
    if not conn.execute("SELECT 1 FROM to_groups WHERE group_id=?", (gid,)).fetchone():
        gid = _group_id(conn, gid)                       # a requisition id opens its TO group
    ids = _group_reqs(conn, gid)
    holds = _holds(conn, d)
    reqs = [dict(r) | {"group_id": gid, "n_candidates": conn.execute("SELECT COUNT(*) FROM candidates WHERE requisition_id=?", (r["requisition_id"],)).fetchone()[0]}
            for r in (conn.execute("SELECT * FROM requisitions WHERE requisition_id=?", (i,)).fetchone() for i in ids)]
    g = row(conn, "to_groups", "group_id", gid)
    out = _group_summary(conn, gid, reqs, g, holds, d)
    q = ",".join("?" * len(ids))
    see_emp = user.can("directory")
    for r in reqs:
        h = holds.get(r["requisition_id"], {})
        r.update(status_ko=STATUS_KO[r["status"]], on_hold=h.get("on_hold", False), hold_since=h.get("since"), hold_days=h.get("days", 0),
                 filled_name=_name(conn, r["filled_employee_id"]) if see_emp else None,
                 offer=next((dict(o) for o in conn.execute("""SELECT * FROM offers WHERE requisition_id=? AND (status='OFFERED' OR (status='ACCEPTED'
                                                              AND post_accept_status IS NOT 'NO_SHOW'))""", (r["requisition_id"],))), None))
    cands = [dict(c) for c in conn.execute(f"""SELECT c.*, (SELECT MAX(event_date) FROM candidate_stage_events e WHERE e.candidate_id=c.candidate_id) last_event
        FROM candidates c WHERE c.requisition_id IN ({q}) ORDER BY c.application_date DESC, c.candidate_id""", ids)]
    funnel = {s: conn.execute(f"SELECT COUNT(DISTINCT candidate_id) FROM candidate_stage_events WHERE requisition_id IN ({q}) AND stage=?", (*ids, s)).fetchone()[0]
              for s in STAGE_ORDER}
    agg = {r["stage"]: dict(r) for r in conn.execute("SELECT * FROM req_funnel_agg WHERE group_id=?", (gid,))}
    rn = {r["code"]: r["name_ko"] for r in conn.execute("SELECT code, name_ko FROM offer_decline_reasons")}
    offers = [dict(o) | {"decline_reason_ko": rn.get(o["decline_reason"]), "no_show_reason_ko": rn.get(o["no_show_reason"])}
              for o in conn.execute(f"SELECT * FROM offers WHERE requisition_id IN ({q}) ORDER BY offered_date DESC, created_at DESC", ids)]
    events = [dict(e) | {"changed_by_name": conn.execute("SELECT display_name FROM users WHERE user_id=?", (e["changed_by"],)).fetchone()[0]}
              for e in conn.execute(f"SELECT * FROM req_status_events WHERE requisition_id IN ({q}) ORDER BY event_date DESC, changed_at DESC", ids)]
    parts = [dict(p) | {"display_name": _name(conn, p["employee_id"])} for p in conn.execute("SELECT * FROM req_participants WHERE group_id=? ORDER BY role, employee_id", (gid,))]
    costs = [dict(c) | {"channel_name": c["channel_id"] and conn.execute("SELECT name FROM recruit_channels WHERE channel_id=?", (c["channel_id"],)).fetchone()[0]}
             for c in conn.execute(f"SELECT * FROM recruit_costs WHERE requisition_id IN ({q}) ORDER BY cost_date DESC", ids)]
    details = [dict(x) | {"hiring_manager_name": _name(conn, x["hiring_manager_id"]), "replaced_name": _name(conn, x["replaced_employee_id"]) if see_emp else None}
               for x in conn.execute(f"SELECT * FROM requisition_details WHERE requisition_id IN ({q})", ids)]
    bottlenecks = [dict(x) | {"owner_name": _name(conn, x["owner_employee_id"]), "category_ko": BOTTLENECK_KO.get(x["category"], x["category"]),
                              "days": (date.fromisoformat(x["end_date"] or d) - date.fromisoformat(x["start_date"])).days}
                   for x in conn.execute(f"SELECT * FROM req_bottlenecks WHERE requisition_id IN ({q}) ORDER BY start_date", ids)]
    out.update({"group": g and dict(g) | {"replaces_name": _name(conn, g["replaces_employee_id"])}, "requisitions": reqs, "candidates": cands,
                "details": details, "bottlenecks": bottlenecks,
                "funnel": funnel, "funnel_agg": agg, "offers": offers, "events": events, "participants": parts, "costs": costs,
                "status_ko_map": STATUS_KO, "can_edit": user.can("recruiting.edit"), "budget_base_krw": g["budget_base_krw"] if g else reqs[0]["annual_base_budget_krw"],
                "channels": [dict(c) for c in conn.execute("SELECT channel_id, name FROM recruit_channels WHERE active=1 ORDER BY name")],
                "decline_reasons": [dict(r) for r in conn.execute("SELECT code, name_ko FROM offer_decline_reasons ORDER BY sort_order")]})
    return out


# ------------------------------------------------------------------ TO opening (4-eyes, through corehr requests)
def validate_to(conn, p: dict) -> dict:
    _need(p, "org_id", "job_title", "work_country", "req_type", "requested_count", "approved_count", "request_date", "target_start_date", "budget_base_krw", "reason")
    d = _today(conn)
    v = {"org_id": p["org_id"], "job_title": p["job_title"].strip(), "work_country": p["work_country"], "req_type": p["req_type"],
         "requested_count": _int(p["requested_count"], "요청 인원", False, 1), "approved_count": _int(p["approved_count"], "승인 인원", False, 1),
         "request_date": _date(p["request_date"], "요청일"), "target_start_date": _date(p["target_start_date"], "목표 입사일"),
         "open_date": _date(p["open_date"], "오픈일") if p.get("open_date") else None,
         "budget_base_krw": _int(p["budget_base_krw"], "1인 기본연봉 예산(KRW)", False, 0), "priority": p.get("priority") or "Normal",
         "replaces_employee_id": p.get("replaces_employee_id") or None, "hiring_manager_id": p.get("hiring_manager_id") or None,
         "hr_owner": p.get("hr_owner") or None, "jd_link": p.get("jd_link") or None, "ats_link": p.get("ats_link") or None, "reason": p["reason"].strip(),
         "plan_id": p.get("plan_id") or f"ADHOC-{d[:4]}"}
    if v["work_country"] not in ("KR", "US"):
        raise HRValidationError("근무국가는 KR 또는 US")
    if v["req_type"] not in ("NEW", "REPLACEMENT"):
        raise HRValidationError("구분은 신규(NEW) 또는 대체(REPLACEMENT)")
    if v["req_type"] == "REPLACEMENT" and not v["replaces_employee_id"]:
        raise HRValidationError("대체 채용은 대체 대상 직원 필수")
    if v["replaces_employee_id"] and not row(conn, "employees", "employee_id", v["replaces_employee_id"]):
        raise HRValidationError("대체 대상 직원 없음")
    if v["approved_count"] > v["requested_count"]:
        raise HRValidationError("승인 인원은 요청 인원 이하")
    if v["approved_count"] > 20:
        raise HRValidationError("한 번에 20명 이하 (나눠서 요청)")
    if v["priority"] not in ("High", "Normal"):
        raise HRValidationError("우선순위는 High 또는 Normal")
    if v["request_date"] > d:
        raise HRValidationError("요청일은 기준일 이전")
    if v["target_start_date"] <= v["request_date"]:
        raise HRValidationError("목표 입사일은 요청일 이후")
    if not _org_valid(conn, v["org_id"], max(d, v["request_date"])):
        raise HRValidationError("유효하지 않은 조직")
    if v["hiring_manager_id"] and not conn.execute("SELECT 1 FROM employment_spells WHERE employee_id=? AND hire_date<=? AND (exit_date IS NULL OR ?<exit_date)", (v["hiring_manager_id"], d, d)).fetchone():
        raise HRValidationError("Hiring Manager는 기준일 재직자")
    return v


def apply_to_open(conn, p, actor, cid):
    v = validate_to(conn, p)
    req = conn.execute("SELECT request_id, requested_by FROM hr_change_requests WHERE correlation_id=?", (cid,)).fetchone()
    d = _today(conn)
    if v["open_date"] and v["open_date"] < d:
        raise HRValidationError("오픈일은 승인일(기준일) 이후")
    gid = _next_id(conn, "to_groups", "group_id", "TG", 4)
    conn.execute("""INSERT INTO to_groups(group_id,plan_id,org_id,job_title,work_country,req_type,replaces_employee_id,requested_count,approved_count,request_date,approved_date,
        open_date,target_start_date,priority,budget_base_krw,hiring_manager_id,hr_owner,approver,jd_link,ats_link,reason,request_id,requested_by,approved_by,created_at)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                 (gid, v["plan_id"], v["org_id"], v["job_title"], v["work_country"], v["req_type"], v["replaces_employee_id"], v["requested_count"], v["approved_count"],
                  v["request_date"], d, v["open_date"] or d, v["target_start_date"], v["priority"], v["budget_base_krw"], v["hiring_manager_id"], v["hr_owner"],
                  conn.execute("SELECT display_name FROM users WHERE user_id=?", (actor,)).fetchone()[0], v["jd_link"], v["ats_link"], v["reason"],
                  req["request_id"] if req else cid, req["requested_by"] if req else actor, actor, now_utc()))
    rids = []
    for i in range(v["approved_count"]):
        rid = _next_id(conn, "requisitions", "requisition_id", "RQ", 4)
        conn.execute("""INSERT INTO requisitions(requisition_id,plan_id,org_id,job_title,work_country,approved_date,target_start_date,status,priority,annual_base_budget_krw)
                        VALUES (?,?,?,?,?,?,?,'Sourcing',?,?)""", (rid, v["plan_id"], v["org_id"], v["job_title"], v["work_country"], d, v["target_start_date"], v["priority"], v["budget_base_krw"]))
        conn.execute("INSERT INTO req_group_members VALUES (?,?,?)", (rid, gid, i + 1))
        _event(conn, rid, "OPEN", None, "Sourcing", v["open_date"] or d, None, actor, cid)
        rids.append(rid)
    audit(conn, actor, "TO_OPEN", "to_groups", gid, None, {**v, "requisitions": rids}, correlation_id=cid)
    return {"group_id": gid, "requisitions": rids}


def describe(p: dict) -> str:
    return f"TO 오픈 {p.get('job_title', '')} {p.get('approved_count', '')}명 · {p.get('org_id', '')} · 목표 {p.get('target_start_date', '')}"


# ------------------------------------------------------------------ status: manual move / hold / resume / cancel
def change_status(conn, user: Principal, rid: str, body: dict) -> dict:
    _can_edit(user)
    req = row(conn, "requisitions", "requisition_id", rid)
    if not req:
        raise LookupError("TO 없음")
    act = body.get("action")
    d = _date(body.get("date") or _today(conn), "일자")
    if d > _today(conn) or d < req["approved_date"]:
        raise HRValidationError(f"일자는 TO 승인일({req['approved_date']}) ~ 기준일 사이")
    reason = (body.get("reason") or "").strip() or None
    cid = uuid.uuid4().hex
    hold = _holds(conn, _today(conn)).get(rid, {})
    with transaction(conn):
        if req["status"] not in OPEN_STATUSES:
            raise HRValidationError(f"종료된 TO ({STATUS_KO[req['status']]})")
        if act == "STATUS":
            to = body.get("to")
            if to not in ("Sourcing", "Interview", "Offer"):
                raise HRValidationError("직접 변경 가능 상태: 오픈 / 진행 중 / 오퍼 (오퍼 수락은 오퍼 결과로, 충원은 입사 승인으로)")
            if req["status"] == "Accepted":
                raise HRValidationError("오퍼 수락 TO — 수락을 철회하려면 오퍼 결과를 바꿀 수 없으므로 TO를 취소 후 재오픈")
            if to == req["status"]:
                raise HRValidationError("현재와 같은 상태")
            _set_req_status(conn, req, to, d, reason, user.user_id, cid)
        elif act == "HOLD":
            if hold.get("on_hold"):
                raise HRValidationError("이미 보류 중")
            if not reason:
                raise HRValidationError("보류 사유 필수")
            _event(conn, rid, "HOLD", req["status"], req["status"], d, reason, user.user_id, cid)
        elif act == "RESUME":
            if not hold.get("on_hold"):
                raise HRValidationError("보류 중이 아님")
            if d < hold["since"]:
                raise HRValidationError("재개일은 보류일 이후")
            _event(conn, rid, "RESUME", req["status"], req["status"], d, reason, user.user_id, cid)
        elif act == "CANCEL":
            if not reason:
                raise HRValidationError("취소 사유 필수")
            if conn.execute("SELECT 1 FROM offers WHERE requisition_id=? AND status='OFFERED'", (rid,)).fetchone():
                raise HRValidationError("응답 대기 중인 오퍼가 있음 — 오퍼를 먼저 철회")
            if hold.get("on_hold"):
                _event(conn, rid, "RESUME", req["status"], req["status"], d, "취소로 보류 종료", user.user_id, cid)
            _set_req_status(conn, req, "Cancelled", d, reason, user.user_id, cid)
            conn.execute("UPDATE planned_events SET status='Cancelled' WHERE requisition_id=? AND status='Scheduled'", (rid,))
        else:
            raise HRValidationError("action = STATUS / HOLD / RESUME / CANCEL")
    return to_detail(conn, user, _group_id(conn, rid))


# ------------------------------------------------------------------ candidates (minimal: channel + date + stage; no names, no scoring)
def add_candidate(conn, user: Principal, rid: str, body: dict) -> dict:
    _can_edit(user)
    req = row(conn, "requisitions", "requisition_id", rid)
    if not req or req["status"] not in ("Sourcing", "Interview", "Offer"):
        raise HRValidationError("진행 중인 TO에만 후보자를 추가")
    ch = body.get("channel")
    if not conn.execute("SELECT 1 FROM recruit_channels WHERE name=? AND active=1", (ch,)).fetchone():
        raise HRValidationError("등록된 채용 채널을 선택")
    ad = _date(body.get("application_date"), "지원일")
    if ad > _today(conn) or ad < req["approved_date"]:
        raise HRValidationError("지원일은 TO 승인일 ~ 기준일 사이")
    cid = uuid.uuid4().hex
    with transaction(conn):
        cand = _next_id(conn, "candidates", "candidate_id", "CA", 5)
        conn.execute("INSERT INTO candidates(candidate_id,requisition_id,channel,application_date,current_stage) VALUES (?,?,?,?, 'Applied')", (cand, rid, ch, ad))
        conn.execute("INSERT INTO candidate_stage_events VALUES (?,?,?,'Applied',?)", (_next_id(conn, "candidate_stage_events", "stage_event_id", "CE", 5), cand, rid, ad))
        audit(conn, user.user_id, "CANDIDATE_ADD", "candidates", cand, None, {"requisition_id": rid, "channel": ch, "application_date": ad}, correlation_id=cid)
    return {"candidate_id": cand}


def move_candidate(conn, user: Principal, cand: str, body: dict) -> dict:
    _can_edit(user)
    c = row(conn, "candidates", "candidate_id", cand)
    if not c:
        raise LookupError("후보자 없음")
    to, d = body.get("stage"), _date(body.get("date") or _today(conn), "일자")
    if to not in ("Screen", "Interview", "Rejected", "Withdrawn"):
        raise HRValidationError("직접 변경 가능 단계: 서류 / 면접 / 불합격 / 지원 철회 (오퍼는 오퍼 등록으로, 수락은 오퍼 결과로)")
    if c["current_stage"] in ("Accepted", "Joined", "Rejected", "Withdrawn"):
        raise HRValidationError(f"종료된 후보자 ({c['current_stage']})")
    if to in STAGE_ORDER and STAGE_ORDER.index(to) <= STAGE_ORDER.index(c["current_stage"]):
        raise HRValidationError("이전 단계로 되돌릴 수 없음")
    last = conn.execute("SELECT MAX(event_date) FROM candidate_stage_events WHERE candidate_id=?", (cand,)).fetchone()[0]
    if d < last or d > _today(conn):
        raise HRValidationError(f"일자는 직전 단계({last}) ~ 기준일 사이")
    if conn.execute("SELECT 1 FROM offers WHERE candidate_id=? AND status='OFFERED'", (cand,)).fetchone():
        raise HRValidationError("응답 대기 중인 오퍼가 있음 — 오퍼 결과를 먼저 기록")
    cid = uuid.uuid4().hex
    with transaction(conn):
        conn.execute("UPDATE candidates SET current_stage=? WHERE candidate_id=?", (to, cand))
        conn.execute("INSERT INTO candidate_stage_events VALUES (?,?,?,?,?)", (_next_id(conn, "candidate_stage_events", "stage_event_id", "CE", 5), cand, c["requisition_id"], to, d))
        audit(conn, user.user_id, "CANDIDATE_STAGE", "candidates", cand, {"stage": c["current_stage"]}, {"stage": to, "date": d}, correlation_id=cid)
        req = row(conn, "requisitions", "requisition_id", c["requisition_id"])
        if to == "Interview" and req["status"] == "Sourcing":
            _set_req_status(conn, req, "Interview", d, f"후보자 {cand} 면접 단계", user.user_id, cid)
    return {"candidate_id": cand, "stage": to}


# ------------------------------------------------------------------ offers
def create_offer(conn, user: Principal, rid: str, body: dict) -> dict:
    _can_edit(user)
    req = row(conn, "requisitions", "requisition_id", rid)
    if not req or req["status"] not in ("Sourcing", "Interview", "Offer"):
        raise HRValidationError("진행 중인 TO에만 오퍼 등록")
    if conn.execute("SELECT 1 FROM offers WHERE requisition_id=? AND status IN ('OFFERED','ACCEPTED')", (rid,)).fetchone():
        raise HRValidationError("이 TO에 응답 대기 또는 수락된 오퍼가 이미 있음 (TO 1건 = 1명)")
    cand = body.get("candidate_id")
    c = row(conn, "candidates", "candidate_id", cand) if cand else None
    if not c or c["requisition_id"] != rid:
        raise HRValidationError("이 TO의 후보자를 선택")
    if c["current_stage"] in ("Accepted", "Joined", "Rejected", "Withdrawn"):
        raise HRValidationError(f"종료된 후보자 ({c['current_stage']})")
    od = _date(body.get("offered_date"), "오퍼일")
    last = conn.execute("SELECT MAX(event_date) FROM candidate_stage_events WHERE candidate_id=?", (cand,)).fetchone()[0]
    if od < last or od > _today(conn):
        raise HRValidationError(f"오퍼일은 직전 단계({last}) ~ 기준일 사이")
    cur = "KRW" if req["work_country"] == "KR" else "USD"
    if body.get("currency", cur) != cur:
        raise HRValidationError(f"통화는 근무국가 기준 {cur}")
    v = {"annual_base": _int(body.get("annual_base"), "기본연봉", False, 1), "annual_pbb_target": _int(body.get("annual_pbb_target"), "목표 PBB"),
         "stock_shares": _int(body.get("stock_shares"), "Stock Option(주)"), "monthly_allowance": _int(body.get("monthly_allowance"), "월 수당"),
         "signing_bonus": _int(body.get("signing_bonus"), "사이닝 보너스")}
    cid = uuid.uuid4().hex
    with transaction(conn):
        oid = _next_id(conn, "offers", "offer_id", "OF", 4)
        conn.execute("""INSERT INTO offers(offer_id,requisition_id,candidate_id,offered_date,currency,annual_base,annual_pbb_target,stock_shares,monthly_allowance,signing_bonus,
                        status,note,created_by,created_at) VALUES (?,?,?,?,?,?,?,?,?,?, 'OFFERED',?,?,?)""",
                     (oid, rid, cand, od, cur, v["annual_base"], v["annual_pbb_target"], v["stock_shares"], v["monthly_allowance"], v["signing_bonus"],
                      body.get("note") or None, user.user_id, now_utc()))
        if c["current_stage"] != "Offer":
            conn.execute("UPDATE candidates SET current_stage='Offer' WHERE candidate_id=?", (cand,))
            conn.execute("INSERT INTO candidate_stage_events VALUES (?,?,?,'Offer',?)", (_next_id(conn, "candidate_stage_events", "stage_event_id", "CE", 5), cand, rid, od))
        if req["status"] != "Offer":
            _set_req_status(conn, req, "Offer", od, f"오퍼 {oid}", user.user_id, cid)
        audit(conn, user.user_id, "OFFER_CREATE", "offers", oid, None, {"requisition_id": rid, "candidate_id": cand, **v, "currency": cur, "offered_date": od}, correlation_id=cid)
    return {"offer_id": oid}


def respond_offer(conn, user: Principal, oid: str, body: dict) -> dict:
    _can_edit(user)
    o = row(conn, "offers", "offer_id", oid)
    if not o:
        raise LookupError("오퍼 없음")
    if o["status"] != "OFFERED":
        raise HRValidationError("이미 결과가 기록된 오퍼")
    st = body.get("status")
    if st not in ("ACCEPTED", "DECLINED", "WITHDRAWN"):
        raise HRValidationError("결과 = 수락 / 거절 / 회사 철회")
    rd = _date(body.get("response_date"), "응답일")
    if rd < o["offered_date"] or rd > _today(conn):
        raise HRValidationError("응답일은 오퍼일 ~ 기준일 사이")
    reason = body.get("decline_reason") or None
    if st == "DECLINED" and not conn.execute("SELECT 1 FROM offer_decline_reasons WHERE code=?", (reason,)).fetchone():
        raise HRValidationError("거절 사유 분류 필수")
    if st != "DECLINED":
        reason = None
    req = row(conn, "requisitions", "requisition_id", o["requisition_id"])
    cid = uuid.uuid4().hex
    with transaction(conn):
        conn.execute("UPDATE offers SET status=?, response_date=?, decline_reason=?, decline_detail=?, row_version=row_version+1 WHERE offer_id=? AND row_version=?",
                     (st, rd, reason, body.get("decline_detail") or None, oid, o["row_version"]))
        if conn.execute("SELECT changes()").fetchone()[0] != 1:
            raise HRValidationError("오퍼가 동시에 변경됨")
        stage = {"ACCEPTED": "Accepted", "DECLINED": "Withdrawn", "WITHDRAWN": "Rejected"}[st]
        conn.execute("UPDATE candidates SET current_stage=? WHERE candidate_id=?", (stage, o["candidate_id"]))
        conn.execute("INSERT INTO candidate_stage_events VALUES (?,?,?,?,?)", (_next_id(conn, "candidate_stage_events", "stage_event_id", "CE", 5), o["candidate_id"], o["requisition_id"], stage, rd))
        if st == "ACCEPTED":
            esd = _date(body.get("expected_start_date"), "예정 입사일") if body.get("expected_start_date") else req["target_start_date"]
            if esd <= rd:
                raise HRValidationError("예정 입사일은 수락일 이후")
            _set_req_status(conn, req, "Accepted", rd, f"오퍼 {oid} 수락", user.user_id, cid, accepted_candidate_id=o["candidate_id"], expected_start_date=esd)
        elif req["status"] == "Offer":
            _set_req_status(conn, req, "Interview", rd, f"오퍼 {oid} {'거절' if st == 'DECLINED' else '철회'}", user.user_id, cid)
        audit(conn, user.user_id, "OFFER_" + st, "offers", oid, {"status": "OFFERED"}, {"status": st, "response_date": rd, "decline_reason": reason}, correlation_id=cid)
    return row(conn, "offers", "offer_id", oid)


# ------------------------------------------------------------------ interviewers, aggregate funnel
def set_participant(conn, user: Principal, gid: str, body: dict) -> dict:
    _can_edit(user)
    _group_reqs(conn, gid)
    eid, role = body.get("employee_id"), body.get("role")
    if role not in ("DEFAULT", "ACTUAL"):
        raise HRValidationError("역할 = 기본 면접관 / 실제 참여")
    if not row(conn, "employees", "employee_id", eid):
        raise HRValidationError("직원 없음")
    cid = uuid.uuid4().hex
    with transaction(conn):
        if body.get("remove"):
            conn.execute("DELETE FROM req_participants WHERE group_id=? AND employee_id=? AND role=?", (gid, eid, role))
            audit(conn, user.user_id, "REQ_PARTICIPANT_REMOVE", "req_participants", f"{gid}:{eid}:{role}", correlation_id=cid)
        else:
            if conn.execute("SELECT 1 FROM req_participants WHERE group_id=? AND employee_id=? AND role=?", (gid, eid, role)).fetchone():
                raise HRValidationError("이미 등록됨")
            conn.execute("INSERT INTO req_participants(group_id,employee_id,role,added_by,added_at) VALUES (?,?,?,?,?)", (gid, eid, role, user.user_id, now_utc()))
            audit(conn, user.user_id, "REQ_PARTICIPANT_ADD", "req_participants", f"{gid}:{eid}:{role}", None, {"role": role}, correlation_id=cid)
    return {"ok": True}


def save_funnel(conn, user: Principal, gid: str, body: dict) -> dict:
    _can_edit(user)
    _group_reqs(conn, gid)
    d = _date(body.get("as_of_date") or _today(conn), "기준일")
    counts = {s: _int(body.get(s), s) for s in ("Applied", "Screen", "Interview", "Offer")}
    vals = [counts[s] for s in ("Applied", "Screen", "Interview", "Offer") if counts[s] is not None]
    if any(a < b for a, b in zip(vals, vals[1:])):
        raise HRValidationError("뒤 단계 인원은 앞 단계 이하 (지원 ≥ 서류 ≥ 면접 ≥ 오퍼)")
    cid = uuid.uuid4().hex
    with transaction(conn):
        for s, n in counts.items():
            if n is None:
                conn.execute("DELETE FROM req_funnel_agg WHERE group_id=? AND stage=?", (gid, s))
            else:
                conn.execute("INSERT INTO req_funnel_agg VALUES (?,?,?,?,?,?) ON CONFLICT(group_id, stage) DO UPDATE SET n=excluded.n, as_of_date=excluded.as_of_date, entered_by=excluded.entered_by, entered_at=excluded.entered_at",
                             (gid, s, n, d, user.user_id, now_utc()))
        audit(conn, user.user_id, "REQ_FUNNEL_AGG", "req_funnel_agg", gid, None, {**counts, "as_of_date": d}, correlation_id=cid)
    return {"ok": True}


# ------------------------------------------------------------------ channels, contracts, costs
def _category(conn, k: dict) -> tuple[str | None, bool]:
    """(category, inferred). Rows recorded before categories existed get a display-only guess from type / channel / contract."""
    if k.get("cost_category"):
        return k["cost_category"], False
    if k["cost_type"] == "REFUND":
        return None, False
    ct = conn.execute("SELECT channel_type FROM recruit_channels WHERE channel_id=?", (k["channel_id"],)).fetchone() if k.get("channel_id") else None
    fb = conn.execute("SELECT fee_basis FROM channel_contracts WHERE contract_id=?", (k["contract_id"],)).fetchone() if k.get("contract_id") else None
    if fb and fb[0] == "SUBSCRIPTION":
        return "SUBSCRIPTION", True
    guess = {"AGENCY": "AGENCY_FEE", "JOB_BOARD": "PLATFORM_FEE", "REFERRAL": "REFERRAL_BONUS", "UNIVERSITY": "UNIVERSITY"}.get(ct[0] if ct else "")
    return guess or "OTHER", True


def channels_view(conn, user: Principal) -> dict:
    _can_view(user)
    d = _today(conn)
    fx = {r["currency"]: r["rate_to_krw"] for r in conn.execute("SELECT currency, rate_to_krw FROM fx_rates WHERE valid_from<=? AND (valid_to IS NULL OR ?<valid_to)", (d, d))}
    chs = [dict(c) for c in conn.execute("SELECT * FROM recruit_channels ORDER BY active DESC, name")]
    for c in chs:
        c["type_ko"] = CHANNEL_TYPE_KO[c["channel_type"]]
        c["contracts"] = [dict(k) | {"fee_basis_ko": FEE_BASIS_KO["PREPAID_PACK" if k["prepaid_hires"] else k["fee_basis"]], "vat_ko": VAT_KO.get(k["vat_mode"] or "", "VAT 미기재"),
                                     "active": k["start_date"] <= d and (k["end_date"] is None or d < k["end_date"])}
                          for k in conn.execute("SELECT * FROM channel_contracts WHERE channel_id=? ORDER BY start_date DESC", (c["channel_id"],))]
        c["applicants"] = conn.execute(f"SELECT COUNT(*) FROM candidates x WHERE {IN_CH}", {"cid": c["channel_id"], "nm": c["name"]}).fetchone()[0]
        c["hires"] = conn.execute(f"SELECT COUNT(*) FROM candidates x WHERE {IN_CH} AND current_stage='Joined'", {"cid": c["channel_id"], "nm": c["name"]}).fetchone()[0]
        c["n_costs"] = conn.execute("SELECT COUNT(*) FROM recruit_costs WHERE channel_id=?", (c["channel_id"],)).fetchone()[0]
        c["in_use"] = bool(c["applicants"] or c["hires"] or c["contracts"] or c["n_costs"])
        for k in c["contracts"]:
            if k["prepaid_hires"]:   # package usage = hires via this channel applied within the contract period (display only)
                k["prepaid_used"] = conn.execute(f"SELECT COUNT(*) FROM candidates x WHERE {IN_CH} AND current_stage='Joined' AND application_date>=:s AND (:e IS NULL OR application_date<:e)",
                                                 {"cid": c["channel_id"], "nm": c["name"], "s": k["start_date"], "e": k["end_date"]}).fetchone()[0]
            k["remedy_ko"] = REMEDY_KO.get(k.get("remedy") or "", k.get("remedy"))
            k["bands"] = [dict(b) for b in conn.execute("SELECT from_month_inclusive, to_month_exclusive, refund_pct FROM contract_refund_bands WHERE contract_id=? ORDER BY 1", (k["contract_id"],))]
    costs = [dict(r) | {"type_ko": COST_TYPE_KO[r["cost_type"]], "amount_krw": round(r["amount"] * fx.get(r["currency"], 0)) if r["currency"] in fx else None}
             for r in conn.execute("""SELECT k.*, c.name channel_name, u.display_name created_by_name, rf.display_name referrer_name, he.display_name hire_name
                                      FROM recruit_costs k LEFT JOIN recruit_channels c USING(channel_id) JOIN users u ON u.user_id=k.created_by
                                      LEFT JOIN employees rf ON rf.employee_id=k.referrer_employee_id LEFT JOIN employees he ON he.employee_id=k.employee_id
                                      ORDER BY k.cost_date DESC, k.created_at DESC""")]
    by_cat: dict = {}
    for k in costs:
        cat, inf = _category(conn, k)
        k["category"], k["category_inferred"] = cat, inf
        k["category_ko"] = COST_CATEGORY_KO.get(cat, "환급") if cat else "환급 (차감)"
        if k["status"] != "ACTIVE" or k["amount_krw"] is None:
            continue
        b = by_cat.setdefault((k["cost_date"][:4], k["category_ko"]), {"year": k["cost_date"][:4], "category": k["category_ko"], "n": 0, "krw": 0, "inferred": 0})
        b["n"] += 1
        b["krw"] += -k["amount_krw"] if k["cost_type"] == "REFUND" else k["amount_krw"]
        b["inferred"] += int(inf)
    return {"as_of": d, "channels": chs, "costs": costs, "can_edit": user.can("recruiting.edit"), "fee_basis": FEE_BASIS_KO, "vat_modes": VAT_KO, "cost_types": COST_TYPE_KO,
            "cost_categories": COST_CATEGORY_KO, "by_category": sorted(by_cat.values(), key=lambda b: (b["year"], -b["krw"]), reverse=False),
            "channel_types": CHANNEL_TYPE_KO,
            "requisitions": [r[0] for r in conn.execute("SELECT requisition_id FROM requisitions ORDER BY requisition_id DESC")]}


def add_channel(conn, user: Principal, body: dict) -> dict:
    _can_edit(user)
    _need(body, "name", "channel_type")
    if body["channel_type"] not in CHANNEL_TYPE_KO:
        raise HRValidationError("채널 유형 선택")
    name = body["name"].strip()
    if conn.execute("SELECT 1 FROM recruit_channels WHERE lower(name)=lower(?)", (name,)).fetchone():
        raise HRValidationError("이미 있는 채널")
    cid = uuid.uuid4().hex
    with transaction(conn):
        ch = "CH-" + uuid.uuid4().hex[:6].upper()
        conn.execute("INSERT INTO recruit_channels(channel_id,name,channel_type,note) VALUES (?,?,?,?)", (ch, name, body["channel_type"], body.get("note") or None))
        audit(conn, user.user_id, "CHANNEL_ADD", "recruit_channels", ch, None, {"name": name, "channel_type": body["channel_type"]}, correlation_id=cid)
    return {"channel_id": ch}


def add_contract(conn, user: Principal, body: dict) -> dict:
    _can_edit(user)
    _need(body, "channel_id", "vendor", "fee_basis", "start_date")
    if not row(conn, "recruit_channels", "channel_id", body["channel_id"]):
        raise HRValidationError("채널 없음")
    if body["fee_basis"] not in FEE_BASIS_KO:
        raise HRValidationError("수수료 기준 선택")
    if body.get("vat_mode") and body["vat_mode"] not in VAT_KO:
        raise HRValidationError("VAT 구분 선택")
    pack = _int(body.get("prepaid_hires"), "선급 인원") if body["fee_basis"] == "PREPAID_PACK" else None
    if body["fee_basis"] == "PREPAID_PACK" and not pack:
        raise HRValidationError("선급 TO 패키지는 인원(명)과 금액·통화 필수")
    basis = "OTHER" if pack else body["fee_basis"]
    fv = body.get("fee_value")
    try:
        fv = float(fv) if fv not in (None, "") else None
    except ValueError:
        raise HRValidationError("수수료 값은 숫자")
    sd = _date(body["start_date"], "계약 시작일")
    ed = _date(body["end_date"], "계약 종료일") if body.get("end_date") else None
    cid = uuid.uuid4().hex
    with transaction(conn):
        k = _next_id(conn, "channel_contracts", "contract_id", "CT", 4)
        try:
            conn.execute("""INSERT INTO channel_contracts(contract_id,channel_id,vendor,fee_basis,fee_value,currency,start_date,end_date,guarantee_days,doc_link,note,created_by,created_at,vat_mode,prepaid_hires)
                            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                         (k, body["channel_id"], body["vendor"].strip(), basis, fv, body.get("currency") or None, sd, ed, _int(body.get("guarantee_days"), "보증 기간(일)"),
                          body.get("doc_link") or None, body.get("note") or None, user.user_id, now_utc(), body.get("vat_mode") or None, pack))
        except Exception as e:
            if "CHECK" in str(e):
                raise HRValidationError("수수료: % 기준은 0~100, 고정액·구독·선급 패키지는 금액과 통화 필수, 종료일은 시작일 이후")
            raise
        audit(conn, user.user_id, "CONTRACT_ADD", "channel_contracts", k, None, dict(body), correlation_id=cid)
    return {"contract_id": k}


def add_cost(conn, user: Principal, body: dict) -> dict:
    _can_edit(user)
    _need(body, "cost_date", "cost_type", "amount", "currency", "description")
    t = body["cost_type"]
    if t not in COST_TYPE_KO:
        raise HRValidationError("비용 구분 선택")
    rid = body.get("requisition_id") or None
    if t in ("DIRECT", "REFUND") and not rid:
        raise HRValidationError("직접 비용·환불은 귀속 TO 필수")
    if t == "SHARED" and rid:
        raise HRValidationError("공통 비용은 TO에 귀속하지 않음 (분석에서 배분)")
    if rid and not row(conn, "requisitions", "requisition_id", rid):
        raise HRValidationError("TO 없음")
    ch = body.get("channel_id") or None
    if ch and not row(conn, "recruit_channels", "channel_id", ch):
        raise HRValidationError("채널 없음")
    k = body.get("contract_id") or None
    if k:
        kk = row(conn, "channel_contracts", "contract_id", k)
        if not kk or (ch and kk["channel_id"] != ch):
            raise HRValidationError("계약이 채널과 다름")
        ch = kk["channel_id"]
    if body["currency"] not in ("KRW", "USD"):
        raise HRValidationError("통화 KRW/USD")
    cd = _date(body["cost_date"], "발생일")
    cat = body.get("cost_category") or None
    if cat is not None and cat not in COST_CATEGORY_KO:
        raise HRValidationError("알 수 없는 비용 분류")      # optional in the API (older clients); required on the screen
    if t == "REFUND":
        cat = None
    ref, hire = body.get("referrer_employee_id") or None, body.get("employee_id") or None
    for e, label in ((ref, "추천인"), (hire, "입사자")):
        if e and not row(conn, "employees", "employee_id", e):
            raise HRValidationError(f"{label} 사번 없음: {e}")
    if cat == "REFERRAL_BONUS":
        if not ref:
            raise HRValidationError("사내추천 보상은 추천인 필수")
        if not (hire or rid):
            raise HRValidationError("사내추천 보상은 입사자 또는 귀속 TO 필수")
        if hire and ref == hire:
            raise HRValidationError("추천인과 입사자가 같음")
    elif ref:
        raise HRValidationError("추천인은 사내추천 보상에만 입력")
    ev = (body.get("event_name") or "").strip() or None
    if cat == "EVENT" and not ev:
        raise HRValidationError("채용 행사·캠페인은 행사명 필수")
    ps = _date(body["period_start"], "기간 시작") if body.get("period_start") else None
    pe = _date(body["period_end"], "기간 종료") if body.get("period_end") else None
    if ps and pe and pe < ps:
        raise HRValidationError("기간 종료가 시작보다 빠름")
    cid = uuid.uuid4().hex
    with transaction(conn):
        cost = _next_id(conn, "recruit_costs", "cost_id", "RC", 5)
        conn.execute("""INSERT INTO recruit_costs(cost_id,cost_date,cost_type,channel_id,requisition_id,contract_id,amount,currency,description,created_by,created_at,
                        employee_id,cost_category,referrer_employee_id,event_name,period_start,period_end)
                        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (cost, cd, t, ch, rid, k, _int(body["amount"], "금액", False, 1), body["currency"], body["description"].strip(),
                                                                user.user_id, now_utc(), hire, cat, ref, ev, ps, pe))
        audit(conn, user.user_id, "COST_ADD", "recruit_costs", cost, None, dict(body), correlation_id=cid)
    return {"cost_id": cost}


def cancel_cost(conn, user: Principal, cost: str, reason: str) -> dict:
    _can_edit(user)
    c = row(conn, "recruit_costs", "cost_id", cost)
    if not c:
        raise LookupError("비용 없음")
    if c["status"] != "ACTIVE":
        raise HRValidationError("이미 취소됨")
    if not (reason or "").strip():
        raise HRValidationError("취소 사유 필수")
    cid = uuid.uuid4().hex
    with transaction(conn):
        conn.execute("UPDATE recruit_costs SET status='CANCELLED', cancel_reason=? WHERE cost_id=?", (reason.strip(), cost))
        audit(conn, user.user_id, "COST_CANCEL", "recruit_costs", cost, {"status": "ACTIVE"}, {"status": "CANCELLED"}, reason=reason, correlation_id=cid)
    return {"ok": True}


# ------------------------------------------------------------------ analytics (descriptive; n and definitions shown; no causal claims)
def analytics(conn, user: Principal) -> dict:
    _can_view(user)
    d = _today(conn)
    fx = {r["currency"]: r["rate_to_krw"] for r in conn.execute("SELECT currency, rate_to_krw FROM fx_rates WHERE valid_from<=? AND (valid_to IS NULL OR ?<valid_to)", (d, d))}
    lst = to_list(conn, user, "all")
    groups = lst["rows"]
    # time to fill: requisition approval -> hire date of the filled employee (started or scheduled)
    ttf = {}
    for r in conn.execute("""SELECT r.approved_date, s.hire_date FROM requisitions r JOIN employment_spells s ON s.employee_id=r.filled_employee_id
                             WHERE r.status='Filled'"""):
        ttf.setdefault(r["hire_date"][:4], []).append((date.fromisoformat(r["hire_date"]) - date.fromisoformat(r["approved_date"])).days)
    ttf_rows = [{"year": y, "n": len(v), "median_days": statistics.median(v), "p75_days": round(statistics.quantiles(v, n=4)[2]) if len(v) >= 2 else v[0]}
                for y, v in sorted(ttf.items())]
    # stage durations for candidates that joined (bottleneck view)
    dur = {}
    for c in conn.execute("SELECT candidate_id FROM candidates WHERE current_stage IN ('Joined','Accepted')"):
        ev = {e["stage"]: e["event_date"] for e in conn.execute("SELECT stage, MIN(event_date) event_date FROM candidate_stage_events WHERE candidate_id=? GROUP BY stage", (c[0],))}
        seq = [s for s in STAGE_ORDER if s in ev]
        for a, b in zip(seq, seq[1:]):
            dur.setdefault(f"{a}→{b}", []).append((date.fromisoformat(ev[b]) - date.fromisoformat(ev[a])).days)
    stages = [{"step": k, "n": len(v), "median_days": statistics.median(v), "avg_days": round(statistics.mean(v), 1)} for k, v in dur.items()]
    stages.sort(key=lambda r: STAGE_ORDER.index(r["step"].split("→")[0]))
    holds = _holds(conn, d)
    hold_rows = [{"requisition_id": k, **v} for k, v in holds.items() if v["days"] or v["on_hold"]]
    # funnel (current plans with candidates) + aggregate entries
    funnel = [{"stage": s, "n": conn.execute("SELECT COUNT(DISTINCT candidate_id) FROM candidate_stage_events WHERE stage=?", (s,)).fetchone()[0]} for s in STAGE_ORDER]
    agg = [dict(r) for r in conn.execute("SELECT group_id, stage, n, as_of_date FROM req_funnel_agg ORDER BY group_id, stage")]
    # channels: applicants / hires / costs (direct+refund by channel; shared allocated by hires in the same year)
    years = sorted({r[0][:4] for r in conn.execute("SELECT cost_date FROM recruit_costs WHERE status='ACTIVE'")})
    ch_rows = []
    for c in conn.execute("SELECT * FROM recruit_channels ORDER BY name"):
        P = {"cid": c["channel_id"], "nm": c["name"]}
        hires = conn.execute(f"SELECT COUNT(*) FROM candidates x WHERE {IN_CH} AND current_stage='Joined'", P).fetchone()[0]
        app_ = conn.execute(f"SELECT COUNT(*) FROM candidates x WHERE {IN_CH}", P).fetchone()[0]
        direct = sum((1 if k["cost_type"] == "DIRECT" else -1) * k["amount"] * fx.get(k["currency"], 0)
                     for k in conn.execute("SELECT * FROM recruit_costs WHERE status='ACTIVE' AND channel_id=? AND cost_type IN ('DIRECT','REFUND')", (c["channel_id"],)))
        shared = 0.0
        for y in years:
            pool = sum(k["amount"] * fx.get(k["currency"], 0) for k in conn.execute("SELECT * FROM recruit_costs WHERE status='ACTIVE' AND cost_type='SHARED' AND channel_id IS NULL AND substr(cost_date,1,4)=?", (y,)))
            own = sum(k["amount"] * fx.get(k["currency"], 0) for k in conn.execute("SELECT * FROM recruit_costs WHERE status='ACTIVE' AND cost_type='SHARED' AND channel_id=? AND substr(cost_date,1,4)=?", (c["channel_id"], y)))
            hy = conn.execute("""SELECT COUNT(*) FROM candidates x JOIN candidate_stage_events e ON e.candidate_id=x.candidate_id AND e.stage='Joined'
                                 WHERE substr(e.event_date,1,4)=?""", (y,)).fetchone()[0]
            hc = conn.execute(f"""SELECT COUNT(*) FROM candidates x JOIN candidate_stage_events e ON e.candidate_id=x.candidate_id AND e.stage='Joined'
                                 WHERE {IN_CH} AND substr(e.event_date,1,4)=:y""", {**P, "y": y}).fetchone()[0]
            shared += own + (pool * hc / hy if hy else 0)
        total = direct + shared
        if not (app_ or direct or shared):
            continue   # unused channel rows (e.g. generic labels fully replaced by vendor rows in the synthetic_v2 profile)
        ch_rows.append({"channel": c["name"], "type_ko": CHANNEL_TYPE_KO[c["channel_type"]], "applicants": app_, "hires": hires,
                        "hire_rate_pct": round(hires / app_ * 100, 1) if app_ else None, "direct_krw": round(direct), "shared_alloc_krw": round(shared),
                        "total_krw": round(total), "cost_per_hire_krw": round(total / hires) if hires and total else None})
    # bottlenecks (recorded intervals; not inferred)
    bn = {}
    for x in conn.execute("SELECT category, start_date, COALESCE(end_date, ?) e FROM req_bottlenecks", (d,)):
        bn.setdefault(x["category"], []).append((date.fromisoformat(x["e"]) - date.fromisoformat(x["start_date"])).days)
    bottlenecks = [{"category": k, "category_ko": BOTTLENECK_KO.get(k, k), "n": len(v), "median_days": statistics.median(v), "total_days": sum(v)}
                   for k, v in sorted(bn.items(), key=lambda kv: -sum(kv[1]))]
    # offers
    offers = [dict(o) for o in conn.execute("SELECT o.*, r.annual_base_budget_krw FROM offers o JOIN requisitions r USING(requisition_id)")]
    answered = [o for o in offers if o["status"] in ("ACCEPTED", "DECLINED")]
    reasons = [{"reason": r["name_ko"], "n": sum(o["decline_reason"] == r["code"] for o in offers), "no_show": sum(o.get("no_show_reason") == r["code"] for o in offers)}
               for r in conn.execute("SELECT * FROM offer_decline_reasons ORDER BY sort_order")]
    vs_budget = [o["annual_base"] * fx.get(o["currency"], 0) / o["annual_base_budget_krw"] * 100 for o in offers if o["annual_base_budget_krw"] and o["currency"] in fx]
    overdue = [g for g in groups if g["overdue"]]
    return {"as_of": d, "status_counts": lst["status_counts"], "status_ko": GROUP_STATUS_KO, "n_groups": len(groups),
            "open_positions": sum(g["open"] for g in groups), "overdue": [{k: g[k] for k in ("group_id", "job_title", "org_name", "target_start_date", "open", "status_ko")} for g in overdue],
            "time_to_fill": ttf_rows, "stage_durations": stages, "holds": hold_rows, "funnel": funnel, "funnel_agg": agg, "channels": ch_rows, "bottlenecks": bottlenecks,
            "offers": {"n": len(offers), "accepted": sum(o["status"] == "ACCEPTED" for o in offers), "declined": sum(o["status"] == "DECLINED" for o in offers),
                       "withdrawn": sum(o["status"] == "WITHDRAWN" for o in offers), "pending": sum(o["status"] == "OFFERED" for o in offers),
                       "no_show": sum(o.get("post_accept_status") == "NO_SHOW" for o in offers),
                       "acceptance_pct": round(sum(o["status"] == "ACCEPTED" for o in answered) / len(answered) * 100, 1) if answered else None,
                       "decline_reasons": reasons, "base_vs_budget_median_pct": round(statistics.median(vs_budget), 1) if vs_budget else None, "n_vs_budget": len(vs_budget)},
            "fx_note": " · ".join(f"{c} 1 = KRW {v:,.0f}" for c, v in fx.items() if c != "KRW") + " (시드 고정 가정 환율)",
            "definitions": {"time_to_fill": "TO 승인일 → 충원 직원 입사일 (입사 예정 포함). 입사 연도 기준",
                            "stages": "수락·입사한 후보자의 단계별 첫 기록일 간격 (중앙값). 병목 확인용",
                            "channels": "지원·입사는 후보자 기록 기준(과거 시드 포함). 비용 = 직접 비용 − 환불 + 공통 비용 배분(같은 해 입사자 수 비례, 분석 시 계산). 회계 금액 아님",
                            "offers": "수락률 = 수락 ÷ (수락+거절). 회사 철회·대기 제외. 오퍼 기본연봉 ÷ TO 1인 예산 (KRW 환산)",
                            "caution": "채널별 입사율·비용은 관측 기술통계이며 채널의 효과(인과)를 뜻하지 않습니다. 표본이 작으면 해석하지 마세요."}}


def employee_offer(conn, eid: str):
    r = conn.execute("""SELECT o.offer_id, o.offered_date, o.response_date, o.currency, o.annual_base, o.annual_pbb_target, o.stock_shares, o.signing_bonus
        FROM offers o JOIN requisitions q ON q.requisition_id=o.requisition_id WHERE q.filled_employee_id=? AND o.status='ACCEPTED'""", (eid,)).fetchone()
    return dict(r) if r else None


# ------------------------------------------------------------------ hire cost / early-exit refund (per employee)
REMEDY_KO = {"REFUND": "환급", "REPLACEMENT": "무상 대체 채용", "FIXED": "고정 수수료 환급", "SUBSCRIPTION": "구독(환급 없음)", "NONE": "없음"}
REFUND_STATUS_KO = {"UNDER_REVIEW": "검토 중", "REFUNDED": "전액 환급 확정", "PARTIAL_REFUNDED": "부분 환급 확정", "REPLACEMENT_PENDING": "대체 채용 진행",
                    "REPLACED": "대체 채용 완료", "EXCLUDED_BY_CONTRACT": "계약상 제외", "OUTSIDE_GUARANTEE": "보증기간 경과", "NO_REFUND": "환급 없음"}


def hire_cost(conn, eid: str) -> dict | None:
    """Vendor / contract version / fee / guarantee / refund for one hire. Contract = the version valid on the hire (renewals never rewrite it)."""
    k = conn.execute("""SELECT k.*, c.name channel_name, c.channel_type FROM recruit_costs k LEFT JOIN recruit_channels c USING(channel_id)
                        WHERE k.employee_id=? AND k.cost_type='DIRECT' AND k.status='ACTIVE' ORDER BY k.cost_date LIMIT 1""", (eid,)).fetchone()
    cand = conn.execute("""SELECT c.candidate_id, c.channel, c.channel_id, ch.name channel_name, r.requisition_id FROM requisitions r
                           JOIN candidates c ON c.candidate_id=r.accepted_candidate_id LEFT JOIN recruit_channels ch ON ch.channel_id=c.channel_id
                           WHERE r.filled_employee_id=?""", (eid,)).fetchone()
    if not k and not cand:
        return None
    out = {"channel": cand and cand["channel"], "vendor": (k and k["channel_name"]) or (cand and cand["channel_name"]),
           "requisition_id": (k and k["requisition_id"]) or (cand and cand["requisition_id"]), "fee_krw": k and k["amount"], "fee_currency": k and k["currency"],
           "cost_id": k and k["cost_id"], "fee_date": k and k["cost_date"], "contract": None, "refund": None}
    if k and k["contract_id"]:
        c = conn.execute("SELECT * FROM channel_contracts WHERE contract_id=?", (k["contract_id"],)).fetchone()
        bands = [dict(b) for b in conn.execute("SELECT from_month_inclusive, to_month_exclusive, refund_pct FROM contract_refund_bands WHERE contract_id=? ORDER BY 1", (c["contract_id"],))]
        out["contract"] = {"contract_id": c["contract_id"], "vendor": c["vendor"], "valid": f"{c['start_date']} ~ {c['end_date'] or ''}", "fee_basis": c["fee_basis"],
                           "fee_basis_ko": FEE_BASIS_KO.get(c["fee_basis"], c["fee_basis"]), "fee_value": c["fee_value"], "guarantee_months": c["guarantee_months"],
                           "guarantee_days": c["guarantee_days"], "remedy": c["remedy"], "remedy_ko": REMEDY_KO.get(c["remedy"] or "", c["remedy"]), "notice_days": c["notice_days"],
                           "eligibility": c["eligibility"], "doc_link": c["doc_link"], "bands": bands}
    f = conn.execute("SELECT * FROM recruit_refund_cases WHERE employee_id=? ORDER BY exit_date DESC LIMIT 1", (eid,)).fetchone()
    if f:
        out["refund"] = {**dict(f), "status_ko": REFUND_STATUS_KO.get(f["status"], f["status"])}
    refunded = conn.execute("SELECT COALESCE(SUM(amount),0) FROM recruit_costs WHERE employee_id=? AND cost_type='REFUND' AND status='ACTIVE'", (eid,)).fetchone()[0]
    out["confirmed_refund_krw"] = refunded
    out["net_cost_krw"] = (k["amount"] - refunded) if k else None
    out["note"] = "예상 환급은 계약 구간(입사일 기준 달력 월, 상한 미포함)으로 계산한 검토용 값입니다. 순비용에는 HR이 확정한 환급액만 반영됩니다."
    return out


def refund_cases(conn, user: Principal) -> list[dict]:
    _can_view(user)
    rows = []
    for f in conn.execute("""SELECT f.*, e.display_name, s.exit_type, k.amount fee_krw, c.vendor, c.guarantee_months FROM recruit_refund_cases f
                             JOIN employees e USING(employee_id) JOIN employment_spells s ON s.employee_id=f.employee_id AND s.exit_date=f.exit_date
                             JOIN recruit_costs k ON k.cost_id=f.cost_id JOIN channel_contracts c ON c.contract_id=f.contract_id ORDER BY f.exit_date DESC"""):
        rows.append({**dict(f), "status_ko": REFUND_STATUS_KO.get(f["status"], f["status"]), "remedy_ko": REMEDY_KO.get(f["remedy"], f["remedy"]),
                     "net_cost_krw": f["fee_krw"] - (f["confirmed_refund_krw"] or 0)})
    return rows


def confirm_refund(conn, user: Principal, case_id: str, body: dict) -> dict:
    """HR confirms the outcome. Only a confirmed cash refund becomes a REFUND cost row (reduces net cost); the estimate never does."""
    _can_edit(user)
    f = row(conn, "recruit_refund_cases", "refund_case_id", case_id)
    if not f:
        raise LookupError("환급 사례 없음")
    if f["status"] not in ("UNDER_REVIEW", "REPLACEMENT_PENDING"):
        raise HRValidationError("이미 확정된 사례입니다")
    st = body.get("status")
    if st not in ("REFUNDED", "PARTIAL_REFUNDED", "REPLACED", "EXCLUDED_BY_CONTRACT", "NO_REFUND"):
        raise HRValidationError("확정 결과를 선택하세요")
    fee = conn.execute("SELECT amount FROM recruit_costs WHERE cost_id=?", (f["cost_id"],)).fetchone()[0]
    amt = _int(body.get("confirmed_refund_krw"), "확정 환급액", allow_none=st not in ("REFUNDED", "PARTIAL_REFUNDED"))
    if st in ("REFUNDED", "PARTIAL_REFUNDED"):
        if not amt:
            raise HRValidationError("확정 환급액은 0보다 커야 합니다")
        if amt > fee:
            raise HRValidationError("확정 환급액이 수수료를 넘을 수 없습니다")
        st = "REFUNDED" if amt == fee else "PARTIAL_REFUNDED"
    else:
        amt = None
    if not (body.get("note") or "").strip():
        raise HRValidationError("확정 근거(메모) 필수")
    d = _date(body.get("confirmed_date") or _today(conn), "확정일")
    cid = "CID-" + uuid.uuid4().hex[:10]
    with transaction(conn):
        conn.execute("""UPDATE recruit_refund_cases SET status=?, confirmed_refund_krw=?, confirmed_by=?, confirmed_at=?, note=?, row_version=row_version+1
                        WHERE refund_case_id=? AND row_version=?""", (st, amt, user.user_id, now_utc(), body["note"].strip(), case_id, f["row_version"]))
        if amt:
            k = conn.execute("SELECT * FROM recruit_costs WHERE cost_id=?", (f["cost_id"],)).fetchone()
            conn.execute("""INSERT INTO recruit_costs(cost_id,cost_date,cost_type,channel_id,requisition_id,contract_id,amount,currency,description,created_by,created_at,
                            candidate_id,employee_id,refund_case_id) VALUES (?,?, 'REFUND', ?,?,?,?, 'KRW', ?,?,?,?,?,?)""",
                         (f"REF-{case_id}", d, k["channel_id"], k["requisition_id"], f["contract_id"], amt, f"조기퇴사 환급 확정 ({case_id})", user.user_id, now_utc(),
                          k["candidate_id"], f["employee_id"], case_id))
        conn.execute("UPDATE hr_actions SET status='DONE' WHERE source_metric='RECRUIT_REFUND' AND evidence=? AND status IN ('OPEN','IN_PROGRESS')", (case_id,))
        audit(conn, user.user_id, "REFUND_CONFIRM", "recruit_refund_cases", case_id, {"status": f["status"]}, {"status": st, "confirmed_refund_krw": amt},
              reason=body["note"].strip(), correlation_id=cid)
    return dict(row(conn, "recruit_refund_cases", "refund_case_id", case_id))
