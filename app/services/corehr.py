"""Core HR writes. Flow: request (PENDING) -> approve by a different user -> validate again -> apply in ONE transaction
(+ audit before/after) -> APPLIED. Any validation or integrity error rolls everything back and marks the request FAILED.
History is never overwritten: intervals are closed at the effective date and new rows are appended.
"""
from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import date, timedelta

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
def _org_valid(conn, org_id, d):
    return conn.execute("SELECT 1 FROM organization_versions WHERE org_id=? AND valid_from<=? AND (valid_to IS NULL OR ?<valid_to)",
                        (org_id, d, d)).fetchone() is not None


def _months(a: str, b: str) -> int:
    ya, ma, da = map(int, a.split("-"))
    yb, mb, db_ = map(int, b.split("-"))
    return max(0, (yb - ya) * 12 + (mb - ma) - (1 if db_ < da else 0))


def insert_education(conn, eid, e):
    _need(e, "degree", "school_code", "major", "start_date", "end_date")
    if e["degree"] not in ("Bachelor", "Master", "PhD"):
        raise HRValidationError("학위는 학사/석사/박사 중 선택")
    if e["end_date"] <= e["start_date"]:
        raise HRValidationError("학력 종료일은 시작일 이후")
    rid = _next_id(conn, "education", "education_id", "ED", 4)
    conn.execute("INSERT INTO education VALUES (?,?,?,?,?,?,?,?,?)", (rid, eid, e["degree"], e["school_code"], e["major"], e.get("lab_name") or None,
                                                                    e["start_date"], e["end_date"], _months(e["start_date"], e["end_date"])))
    return rid


def insert_career(conn, eid, c):
    _need(c, "company_code", "job_family", "start_date", "end_date")
    if c["end_date"] <= c["start_date"]:
        raise HRValidationError("경력 종료일은 시작일 이후")
    rid = _next_id(conn, "career_history", "career_id", "CR", 4)
    conn.execute("INSERT INTO career_history VALUES (?,?,?,?,?,?)", (rid, eid, c["company_code"], c["job_family"], c["start_date"], c["end_date"]))
    return rid


