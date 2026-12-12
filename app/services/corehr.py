"""Core HR writes. Flow: request (PENDING) -> approve by a different user -> validate again -> apply in ONE transaction
(+ audit before/after) -> APPLIED. Any validation or integrity error rolls everything back and marks the request FAILED.
History is never overwritten: intervals are closed at the effective date and new rows are appended.
"""
from __future__ import annotations

import json
import sqlite3
import uuid

from ..auth import Principal
from ..db import now_utc, transaction
from .audit import audit, row


class HRValidationError(ValueError):
    pass


def _need(p: dict, *keys):
    miss = [k for k in keys if p.get(k) in (None, "")]
    if miss:
        raise HRValidationError(f"필수값 누락: {', '.join(miss)}")


def _active_spell(conn, eid, d):
    return conn.execute("""SELECT * FROM employment_spells WHERE employee_id=? AND hire_date <= ? AND (exit_date IS NULL OR ? < exit_date)""",
                        (eid, d, d)).fetchone()


def _open_spell(conn, eid):
    return conn.execute("SELECT * FROM employment_spells WHERE employee_id=? AND exit_date IS NULL", (eid,)).fetchone()


def _next_employee_id(conn) -> str:
    n = conn.execute("SELECT MAX(CAST(substr(employee_id,3) AS INTEGER)) FROM employees").fetchone()[0] or 0
    return f"NX{n + 1:04d}"


def _next_id(conn, table, col, prefix, width):
    n = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] + 1
    while conn.execute(f"SELECT 1 FROM {table} WHERE {col}=?", (f"{prefix}{n:0{width}d}",)).fetchone():
        n += 1
    return f"{prefix}{n:0{width}d}"


# ------------------------------------------------------------------ appliers (run inside a transaction)
def apply_hire(conn, p, actor, cid):
    _need(p, "requisition_id", "display_name", "nationality", "hire_date", "office", "annual_base", "currency")
    req = row(conn, "requisitions", "requisition_id", p["requisition_id"])
    if not req:
        raise HRValidationError("TO 없음")
    if req["status"] != "Accepted" or not req["accepted_candidate_id"]:
        raise HRValidationError(f"입사 처리는 Accepted TO만 가능 (현재 {req['status']})")
    expected_cur = "KRW" if req["work_country"] == "KR" else "USD"
    if p["currency"] != expected_cur:
        raise HRValidationError(f"통화는 근무국가 {req['work_country']} 기준 {expected_cur}")
    eid = _next_employee_id(conn)          # server-issued employee id
    hd = p["hire_date"]
    conn.execute("INSERT INTO employees(employee_id,display_name,nationality,employment_type,data_source) VALUES (?,?,?,?, 'APP')",
                 (eid, p["display_name"], p["nationality"], p.get("employment_type") or "Regular"))
    conn.execute("INSERT INTO employment_spells(spell_id,employee_id,hire_date) VALUES (?,?,?)", (f"SP-{eid}-1", eid, hd))
    conn.execute("INSERT INTO work_location_history VALUES (?,?,?,?,?,NULL,'APP')", (f"WL-{eid}-1", eid, req["work_country"], p["office"], hd))
    asg = _next_id(conn, "assignments", "assignment_id", "AS", 4)
    conn.execute("""INSERT INTO assignments(assignment_id,employee_id,org_id,assignment_type,job_title,valid_from,allocation_pct,change_reason)
                    VALUES (?,?,?,'PRIMARY',?,?,100,'Hire')""", (asg, eid, req["org_id"], p.get("job_title") or req["job_title"], hd))
    comp = _next_id(conn, "compensation_history", "comp_id", "CP", 4)
    conn.execute("""INSERT INTO compensation_history(comp_id,employee_id,valid_from,currency,annual_base,annual_pbb_target)
                    VALUES (?,?,?,?,?,?)""", (comp, eid, hd, p["currency"], int(p["annual_base"]), int(p.get("annual_pbb_target") or 0)))
    conn.execute("""UPDATE requisitions SET status='Filled', filled_employee_id=?, expected_start_date=?, row_version=row_version+1
                    WHERE requisition_id=? AND row_version=?""", (eid, hd, req["requisition_id"], req["row_version"]))
    if conn.execute("SELECT changes()").fetchone()[0] != 1:
        raise HRValidationError("TO가 동시에 변경됨(버전 충돌)")
    conn.execute("UPDATE candidates SET current_stage='Joined' WHERE candidate_id=?", (req["accepted_candidate_id"],))
    conn.execute("INSERT INTO candidate_stage_events VALUES (?,?,?,'Joined',?)",
                 (_next_id(conn, "candidate_stage_events", "stage_event_id", "CE", 5), req["accepted_candidate_id"], req["requisition_id"], hd))
    # planned hire is now realised by a real spell -> close the plan row so forecasts never count it twice
    conn.execute("UPDATE planned_events SET status='Completed' WHERE requisition_id=? AND status='Scheduled'", (req["requisition_id"],))
    after = {"employee": row(conn, "employees", "employee_id", eid), "assignment_id": asg, "comp_id": comp, "requisition": req["requisition_id"]}
    audit(conn, actor, "HIRE", "employees", eid, None, after, correlation_id=cid)
    return {"employee_id": eid, "assignment_id": asg, "comp_id": comp}


