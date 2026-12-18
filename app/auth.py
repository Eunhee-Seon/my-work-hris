"""Local demo authentication + server-side authorization (row scope / column sections / actions).

- Passwords: scrypt (stdlib). Sessions: random token in an HttpOnly SameSite=Strict cookie; only its sha256 is stored.
- Every API dependency re-checks permissions on the server; the UI only hides what the server would refuse anyway.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException, Request

from . import db as dbm

COOKIE = "nx_session"
SESSION_HOURS = 8

# ------------------------------------------------------------------ passwords
def hash_password(pw: str) -> str:
    salt = os.urandom(16)
    h = hashlib.scrypt(pw.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return "scrypt$16384$8$1$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(h).decode()


def verify_password(pw: str, stored: str) -> bool:
    try:
        _, n, r, p, salt, h = stored.split("$")
        calc = hashlib.scrypt(pw.encode(), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p), dklen=32)
        return hmac.compare_digest(calc, base64.b64decode(h))
    except Exception:
        return False


# ------------------------------------------------------------------ permission matrix
SECTIONS = ["basic", "org_history", "education_career", "leave", "leave_medical", "compensation", "stock", "bonus",
            "performance", "research", "learning", "military", "restricted", "certificates", "recruiting_ref", "exit_summary", "exit_interview", "awards", "discipline"]

ROLE_SECTIONS = {
    "HR_ADMIN": {"basic", "org_history", "education_career", "leave", "leave_medical", "research", "learning", "military",
                 "restricted", "certificates", "recruiting_ref", "exit_summary", "exit_interview", "awards", "discipline"},
    "HR_OPS": {"basic", "org_history", "education_career", "leave", "research", "learning", "certificates", "recruiting_ref", "exit_summary", "awards"},
    "COMP_HR": {"basic", "org_history", "compensation", "stock", "bonus", "performance", "research", "awards"},
    "RECRUITER": {"basic", "recruiting_ref"},
    "MANAGER": {"basic", "org_history", "education_career", "performance", "research", "learning", "awards"},
    "EXEC_FINANCE": set(),
    "EMPLOYEE": {"basic", "org_history", "education_career", "leave", "compensation", "stock", "bonus", "performance",
                 "research", "learning", "certificates", "awards"},
    "PUBLIC": set(),
}
ROLE_ACTIONS = {
    "HR_ADMIN": {"directory", "org", "quality", "corehr.request", "corehr.approve", "cert.review", "cert.issue",
                 "excel.export", "excel.import", "analytics", "audit.view", "recruiting", "research", "performance.view",
                 "employee.edit", "restricted.edit", "org.request", "research.edit", "settings.edit", "award.edit", "discipline.edit", "evidence.edit", "recruiting.edit"},
    "HR_OPS": {"directory", "org", "quality", "corehr.request", "cert.review", "cert.issue", "excel.export", "analytics",
               "recruiting", "research", "employee.edit", "org.request", "research.edit", "award.edit", "evidence.edit"},
    "COMP_HR": {"directory", "org", "comp.view", "comp.request", "performance.view", "performance.manage",
                "excel.export", "excel.import", "analytics", "analytics.comp", "evidence.edit"},
    "RECRUITER": {"directory", "org", "recruiting", "recruiting.edit"},
    "MANAGER": {"directory", "org", "performance.view", "research"},
    "EXEC_FINANCE": {"org", "analytics", "analytics.comp"},
    "EMPLOYEE": {"cert.request", "self"},
    "PUBLIC": set(),
}
# HR lead (인사팀장): every section and every staff action, plus access management (only this role may change roles).
ROLE_SECTIONS["HR_LEAD"] = set(SECTIONS)
ROLE_ACTIONS["HR_LEAD"] = set().union(*(a for r, a in ROLE_ACTIONS.items() if r not in ("EMPLOYEE", "PUBLIC"))) | {"access.manage", "target.manage"}
ROLES = list(ROLE_SECTIONS)


@dataclass
class Principal:
    user_id: str
    login: str
    display_name: str
    employee_id: str | None
    roles: list[tuple[str, str]] = field(default_factory=list)   # (role, scope)

    @property
    def role_names(self) -> set[str]:
        return {r for r, _ in self.roles}

    def can(self, action: str) -> bool:
        return any(action in ROLE_ACTIONS.get(r, set()) for r in self.role_names)

    def sections_for(self, conn, employee_id: str, as_of: str) -> set[str]:
        """Sections of one employee's record this principal may read (row scope applied per role)."""
        out: set[str] = set()
        for role, scope in self.roles:
            if in_scope(conn, scope, self.employee_id, employee_id, as_of):
                out |= ROLE_SECTIONS.get(role, set())
        return out

    def directory_scopes(self) -> list[str]:
        return [s for r, s in self.roles if "directory" in ROLE_ACTIONS.get(r, set())]