def apply_hire(conn, p, actor, cid):
    """Two paths: TO-linked (Accepted requisition -> Filled) or HR direct registration (reason required). Employee id is server-issued."""
    source = p.get("source") or ("TO" if p.get("requisition_id") else "DIRECT")
    _need(p, "display_name", "nationality", "hire_date", "office", "annual_base", "currency")
    req = None
    if source == "TO":
        _need(p, "requisition_id")
        req = row(conn, "requisitions", "requisition_id", p["requisition_id"])
        if not req:
            raise HRValidationError("TO 없음")
        if req["status"] != "Accepted" or not req["accepted_candidate_id"]:
            raise HRValidationError(f"TO 연계 입사는 Accepted TO만 가능 (현재 {req['status']})")
        org_id, country = req["org_id"], req["work_country"]
        job = p.get("job_title") or req["job_title"]
    elif source == "DIRECT":
        _need(p, "direct_reason", "org_id", "job_title", "work_country")
        org_id, country, job = p["org_id"], p["work_country"], p["job_title"]
    else:
        raise HRValidationError("등록 경로는 TO 또는 DIRECT")
    hd = p["hire_date"]
    if not _org_valid(conn, org_id, hd):
        raise HRValidationError("입사일에 유효하지 않은 조직")
    if country not in ("KR", "US"):
        raise HRValidationError("근무국가는 KR 또는 US")
    if not p["office"].startswith(country + "-"):
        raise HRValidationError(f"근무지는 {country} 오피스여야 함")
    expected_cur = "KRW" if country == "KR" else "USD"
    if p["currency"] != expected_cur:
        raise HRValidationError(f"통화는 근무국가 {country} 기준 {expected_cur}")
    if not str(p["annual_base"]).isdigit() or (p.get("annual_pbb_target") and not str(p["annual_pbb_target"]).isdigit()):
        raise HRValidationError("연봉·목표 PBB는 0 이상 정수")
    eid = _next_employee_id(conn)          # server-issued employee id
    conn.execute("INSERT INTO employees(employee_id,display_name,nationality,employment_type,data_source,name_en) VALUES (?,?,?,?, 'APP',?)",
                 (eid, p["display_name"], p["nationality"], p.get("employment_type") or "Regular", p.get("name_en") or None))
    conn.execute("INSERT INTO employment_spells(spell_id,employee_id,hire_date) VALUES (?,?,?)", (f"SP-{eid}-1", eid, hd))
    conn.execute("INSERT INTO work_location_history VALUES (?,?,?,?,?,NULL,'APP')", (f"WL-{eid}-1", eid, country, p["office"], hd))
    asg = _next_id(conn, "assignments", "assignment_id", "AS", 4)
    conn.execute("""INSERT INTO assignments(assignment_id,employee_id,org_id,assignment_type,job_title,valid_from,allocation_pct,change_reason)
                    VALUES (?,?,?,'PRIMARY',?,?,100,?)""", (asg, eid, org_id, job, hd, "Hire" if source == "TO" else "Hire (direct)"))
    comp = _next_id(conn, "compensation_history", "comp_id", "CP", 4)
    conn.execute("""INSERT INTO compensation_history(comp_id,employee_id,valid_from,currency,annual_base,annual_pbb_target)
                    VALUES (?,?,?,?,?,?)""", (comp, eid, hd, p["currency"], int(p["annual_base"]), int(p.get("annual_pbb_target") or 0)))
    for e in p.get("education") or []:
        insert_education(conn, eid, e)
    for c in p.get("career") or []:
        insert_career(conn, eid, c)
    if p.get("restricted"):
        r = p["restricted"]
        conn.execute("""INSERT INTO restricted_personal(employee_id,emergency_contact_name,emergency_contact_number,emergency_relationship,family_status,
                        dependent_children,visa_type,visa_expiry,privacy_class) VALUES (?,?,?,?,?,?,?,?,'RESTRICTED_SYNTHETIC')""",
                     (eid, r.get("emergency_contact_name"), r.get("emergency_contact_number"), r.get("emergency_relationship"), r.get("family_status"),
                      int(r["dependent_children"]) if r.get("dependent_children") not in (None, "") else None, r.get("visa_type") or None, r.get("visa_expiry") or None))
    if req:
        conn.execute("""UPDATE requisitions SET status='Filled', filled_employee_id=?, expected_start_date=?, row_version=row_version+1
                        WHERE requisition_id=? AND row_version=?""", (eid, hd, req["requisition_id"], req["row_version"]))
        if conn.execute("SELECT changes()").fetchone()[0] != 1:
            raise HRValidationError("TO가 동시에 변경됨(버전 충돌)")
        conn.execute("UPDATE candidates SET current_stage='Joined' WHERE candidate_id=?", (req["accepted_candidate_id"],))
        conn.execute("INSERT INTO candidate_stage_events VALUES (?,?,?,'Joined',?)",
                     (_next_id(conn, "candidate_stage_events", "stage_event_id", "CE", 5), req["accepted_candidate_id"], req["requisition_id"], hd))
        # planned hire is now realised by a real spell -> close the plan row so forecasts never count it twice
        conn.execute("UPDATE planned_events SET status='Completed' WHERE requisition_id=? AND status='Scheduled'", (req["requisition_id"],))
    after = {"employee": row(conn, "employees", "employee_id", eid), "assignment_id": asg, "comp_id": comp, "org_id": org_id,
             "source": source, "requisition": req and req["requisition_id"], "direct_reason": p.get("direct_reason")}
    audit(conn, actor, "HIRE", "employees", eid, None, after, reason=p.get("direct_reason"), correlation_id=cid)
    return {"employee_id": eid, "assignment_id": asg, "comp_id": comp, "source": source}


def _close(conn, table, pk, where, params, d, actor, cid, action):
    """Close open/overlapping intervals at d (valid_to = d). Rows starting on/after d are rejected (no silent rewrite)."""
    for r in conn.execute(f"SELECT * FROM {table} WHERE {where}", params).fetchall():
        r = dict(r)
        if r["valid_from"] >= d:
            raise HRValidationError(f"{table} {r[pk]}가 효력일 이후 시작 — 먼저 해당 이력을 정정해야 함")
        if r["valid_to"] is None or r["valid_to"] > d:
            conn.execute(f"UPDATE {table} SET valid_to=? WHERE {pk}=?", (d, r[pk]))
            audit(conn, actor, action, table, r[pk], {"valid_to": r["valid_to"]}, {"valid_to": d}, correlation_id=cid)