def _close(conn, table, pk, where, params, d, actor, cid, action):
    """Close open/overlapping intervals at d (valid_to = d). Rows starting on/after d are rejected (no silent rewrite)."""
    for r in conn.execute(f"SELECT * FROM {table} WHERE {where}", params).fetchall():
        r = dict(r)
        if r["valid_from"] >= d:
            raise HRValidationError(f"{table} {r[pk]}가 효력일 이후 시작 — 먼저 해당 이력을 정정해야 함")
        if r["valid_to"] is None or r["valid_to"] > d:
            conn.execute(f"UPDATE {table} SET valid_to=? WHERE {pk}=?", (d, r[pk]))
            audit(conn, actor, action, table, r[pk], {"valid_to": r["valid_to"]}, {"valid_to": d}, correlation_id=cid)


def apply_terminate(conn, p, actor, cid):
    _need(p, "employee_id", "exit_date", "exit_type", "exit_reason")
    eid, d = p["employee_id"], p["exit_date"]
    sp = _open_spell(conn, eid)
    if not sp:
        raise HRValidationError("재직 중인 고용 구간이 없음")
    if d <= sp["hire_date"]:
        raise HRValidationError("퇴사 효력일은 입사일 이후여야 함")
    if conn.execute("""SELECT 1 FROM leave_records WHERE employee_id=? AND status='APPROVED'
                       AND COALESCE(actual_return_date, planned_return_date) > ?""", (eid, d)).fetchone():
        raise HRValidationError("퇴사 효력일 이후까지 이어지는 휴직이 있음 — 복직/휴직 종료 먼저 처리")
    before = dict(sp)
    conn.execute("UPDATE employment_spells SET exit_date=?, exit_type=?, exit_reason=?, row_version=row_version+1 WHERE spell_id=?",
                 (d, p["exit_type"], p["exit_reason"], sp["spell_id"]))
    for table, pk in (("assignments", "assignment_id"), ("org_leadership", "leadership_id"),
                      ("compensation_history", "comp_id"), ("work_location_history", "location_id")):
        _close(conn, table, pk, "employee_id=? AND (valid_to IS NULL OR valid_to > ?)", (eid, d), d, actor, cid, "CLOSE_ON_EXIT")
    conn.execute("UPDATE stock_grants SET grant_status='TERMINATED' WHERE employee_id=? AND grant_status='ACTIVE'", (eid,))
    conn.execute("UPDATE planned_events SET status='Completed' WHERE employee_id=? AND event_type='Planned exit' AND status='Scheduled'", (eid,))
    audit(conn, actor, "TERMINATE", "employment_spells", sp["spell_id"], before, row(conn, "employment_spells", "spell_id", sp["spell_id"]), correlation_id=cid)
    return {"spell_id": sp["spell_id"], "exit_date": d}


