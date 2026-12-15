"""Access management (인사팀장 only): grant / revoke roles per account, deactivate accounts. Every change is audited.

- Roles are never deleted: a revoke closes valid_to (a grant made the same day is removed instead, since valid_to must be > valid_from).
- Changes take effect on the account's next request (roles are read per request).
- The acting lead cannot remove their own HR_LEAD role or deactivate themselves (keeps at least one manager of access).
"""
from __future__ import annotations

import uuid

from .. import auth as A
from ..db import transaction
from .audit import audit, row
from .corehr import HRValidationError

ROLE_LABEL = {"HR_LEAD": "인사팀장", "HR_ADMIN": "HR 관리자", "HR_OPS": "HR 운영", "COMP_HR": "보상 담당", "RECRUITER": "채용 담당",
              "MANAGER": "조직장", "EXEC_FINANCE": "경영진", "EMPLOYEE": "임직원"}


def _today(conn) -> str:
    return conn.execute("SELECT date('now')").fetchone()[0]


def _system(u) -> bool:
    return u["login"].startswith("system-")      # data loader identities: never granted roles or activated


def _need(user):
    if not user.can("access.manage"):
        raise PermissionError("access.manage")


def users(conn, user) -> dict:
    _need(user)
    t = _today(conn)
    orgs = {r["org_id"]: r["org_name"] for r in conn.execute(
        "SELECT org_id, org_name FROM organization_versions WHERE valid_from <= ? AND (valid_to IS NULL OR ? < valid_to)", (t, t))}
    out = []
    for u in conn.execute("""SELECT u.user_id, u.login, u.display_name, u.employee_id, u.is_active, e.display_name employee_name
                             FROM users u LEFT JOIN employees e USING(employee_id) ORDER BY u.login"""):
        roles = [dict(r) for r in conn.execute("SELECT role, scope, valid_from, valid_to FROM role_assignments WHERE user_id=? ORDER BY valid_from DESC, role", (u["user_id"],))]
        for r in roles:
            r["active"] = r["valid_from"] <= t and (r["valid_to"] is None or r["valid_to"] > t)
            r["label"] = ROLE_LABEL.get(r["role"], r["role"])
            r["scope_label"] = {"ALL": "전사", "SELF": "본인"}.get(r["scope"]) or f"{orgs.get(r['scope'][4:], r['scope'][4:])} (하위 포함)"
        out.append({**dict(u), "roles": roles, "is_self": u["user_id"] == user.user_id, "system": _system(u)})
    return {"today": t, "users": out, "roles": [{"role": k, "label": v} for k, v in ROLE_LABEL.items()],
            "orgs": [{"org_id": k, "org_name": v} for k, v in sorted(orgs.items(), key=lambda x: x[1])]}


def _check_scope(conn, role, scope):
    if role not in A.ROLES or role == "PUBLIC":
        raise HRValidationError(f"알 수 없는 역할: {role}")
    if scope not in ("ALL", "SELF") and not (scope or "").startswith("ORG:"):
        raise HRValidationError("범위는 전사 / 조직 / 본인 중 하나")
    if scope.startswith("ORG:"):
        t = _today(conn)
        if not conn.execute("SELECT 1 FROM organization_versions WHERE org_id=? AND valid_from <= ? AND (valid_to IS NULL OR ? < valid_to)", (scope[4:], t, t)).fetchone():
            raise HRValidationError(f"현재 유효한 조직이 아님: {scope[4:]}")
    if role == "EMPLOYEE" and scope != "SELF":
        raise HRValidationError("임직원 역할은 본인 범위만 가능")
    if scope == "SELF" and role != "EMPLOYEE":
        raise HRValidationError("본인 범위는 임직원 역할에만 사용")