EXIT_TYPES = ("Voluntary", "Involuntary", "Contractual", "Other")


def apply_terminate(conn, p, actor, cid):
    _need(p, "employee_id", "exit_date", "exit_type", "exit_reason")
    eid, d = p["employee_id"], p["exit_date"]
    sp = _open_spell(conn, eid)
    if not sp:
        raise HRValidationError("재직 중인 고용 구간이 없음")
    if d <= sp["hire_date"]:
        raise HRValidationError("퇴사 효력일은 입사일 이후여야 함")
    if p["exit_type"] not in EXIT_TYPES:
        raise HRValidationError("퇴사 유형은 자발적/비자발적/계약만료/기타")
    lwd = p.get("last_working_day") or (date.fromisoformat(d) - timedelta(days=1)).isoformat()
    if not (sp["hire_date"] <= lwd < d):
        raise HRValidationError("최종 근무일은 입사일 이후, 퇴사 효력일 이전이어야 함")
    if p.get("notice_date") and not (sp["hire_date"] <= p["notice_date"] <= d):
        raise HRValidationError("퇴사 의사 전달일은 입사일과 퇴사 효력일 사이여야 함")
    if conn.execute("""SELECT 1 FROM leave_records WHERE employee_id=? AND status='APPROVED'
                       AND COALESCE(actual_return_date, planned_return_date) > ?""", (eid, d)).fetchone():
        raise HRValidationError("퇴사 효력일 이후까지 이어지는 휴직이 있음 — 복직/휴직 종료 먼저 처리")
    before = dict(sp)
    conn.execute("""UPDATE employment_spells SET exit_date=?, exit_type=?, exit_reason=?, notice_date=?, last_working_day=?, row_version=row_version+1
                    WHERE spell_id=?""", (d, p["exit_type"], p["exit_reason"], p.get("notice_date") or None, lwd, sp["spell_id"]))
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
    from . import perfcomp
    types, amounts, review_id = perfcomp.validate_comp_meta(conn, p, eid, base - cur["annual_base"])
    conn.execute("UPDATE compensation_history SET valid_to=?, row_version=row_version+1 WHERE comp_id=?", (d, cur["comp_id"]))
    new = _next_id(conn, "compensation_history", "comp_id", "CP", 4)
    conn.execute("INSERT INTO compensation_history(comp_id,employee_id,valid_from,valid_to,currency,annual_base,annual_pbb_target) VALUES (?,?,?,?,?,?,?)",
                 (new, eid, d, cur["valid_to"], cur["currency"], base, pbb))
    audit(conn, actor, "COMP_CHANGE", "compensation_history", new, dict(cur), row(conn, "compensation_history", "comp_id", new), correlation_id=cid)
    perfcomp.insert_comp_details(conn, new, eid, p, types, amounts, review_id, actor, cid)
    return {"closed": cur["comp_id"], "new_comp_id": new}


# ------------------------------------------------------------------ organisation reorganisation
ORG_OPS = ("CREATE", "RENAME", "MOVE", "LEADER", "CLOSE", "ASSIGN")      # also the apply order (phase)
ORG_TYPES = ("EXEC", "GROUP", "TEAM")


def _cur_version(conn, org_id, d):
    return conn.execute("SELECT * FROM organization_versions WHERE org_id=? AND valid_from<=? AND (valid_to IS NULL OR ?<valid_to)",
                        (org_id, d, d)).fetchone()


def _new_org_id(conn):
    n = 1
    while conn.execute("SELECT 1 FROM organizations WHERE org_id=?", (f"N{n:03d}",)).fetchone():
        n += 1
    return f"N{n:03d}"