def apply_transfer(conn, p, actor, cid):
    _need(p, "employee_id", "effective_date", "to_org_id")
    eid, d = p["employee_id"], p["effective_date"]
    if not _active_spell(conn, eid, d):
        raise HRValidationError("효력일에 재직 중이 아님")
    if not conn.execute("SELECT 1 FROM organization_versions WHERE org_id=? AND valid_from<=? AND (valid_to IS NULL OR ?<valid_to)", (p["to_org_id"], d, d)).fetchone():
        raise HRValidationError("효력일에 유효하지 않은 조직")
    cur = conn.execute("""SELECT * FROM assignments WHERE employee_id=? AND assignment_type='PRIMARY' AND valid_from<=? AND (valid_to IS NULL OR ?<valid_to)""",
                       (eid, d, d)).fetchone()
    if not cur:
        raise HRValidationError("효력일의 PRIMARY 발령이 없음")
    if cur["org_id"] == p["to_org_id"] and not p.get("job_title"):
        raise HRValidationError("같은 조직으로의 발령")
    if cur["valid_from"] == d:
        raise HRValidationError("같은 효력일에 이미 발령이 있음")
    if conn.execute("SELECT 1 FROM org_leadership WHERE employee_id=? AND org_id=? AND (valid_to IS NULL OR valid_to > ?)", (eid, cur["org_id"], d)).fetchone():
        raise HRValidationError("현 조직 리더 — 리더 교체를 먼저 등록해야 함(리더 공백을 만들지 않음)")
    if conn.execute("SELECT 1 FROM assignments WHERE employee_id=? AND assignment_type='PRIMARY' AND valid_from > ?", (eid, d)).fetchone():
        raise HRValidationError("효력일 이후 예정된 발령이 있음")
    conn.execute("UPDATE assignments SET valid_to=?, row_version=row_version+1 WHERE assignment_id=?", (d, cur["assignment_id"]))
    new_id = _next_id(conn, "assignments", "assignment_id", "AS", 4)
    conn.execute("""INSERT INTO assignments(assignment_id,employee_id,org_id,assignment_type,job_title,valid_from,valid_to,allocation_pct,change_reason)
                    VALUES (?,?,?,'PRIMARY',?,?,?,100,'Organization transfer')""",
                 (new_id, eid, p["to_org_id"], p.get("job_title") or cur["job_title"], d, cur["valid_to"]))
    ev = _next_id(conn, "transfer_events", "event_id", "TR", 4)
    if cur["org_id"] != p["to_org_id"]:
        conn.execute("INSERT INTO transfer_events VALUES (?,?,?,'Transfer',?,?)", (ev, eid, d, cur["org_id"], p["to_org_id"]))
    audit(conn, actor, "TRANSFER", "assignments", new_id, dict(cur), row(conn, "assignments", "assignment_id", new_id), correlation_id=cid)
    return {"closed": cur["assignment_id"], "new_assignment_id": new_id}


def apply_leave_start(conn, p, actor, cid):
    _need(p, "employee_id", "leave_type", "start_date", "planned_return_date")
    eid = p["employee_id"]
    sp = _active_spell(conn, eid, p["start_date"])
    if not sp:
        raise HRValidationError("휴직 시작일에 재직 중이 아님")
    if sp["exit_date"] and p["planned_return_date"] > sp["exit_date"]:
        raise HRValidationError("복직 예정일이 퇴사 효력일 이후")
    pol = conn.execute("""SELECT * FROM leave_policies WHERE leave_type=? AND effective_from<=? AND (effective_to IS NULL OR ?<effective_to)""",
                       (p["leave_type"], p["start_date"], p["start_date"])).fetchone()
    if not pol:
        raise HRValidationError("시작일에 유효한 휴직 정책 버전이 없음")
    days = conn.execute("SELECT julianday(?)-julianday(?)", (p["planned_return_date"], p["start_date"])).fetchone()[0]
    parent = p.get("parent_leave_id")
    prior = 0
    if parent:
        prior = conn.execute("""WITH RECURSIVE ch(id) AS (SELECT ? UNION ALL SELECT l.parent_leave_id FROM leave_records l JOIN ch ON l.leave_id=ch.id WHERE l.parent_leave_id IS NOT NULL)
            SELECT COALESCE(SUM(julianday(COALESCE(actual_return_date,planned_return_date))-julianday(start_date)),0), COUNT(*) FROM leave_records WHERE leave_id IN ch AND status<>'CANCELLED'""",
                             (parent,)).fetchone()
        if pol["max_splits"] and prior[1] + 1 > pol["max_splits"]:
            raise HRValidationError(f"정책 {pol['policy_id']} 분할 횟수 한도 {pol['max_splits']} 초과")
        prior = prior[0]
    if pol["max_days"] and days + prior > pol["max_days"]:
        raise HRValidationError(f"정책 {pol['policy_id']} 최대 {pol['max_days']}일 초과 (누적 {int(days + prior)}일)")
    lid = _next_id(conn, "leave_records", "leave_id", "LV", 3)
    seq = 1 + (conn.execute("SELECT split_seq FROM leave_records WHERE leave_id=?", (parent,)).fetchone()[0] if parent else 0)
    conn.execute("""INSERT INTO leave_records(leave_id,employee_id,leave_type,policy_id,start_date,planned_return_date,status,parent_leave_id,split_seq,data_source)
                    VALUES (?,?,?,?,?,?,'APPROVED',?,?,'APP')""",
                 (lid, eid, p["leave_type"], pol["policy_id"], p["start_date"], p["planned_return_date"], parent, seq))
    audit(conn, actor, "LEAVE_START", "leave_records", lid, None, row(conn, "leave_records", "leave_id", lid), correlation_id=cid)
    return {"leave_id": lid, "policy_id": pol["policy_id"], "policy_params_missing": pol["max_days"] is None}


