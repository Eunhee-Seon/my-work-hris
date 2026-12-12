"""Directory, Employee 360, as-of org chart, derived reporting line. All current values are computed from history + as_of."""
from __future__ import annotations

import os
from datetime import date, timedelta

from ..auth import Principal, in_scope, org_subtree


def business_date(conn) -> str:
    """'Today' for the demo: env HRIS_TODAY or the data cutoff (keeps results reproducible)."""
    return os.environ.get("HRIS_TODAY") or conn.execute("SELECT value FROM app_settings WHERE key='cutoff'").fetchone()[0]


def _valid(alias="x"):
    return f"{alias}.valid_from <= :d AND ({alias}.valid_to IS NULL OR :d < {alias}.valid_to)"


def org_versions(conn, d):
    return {r["org_id"]: dict(r) for r in conn.execute(f"""
        SELECT v.org_id, v.org_name, v.parent_org_id, v.org_version_id, o.org_type, o.group_code, o.function
        FROM organization_versions v JOIN organizations o USING(org_id) WHERE {_valid('v')}""", {"d": d})}


def leaders(conn, d) -> dict[str, dict]:
    return {r["org_id"]: dict(r) for r in conn.execute(f"""
        SELECT l.org_id, l.employee_id, l.role, l.leadership_id, l.valid_from, e.display_name
        FROM org_leadership l JOIN employees e USING(employee_id) WHERE {_valid('l')}""", {"d": d})}


def spell_at(conn, eid, d):
    """Spell active at d, else the latest spell started on/before d, else None."""
    return conn.execute("""SELECT * FROM employment_spells WHERE employee_id = :e AND hire_date <= :d
                           ORDER BY (exit_date IS NULL OR :d < exit_date) DESC, hire_date DESC LIMIT 1""",
                        {"e": eid, "d": d}).fetchone()


def status_at(conn, eid, d) -> str:
    s = spell_at(conn, eid, d)
    if s is None:
        return "NOT_YET_HIRED"
    if s["exit_date"] and s["exit_date"] <= d:
        return "TERMINATED"
    on_leave = conn.execute("""SELECT 1 FROM leave_records WHERE employee_id=? AND status IN ('APPROVED','RETURNED')
                               AND start_date <= ? AND ? < COALESCE(actual_return_date, planned_return_date)""", (eid, d, d)).fetchone()
    return "ON_LEAVE" if on_leave else "ACTIVE"


def positions_at(conn, eid, d) -> list[dict]:
    return [dict(r) for r in conn.execute(f"""SELECT l.role, l.org_id, l.valid_from, l.leadership_id, o.org_type
        FROM org_leadership l JOIN organizations o USING(org_id) WHERE l.employee_id = :e AND {_valid('l')}
        ORDER BY CASE o.org_type WHEN 'EXEC' THEN 0 WHEN 'GROUP' THEN 1 ELSE 2 END""", {"e": eid, "d": d})]


def reporting_line(conn, eid, d, vers=None, leads=None) -> dict:
    """Manager = leader of own primary org; if self leads it, leader of parent. Leader gap => UNKNOWN (never back-filled)."""
    vers = vers or org_versions(conn, d)
    leads = leads or leaders(conn, d)
    a = conn.execute(f"SELECT org_id FROM assignments x WHERE employee_id=:e AND assignment_type='PRIMARY' AND {_valid()}",
                     {"e": eid, "d": d}).fetchone()
    if not a:
        return {"status": "NOT_EMPLOYED"}
    org = a["org_id"]
    while org:
        ld = leads.get(org)
        if ld is None:
            return {"status": "UNKNOWN", "org_id": org, "note": "해당 시점 조직 리더 이력 없음"}
        if ld["employee_id"] != eid:
            return {"status": "KNOWN", "manager_id": ld["employee_id"], "manager_name": ld["display_name"],
                    "via_org_id": org, "source_id": ld["leadership_id"]}
        org = vers.get(org, {}).get("parent_org_id")
    return {"status": "TOP", "note": "최상위 조직장"}