def _new_version(conn, org_id, d, name, parent, actor, cid):
    """Close the version valid at d and append a new one from d (never overwrite history)."""
    cur = _cur_version(conn, org_id, d)
    if not cur:
        raise HRValidationError(f"{org_id}: 효력일에 유효한 조직이 아님")
    if conn.execute("SELECT 1 FROM organization_versions WHERE org_id=? AND valid_from>?", (org_id, d)).fetchone():
        raise HRValidationError(f"{org_id}: 효력일 이후 예정된 조직 변경이 있음")
    if cur["valid_from"] == d:              # version created on the same effective date (same batch) -> amend it
        conn.execute("UPDATE organization_versions SET org_name=?, parent_org_id=? WHERE org_version_id=?", (name, parent, cur["org_version_id"]))
        vid = cur["org_version_id"]
    else:
        conn.execute("UPDATE organization_versions SET valid_to=? WHERE org_version_id=?", (d, cur["org_version_id"]))
        vid = f"OV-{org_id}-{d}"
        conn.execute("INSERT INTO organization_versions VALUES (?,?,?,?,?,?, 'APP')", (vid, org_id, name, parent, d, cur["valid_to"]))
    audit(conn, actor, "ORG_VERSION", "organization_versions", vid, dict(cur), {"org_name": name, "parent_org_id": parent, "valid_from": d}, correlation_id=cid)
    return vid


def _resolve_org(conn, ref, d, created):
    """Org reference by code, by a code created earlier in the same request, or by a unique name valid at d."""
    if not ref:
        return None
    if ref in created or _cur_version(conn, ref, d):
        return ref
    hits = conn.execute("SELECT org_id FROM organization_versions WHERE org_name=? AND valid_from<=? AND (valid_to IS NULL OR ?<valid_to)", (ref, d, d)).fetchall()
    hits = list({h[0] for h in hits} | {k for k, v in created.items() if v == ref})
    if len(hits) == 1:
        return hits[0]
    raise HRValidationError(f"조직 '{ref}'을(를) 찾을 수 없거나 이름이 중복됨")


