"""HR Calendar: read-only view over dates that already exist in the DB. No calendar table, nothing is generated.

Every event comes from one source row (or a date derived from that row's own terms: stock cliff = grant + cliff_months,
headhunter guarantee end = hire + contract guarantee_months). Types without source data are reported as unavailable.
Row visibility follows the employee-record sections (auth.ROLE_SECTIONS + row scope); TO/action items follow actions.
"""
from __future__ import annotations

from ..auth import ROLE_SECTIONS, Principal, org_subtree
from .refunds import add_months

# type -> (label, group, section-or-action needed). group drives colour + filter.
TYPES = {
    "HIRE": ("입사", "lifecycle", "S:basic"), "EXIT": ("퇴사", "lifecycle", "S:basic"),
    "PLANNED_HIRE": ("입사 예정", "lifecycle", "S:basic"), "PLANNED_EXIT": ("퇴사 예정", "lifecycle", "S:basic"),
    "LEAVE_START": ("휴직 시작", "leave", "S:leave"), "LEAVE_RETURN": ("복직", "leave", "S:leave"), "LEAVE_RETURN_PLAN": ("복직 예정", "leave", "S:leave"),
    "PROBATION_END": ("수습 종료", "lifecycle", "S:basic"),
    "REQ_TARGET": ("채용 목표일", "recruiting", "A:recruiting"), "GUARANTEE_END": ("헤드헌팅 보증 종료", "recruiting", "A:recruiting"),
    "REFUND_NOTICE": ("환급 통지 기한", "recruiting", "A:recruiting"),
    "REVIEW_PERIOD_END": ("평가 기간 종료", "review", "A:performance.view"), "REVIEW_FINAL": ("평가 확정", "review", "S:performance"),
    "COMP_CHANGE": ("보상 변경", "comp", "S:compensation"), "BONUS_PAID": ("성과급 지급", "comp", "S:bonus"), "SALARY_ROUND": ("연봉조정 반영", "comp", "A:comp.request"),
    "STOCK_GRANT": ("스톡옵션 부여", "stock", "S:stock"), "STOCK_CLIFF": ("스톡옵션 클리프", "stock", "S:stock"), "STOCK_VESTED": ("베스팅 완료", "stock", "S:stock"),
    "VISA_EXPIRY": ("비자 만료", "visa", "S:restricted"),
    "RESEARCH_START": ("전문연구요원 복무 시작", "research", "S:research"), "RESEARCH_END": ("전문연구요원 복무 만료 예정", "research", "S:research"),
    "TRANSFER": ("인사발령", "transfer", "S:org_history"),
    "ORG_CREATE": ("조직 신설", "org", "A:org"), "ORG_CHANGE": ("조직 변경", "org", "A:org"), "ORG_CLOSE": ("조직 폐지", "org", "A:org"),
    "ACTION_DUE": ("대응 과제 기한", "action", "A:analytics"),
}
GROUPS = {"lifecycle": "입퇴사", "leave": "휴복직", "recruiting": "채용", "review": "평가", "comp": "보상", "stock": "Stock Option",
          "visa": "VISA", "research": "전문연구요원", "transfer": "인사발령", "org": "조직개편", "action": "대응 과제"}
SHORT = {"HIRE": "입사", "EXIT": "퇴사", "PLANNED_HIRE": "입사예정", "PLANNED_EXIT": "퇴사예정", "LEAVE_START": "휴직", "LEAVE_RETURN": "복직",
         "LEAVE_RETURN_PLAN": "복직예정", "REQ_TARGET": "TO목표", "GUARANTEE_END": "보증종료", "REFUND_NOTICE": "환급기한", "REVIEW_PERIOD_END": "평가마감",
         "REVIEW_FINAL": "평가확정", "COMP_CHANGE": "보상변경", "BONUS_PAID": "성과급", "SALARY_ROUND": "연봉조정", "STOCK_GRANT": "SO부여",
         "STOCK_CLIFF": "SO클리프", "STOCK_VESTED": "SO베스팅", "VISA_EXPIRY": "비자만료", "RESEARCH_START": "전문연편입", "RESEARCH_END": "전문연만료",
         "TRANSFER": "발령", "ORG_CREATE": "조직신설", "ORG_CHANGE": "조직변경", "ORG_CLOSE": "조직폐지", "ACTION_DUE": "과제기한"}