# ------------------------------------------------------------------ directory
def directory(conn, user: Principal, d: str, status="ACTIVE", country=None, org_id=None, group=None, q=None,
              limit=50, offset=0) -> dict:
    vers = org_versions(conn, d)
    rows = conn.execute(f"""
      WITH sp AS (SELECT s.* FROM employment_spells s WHERE s.hire_date <= :d
                    AND s.hire_date = (SELECT MAX(hire_date) FROM employment_spells s2 WHERE s2.employee_id=s.employee_id AND s2.hire_date <= :d)),
           pa AS (SELECT a.* FROM assignments a WHERE a.assignment_type='PRIMARY' AND a.valid_from <= :d
                    AND a.valid_from = (SELECT MAX(valid_from) FROM assignments a2 WHERE a2.employee_id=a.employee_id AND a2.assignment_type='PRIMARY' AND a2.valid_from <= :d)),
           wl AS (SELECT w.* FROM work_location_history w WHERE w.valid_from <= :d
                    AND w.valid_from = (SELECT MAX(valid_from) FROM work_location_history w2 WHERE w2.employee_id=w.employee_id AND w2.valid_from <= :d))
      SELECT e.employee_id, e.display_name, e.nationality, sp.hire_date, sp.exit_date,
             CASE WHEN sp.exit_date IS NULL OR :d < sp.exit_date THEN 'ACTIVE' ELSE 'TERMINATED' END emp_status,
             pa.org_id, pa.job_title, pa.assignment_id, wl.work_country, wl.office, o.group_code
      FROM employees e JOIN sp USING(employee_id) LEFT JOIN pa USING(employee_id) LEFT JOIN wl USING(employee_id)
      LEFT JOIN organizations o ON o.org_id = pa.org_id
      ORDER BY e.employee_id""", {"d": d}).fetchall()
    scopes = user.directory_scopes()
    allowed_orgs = None
    if "ALL" not in scopes:
        allowed_orgs = set()
        for s in scopes:
            if s.startswith("ORG:"):
                allowed_orgs |= org_subtree(conn, s[4:], d)
    filt_orgs = org_subtree(conn, org_id, d) if org_id else None
    leave_ids = {r[0] for r in conn.execute("""SELECT employee_id FROM leave_records WHERE status IN ('APPROVED','RETURNED')
        AND start_date <= :d AND :d < COALESCE(actual_return_date, planned_return_date)""", {"d": d})}
    lead = {}
    for r in conn.execute(f"SELECT employee_id, role FROM org_leadership x WHERE {_valid()}", {"d": d}):
        lead.setdefault(r["employee_id"], []).append(r["role"])
    out = []
    for r in rows:
        if allowed_orgs is not None and r["org_id"] not in allowed_orgs:
            continue
        if status in ("ACTIVE", "TERMINATED") and r["emp_status"] != status:
            continue
        if country and r["work_country"] != country:
            continue
        if filt_orgs is not None and r["org_id"] not in filt_orgs:
            continue
        if group and r["group_code"] != group:
            continue
        if q and q.lower() not in (r["employee_id"] + " " + r["display_name"]).lower():
            continue
        x = dict(r)
        x["on_leave"] = r["employee_id"] in leave_ids and r["emp_status"] == "ACTIVE"
        x["org_name"] = vers.get(r["org_id"], {}).get("org_name") if r["emp_status"] == "ACTIVE" else r["org_id"]
        x["position"] = ", ".join(lead.get(r["employee_id"], [])) if r["emp_status"] == "ACTIVE" else ""
        out.append(x)
    return {"as_of": d, "total": len(out), "limit": limit, "offset": offset, "rows": out[offset:offset + limit]}


# ------------------------------------------------------------------ employee 360
def _rows(conn, sql, params):
    return [dict(r) for r in conn.execute(sql, params)]