def org_subtree(conn, root: str, as_of: str) -> set[str]:
    vers = conn.execute("""SELECT org_id, parent_org_id FROM organization_versions
                           WHERE valid_from <= ? AND (valid_to IS NULL OR ? < valid_to)""", (as_of, as_of)).fetchall()
    kids: dict[str, list[str]] = {}
    for v in vers:
        kids.setdefault(v["parent_org_id"], []).append(v["org_id"])
    out, stack = set(), [root]
    while stack:
        o = stack.pop()
        if o in out:
            continue
        out.add(o)
        stack += kids.get(o, [])
    return out


def primary_org(conn, employee_id: str, as_of: str) -> str | None:
    r = conn.execute("""SELECT org_id FROM assignments WHERE employee_id = ? AND assignment_type = 'PRIMARY'
                        AND valid_from <= ? AND (valid_to IS NULL OR ? < valid_to)""", (employee_id, as_of, as_of)).fetchone()
    if r:
        return r["org_id"]
    r = conn.execute("""SELECT org_id FROM assignments WHERE employee_id = ? AND assignment_type='PRIMARY'
                        AND valid_from <= ? ORDER BY valid_from DESC LIMIT 1""", (employee_id, as_of)).fetchone()
    return r["org_id"] if r else None


def in_scope(conn, scope: str, self_emp: str | None, target: str, as_of: str) -> bool:
    if scope == "ALL":
        return True
    if scope == "SELF":
        return self_emp is not None and self_emp == target
    if scope.startswith("ORG:"):
        org = primary_org(conn, target, as_of)
        return org is not None and org in org_subtree(conn, scope[4:], as_of)
    return False


# ------------------------------------------------------------------ demo users
DEMO_USERS = [
    # user_id, login, name, employee_id, [(role, scope)]
    ("U-HRLEAD", "hrlead", "HR Lead (demo)", "NX0095", [("HR_LEAD", "ALL"), ("EMPLOYEE", "SELF")]),
    ("U-HRADMIN", "hradmin", "HR Admin (demo)", "NX0095", [("HR_ADMIN", "ALL"), ("EMPLOYEE", "SELF")]),
    ("U-HROPS", "hrops", "HR Operations (demo)", None, [("HR_OPS", "ALL")]),
    ("U-COMP", "comphr", "Compensation HR (demo)", None, [("COMP_HR", "ALL")]),
    ("U-RECRUIT", "recruiter", "Recruiter (demo)", None, [("RECRUITER", "ALL")]),
    ("U-MANAGER", "manager", "HW Group Manager (demo)", "NX0010", [("MANAGER", "ORG:HW"), ("EMPLOYEE", "SELF")]),
    ("U-EXEC", "exec", "Executive / Finance (demo)", None, [("EXEC_FINANCE", "ALL")]),
    ("U-EMP", "employee", "Employee NX0004 (demo)", "NX0004", [("EMPLOYEE", "SELF")]),
]


def demo_password() -> str:
    return os.environ.get("HRIS_DEMO_PASSWORD", "nexora-demo")