UNAVAILABLE = {"PROBATION_END": "수습 기간 데이터 없음 (DB에 수습 종료일·기간 필드가 없어 표시하지 않음)"}


def _visible(conn, user: Principal, section: str, as_of: str):
    """None = every employee; else the set of employee_ids whose `section` this user may read."""
    out: set[str] = set()
    for role, scope in user.roles:
        if section not in ROLE_SECTIONS.get(role, set()):
            continue
        if scope == "ALL":
            return None
        if scope == "SELF" and user.employee_id:
            out.add(user.employee_id)
        elif scope.startswith("ORG:"):
            orgs = org_subtree(conn, scope[4:], as_of)
            out |= {r[0] for r in conn.execute("""SELECT employee_id, org_id FROM assignments WHERE assignment_type='PRIMARY'
                     AND valid_from <= ? AND (valid_to IS NULL OR ? < valid_to)""", (as_of, as_of)) if r[1] in orgs}
    return out


def events(conn, user: Principal, d_from: str, d_to: str, as_of: str) -> dict:
    vis_cache: dict = {}

    def allowed(t):
        need = TYPES[t][2]
        if need.startswith("A:"):
            return user.can(need[2:])
        s = need[2:]
        if s not in vis_cache:
            vis_cache[s] = _visible(conn, user, s, as_of)
        return vis_cache[s] is None or bool(vis_cache[s])

    def ok_emp(t, eid):
        need = TYPES[t][2]
        if need.startswith("A:") or not eid:
            return True
        v = vis_cache[need[2:]]
        return v is None or eid in v

    names = {r[0]: r[1] for r in conn.execute("SELECT employee_id, display_name FROM employees")}
    out: list[dict] = []

    def add(t, date, eid=None, detail="", link=None, ref=None):
        if not date or not (d_from <= date <= d_to) or not ok_emp(t, eid):
            return
        out.append({"date": date, "type": t, "label": TYPES[t][0], "short": SHORT.get(t, TYPES[t][0]), "group": TYPES[t][1], "employee_id": eid,
                    "name": names.get(eid) if eid else None, "detail": detail, "ref": ref,
                    "link": link or (f"employee.html?id={eid}" if eid else None)})

    q = lambda sql, *a: conn.execute(sql, a).fetchall()
    rng = (d_from, d_to)
    if allowed("HIRE"):
        for r in q("SELECT employee_id, hire_date, exit_date, exit_type FROM employment_spells WHERE hire_date BETWEEN ? AND ? OR exit_date BETWEEN ? AND ?", *rng, *rng):
            add("HIRE", r["hire_date"], r["employee_id"])
            add("EXIT", r["exit_date"], r["employee_id"], r["exit_type"] or "")
    if allowed("PLANNED_HIRE"):
        for r in q("SELECT * FROM planned_events WHERE status='Scheduled' AND effective_date BETWEEN ? AND ?", *rng):
            t = "PLANNED_HIRE" if "hire" in r["event_type"].lower() else "PLANNED_EXIT"
            add(t, r["effective_date"], r["employee_id"], f"{r['org_id'] or ''} · {r['certainty'] or ''}".strip(" ·"),
                link=None if r["employee_id"] else (f"to.html?id={r['requisition_id']}" if r["requisition_id"] else None), ref=r["requisition_id"])
    if allowed("LEAVE_START"):
        for r in q("""SELECT employee_id, leave_type, start_date, planned_return_date, actual_return_date FROM leave_records
                      WHERE start_date BETWEEN ? AND ? OR planned_return_date BETWEEN ? AND ? OR actual_return_date BETWEEN ? AND ?""", *rng, *rng, *rng):
            lk = f"employee.html?id={r['employee_id']}&tab=history"
            add("LEAVE_START", r["start_date"], r["employee_id"], r["leave_type"], lk)
            if r["actual_return_date"]:
                add("LEAVE_RETURN", r["actual_return_date"], r["employee_id"], r["leave_type"], lk)
            else:
                add("LEAVE_RETURN_PLAN", r["planned_return_date"], r["employee_id"], r["leave_type"], lk)
    if allowed("REQ_TARGET"):
        for r in q("""SELECT requisition_id, job_title, org_id, status, target_start_date FROM requisitions
                      WHERE status NOT IN ('Filled','Cancelled','Closed') AND target_start_date BETWEEN ? AND ?""", *rng):
            add("REQ_TARGET", r["target_start_date"], None, f"{r['job_title']} · {r['org_id']} · {r['status']}", f"to.html?id={r['requisition_id']}", r["requisition_id"])
        for r in q("""SELECT k.employee_id, s.hire_date, c.guarantee_months, c.vendor FROM recruit_costs k
                      JOIN channel_contracts c USING(contract_id) JOIN employment_spells s ON s.employee_id=k.employee_id
                      WHERE k.cost_type='DIRECT' AND k.status='ACTIVE' AND c.guarantee_months > 0"""):
            add("GUARANTEE_END", add_months(r["hire_date"], r["guarantee_months"]), r["employee_id"],
                f"{r['vendor']} · 입사 후 {r['guarantee_months']}개월 (이 날부터 보증 밖)", f"employee.html?id={r['employee_id']}&tab=hiring")
        for r in q("SELECT employee_id, notice_deadline, status FROM recruit_refund_cases WHERE notice_deadline BETWEEN ? AND ?", *rng):
            add("REFUND_NOTICE", r["notice_deadline"], r["employee_id"], r["status"], "recruit_channels.html#refunds")
    if allowed("REVIEW_PERIOD_END"):
        for r in q("SELECT year, COUNT(*) n, SUM(status='FINAL') f FROM performance_reviews GROUP BY year"):
            allp = _visible(conn, user, "performance", as_of) is None
            add("REVIEW_PERIOD_END", f"{r['year']}-12-31", None, f"{r['year']}년 평가 기간 종료 (연간 주기)" + (f" · 대상 {r['n']}건 · 확정 {r['f']}건" if allp else ""),
                f"performance.html?year={r['year']}", str(r["year"]))
    if allowed("REVIEW_FINAL"):
        for r in q("SELECT employee_id, year, final_grade, finalized_date FROM performance_reviews WHERE status='FINAL' AND finalized_date BETWEEN ? AND ?", *rng):
            add("REVIEW_FINAL", r["finalized_date"], r["employee_id"], f"{r['year']}년 · {r['final_grade'] or ''}", f"employee.html?id={r['employee_id']}&tab=perf")
    if allowed("COMP_CHANGE"):
        for r in q("""SELECT h.employee_id, h.valid_from, h.currency, d.change_types FROM compensation_history h
                      LEFT JOIN comp_change_details d USING(comp_id)
                      WHERE h.valid_from BETWEEN ? AND ? AND h.valid_from > (SELECT MIN(valid_from) FROM compensation_history x WHERE x.employee_id=h.employee_id)""", *rng):
            add("COMP_CHANGE", r["valid_from"], r["employee_id"], (r["change_types"] or "").strip('[]"').replace('","', ", "),
                f"employee.html?id={r['employee_id']}&tab=comp")
    if allowed("BONUS_PAID"):
        for r in q("SELECT employee_id, payment_date FROM bonus_payments WHERE payment_status='PAID' AND payment_date BETWEEN ? AND ?", *rng):
            add("BONUS_PAID", r["payment_date"], r["employee_id"], "", f"employee.html?id={r['employee_id']}&tab=comp")
    if allowed("SALARY_ROUND"):
        for r in q("SELECT round_id, name, status, effective_date FROM salary_rounds WHERE effective_date BETWEEN ? AND ?", *rng):
            add("SALARY_ROUND", r["effective_date"], None, f"{r['name']} · {r['status']}", f"round.html?id={r['round_id']}", r["round_id"])
    if allowed("STOCK_GRANT"):
        for r in q("SELECT employee_id, grant_id, grant_date, cliff_months, vesting_months, shares_granted FROM stock_grants WHERE grant_status<>'CANCELLED'"):
            lk = f"employee.html?id={r['employee_id']}&tab=comp"
            add("STOCK_GRANT", r["grant_date"], r["employee_id"], f"{r['grant_id']} · {r['shares_granted']:,}주", lk)
            if r["cliff_months"]:
                add("STOCK_CLIFF", add_months(r["grant_date"], r["cliff_months"]), r["employee_id"], f"{r['grant_id']} · 부여 후 {r['cliff_months']}개월", lk)
            if r["vesting_months"]:
                add("STOCK_VESTED", add_months(r["grant_date"], r["vesting_months"]), r["employee_id"], f"{r['grant_id']} · 부여 후 {r['vesting_months']}개월", lk)
    if allowed("VISA_EXPIRY"):
        for r in q("""SELECT p.employee_id, p.visa_type, p.visa_expiry FROM restricted_personal p JOIN employment_spells s
                      ON s.employee_id=p.employee_id AND (s.exit_date IS NULL OR s.exit_date > p.visa_expiry) WHERE p.visa_expiry BETWEEN ? AND ?""", *rng):
            add("VISA_EXPIRY", r["visa_expiry"], r["employee_id"], r["visa_type"] or "", f"employee.html?id={r['employee_id']}&tab=restricted")
    if allowed("RESEARCH_START"):
        for r in q("SELECT employee_id, start_date, planned_end_date FROM military_service WHERE start_date BETWEEN ? AND ? OR planned_end_date BETWEEN ? AND ?", *rng, *rng):
            lk = f"employee.html?id={r['employee_id']}&tab=history"
            add("RESEARCH_START", r["start_date"], r["employee_id"], "", lk)
            add("RESEARCH_END", r["planned_end_date"], r["employee_id"], "계획 종료일 (법적 판단 아님)", lk)
    if allowed("TRANSFER"):
        for r in q("SELECT employee_id, effective_date, event_type, from_org_id, to_org_id FROM transfer_events WHERE effective_date BETWEEN ? AND ?", *rng):
            add("TRANSFER", r["effective_date"], r["employee_id"], f"{r['from_org_id'] or ''} → {r['to_org_id'] or ''}", f"employee.html?id={r['employee_id']}&tab=history")
    if allowed("ORG_CHANGE"):
        # organization_versions: first version = 신설, later version = 이름/상위 변경, last version ending without successor = 폐지
        vers: dict[str, list] = {}
        for r in q("SELECT org_id, org_name, parent_org_id, valid_from, valid_to FROM organization_versions ORDER BY org_id, valid_from"):
            vers.setdefault(r["org_id"], []).append(r)
        for oid, vs in vers.items():
            for i, v in enumerate(vs):
                lk = f"org.html?focus={oid}&as_of={v['valid_from']}"
                if i == 0:
                    add("ORG_CREATE", v["valid_from"], None, f"{v['org_name']} ({oid}) · 상위 {v['parent_org_id'] or '—'}", lk, oid)
                else:
                    p0 = vs[i - 1]
                    what = [f"이름 {p0['org_name']} → {v['org_name']}"] if p0["org_name"] != v["org_name"] else []
                    what += [f"상위 {p0['parent_org_id'] or '—'} → {v['parent_org_id'] or '—'}"] if p0["parent_org_id"] != v["parent_org_id"] else []
                    add("ORG_CHANGE", v["valid_from"], None, f"{v['org_name']} ({oid}) · {', '.join(what) or '버전 변경'}", lk, oid)
            last = vs[-1]
            if last["valid_to"]:
                add("ORG_CLOSE", last["valid_to"], None, f"{last['org_name']} ({oid})", f"org.html?focus={oid}&as_of={vs[-1]['valid_from']}", oid)
    if allowed("ACTION_DUE"):
        for r in q("SELECT action_id, title, status, due_date FROM hr_actions WHERE status IN ('OPEN','IN_PROGRESS') AND due_date BETWEEN ? AND ?", *rng):
            add("ACTION_DUE", r["due_date"], None, f"{r['title']} · {r['status']}", "summary.html#act", r["action_id"])
    out.sort(key=lambda e: (e["date"], e["group"], e["label"], e["name"] or ""))
    types = [{"type": t, "label": v[0], "group": v[1], "allowed": allowed(t), "unavailable": UNAVAILABLE.get(t),
              "n": sum(e["type"] == t for e in out)} for t, v in TYPES.items()]
    return {"from": d_from, "to": d_to, "as_of": as_of, "groups": GROUPS, "types": types, "events": out}