def employee_360(conn, user: Principal, eid: str, d: str) -> dict | None:
    e = conn.execute("SELECT * FROM employees WHERE employee_id = ?", (eid,)).fetchone()
    if not e:
        return None
    sections = user.sections_for(conn, eid, d)
    if not sections:
        return {"forbidden": True}
    vers = org_versions(conn, d)
    out: dict = {"employee_id": eid, "as_of": d, "visible_sections": sorted(sections), "hidden_sections":
                 sorted({"basic", "org_history", "education_career", "leave", "compensation", "stock", "bonus", "performance",
                         "research", "learning", "military", "restricted", "certificates", "recruiting_ref"} - sections)}
    sp = spell_at(conn, eid, d)
    loc = conn.execute(f"SELECT * FROM work_location_history x WHERE employee_id=:e AND {_valid()}", {"e": eid, "d": d}).fetchone()
    pa = conn.execute(f"SELECT * FROM assignments x WHERE employee_id=:e AND assignment_type='PRIMARY' AND {_valid()}",
                      {"e": eid, "d": d}).fetchone()
    out["basic"] = {
        "employee_id": eid, "display_name": e["display_name"], "nationality": e["nationality"],
        "employment_type": e["employment_type"], "status": status_at(conn, eid, d),
        "hire_date": sp and sp["hire_date"], "exit_date": sp and sp["exit_date"],
        "last_working_day": sp and sp["exit_date"] and (date.fromisoformat(sp["exit_date"]) - timedelta(days=1)).isoformat(),
        "work_country": loc and loc["work_country"], "office": loc and loc["office"],
        "location_source": loc and f"{loc['location_id']} ({loc['data_source']})",
        "org_id": pa and pa["org_id"], "org_name": pa and vers.get(pa["org_id"], {}).get("org_name"),
        "job_title": pa and pa["job_title"], "assignment_source": pa and pa["assignment_id"],
        "positions": positions_at(conn, eid, d), "reporting_line": reporting_line(conn, eid, d, vers),
        "spell_source": sp and sp["spell_id"],
    }
    if "org_history" in sections:
        out["assignments"] = _rows(conn, """SELECT a.*, COALESCE((SELECT v.org_name FROM organization_versions v WHERE v.org_id=a.org_id
            AND v.valid_from <= a.valid_from AND (v.valid_to IS NULL OR a.valid_from < v.valid_to)), a.org_id) org_name
            FROM assignments a WHERE employee_id = ? ORDER BY valid_from, assignment_type DESC""", (eid,))
        out["leadership"] = _rows(conn, "SELECT * FROM org_leadership WHERE employee_id = ? ORDER BY valid_from", (eid,))
        out["transfers"] = _rows(conn, "SELECT * FROM transfer_events WHERE employee_id = ? ORDER BY effective_date", (eid,))
        out["spells"] = _rows(conn, "SELECT spell_id, hire_date, exit_date, exit_type FROM employment_spells WHERE employee_id = ?", (eid,))
        out["position_note"] = "직책 SSOT=org_leadership. 리더 이력이 없는 기간은 공란(추정하지 않음)."
    if "education_career" in sections:
        out["education"] = _rows(conn, "SELECT * FROM education WHERE employee_id=? ORDER BY start_date", (eid,))
        out["career"] = _rows(conn, "SELECT * FROM career_history WHERE employee_id=? ORDER BY start_date", (eid,))
    if "leave" in sections:
        medical = "leave_medical" in sections or user.employee_id == eid
        out["leave"] = [
            {**r, "leave_type": r["leave_type"] if (medical or not r["restricted"]) else "RESTRICTED"}
            for r in _rows(conn, """SELECT l.leave_id, l.leave_type, t.restricted, l.policy_id, l.start_date, l.planned_return_date,
                l.actual_return_date, l.status FROM leave_records l JOIN leave_types t USING(leave_type)
                WHERE employee_id=? ORDER BY start_date""", (eid,))]
    if "compensation" in sections:
        out["compensation"] = _rows(conn, """SELECT c.*, fx.rate_to_krw, ROUND(c.annual_base*fx.rate_to_krw) annual_base_krw,
            ROUND(c.annual_pbb_target*fx.rate_to_krw) annual_pbb_target_krw FROM compensation_history c
            JOIN fx_rates fx ON fx.currency=c.currency AND fx.valid_from <= c.valid_from AND (fx.valid_to IS NULL OR c.valid_from < fx.valid_to)
            WHERE employee_id=? ORDER BY valid_from""", (eid,))
        out["compensation_note"] = ("Base는 연간 run-rate(실지급 아님). 기본 연봉에 주 12시간 한도 고정 OT 포함. "
                                    "PBB는 목표액이며 실지급은 bonus 탭.")
    if "bonus" in sections:
        out["bonus"] = _rows(conn, """SELECT b.*, r.year, r.final_grade FROM bonus_payments b JOIN performance_reviews r USING(review_id)
            WHERE b.employee_id=? ORDER BY r.year""", (eid,))
    if "stock" in sections:
        from .comp import vesting
        out["stock"] = [{**g, **vesting(conn, g["grant_id"], d)} for g in _rows(conn, "SELECT * FROM stock_grants WHERE employee_id=?", (eid,))]
    if "performance" in sections:
        revs = _rows(conn, "SELECT * FROM performance_reviews WHERE employee_id=? ORDER BY year", (eid,))
        if user.employee_id == eid and not (user.role_names & {"COMP_HR", "MANAGER", "HR_ADMIN"}):
            revs = [r for r in revs if r["status"] == "FINAL"]
        for r in revs:
            r["goals"] = _rows(conn, "SELECT * FROM performance_goals WHERE review_id=? ORDER BY goal_id", (r["review_id"],))
        out["performance"] = revs
    if "research" in sections:
        out["patents"] = _rows(conn, """SELECT p.*, i.inventor_order, (SELECT COUNT(*) FROM patent_inventors x WHERE x.patent_id=p.patent_id) n_inventors
            FROM patent_inventors i JOIN patents p USING(patent_id) WHERE i.employee_id=? ORDER BY p.filed_date""", (eid,))
        out["publications"] = _rows(conn, """SELECT p.*, a.author_order FROM publication_authors a JOIN publications p USING(publication_id)
            WHERE a.employee_id=? ORDER BY p.published_date""", (eid,))
        out["projects"] = _rows(conn, """SELECT m.*, p.name, p.status project_status FROM project_members m JOIN research_projects p USING(project_id)
            WHERE m.employee_id=?""", (eid,))
        out["skills"] = _rows(conn, "SELECT * FROM employee_skills WHERE employee_id=?", (eid,))
    if "learning" in sections:
        out["training"] = _rows(conn, "SELECT * FROM training_history WHERE employee_id=?", (eid,))
        out["certifications"] = _rows(conn, "SELECT * FROM certifications WHERE employee_id=?", (eid,))
    if "military" in sections:
        out["military"] = _rows(conn, "SELECT * FROM military_service WHERE employee_id=?", (eid,))
    if "restricted" in sections:
        r = conn.execute("SELECT * FROM restricted_personal WHERE employee_id=?", (eid,)).fetchone()
        out["restricted"] = dict(r) if r else None
    if "recruiting_ref" in sections:
        out["recruiting"] = _rows(conn, """SELECT r.requisition_id, r.plan_id, r.org_id, r.job_title, r.approved_date, c.candidate_id, c.channel
            FROM requisitions r LEFT JOIN candidates c ON c.candidate_id=r.accepted_candidate_id WHERE r.filled_employee_id=?""", (eid,))
    if "certificates" in sections:
        out["certificates"] = _rows(conn, """SELECT q.request_id, q.type, q.language, q.status, q.requested_at, i.issue_id, i.certificate_no,
            i.status issue_status, i.issued_at FROM certificate_requests q LEFT JOIN certificate_issues i USING(request_id)
            WHERE q.employee_id=? ORDER BY q.requested_at""", (eid,))
    return out


