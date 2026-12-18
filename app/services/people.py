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
              limit=50, offset=0, office=None, ids=None) -> dict:
    vers = org_versions(conn, d)
    rows = conn.execute(f"""
      WITH sp AS (SELECT s.* FROM employment_spells s WHERE s.hire_date <= :d
                    AND s.hire_date = (SELECT MAX(hire_date) FROM employment_spells s2 WHERE s2.employee_id=s.employee_id AND s2.hire_date <= :d)),
           pa AS (SELECT a.* FROM assignments a WHERE a.assignment_type='PRIMARY' AND a.valid_from <= :d
                    AND a.valid_from = (SELECT MAX(valid_from) FROM assignments a2 WHERE a2.employee_id=a.employee_id AND a2.assignment_type='PRIMARY' AND a2.valid_from <= :d)),
           wl AS (SELECT w.* FROM work_location_history w WHERE w.valid_from <= :d
                    AND w.valid_from = (SELECT MAX(valid_from) FROM work_location_history w2 WHERE w2.employee_id=w.employee_id AND w2.valid_from <= :d))
      SELECT e.employee_id, e.display_name, e.name_en, e.nationality, e.employment_type, sp.hire_date, sp.exit_date, sp.exit_type,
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
        on_leave = r["employee_id"] in leave_ids and r["emp_status"] == "ACTIVE"
        if status in ("ACTIVE", "TERMINATED") and r["emp_status"] != status:
            continue
        if status == "ON_LEAVE" and not on_leave:
            continue
        if office and r["office"] != office:
            continue
        if ids is not None and r["employee_id"] not in ids:
            continue
        if country and r["work_country"] != country:
            continue
        if filt_orgs is not None and r["org_id"] not in filt_orgs:
            continue
        if group and r["group_code"] != group:
            continue
        last_org = vers.get(r["org_id"], {}).get("org_name") or _org_name_at(conn, r["org_id"], r["exit_date"])
        if q and q.lower() not in " ".join(filter(None, (r["employee_id"], r["display_name"], r["name_en"], last_org))).lower():
            continue
        x = dict(r)
        x["on_leave"] = on_leave
        x["status"] = "ON_LEAVE" if on_leave else r["emp_status"]
        x["org_name"] = last_org
        x["position"] = ", ".join(lead.get(r["employee_id"], [])) if r["emp_status"] == "ACTIVE" else ""
        out.append(x)
    return {"as_of": d, "total": len(out), "limit": limit, "offset": offset, "rows": out[offset:offset + limit]}


# ------------------------------------------------------------------ employee 360
def _career_profile(edu, career, basic) -> str:
    """Descriptive label only (not an evaluation): 신입 석사 / 박사 신입 / 박사후 연구원 출신 / 경력 / 시니어."""
    from .comp import months_between
    top = max((r["degree"] for r in edu), key=lambda x: {"Bachelor": 1, "Master": 2, "PhD": 3}[x], default=None)
    prior = sum(months_between(c["start_date"], c["end_date"]) for c in career)
    if any((c.get("job_title") or "") == "Postdoctoral Researcher" for c in career):
        return "박사후 연구원 출신"
    if prior < 12:
        return {"PhD": "박사 신입", "Master": "석사 신입"}.get(top, "신입")
    if prior >= 15 * 12:
        return "시니어 경력"
    return "경력"



def _rows(conn, sql, params):
    return [dict(r) for r in conn.execute(sql, params)]


def _org_name_at(conn, org_id, d):
    """Org name valid just before d (terminated employees keep their last org name)."""
    if not org_id:
        return None
    r = conn.execute("""SELECT org_name FROM organization_versions WHERE org_id=? AND (? IS NULL OR valid_from < ?)
                        ORDER BY valid_from DESC LIMIT 1""", (org_id, d, d)).fetchone()
    return r[0] if r else org_id


def employee_360(conn, user: Principal, eid: str, d: str) -> dict | None:
    e = conn.execute("SELECT * FROM employees WHERE employee_id = ?", (eid,)).fetchone()
    if not e:
        return None
    sections = user.sections_for(conn, eid, d)
    if not sections:
        return {"forbidden": True}
    vers = org_versions(conn, d)
    from ..auth import SECTIONS
    from . import perfcomp as PC
    out: dict = {"employee_id": eid, "as_of": d, "visible_sections": sorted(sections), "hidden_sections": sorted(set(SECTIONS) - sections)}
    sp = spell_at(conn, eid, d)
    loc = conn.execute(f"SELECT * FROM work_location_history x WHERE employee_id=:e AND {_valid()}", {"e": eid, "d": d}).fetchone()
    pa = conn.execute(f"SELECT * FROM assignments x WHERE employee_id=:e AND assignment_type='PRIMARY' AND {_valid()}",
                      {"e": eid, "d": d}).fetchone()
    prof = conn.execute("SELECT work_email FROM employee_profiles WHERE employee_id=?", (eid,)).fetchone()
    out["basic"] = {
        "employee_id": eid, "display_name": e["display_name"], "name_en": e["name_en"], "nationality": e["nationality"],
        "work_email": prof and prof["work_email"],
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
    ld = leaders(conn, d).get(pa["org_id"]) if pa else None
    out["basic"]["org_leader"] = ld and {"employee_id": ld["employee_id"], "display_name": ld["display_name"], "role": ld["role"]}
    if sp:
        end = min(d, sp["exit_date"]) if sp["exit_date"] else d
        from .comp import months_between
        out["basic"]["tenure_months"] = max(0, months_between(sp["hire_date"], end))
    out["summary"] = PC.header_summary(conn, user, eid, d)
    out["timeline"] = PC.timeline(conn, user, eid, d)
    if "org_history" in sections:
        out["assignments"] = _rows(conn, """SELECT a.*, COALESCE((SELECT v.org_name FROM organization_versions v WHERE v.org_id=a.org_id
            AND v.valid_from <= a.valid_from AND (v.valid_to IS NULL OR a.valid_from < v.valid_to)), a.org_id) org_name
            FROM assignments a WHERE employee_id = ? ORDER BY valid_from, assignment_type DESC""", (eid,))
        out["leadership"] = _rows(conn, "SELECT * FROM org_leadership WHERE employee_id = ? ORDER BY valid_from", (eid,))
        out["transfers"] = _rows(conn, "SELECT * FROM transfer_events WHERE employee_id = ? ORDER BY effective_date", (eid,))
        out["spells"] = _rows(conn, "SELECT spell_id, hire_date, exit_date, exit_type FROM employment_spells WHERE employee_id = ?", (eid,))
        out["position_note"] = "직책 SSOT=org_leadership. 리더 이력이 없는 기간은 공란(추정하지 않음)."
    if "education_career" in sections:
        out["education"] = _rows(conn, """SELECT e.*, d.school_name, d.school_country, d.department, d.major major_detail, d.specialization, d.lab_name lab_detail,
            d.advisor_name FROM education e LEFT JOIN education_details d USING(education_id) WHERE employee_id=? ORDER BY start_date DESC, end_date DESC""", (eid,))
        out["career"] = _rows(conn, """SELECT c.*, d.company_name, d.company_type, d.company_country, d.org_name, d.job_title, d.rank_title, d.responsibility, d.relevance
            FROM career_history c LEFT JOIN career_details d USING(career_id) WHERE employee_id=? ORDER BY start_date DESC, end_date DESC""", (eid,))
        snap = conn.execute("SELECT highest_degree, education_months, prior_experience_months FROM seed_employee_snapshot WHERE employee_id=?", (eid,)).fetchone()
        from .comp import months_between
        prior = sum(months_between(c["start_date"], c["end_date"]) for c in out["career"])
        top = max(out["education"], key=lambda r: {"Bachelor": 1, "Master": 2, "PhD": 3}[r["degree"]], default=None)
        out["edu_summary"] = {"highest_degree": top and top["degree"], "prior_experience_months": prior,
                              "profile": _career_profile(out["education"], out["career"], out["basic"]),
                              "seed_highest_degree": snap and snap["highest_degree"]}
    if "leave" in sections:
        medical = "leave_medical" in sections or user.employee_id == eid
        out["leave"] = [
            {**r, "leave_type": r["leave_type"] if (medical or not r["restricted"]) else "RESTRICTED"}
            for r in _rows(conn, """SELECT l.leave_id, l.leave_type, t.restricted, l.policy_id, l.start_date, l.planned_return_date,
                l.actual_return_date, l.status FROM leave_records l JOIN leave_types t USING(leave_type)
                WHERE employee_id=? ORDER BY start_date""", (eid,))]
        out["attendance"] = _rows(conn, """SELECT month, scheduled_weekdays, worked_days, leave_days, overtime_hours, is_partial_month
            FROM attendance_monthly WHERE employee_id=? AND month <= substr(?,1,7) ORDER BY month DESC LIMIT 12""", (eid, d))
        out["attendance_note"] = "근태는 시드 조회 전용(D2). 시드 근태는 휴직 기간을 반영하지 않은 구간이 있음(품질 경고 ATTENDANCE_LEAVE_MISMATCH)."
    if "compensation" in sections:
        out["compensation"] = _rows(conn, """SELECT c.*, fx.rate_to_krw, ROUND(c.annual_base*fx.rate_to_krw) annual_base_krw,
            ROUND(c.annual_pbb_target*fx.rate_to_krw) annual_pbb_target_krw FROM compensation_history c
            JOIN fx_rates fx ON fx.currency=c.currency AND fx.valid_from <= c.valid_from AND (fx.valid_to IS NULL OR c.valid_from < fx.valid_to)
            WHERE employee_id=? ORDER BY valid_from""", (eid,))
        out["compensation_note"] = ("기본연봉은 연간 run-rate(실지급 아님)이며 주 12시간 한도 고정 OT가 포함되어 있어 OT를 별도 합산하지 않습니다. "
                                    "목표 PBB와 실제 지급액은 구분해 표시합니다.")
        hist = {h["comp_id"]: h for h in PC.comp_history(conn, eid)}
        for c in out["compensation"]:
            h = hist[c["comp_id"]]
            c.update({k: h[k] for k in ("kind", "prev_base", "delta", "pct", "pct_note", "detail", "review", "link_status")})
        out["allowances"] = _rows(conn, "SELECT * FROM allowances WHERE employee_id=? ORDER BY valid_from", (eid,))
    if "bonus" in sections:
        out["bonus"] = PC.bonus_rows(conn, eid)
    if "stock" in sections:
        from .comp import vesting
        out["stock"] = [{**g, **vesting(conn, g["grant_id"], d)} for g in _rows(conn, "SELECT * FROM stock_grants WHERE employee_id=?", (eid,))]
    if "performance" in sections:
        revs = _rows(conn, "SELECT * FROM performance_reviews WHERE employee_id=? ORDER BY year", (eid,))
        if user.employee_id == eid and not (user.role_names & {"COMP_HR", "MANAGER", "HR_ADMIN", "HR_LEAD"}):
            revs = [r for r in revs if r["status"] == "FINAL"]
        for r in revs:
            r["goals"] = _rows(conn, "SELECT * FROM performance_goals WHERE review_id=? ORDER BY goal_id", (r["review_id"],))
        out["performance"] = revs
        out["perf_comp_linkage"] = PC.linkage(conn, user, eid)
    if "research" in sections:
        out["patents"] = _rows(conn, """SELECT p.*, i.inventor_order, (SELECT COUNT(*) FROM patent_inventors x WHERE x.patent_id=p.patent_id) n_inventors
            FROM patent_inventors i JOIN patents p USING(patent_id) WHERE i.employee_id=? ORDER BY p.filed_date""", (eid,))
        out["publications"] = _rows(conn, """SELECT p.*, a.author_order FROM publication_authors a JOIN publications p USING(publication_id)
            WHERE a.employee_id=? ORDER BY p.published_date""", (eid,))
        out["projects"] = _rows(conn, """SELECT m.*, p.name, p.status project_status FROM project_members m JOIN research_projects p USING(project_id)
            WHERE m.employee_id=?""", (eid,))
        out["skills"] = _rows(conn, "SELECT * FROM employee_skills WHERE employee_id=?", (eid,))
    if "research" in sections or "performance" in sections:
        out["evidence"] = PC.evidence_for(conn, eid)
    if "awards" in sections:
        out["awards"] = _rows(conn, "SELECT * FROM awards WHERE employee_id=? ORDER BY award_date DESC", (eid,))
    if "discipline" in sections:
        out["discipline"] = PC.discipline_list(conn, user, eid)
    if "learning" in sections:
        out["training"] = _rows(conn, "SELECT * FROM training_history WHERE employee_id=?", (eid,))
        out["certifications"] = _rows(conn, "SELECT * FROM certifications WHERE employee_id=?", (eid,))
    if "military" in sections:
        out["military"] = _rows(conn, "SELECT * FROM military_service WHERE employee_id=?", (eid,))
    if "restricted" in sections:
        r = conn.execute("SELECT * FROM restricted_personal WHERE employee_id=?", (eid,)).fetchone()
        out["restricted"] = dict(r) if r else None
        p = conn.execute("SELECT gender, birth_date, personal_email, mobile FROM employee_profiles WHERE employee_id=?", (eid,)).fetchone()
        if p:
            out["restricted"] = {**(out["restricted"] or {}), **dict(p)}
    if "recruiting_ref" in sections:
        out["recruiting"] = _rows(conn, """SELECT r.requisition_id, r.plan_id, r.org_id, r.job_title, r.approved_date, c.candidate_id, c.channel
            , COALESCE(m.group_id, r.requisition_id) group_id, (SELECT MIN(e.event_date) FROM candidate_stage_events e WHERE e.candidate_id=c.candidate_id) application_date,
            (SELECT MIN(e.event_date) FROM candidate_stage_events e WHERE e.candidate_id=c.candidate_id AND e.stage='Accepted') accepted_date
            FROM requisitions r LEFT JOIN candidates c ON c.candidate_id=r.accepted_candidate_id LEFT JOIN req_group_members m ON m.requisition_id=r.requisition_id
            WHERE r.filled_employee_id=?""", (eid,))
        from .recruiting import employee_offer, hire_cost
        out["offer"] = employee_offer(conn, eid)
        if user.can("recruiting") or user.can("recruiting.edit") or user.role_names & {"HR_ADMIN", "HR_LEAD"}:
            out["hire_cost"] = hire_cost(conn, eid)
    if ("exit_summary" in sections or "exit_interview" in sections) and sp:
        from .exits import exit_view
        ex = exit_view(conn, user, eid, sections)
        if ex:
            out["exits"] = ex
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


# ------------------------------------------------------------------ org detail / compare / search
def org_detail(conn, user: Principal, org_id: str, d: str) -> dict | None:
    o = conn.execute("SELECT * FROM organizations WHERE org_id=?", (org_id,)).fetchone()
    if not o:
        return None
    v = conn.execute(f"SELECT * FROM organization_versions x WHERE org_id=:o AND {_valid()}", {"o": org_id, "d": d}).fetchone()
    vers = org_versions(conn, d)
    ld = leaders(conn, d).get(org_id)
    members = []
    scopes = user.directory_scopes()
    can_see = bool(scopes)
    for r in conn.execute(f"""SELECT a.employee_id, a.assignment_type, a.job_title, a.valid_from, e.display_name, e.name_en
            FROM assignments a JOIN employees e USING(employee_id)
            JOIN employment_spells s ON s.employee_id=a.employee_id AND s.hire_date <= :d AND (s.exit_date IS NULL OR :d < s.exit_date)
            WHERE a.org_id=:o AND {_valid('a')} ORDER BY a.assignment_type DESC, e.display_name""", {"o": org_id, "d": d}):
        if can_see and ("ALL" in scopes or any(in_scope(conn, sc, user.employee_id, r["employee_id"], d) for sc in scopes)):
            members.append({**dict(r), "positions": [p["role"] for p in positions_at(conn, r["employee_id"], d) if p["org_id"] == org_id]})
    history = [dict(r) for r in conn.execute("SELECT org_name, parent_org_id, valid_from, valid_to FROM organization_versions WHERE org_id=? ORDER BY valid_from", (org_id,))]
    lead_hist = [dict(r) for r in conn.execute("""SELECT l.employee_id, e.display_name, l.role, l.valid_from, l.valid_to FROM org_leadership l
        JOIN employees e USING(employee_id) WHERE org_id=? ORDER BY valid_from""", (org_id,))]
    return {"org_id": org_id, "as_of": d, "exists": v is not None, "org_type": o["org_type"], "group_code": o["group_code"],
            "established_date": o["established_date"], "closed_date": o["closed_date"],
            "org_name": v["org_name"] if v else (history[-1]["org_name"] if history else org_id),
            "parent_org_id": v["parent_org_id"] if v else None,
            "parent_name": vers.get(v["parent_org_id"], {}).get("org_name") if v and v["parent_org_id"] else None,
            "leader": ({"employee_id": ld["employee_id"], "name": ld["display_name"], "role": ld["role"], "since": ld["valid_from"]} if ld else None),
            "children": sorted([{"org_id": k, "org_name": x["org_name"], "org_type": x["org_type"]} for k, x in vers.items() if x["parent_org_id"] == org_id],
                               key=lambda c: c["org_name"]),
            "members": members, "members_visible": can_see, "history": history, "leader_history": lead_hist}


def _flatten(tree: dict) -> dict:
    out = {}

    def walk(n, parent):
        out[n["org_id"]] = {"org_name": n["org_name"], "parent_org_id": parent, "org_type": n["org_type"], "direct": n["direct_headcount"],
                            "total": n["total_headcount"], "leader": n["leader"] and n["leader"]["employee_id"],
                            "leader_name": n["leader"] and n["leader"]["name"]}
        for c in n["children"]:
            walk(c, n["org_id"])
    for r in tree["roots"]:
        walk(r, None)
    return out


def compare_trees(a: dict, b: dict) -> dict:
    """Structural diff between two org_chart() results (before -> after)."""
    fa, fb = _flatten(a), _flatten(b)
    rows = []
    for oid in sorted(set(fa) | set(fb)):
        x, y = fa.get(oid), fb.get(oid)
        ch = []
        if x is None:
            ch.append("신설")
        elif y is None:
            ch.append("폐지")
        else:
            if x["org_name"] != y["org_name"]:
                ch.append("명칭변경")
            if x["parent_org_id"] != y["parent_org_id"]:
                ch.append("상위변경")
            if x["leader"] != y["leader"]:
                ch.append("조직장변경")
            if x["direct"] != y["direct"]:
                ch.append("인원변동")
        if ch:
            rows.append({"org_id": oid, "changes": ch,
                         "before": x, "after": y,
                         "before_name": x and x["org_name"], "after_name": y and y["org_name"],
                         "before_parent": x and x["parent_org_id"], "after_parent": y and y["parent_org_id"],
                         "before_direct": x and x["direct"], "after_direct": y and y["direct"],
                         "before_leader": x and x["leader_name"], "after_leader": y and y["leader_name"]})
    return {"from": a["as_of"], "to": b["as_of"], "headcount_from": a["headcount_distinct"], "headcount_to": b["headcount_distinct"],
            "orgs_from": len(fa), "orgs_to": len(fb), "rows": rows}


def search(conn, user: Principal, q: str, d: str, limit=8) -> dict:
    q = (q or "").strip()
    if len(q) < 1:
        return {"employees": [], "orgs": []}
    emps = []
    if user.can("directory"):
        res = directory(conn, user, d, "ALL", q=q, limit=limit)
        emps = [{k: r[k] for k in ("employee_id", "display_name", "name_en", "org_name", "status")} for r in res["rows"]]
    elif user.employee_id:
        e = conn.execute("SELECT employee_id, display_name, name_en FROM employees WHERE employee_id=?", (user.employee_id,)).fetchone()
        if e and q.lower() in (e["employee_id"] + " " + e["display_name"]).lower():
            emps = [dict(e)]
    orgs = []
    if user.can("org"):
        orgs = [{"org_id": k, "org_name": v["org_name"], "org_type": v["org_type"]} for k, v in org_versions(conn, d).items()
                if q.lower() in (k + " " + v["org_name"]).lower()][:limit]
    return {"employees": emps, "orgs": orgs}