def apply_leave_return(conn, p, actor, cid):
    _need(p, "leave_id", "actual_return_date")
    lv = row(conn, "leave_records", "leave_id", p["leave_id"])
    if not lv or lv["status"] != "APPROVED":
        raise HRValidationError("복직 처리 가능한 휴직이 아님")
    if p["actual_return_date"] <= lv["start_date"]:
        raise HRValidationError("복직일은 휴직 시작일 이후")
    conn.execute("UPDATE leave_records SET actual_return_date=?, status='RETURNED', row_version=row_version+1 WHERE leave_id=?",
                 (p["actual_return_date"], lv["leave_id"]))
    audit(conn, actor, "LEAVE_RETURN", "leave_records", lv["leave_id"], lv, row(conn, "leave_records", "leave_id", lv["leave_id"]), correlation_id=cid)
    return {"leave_id": lv["leave_id"]}


def apply_comp_change(conn, p, actor, cid):
    _need(p, "employee_id", "effective_date")
    eid, d = p["employee_id"], p["effective_date"]
    if not _active_spell(conn, eid, d):
        raise HRValidationError("효력일에 재직 중이 아님")
    cur = conn.execute("SELECT * FROM compensation_history WHERE employee_id=? AND valid_from<=? AND (valid_to IS NULL OR ?<valid_to)", (eid, d, d)).fetchone()
    if not cur:
        raise HRValidationError("효력일의 보상 이력이 없음")
    if p.get("expected_comp_id") and p["expected_comp_id"] != cur["comp_id"]:
        raise HRValidationError(f"버전 충돌: 기준 보상 {p['expected_comp_id']} → 현재 {cur['comp_id']}")
    if cur["valid_from"] >= d:
        raise HRValidationError("현재 보상 구간 시작일 이후 효력일만 가능")
    if conn.execute("SELECT 1 FROM compensation_history WHERE employee_id=? AND valid_from > ?", (eid, d)).fetchone():
        raise HRValidationError("효력일 이후 예정된 보상 변경이 있음")
    base = int(p["annual_base"]) if p.get("annual_base") not in (None, "") else cur["annual_base"]     # blank = no change
    pbb = int(p["annual_pbb_target"]) if p.get("annual_pbb_target") not in (None, "") else cur["annual_pbb_target"]
    cur_ccy = p.get("currency") or cur["currency"]
    if cur_ccy != cur["currency"]:
        raise HRValidationError("통화 변경은 근무지 변경과 함께 별도 처리")
    if base < 0 or pbb < 0:
        raise HRValidationError("금액은 0 이상")
    if (base, pbb) == (cur["annual_base"], cur["annual_pbb_target"]):
        raise HRValidationError("변경 사항 없음")
    conn.execute("UPDATE compensation_history SET valid_to=?, row_version=row_version+1 WHERE comp_id=?", (d, cur["comp_id"]))
    new = _next_id(conn, "compensation_history", "comp_id", "CP", 4)
    conn.execute("INSERT INTO compensation_history(comp_id,employee_id,valid_from,valid_to,currency,annual_base,annual_pbb_target) VALUES (?,?,?,?,?,?,?)",
                 (new, eid, d, cur["valid_to"], cur["currency"], base, pbb))
    audit(conn, actor, "COMP_CHANGE", "compensation_history", new, dict(cur), row(conn, "compensation_history", "comp_id", new), correlation_id=cid)
    return {"closed": cur["comp_id"], "new_comp_id": new}