def seed_demo_users(conn: sqlite3.Connection) -> str:
    """Insert demo accounts that are missing (an existing DB gains accounts added later, e.g. hrlead)."""
    have = {r[0] for r in conn.execute("SELECT user_id FROM users")}
    todo = [u for u in DEMO_USERS if u[0] not in have]
    if not todo:
        return "already-present"
    pw = demo_password()
    with dbm.transaction(conn):
        for uid, login, name, emp, roles in todo:
            conn.execute("INSERT INTO users VALUES (?,?,?,?,?,1,?)", (uid, login, name, emp, hash_password(pw), dbm.now_utc()))
            for role, scope in roles:
                conn.execute("INSERT INTO role_assignments VALUES (?,?,?,?,NULL)", (uid, role, scope, "2022-01-01"))
    return "seeded" if not have else f"added {len(todo)}"


# ------------------------------------------------------------------ sessions
def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def login(conn, login_name: str, password: str) -> str | None:
    u = conn.execute("SELECT * FROM users WHERE login = ? AND is_active = 1", (login_name,)).fetchone()
    from . import readonly
    if readonly.READONLY:
        return readonly.make_token(u["user_id"], SESSION_HOURS) if u and readonly.check_password(password) else None
    if not u or not verify_password(password, u["password_hash"]):
        return None
    token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    conn.execute("INSERT INTO sessions VALUES (?,?,?,?,NULL)", (_token_hash(token), u["user_id"], now.isoformat(),
                                                                 (now + timedelta(hours=SESSION_HOURS)).isoformat()))
    return token


def logout(conn, token: str) -> None:
    if token.startswith("ro."):
        return                                   # stateless read-only session: the cookie is simply deleted
    conn.execute("UPDATE sessions SET revoked_at = ? WHERE session_hash = ?", (dbm.now_utc(), _token_hash(token)))


def principal_from_token(conn, token: str | None) -> Principal | None:
    from . import readonly
    if not token:
        if readonly.OPEN:                        # open read-only view: default demo account, no login wall
            v = conn.execute("SELECT user_id FROM users WHERE login = ? AND is_active = 1", (readonly.VIEW_AS,)).fetchone()
            return v and principal_from_token(conn, readonly.make_token(v["user_id"], 1))
        return None
    if readonly.READONLY:
        uid = readonly.read_token(token)
        s = uid and conn.execute("SELECT * FROM users WHERE user_id = ? AND is_active = 1", (uid,)).fetchone()
    else:
        s = conn.execute("""SELECT u.* FROM sessions s JOIN users u USING(user_id)
                        WHERE s.session_hash = ? AND s.revoked_at IS NULL AND s.expires_at > ? AND u.is_active = 1""",
                         (_token_hash(token), datetime.now(timezone.utc).isoformat())).fetchone()
    if not s:
        return None
    roles = [(r["role"], r["scope"]) for r in conn.execute(
        "SELECT role, scope FROM role_assignments WHERE user_id = ? AND valid_from <= date('now') AND (valid_to IS NULL OR valid_to > date('now'))", (s["user_id"],))]
    return Principal(s["user_id"], s["login"], s["display_name"], s["employee_id"], roles)


# ------------------------------------------------------------------ FastAPI dependencies
def get_conn():
    conn = dbm.connect()
    try:
        yield conn
    finally:
        conn.close()


def current_user(request: Request, conn=Depends(get_conn)) -> Principal:
    p = principal_from_token(conn, request.cookies.get(COOKIE))
    if p is None:
        raise HTTPException(401, "login required")
    return p


def require(action: str):
    def dep(user: Principal = Depends(current_user)) -> Principal:
        if not user.can(action):
            raise HTTPException(403, f"permission '{action}' required")
        return user
    return dep


def require_write_header(request: Request) -> None:
    """CSRF guard for state-changing calls (in addition to SameSite=Strict cookie)."""
    if request.headers.get("X-Requested-With") != "nexora":
        raise HTTPException(403, "missing X-Requested-With header")