def apply_org_reorg(conn, p, actor, cid):
    """One effective date, many operations, one transaction. Post-checks: no cycle, closed orgs empty, leaders employed."""
    _need(p, "effective_date", "ops")
    d = p["effective_date"]
    ops = p["ops"]
    if not isinstance(ops, list) or not ops:
        raise HRValidationError("조직개편 작업이 없음")
    for i, op in enumerate(ops):
        if op.get("op") not in ORG_OPS:
            raise HRValidationError(f"{i + 1}행: 알 수 없는 작업 {op.get('op')}")
    created: dict[str, str] = {}
    closed: list[str] = []
    done = []
    for phase in ORG_OPS:
        for op in [o for o in ops if o["op"] == phase]:
            if phase == "CREATE":
                _need(op, "name", "org_type")
                if op["org_type"] not in ORG_TYPES:
                    raise HRValidationError("조직유형은 EXEC/GROUP/TEAM")
                parent = _resolve_org(conn, op.get("parent"), d, created)
                if op["org_type"] != "EXEC" and not parent:
                    raise HRValidationError(f"{op['name']}: 상위 조직 필요")
                oid = (op.get("org_id") or "").strip().upper() or _new_org_id(conn)
                if conn.execute("SELECT 1 FROM organizations WHERE org_id=?", (oid,)).fetchone():
                    raise HRValidationError(f"조직코드 {oid} 이미 사용 중")
                prow = row(conn, "organizations", "org_id", parent) if parent else None
                group = oid if op["org_type"] in ("EXEC", "GROUP") else (prow["group_code"] if prow else oid)
                func = op.get("function") or (prow["function"] if prow else op["name"])
                conn.execute("INSERT INTO organizations VALUES (?,?,?,?,?,NULL)", (oid, group, func, op["org_type"], d))
                conn.execute("INSERT INTO organization_versions VALUES (?,?,?,?,?,NULL,'APP')", (f"OV-{oid}-{d}", oid, op["name"], parent, d))
                created[oid] = op["name"]
                audit(conn, actor, "ORG_CREATE", "organizations", oid, None, {"name": op["name"], "parent": parent, "type": op["org_type"], "from": d}, correlation_id=cid)
                done.append({"op": phase, "org_id": oid, "name": op["name"]})
            elif phase in ("RENAME", "MOVE"):
                oid = _resolve_org(conn, op.get("org_id"), d, created)
                if not oid:
                    raise HRValidationError(f"{phase}: 조직 필요")
                cur = _cur_version(conn, oid, d)
                name = op.get("name") if phase == "RENAME" else cur["org_name"]
                parent = _resolve_org(conn, op.get("parent"), d, created) if phase == "MOVE" else cur["parent_org_id"]
                if phase == "RENAME" and not name:
                    raise HRValidationError(f"{oid}: 새 조직명 필요")
                if phase == "MOVE" and not parent:
                    raise HRValidationError(f"{oid}: 새 상위 조직 필요")
                if parent == oid:
                    raise HRValidationError(f"{oid}: 자기 자신을 상위 조직으로 지정할 수 없음")
                _new_version(conn, oid, d, name, parent, actor, cid)
                done.append({"op": phase, "org_id": oid, "name": name, "parent": parent})
            elif phase == "LEADER":
                oid = _resolve_org(conn, op.get("org_id"), d, created)
                if not oid:
                    raise HRValidationError("조직장 변경: 조직 필요")
                for ld in conn.execute("SELECT * FROM org_leadership WHERE org_id=? AND (valid_to IS NULL OR valid_to>?)", (oid, d)).fetchall():
                    if ld["valid_from"] >= d:
                        raise HRValidationError(f"{oid}: 효력일 이후 시작하는 조직장 이력이 있음")
                    conn.execute("UPDATE org_leadership SET valid_to=? WHERE leadership_id=?", (d, ld["leadership_id"]))
                    audit(conn, actor, "LEADER_END", "org_leadership", ld["leadership_id"], dict(ld), {"valid_to": d}, correlation_id=cid)
                if op.get("employee_id"):
                    if not _active_spell(conn, op["employee_id"], d):
                        raise HRValidationError(f"{op['employee_id']}: 효력일에 재직 중이 아님")
                    otype = row(conn, "organizations", "org_id", oid)["org_type"]
                    role = op.get("role") or {"TEAM": "Team Lead", "GROUP": "Group Lead"}.get(otype, oid)
                    lid = _next_id(conn, "org_leadership", "leadership_id", "OL", 3)
                    conn.execute("INSERT INTO org_leadership VALUES (?,?,?,?,?,NULL)", (lid, oid, op["employee_id"], role, d))
                    audit(conn, actor, "LEADER_START", "org_leadership", lid, None, row(conn, "org_leadership", "leadership_id", lid), correlation_id=cid)
                done.append({"op": phase, "org_id": oid, "employee_id": op.get("employee_id")})
            elif phase == "CLOSE":
                oid = _resolve_org(conn, op.get("org_id"), d, created)
                cur = oid and _cur_version(conn, oid, d)
                if not cur:
                    raise HRValidationError(f"폐지: 효력일에 유효한 조직이 아님 ({op.get('org_id')})")
                if cur["valid_from"] == d:
                    raise HRValidationError(f"{oid}: 같은 효력일에 신설·변경한 조직은 폐지할 수 없음")
                conn.execute("UPDATE organization_versions SET valid_to=? WHERE org_version_id=?", (d, cur["org_version_id"]))
                for ld in conn.execute("SELECT * FROM org_leadership WHERE org_id=? AND (valid_to IS NULL OR valid_to>?)", (oid, d)).fetchall():
                    conn.execute("UPDATE org_leadership SET valid_to=? WHERE leadership_id=?", (d, ld["leadership_id"]))
                    audit(conn, actor, "LEADER_END", "org_leadership", ld["leadership_id"], dict(ld), {"valid_to": d}, correlation_id=cid)
                conn.execute("UPDATE organizations SET closed_date=? WHERE org_id=?", (d, oid))
                audit(conn, actor, "ORG_CLOSE", "organizations", oid, dict(cur), {"closed_date": d}, correlation_id=cid)
                closed.append(oid)
                done.append({"op": phase, "org_id": oid})
            elif phase == "ASSIGN":
                _need(op, "employee_id", "org_id")
                to = _resolve_org(conn, op["org_id"], d, created)
                apply_transfer(conn, {"employee_id": op["employee_id"], "effective_date": d, "to_org_id": to, "job_title": op.get("job_title")}, actor, cid)
                done.append({"op": phase, "employee_id": op["employee_id"], "org_id": to})
    _check_org_state(conn, d, closed)
    if p.get("batch_id"):
        conn.execute("UPDATE import_batches SET status='COMMITTED', committed_at=? WHERE batch_id=? AND module='org_reorg' AND status='VALIDATED'",
                     (now_utc(), p["batch_id"]))
        if conn.execute("SELECT changes()").fetchone()[0] != 1:
            raise HRValidationError("조직개편 배치가 검증 상태가 아님(이미 반영되었거나 실패)")
    return {"effective_date": d, "applied": done, "created": list(created)}