APPLIERS = {"HIRE": apply_hire, "TERMINATE": apply_terminate, "TRANSFER": apply_transfer,
            "LEAVE_START": apply_leave_start, "LEAVE_RETURN": apply_leave_return, "COMP_CHANGE": apply_comp_change}
REQUEST_PERMISSION = {"COMP_CHANGE": "comp.request"}
APPROVE_PERMISSION = {"COMP_CHANGE": "comp.request"}   # comp change approved by another COMP_HR / HR admin


# ------------------------------------------------------------------ request / decide
def submit(conn, user: Principal, rtype: str, payload: dict) -> dict:
    if rtype not in APPLIERS:
        raise HRValidationError("알 수 없는 요청 유형")
    need = REQUEST_PERMISSION.get(rtype, "corehr.request")
    if not user.can(need):
        raise PermissionError(need)
    rid = "HCR-" + uuid.uuid4().hex[:10]
    cid = uuid.uuid4().hex
    eid = payload.get("employee_id")
    with transaction(conn):
        conn.execute("INSERT INTO hr_change_requests(request_id,type,employee_id,payload_json,status,requested_by,requested_at,correlation_id) VALUES (?,?,?,?, 'PENDING',?,?,?)",
                     (rid, rtype, eid, json.dumps(payload, ensure_ascii=False, sort_keys=True), user.user_id, now_utc(), cid))
        audit(conn, user.user_id, "REQUEST_" + rtype, "hr_change_requests", rid, None, payload, correlation_id=cid)
    return dict(row(conn, "hr_change_requests", "request_id", rid))


def decide(conn, user: Principal, request_id: str, approve: bool, reason: str | None = None) -> dict:
    req = row(conn, "hr_change_requests", "request_id", request_id)
    if not req or req["status"] != "PENDING":
        raise HRValidationError("대기 중인 요청이 아님")
    need = APPROVE_PERMISSION.get(req["type"], "corehr.approve")
    if not (user.can(need) or user.can("corehr.approve")):
        raise PermissionError(need)
    if req["requested_by"] == user.user_id:
        raise HRValidationError("요청자 본인은 승인할 수 없음(4-eyes)")
    if not approve:
        if not reason:
            raise HRValidationError("반려 사유 필수")
        with transaction(conn):
            conn.execute("UPDATE hr_change_requests SET status='REJECTED', decided_by=?, decided_at=?, decision_reason=? WHERE request_id=?",
                         (user.user_id, now_utc(), reason, request_id))
            audit(conn, user.user_id, "REJECT_" + req["type"], "hr_change_requests", request_id, None, {"reason": reason}, correlation_id=req["correlation_id"])
        return row(conn, "hr_change_requests", "request_id", request_id)
    payload = json.loads(req["payload_json"])
    try:
        with transaction(conn):
            result = APPLIERS[req["type"]](conn, payload, user.user_id, req["correlation_id"])
            conn.execute("UPDATE hr_change_requests SET status='APPLIED', decided_by=?, decided_at=?, decision_reason=?, result_json=? WHERE request_id=?",
                         (user.user_id, now_utc(), reason, json.dumps(result, ensure_ascii=False), request_id))
    except (HRValidationError, sqlite3.IntegrityError) as e:
        # everything above was rolled back; record the failure separately
        with transaction(conn):
            conn.execute("UPDATE hr_change_requests SET status='FAILED', decided_by=?, decided_at=?, result_json=? WHERE request_id=?",
                         (user.user_id, now_utc(), json.dumps({"error": str(e)}, ensure_ascii=False), request_id))
            audit(conn, user.user_id, "FAILED_" + req["type"], "hr_change_requests", request_id, None, {"error": str(e)}, correlation_id=req["correlation_id"])
        raise HRValidationError(str(e)) from e
    return row(conn, "hr_change_requests", "request_id", request_id)