def grant(conn, user, uid: str, body: dict) -> dict:
    _need(user)
    u = row(conn, "users", "user_id", uid)
    if not u:
        raise LookupError(uid)
    if _system(u):
        raise HRValidationError("시스템 계정은 변경할 수 없음")
    role, scope = body.get("role"), body.get("scope") or "ALL"
    _check_scope(conn, role, scope)
    if scope == "SELF" and not u["employee_id"]:
        raise HRValidationError("사번이 연결되지 않은 계정에는 임직원(본인) 역할을 줄 수 없음")
    t = _today(conn)
    if conn.execute("SELECT 1 FROM role_assignments WHERE user_id=? AND role=? AND scope=? AND valid_from <= ? AND (valid_to IS NULL OR valid_to > ?)",
                    (uid, role, scope, t, t)).fetchone():
        raise HRValidationError("이미 부여된 역할")
    reason = (body.get("reason") or "").strip() or None
    with transaction(conn):
        old = conn.execute("SELECT * FROM role_assignments WHERE user_id=? AND role=? AND scope=? AND valid_from=?", (uid, role, scope, t)).fetchone()
        if old:     # revoked earlier the same day and granted again: reopen that row
            conn.execute("UPDATE role_assignments SET valid_to=NULL WHERE user_id=? AND role=? AND scope=? AND valid_from=?", (uid, role, scope, t))
        else:
            conn.execute("INSERT INTO role_assignments VALUES (?,?,?,?,NULL)", (uid, role, scope, t))
        audit(conn, user.user_id, "ROLE_GRANT", "role_assignments", uid, None, {"role": role, "scope": scope, "valid_from": t}, reason, uuid.uuid4().hex)
    return users(conn, user)


def revoke(conn, user, uid: str, body: dict) -> dict:
    _need(user)
    role, scope = body.get("role"), body.get("scope")
    if uid == user.user_id and role == "HR_LEAD":
        raise HRValidationError("본인의 인사팀장 권한은 회수할 수 없음 (다른 인사팀장이 처리)")
    t = _today(conn)
    r = conn.execute("SELECT * FROM role_assignments WHERE user_id=? AND role=? AND scope=? AND valid_from <= ? AND (valid_to IS NULL OR valid_to > ?)",
                     (uid, role, scope, t, t)).fetchone()
    if not r:
        raise HRValidationError("현재 유효한 역할이 아님")
    reason = (body.get("reason") or "").strip() or None
    with transaction(conn):
        if r["valid_from"] == t:
            conn.execute("DELETE FROM role_assignments WHERE user_id=? AND role=? AND scope=? AND valid_from=?", (uid, role, scope, t))
        else:
            conn.execute("UPDATE role_assignments SET valid_to=? WHERE user_id=? AND role=? AND scope=? AND valid_from=?", (t, uid, role, scope, r["valid_from"]))
        audit(conn, user.user_id, "ROLE_REVOKE", "role_assignments", uid, dict(r), {"valid_to": t}, reason, uuid.uuid4().hex)
    return users(conn, user)


def set_active(conn, user, uid: str, body: dict) -> dict:
    _need(user)
    u = row(conn, "users", "user_id", uid)
    if not u:
        raise LookupError(uid)
    if _system(u):
        raise HRValidationError("시스템 계정은 변경할 수 없음")
    active = 1 if body.get("active") in (True, 1, "1", "true") else 0
    if uid == user.user_id and not active:
        raise HRValidationError("본인 계정은 비활성화할 수 없음")
    if u["is_active"] == active:
        return users(conn, user)
    with transaction(conn):
        conn.execute("UPDATE users SET is_active=? WHERE user_id=?", (active, uid))
        if not active:      # end open sessions immediately
            conn.execute("UPDATE sessions SET revoked_at=datetime('now') WHERE user_id=? AND revoked_at IS NULL", (uid,))
        audit(conn, user.user_id, "USER_ACTIVATE" if active else "USER_DEACTIVATE", "users", uid,
              {"is_active": u["is_active"]}, {"is_active": active}, (body.get("reason") or "").strip() or None, uuid.uuid4().hex)
    return users(conn, user)