def _check_org_state(conn, d, closed):
    vers = {r["org_id"]: r["parent_org_id"] for r in conn.execute(
        "SELECT org_id, parent_org_id FROM organization_versions WHERE valid_from<=? AND (valid_to IS NULL OR ?<valid_to)", (d, d))}
    for oid, parent in vers.items():
        if parent and parent not in vers:
            raise HRValidationError(f"{oid}: 상위 조직 {parent}이(가) 효력일에 존재하지 않음(폐지된 상위 아래 하위 조직이 남음)")
        seen, cur = set(), oid
        while cur:
            if cur in seen:
                raise HRValidationError(f"조직 순환 참조: {oid}")
            seen.add(cur)
            cur = vers.get(cur)
    for oid in closed:
        n = conn.execute("""SELECT COUNT(*) FROM assignments a JOIN employment_spells s ON s.employee_id=a.employee_id AND s.hire_date<=:d AND (s.exit_date IS NULL OR :d<s.exit_date)
            WHERE a.org_id=:o AND a.valid_from<=:d AND (a.valid_to IS NULL OR :d<a.valid_to)""", {"o": oid, "d": d}).fetchone()[0]
        if n:
            raise HRValidationError(f"{oid}: 폐지 효력일에 소속(겸직 포함) {n}명이 남아 있음 — 인원이동을 함께 등록")
    for r in conn.execute("""SELECT l.org_id, l.employee_id FROM org_leadership l WHERE l.valid_from<=:d AND (l.valid_to IS NULL OR :d<l.valid_to)
                             AND NOT EXISTS (SELECT 1 FROM employment_spells s WHERE s.employee_id=l.employee_id AND s.hire_date<=:d AND (s.exit_date IS NULL OR :d<s.exit_date))""", {"d": d}):
        raise HRValidationError(f"{r['org_id']}: 조직장 {r['employee_id']}이(가) 효력일에 재직 중이 아님")


APPLIERS = {"HIRE": apply_hire, "TERMINATE": apply_terminate, "TRANSFER": apply_transfer,
            "LEAVE_START": apply_leave_start, "LEAVE_RETURN": apply_leave_return, "COMP_CHANGE": apply_comp_change,
            "ORG_REORG": apply_org_reorg, "SALARY_ROUND": None}
REQUEST_PERMISSION = {"COMP_CHANGE": "comp.request", "ORG_REORG": "org.request", "SALARY_ROUND": "comp.request"}
APPROVE_PERMISSION = {"COMP_CHANGE": "comp.request", "SALARY_ROUND": "comp.request"}   # approved by another COMP_HR / HR admin


def apply_salary_round(conn, p, actor, cid):
    from .perfcomp import apply_salary_round as apply
    return apply(conn, p, actor, cid)


APPLIERS["SALARY_ROUND"] = apply_salary_round


def apply_to_open(conn, p, actor, cid):
    from .recruiting import apply_to_open as apply
    return apply(conn, p, actor, cid)


APPLIERS["TO_OPEN"] = apply_to_open
REQUEST_PERMISSION["TO_OPEN"] = "recruiting.edit"      # approved by HR admin (corehr.approve), never the requester


def _on_not_applied(conn, req, actor):
    """Requests whose subject has its own status (salary round) go back to draft when rejected or failed."""
    if req["type"] == "SALARY_ROUND":
        from .perfcomp import on_round_rejected
        on_round_rejected(conn, json.loads(req["payload_json"]), actor, req["correlation_id"])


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
            _on_not_applied(conn, req, user.user_id)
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
            _on_not_applied(conn, req, user.user_id)
        raise HRValidationError(str(e)) from e
    return row(conn, "hr_change_requests", "request_id", request_id)


