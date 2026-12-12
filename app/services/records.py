"""Record-type data (not effective-dated): saved directly by authorised users, before/after written to audit_logs.
Effective-dated events (hire, exit, transfer, comp, org) never come here -- they go through corehr request/approval.
"""
from __future__ import annotations

import re
import uuid
from datetime import date

from ..auth import Principal
from ..db import transaction
from .audit import audit, row
from .corehr import HRValidationError, _months, _need, _next_id, insert_career, insert_education

DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _date_ok(*vals):
    for v in vals:
        if v not in (None, "") and not DATE.match(str(v)):
            raise HRValidationError(f"날짜 형식 오류: {v} (YYYY-MM-DD)")
        if v not in (None, ""):
            date.fromisoformat(v)


def _clean(body: dict, fields) -> dict:
    return {k: (str(body[k]).strip() if body.get(k) not in (None, "") else None) for k in fields if k in body}


# kind -> (table, pk, fields, permission section, insert function or None)
KINDS = {
    "education": ("education", "education_id", ["degree", "school_code", "major", "lab_name", "start_date", "end_date"], "education_career"),
    "career": ("career_history", "career_id", ["company_code", "job_family", "start_date", "end_date"], "education_career"),
    "training": ("training_history", "training_id", ["course", "completed_date", "hours", "status"], "learning"),
    "certification": ("certifications", "certification_id", ["name", "issued_date", "expiry_date"], "learning"),
}


def _check_access(conn, user: Principal, eid: str, section: str, action="employee.edit"):
    if not conn.execute("SELECT 1 FROM employees WHERE employee_id=?", (eid,)).fetchone():
        raise HRValidationError("직원 없음")
    if not user.can(action):
        raise PermissionError(action)
    from .people import business_date
    if section not in user.sections_for(conn, eid, business_date(conn)):
        raise PermissionError(section)


def _validate(kind, v):
    if kind == "education":
        _need(v, "degree", "school_code", "major", "start_date", "end_date")
        if v["degree"] not in ("Bachelor", "Master", "PhD"):
            raise HRValidationError("학위는 학사/석사/박사 중 선택")
        _date_ok(v["start_date"], v["end_date"])
        if v["end_date"] <= v["start_date"]:
            raise HRValidationError("종료일은 시작일 이후")
    elif kind == "career":
        _need(v, "company_code", "job_family", "start_date", "end_date")
        _date_ok(v["start_date"], v["end_date"])
        if v["end_date"] <= v["start_date"]:
            raise HRValidationError("종료일은 시작일 이후")
    elif kind == "training":
        _need(v, "course", "completed_date", "hours", "status")
        _date_ok(v["completed_date"])
        try:
            if float(v["hours"]) < 0:
                raise ValueError
        except ValueError:
            raise HRValidationError("교육 시간은 0 이상 숫자") from None
        if v["status"] not in ("ENROLLED", "COMPLETED", "DROPPED"):
            raise HRValidationError("상태는 수강중/이수/중도포기")
    elif kind == "certification":
        _need(v, "name", "issued_date")
        _date_ok(v["issued_date"], v.get("expiry_date"))
        if v.get("expiry_date") and v["expiry_date"] <= v["issued_date"]:
            raise HRValidationError("만료일은 취득일 이후")


def save_record(conn, user: Principal, eid: str, kind: str, body: dict, record_id: str | None = None) -> dict:
    if kind not in KINDS:
        raise HRValidationError("알 수 없는 항목")
    table, pk, fields, section = KINDS[kind]
    _check_access(conn, user, eid, section)
    v = _clean(body, fields)
    cid = uuid.uuid4().hex
    with transaction(conn):
        if record_id:
            before = row(conn, table, pk, record_id)
            if not before or before["employee_id"] != eid:
                raise HRValidationError("수정할 기록 없음")
            merged = {**{k: before.get(k) for k in fields}, **v}
            _validate(kind, merged)
            sets = dict(merged)
            if kind == "education":
                sets["study_months"] = _months(merged["start_date"], merged["end_date"])
            if kind == "training":
                sets["hours"] = float(merged["hours"])
            conn.execute(f"UPDATE {table} SET {', '.join(k + '=?' for k in sets)} WHERE {pk}=?", (*sets.values(), record_id))
            rid = record_id
            audit(conn, user.user_id, "RECORD_UPDATE", table, rid, before, row(conn, table, pk, rid), correlation_id=cid)
        else:
            _validate(kind, v)
            if kind == "education":
                rid = insert_education(conn, eid, v)
            elif kind == "career":
                rid = insert_career(conn, eid, v)
            elif kind == "training":
                rid = _next_id(conn, "training_history", "training_id", "TR-APP-", 4)
                conn.execute("INSERT INTO training_history VALUES (?,?,?,?,?,?, 'APP')", (rid, eid, v["course"], v["completed_date"], float(v["hours"]), v["status"]))
            else:
                rid = _next_id(conn, "certifications", "certification_id", "CT-APP-", 4)
                conn.execute("INSERT INTO certifications VALUES (?,?,?,?,?, 'APP')", (rid, eid, v["name"], v["issued_date"], v.get("expiry_date")))
            audit(conn, user.user_id, "RECORD_CREATE", table, rid, None, row(conn, table, pk, rid), correlation_id=cid)
    return row(conn, table, pk, rid)