# ------------------------------------------------------------------ org chart
def org_chart(conn, d: str) -> dict:
    vers = org_versions(conn, d)
    leads = leaders(conn, d)
    prim = {r["org_id"]: r["n"] for r in conn.execute(f"""SELECT a.org_id, COUNT(DISTINCT a.employee_id) n FROM assignments a
        JOIN employment_spells s ON s.employee_id=a.employee_id AND s.hire_date <= :d AND (s.exit_date IS NULL OR :d < s.exit_date)
        WHERE a.assignment_type='PRIMARY' AND {_valid('a')} GROUP BY a.org_id""", {"d": d})}
    conc = {}
    for r in conn.execute(f"""SELECT a.org_id, a.employee_id, a.job_title FROM assignments a WHERE a.assignment_type='CONCURRENT' AND {_valid('a')}""", {"d": d}):
        conc.setdefault(r["org_id"], []).append(dict(r))
    nodes = {}
    for oid, v in vers.items():
        ld = leads.get(oid)
        nodes[oid] = {**v, "direct_headcount": prim.get(oid, 0),
                      "leader": ({"employee_id": ld["employee_id"], "name": ld["display_name"], "role": ld["role"], "since": ld["valid_from"]}
                                 if ld else None),
                      "leader_status": "KNOWN" if ld else "UNKNOWN", "concurrent": conc.get(oid, []), "children": []}
    roots = []
    for oid, n in nodes.items():
        p = n["parent_org_id"]
        (nodes[p]["children"] if p in nodes else roots).append(n)

    def total(n):
        n["children"].sort(key=lambda c: c["org_id"])
        n["total_headcount"] = n["direct_headcount"] + sum(total(c) for c in n["children"])
        return n["total_headcount"]
    for r in roots:
        total(r)
    hc = conn.execute("SELECT COUNT(DISTINCT employee_id) FROM employment_spells WHERE hire_date <= :d AND (exit_date IS NULL OR :d < exit_date)",
                      {"d": d}).fetchone()[0]
    return {"as_of": d, "headcount_distinct": hc, "sum_of_org_primary": sum(prim.values()),
            "concurrent_assignments": sum(len(v) for v in conc.values()), "roots": roots,
            "note": "인원은 PRIMARY 기준 사번 distinct. 겸직은 별도 표시하며 인원에 더하지 않음. 리더 공백은 '미확인'."}