def preview(conn, user: Principal, rtype: str, payload: dict) -> dict:
    """Dry run: run the real applier inside a transaction, collect the audit trail it would write, then ROLLBACK.
    Same validation as approval, so what the user sees is what will happen (as of now)."""
    if rtype not in APPLIERS:
        raise HRValidationError("알 수 없는 요청 유형")
    need = REQUEST_PERMISSION.get(rtype, "corehr.request")
    if not user.can(need):
        raise PermissionError(need)
    if rtype == "HIRE" and payload.get("restricted") and not user.can("restricted.edit"):
        raise PermissionError("restricted.edit")
    cid = "PREVIEW-" + uuid.uuid4().hex[:8]
    from .people import org_chart
    d = payload.get("effective_date") or payload.get("exit_date") or payload.get("hire_date") or payload.get("start_date")
    conn.execute("BEGIN IMMEDIATE")
    try:
        before_tree = org_chart(conn, d) if rtype == "ORG_REORG" and d else None
        try:
            result = APPLIERS[rtype](conn, payload, user.user_id, cid)
        except (HRValidationError, sqlite3.IntegrityError) as e:
            return {"ok": False, "error": str(e), "changes": []}
        changes = [{"action": r["action"], "entity": r["entity"], "entity_id": r["entity_id"],
                    "before": json.loads(r["before_json"]) if r["before_json"] else None,
                    "after": json.loads(r["after_json"]) if r["after_json"] else None}
                   for r in conn.execute("SELECT * FROM audit_logs WHERE correlation_id=? ORDER BY audit_id", (cid,))]
        out = {"ok": True, "result": result, "changes": changes}
        if before_tree:
            from .people import compare_trees
            out["org_diff"] = compare_trees(before_tree, org_chart(conn, d))
        return out
    finally:
        conn.execute("ROLLBACK")


def describe(rtype: str, p: dict) -> str:
    """Human-readable one-line summary (no raw JSON on screens)."""
    try:
        if rtype == "HIRE":
            src = "TO " + p.get("requisition_id", "") if (p.get("source") or ("TO" if p.get("requisition_id") else "DIRECT")) == "TO" else "직접 등록"
            return f"{p.get('display_name', '')} 입사 {p.get('hire_date', '')} · {src}"
        if rtype == "TERMINATE":
            return f"{p.get('employee_id', '')} 퇴사 효력일 {p.get('exit_date', '')} · {p.get('exit_type', '')} / {p.get('exit_reason', '')}"
        if rtype == "TRANSFER":
            return f"{p.get('employee_id', '')} → {p.get('to_org_id', '')} ({p.get('effective_date', '')})" + (f" · 직무 {p['job_title']}" if p.get("job_title") else "")
        if rtype == "LEAVE_START":
            return f"{p.get('employee_id', '')} 휴직 {p.get('leave_type', '')} {p.get('start_date', '')}~{p.get('planned_return_date', '')}"
        if rtype == "LEAVE_RETURN":
            return f"휴직 {p.get('leave_id', '')} 복직 {p.get('actual_return_date', '')}"
        if rtype == "COMP_CHANGE":
            return f"{p.get('employee_id', '')} 보상 변경 {p.get('effective_date', '')}"
        if rtype == "TO_OPEN":
            from .recruiting import describe as d_
            return d_(p)
        if rtype == "SALARY_ROUND":
            return f"연봉조정 {p.get('round_id', '')} 일괄 반영 · 효력일 {p.get('effective_date', '')}"
        if rtype == "ORG_REORG":
            names = {"CREATE": "신설", "RENAME": "명칭변경", "MOVE": "상위변경", "LEADER": "조직장", "CLOSE": "폐지", "ASSIGN": "인원이동"}
            cnt = {}
            for o in p.get("ops", []):
                cnt[names.get(o.get("op"), o.get("op"))] = cnt.get(names.get(o.get("op"), o.get("op")), 0) + 1
            return f"조직개편 {p.get('effective_date', '')} · " + ", ".join(f"{k} {v}" for k, v in cnt.items())
    except Exception:
        pass
    return rtype