def delete_record(conn, user: Principal, eid: str, kind: str, record_id: str, reason: str | None) -> dict:
    """Wrongly entered record. The full row stays in audit_logs (before_json)."""
    if kind not in KINDS:
        raise HRValidationError("알 수 없는 항목")
    table, pk, _, section = KINDS[kind]
    _check_access(conn, user, eid, section)
    if not reason:
        raise HRValidationError("삭제 사유 필수")
    with transaction(conn):
        before = row(conn, table, pk, record_id)
        if not before or before["employee_id"] != eid:
            raise HRValidationError("삭제할 기록 없음")
        conn.execute(f"DELETE FROM {table} WHERE {pk}=?", (record_id,))
        audit(conn, user.user_id, "RECORD_DELETE", table, record_id, before, None, reason=reason, correlation_id=uuid.uuid4().hex)
    return {"deleted": record_id}


BASIC_FIELDS = ["display_name", "name_en", "nationality", "employment_type"]


def save_basic(conn, user: Principal, eid: str, body: dict) -> dict:
    _check_access(conn, user, eid, "basic")
    v = _clean(body, BASIC_FIELDS)
    if "display_name" in v and not v["display_name"]:
        raise HRValidationError("이름은 비울 수 없음")
    if "nationality" in v and not v["nationality"]:
        raise HRValidationError("국적은 비울 수 없음")
    if v.get("employment_type") and v["employment_type"] not in ("Regular", "Contract", "Intern"):
        raise HRValidationError("고용형태는 정규/계약/인턴")
    with transaction(conn):
        before = row(conn, "employees", "employee_id", eid)
        sets = {k: v[k] for k in v if k != "employment_type" or v[k]}
        if not sets:
            raise HRValidationError("변경 사항 없음")
        conn.execute(f"UPDATE employees SET {', '.join(k + '=?' for k in sets)}, row_version=row_version+1 WHERE employee_id=?", (*sets.values(), eid))
        audit(conn, user.user_id, "RECORD_UPDATE", "employees", eid, before, row(conn, "employees", "employee_id", eid), correlation_id=uuid.uuid4().hex)
    return row(conn, "employees", "employee_id", eid)


RESTRICTED_FIELDS = ["emergency_contact_name", "emergency_contact_number", "emergency_relationship", "family_status",
                     "dependent_children", "veteran_status", "disability_status", "visa_type", "visa_expiry"]


def save_restricted(conn, user: Principal, eid: str, body: dict) -> dict:
    _check_access(conn, user, eid, "restricted", action="restricted.edit")
    v = _clean(body, RESTRICTED_FIELDS)
    _date_ok(v.get("visa_expiry"))
    if v.get("visa_type") and v["visa_type"].upper() == "N/A":
        v["visa_type"] = None        # "없음" is NULL, never the string N/A
    if v.get("dependent_children") is not None:
        if not v["dependent_children"].isdigit():
            raise HRValidationError("자녀 수는 0 이상 정수")
        v["dependent_children"] = int(v["dependent_children"])
    with transaction(conn):
        before = row(conn, "restricted_personal", "employee_id", eid)
        if before:
            if v:
                conn.execute(f"UPDATE restricted_personal SET {', '.join(k + '=?' for k in v)}, row_version=row_version+1 WHERE employee_id=?", (*v.values(), eid))
        else:
            conn.execute(f"INSERT INTO restricted_personal(employee_id, privacy_class{''.join(', ' + k for k in v)}) VALUES (?, 'RESTRICTED_SYNTHETIC'{', ?' * len(v)})",
                         (eid, *v.values()))
        # masked audit: field names only for contact numbers
        after = row(conn, "restricted_personal", "employee_id", eid)
        audit(conn, user.user_id, "RESTRICTED_UPDATE", "restricted_personal", eid, before, after, correlation_id=uuid.uuid4().hex)
    return after


# ------------------------------------------------------------------ patents (research records)
def create_patent(conn, user: Principal, body: dict) -> dict:
    if not user.can("research.edit"):
        raise PermissionError("research.edit")
    _need(body, "title", "jurisdiction", "filed_date", "status")
    _date_ok(body["filed_date"], body.get("registered_date"))
    if body["status"] not in ("PENDING", "REGISTERED", "ABANDONED"):
        raise HRValidationError("상태는 출원/등록/포기")
    if (body["status"] == "REGISTERED") != bool(body.get("registered_date")):
        raise HRValidationError("등록 상태는 등록일과 함께 입력(등록 아닌 경우 등록일 비움)")
    inv = [i for i in (body.get("inventors") or []) if i]
    if not inv:
        raise HRValidationError("발명자 최소 1명")
    if len(set(inv)) != len(inv):
        raise HRValidationError("발명자 중복")
    with transaction(conn):
        for e in inv:
            if not conn.execute("SELECT 1 FROM employees WHERE employee_id=?", (e,)).fetchone():
                raise HRValidationError(f"직원 없음: {e}")
            if not conn.execute("SELECT 1 FROM employment_spells WHERE employee_id=? AND hire_date<=? AND (exit_date IS NULL OR ?<exit_date)",
                                (e, body["filed_date"], body["filed_date"])).fetchone():
                raise HRValidationError(f"{e}: 출원일에 재직 중이 아님")
        pid = _next_id(conn, "patents", "patent_id", "PT-APP-", 4)
        ref = "SYN-PAT-" + uuid.uuid4().hex[:8].upper()
        conn.execute("INSERT INTO patents VALUES (?,?,?,?,?,?,?)", (pid, body["title"].strip(), body["jurisdiction"], ref, body["filed_date"],
                                                                   body.get("registered_date") or None, body["status"]))
        for n, e in enumerate(inv, start=1):
            conn.execute("INSERT INTO patent_inventors VALUES (?,?,?)", (pid, e, n))
        audit(conn, user.user_id, "PATENT_CREATE", "patents", pid, None, {**row(conn, "patents", "patent_id", pid), "inventors": inv}, correlation_id=uuid.uuid4().hex)
    return {**row(conn, "patents", "patent_id", pid), "inventors": inv}
