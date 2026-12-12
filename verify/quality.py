"""Data quality rules over the DB (ruleset v1). Each rule returns offending rows; severity decides PASS/FAIL/WARN.

Rules re-check what constraints/triggers already enforce, so that data reaching the DB through any path
(imports, bypassed constraints in fixtures, future migrations) is still caught.
"""
from __future__ import annotations

import calendar
import json
import uuid
from datetime import date, timedelta

from app.db import now_utc, transaction
from app.services import metrics as M

RULESET = "quality-v1"


def _month_ends(cutoff: str, first_year: int = 2022) -> list[str]:
    out = []
    for y in range(first_year, int(cutoff[:4]) + 1):
        for m in range(1, 13):
            d = f"{y}-{m:02}-{calendar.monthrange(y, m)[1]:02}"
            if f"{y}-{m:02}-01" > cutoff:
                break
            out.append(min(d, cutoff))
    return out


def _rows(conn, sql, params=()):
    return [dict(r) for r in conn.execute(sql, params)]


def _per_date_counts(conn, table, extra, dates):
    """Active employees whose count of valid rows in `table` != 1, or valid rows for inactive employees."""
    bad = []
    for d in dates:
        bad += _rows(conn, f"""
            WITH act AS ({M.ACTIVE}),
                 v AS (SELECT employee_id, COUNT(*) n FROM {table}
                       WHERE {extra} valid_from <= :d AND (valid_to IS NULL OR :d < valid_to) GROUP BY employee_id)
            SELECT :d as_of, a.employee_id, COALESCE(v.n, 0) n FROM act a LEFT JOIN v USING(employee_id) WHERE COALESCE(v.n,0) <> 1
            UNION ALL
            SELECT :d, v.employee_id, v.n FROM v WHERE v.employee_id NOT IN (SELECT employee_id FROM act)""", {"d": d})
    return bad


def _overlaps(conn, table, keys, start, end, cond="1=1", pk="rowid"):
    k = " AND ".join(f"a.{c} = b.{c}" for c in keys)
    return _rows(conn, f"""SELECT a.{pk} a_id, b.{pk} b_id FROM {table} a JOIN {table} b ON {k} AND a.{pk} < b.{pk}
        WHERE ({cond.replace('#', 'a.')}) AND ({cond.replace('#', 'b.')})
          AND a.{start} < COALESCE(b.{end}, '9999-12-31') AND b.{start} < COALESCE(a.{end}, '9999-12-31')""")


def _org_tree(conn, cutoff):
    bad = []
    dates = sorted({r[0] for r in conn.execute("SELECT valid_from FROM organization_versions UNION SELECT valid_to FROM organization_versions WHERE valid_to IS NOT NULL")} | {cutoff})
    for d in dates:
        vers = {r["org_id"]: r["parent_org_id"] for r in conn.execute(
            "SELECT org_id, parent_org_id FROM organization_versions WHERE valid_from <= ? AND (valid_to IS NULL OR ? < valid_to)", (d, d))}
        for org, parent in vers.items():
            if parent and parent not in vers:
                bad.append({"as_of": d, "org_id": org, "issue": f"parent {parent} not valid"})
            seen, cur = {org}, parent
            while cur:
                if cur in seen:
                    bad.append({"as_of": d, "org_id": org, "issue": "cycle"})
                    break
                seen.add(cur)
                cur = vers.get(cur)
    return bad


def _primary_covers_spell(conn):
    bad = []
    for s in conn.execute("SELECT * FROM employment_spells"):
        rows = conn.execute("""SELECT valid_from, valid_to FROM assignments WHERE employee_id = ? AND assignment_type='PRIMARY'
            AND valid_from >= ? AND (? IS NULL OR valid_from < ?) ORDER BY valid_from""",
                            (s["employee_id"], s["hire_date"], s["exit_date"], s["exit_date"])).fetchall()
        ok = bool(rows) and rows[0]["valid_from"] == s["hire_date"] and rows[-1]["valid_to"] == s["exit_date"] \
            and all(a["valid_to"] == b["valid_from"] for a, b in zip(rows, rows[1:]))
        if not ok:
            bad.append({"spell_id": s["spell_id"]})
    return bad


def _leave_weekdays(conn, cutoff):
    """Months where seed attendance leave_days < weekdays actually on leave (decision: WARN only)."""
    bad = []
    for lv in conn.execute("SELECT * FROM leave_records WHERE status IN ('APPROVED','RETURNED')"):
        d, end = date.fromisoformat(lv["start_date"]), date.fromisoformat(lv["actual_return_date"] or lv["planned_return_date"])
        end = min(end, date.fromisoformat(cutoff) + timedelta(days=1))  # attendance exists only up to the business date
        per = {}
        while d < end:
            if d.weekday() < 5:
                per[d.strftime("%Y-%m")] = per.get(d.strftime("%Y-%m"), 0) + 1
            d += timedelta(days=1)
        for month, wd in per.items():
            a = conn.execute("SELECT leave_days FROM attendance_monthly WHERE employee_id = ? AND month = ?",
                             (lv["employee_id"], month)).fetchone()
            if a and a["leave_days"] < wd:
                bad.append({"employee_id": lv["employee_id"], "month": month, "leave_weekdays": wd, "attendance_leave_days": a["leave_days"]})
    return bad


def _seed_reconcile(conn, fields=None, exclude=()):
    """DB-derived current values must equal the seed employees.csv snapshot (as of its as_of_date)."""
    bad = []
    touched = {r[0] for r in conn.execute("SELECT employee_id FROM hr_change_requests WHERE status='APPLIED' AND employee_id IS NOT NULL")}
    # any employee whose records were written by the app (record edits, reorg moves, leadership) is legitimately different now
    touched |= {r[0] for r in conn.execute("""SELECT DISTINCT json_extract(COALESCE(after_json, before_json), '$.employee_id') FROM audit_logs
                                              WHERE actor_user_id IS NOT NULL AND json_valid(COALESCE(after_json, before_json))""") if r[0]}
    for s in conn.execute("SELECT * FROM seed_employee_snapshot"):
        if s["employee_id"] in touched:      # legitimately changed after the seed snapshot
            continue
        d = s["as_of_date"] if not s["exit_date"] else (date.fromisoformat(s["exit_date"]) - timedelta(days=1)).isoformat()
        p = conn.execute("""SELECT org_id, job_title FROM assignments WHERE employee_id=? AND assignment_type='PRIMARY'
                            AND valid_from <= ? AND (valid_to IS NULL OR ? < valid_to)""", (s["employee_id"], d, d)).fetchone()
        lead = conn.execute("""SELECT role FROM org_leadership l JOIN organizations o USING(org_id) WHERE employee_id=?
                               AND valid_from <= ? AND (valid_to IS NULL OR ? < valid_to) ORDER BY o.org_type='TEAM' LIMIT 1""",
                            (s["employee_id"], d, d)).fetchone()
        loc = conn.execute("""SELECT work_country, office FROM work_location_history WHERE employee_id=?
                              AND valid_from <= ? AND (valid_to IS NULL OR ? < valid_to)""", (s["employee_id"], d, d)).fetchone()
        sp = conn.execute("SELECT hire_date, exit_date FROM employment_spells WHERE employee_id=?", (s["employee_id"],)).fetchone()
        edu = conn.execute("SELECT COALESCE(SUM(study_months),0) FROM education WHERE employee_id=?", (s["employee_id"],)).fetchone()[0]
        derived = {"current_org_id": p and p["org_id"], "job_title": p and p["job_title"],
                   "position": lead["role"] if lead else "Individual Contributor",
                   "work_country": loc and loc["work_country"], "office": loc and loc["office"],
                   "hire_date": sp["hire_date"], "exit_date": sp["exit_date"],
                   "employment_status": "Active" if not sp["exit_date"] else "Terminated", "education_months": edu}
        for k, v in derived.items():
            if (fields and k not in fields) or k in exclude:
                continue
            if v != s[k]:
                bad.append({"employee_id": s["employee_id"], "field": k, "seed": s[k], "db": v})
    return bad


def _vesting_reconcile(conn):
    from app.services.comp import vesting
    return [{"grant_id": g["grant_id"], "seed": g["seed_vested_shares_at_cutoff"], "calc": v}
            for g in conn.execute("SELECT * FROM stock_grants").fetchall()
            if (v := vesting(conn, g["grant_id"], g["seed_as_of_date"])["vested_shares"]) != g["seed_vested_shares_at_cutoff"]]


def rules(conn, cutoff):
    dates = _month_ends(cutoff)
    J1 = "(SELECT 1 FROM employment_spells s WHERE s.employee_id = {e} AND s.hire_date <= {d} AND (s.exit_date IS NULL OR {d} < s.exit_date))"
    return [
        # id, severity, description, thunk
        ("EMP_UNIQUE", "FAIL", "employee_id 유일", lambda: _rows(conn, "SELECT employee_id FROM employees GROUP BY employee_id HAVING COUNT(*)>1")),
        ("SPELL_EXIT_AFTER_HIRE", "FAIL", "퇴사 효력일 > 입사일", lambda: _rows(conn, "SELECT spell_id FROM employment_spells WHERE exit_date IS NOT NULL AND exit_date <= hire_date")),
        ("SPELL_OVERLAP", "FAIL", "재직기간 중첩 없음", lambda: _overlaps(conn, "employment_spells", ["employee_id"], "hire_date", "exit_date", pk="spell_id")),
        ("PRIMARY_ONE_PER_ACTIVE", "FAIL", "재직자 1인당 유효 PRIMARY 1개(월말·기준일)", lambda: _per_date_counts(conn, "assignments", "assignment_type='PRIMARY' AND", dates)),
        ("PRIMARY_COVERS_SPELL", "FAIL", "PRIMARY 구간이 재직기간을 빈틈없이 덮음", lambda: _primary_covers_spell(conn)),
        ("ASSIGNMENT_FK", "FAIL", "assignment의 org/employee 존재", lambda: _rows(conn, "SELECT assignment_id FROM assignments a WHERE a.org_id NOT IN (SELECT org_id FROM organizations) OR a.employee_id NOT IN (SELECT employee_id FROM employees)")),
        ("ASSIGNMENT_ORG_EXISTS", "FAIL", "발령 시작일에 조직이 신설되어 있음", lambda: _rows(conn, "SELECT a.assignment_id FROM assignments a JOIN organizations o USING(org_id) WHERE a.valid_from < o.established_date")),
        ("COMP_ONE_PER_ACTIVE", "FAIL", "재직자 1인당 유효 보상 1개(월말·기준일)", lambda: _per_date_counts(conn, "compensation_history", "", dates)),
        ("COMP_OVERLAP", "FAIL", "보상 유효기간 중첩 없음", lambda: _overlaps(conn, "compensation_history", ["employee_id"], "valid_from", "valid_to", pk="comp_id")),
        ("ORG_VERSION_OVERLAP", "FAIL", "조직 버전 중첩 없음", lambda: _overlaps(conn, "organization_versions", ["org_id"], "valid_from", "valid_to", pk="org_version_id")),
        ("ORG_TREE_VALID", "FAIL", "모든 시점 조직 트리: 유효 부모, 순환 없음", lambda: _org_tree(conn, cutoff)),
        ("LEADER_OVERLAP", "FAIL", "조직당 동시 리더 1명", lambda: _overlaps(conn, "org_leadership", ["org_id"], "valid_from", "valid_to", pk="leadership_id")),
        ("LEADER_IN_EMPLOYMENT", "FAIL", "리더 기간은 재직기간 안", lambda: _rows(conn, "SELECT l.leadership_id FROM org_leadership l WHERE NOT EXISTS (SELECT 1 FROM employment_spells s WHERE s.employee_id=l.employee_id AND s.hire_date<=l.valid_from AND COALESCE(l.valid_to,'9999-12-31')<=COALESCE(s.exit_date,'9999-12-31'))")),
        ("TRANSFER_MATCHES_ASSIGNMENT", "FAIL", "발령 이벤트 = 전일/당일 PRIMARY 조직", lambda: _rows(conn, """SELECT t.event_id FROM transfer_events t WHERE NOT EXISTS (SELECT 1 FROM assignments a WHERE a.employee_id=t.employee_id AND a.assignment_type='PRIMARY' AND a.org_id=t.to_org_id AND a.valid_from=t.effective_date)
               OR NOT EXISTS (SELECT 1 FROM assignments a WHERE a.employee_id=t.employee_id AND a.assignment_type='PRIMARY' AND a.org_id=t.from_org_id AND a.valid_to=t.effective_date)""")),
        ("ACCEPTED_REQUIRES_CANDIDATE", "FAIL", "Accepted/Filled TO는 수락 후보자 보유", lambda: _rows(conn, "SELECT requisition_id FROM requisitions WHERE status IN ('Accepted','Filled') AND accepted_candidate_id IS NULL")),
        ("FILLED_MATCHES_HIRE", "FAIL", "충원 TO의 직원 입사일 = expected_start_date", lambda: _rows(conn, "SELECT r.requisition_id FROM requisitions r LEFT JOIN employment_spells s ON s.employee_id=r.filled_employee_id AND s.hire_date=r.expected_start_date WHERE r.status='Filled' AND s.spell_id IS NULL")),
        ("CANDIDATE_EVENT_REQ", "FAIL", "단계 이벤트의 TO = 후보자 TO", lambda: _rows(conn, "SELECT e.stage_event_id FROM candidate_stage_events e JOIN candidates c USING(candidate_id) WHERE e.requisition_id <> c.requisition_id")),
        ("CANDIDATE_STAGE_LAST_EVENT", "FAIL", "current_stage = 마지막 이벤트", lambda: _rows(conn, """SELECT c.candidate_id FROM candidates c WHERE c.current_stage <> (SELECT e.stage FROM candidate_stage_events e WHERE e.candidate_id=c.candidate_id ORDER BY e.event_date DESC, e.stage_event_id DESC LIMIT 1)""")),
        ("PLANNED_HIRE_ACCEPTED", "FAIL", "예정 입사 이벤트는 Accepted TO에 1:1", lambda: _rows(conn, "SELECT p.event_id FROM planned_events p LEFT JOIN requisitions r USING(requisition_id) WHERE p.event_type='Planned hire' AND p.status='Scheduled' AND COALESCE(r.status,'')<>'Accepted'")),
        ("PLANNED_EXIT_ACTIVE", "FAIL", "예정 퇴사자는 기준일 재직 중", lambda: _rows(conn, f"SELECT p.event_id FROM planned_events p WHERE p.event_type='Planned exit' AND p.status='Scheduled' AND NOT EXISTS {J1.format(e='p.employee_id', d=':d')}", {"d": cutoff})),
        ("VISA_NONCITIZEN", "FAIL", "국적≠근무국가 재직자는 visa_type 필수", lambda: _rows(conn, f"""SELECT e.employee_id FROM employees e JOIN work_location_history w ON w.employee_id=e.employee_id AND w.valid_from<=:d AND (w.valid_to IS NULL OR :d<w.valid_to)
               LEFT JOIN restricted_personal r ON r.employee_id=e.employee_id WHERE e.employee_id IN ({M.ACTIVE}) AND e.nationality<>w.work_country AND (r.visa_type IS NULL OR r.visa_type='' OR upper(r.visa_type)='N/A')""", {"d": cutoff})),
        ("STOCK_VESTING_BOUNDS", "FAIL", "0 <= 베스팅 <= 부여 수량", lambda: _rows(conn, "SELECT grant_id FROM stock_grants WHERE seed_vested_shares_at_cutoff < 0 OR seed_vested_shares_at_cutoff > shares_granted")),
        ("HC_RECONCILIATION", "FAIL", "월별 기초+입사-퇴사=기말", lambda: [r for r in M.monthly(conn, 2022, cutoff) if r["opening"] + r["hires"] - r["exits"] != r["headcount"]]),
        ("GROUP_RECONCILIATION", "FAIL", "월말 그룹별 HC 합 = 전사 HC", lambda: [{"as_of": d} for d in dates if sum(M.by_group(conn, d).values()) != M.headcount(conn, d)]),
        ("INVENTOR_EMPLOYED", "FAIL", "발명자는 출원일 재직", lambda: _rows(conn, f"SELECT i.patent_id, i.employee_id FROM patent_inventors i JOIN patents p USING(patent_id) WHERE NOT EXISTS {J1.format(e='i.employee_id', d='p.filed_date')}")),
        ("AUTHOR_EMPLOYED", "FAIL", "저자는 게재일 재직", lambda: _rows(conn, f"SELECT a.publication_id, a.employee_id FROM publication_authors a JOIN publications p USING(publication_id) WHERE NOT EXISTS {J1.format(e='a.employee_id', d='p.published_date')}")),
        ("PROJECT_MEMBER_EMPLOYED", "FAIL", "과제 참여 시작일 재직, 과제 시작 이후", lambda: _rows(conn, f"SELECT m.project_id, m.employee_id FROM project_members m JOIN research_projects p USING(project_id) WHERE m.start_date < p.start_date OR NOT EXISTS {J1.format(e='m.employee_id', d='m.start_date')}")),
        ("REVIEW_GOAL_WEIGHTS", "FAIL", "평가별 목표 가중치 합 100", lambda: _rows(conn, "SELECT review_id, SUM(weight_pct) w FROM performance_goals GROUP BY review_id HAVING abs(SUM(weight_pct)-100) > 1e-9")),
        ("BONUS_REVIEW_MATCH", "FAIL", "성과급은 동일 직원의 FINAL 평가에 연결", lambda: _rows(conn, "SELECT b.payment_id FROM bonus_payments b LEFT JOIN performance_reviews r USING(review_id) WHERE r.status IS NOT 'FINAL' OR r.employee_id <> b.employee_id")),
        ("BONUS_ELIGIBILITY", "FAIL", "성과급 대상 = 성과연도 다음 해 1월 1일 재직자 (D3)", lambda: _rows(conn, "SELECT b.payment_id FROM bonus_payments b JOIN performance_reviews r USING(review_id) WHERE b.payment_status <> 'CANCELLED' AND NOT EXISTS " + J1.format(e="b.employee_id", d="(CAST(r.year + 1 AS TEXT) || '-01-01')"))),
        ("ATTENDANCE_IN_EMPLOYMENT", "FAIL", "근태 월은 재직기간과 겹침", lambda: _rows(conn, "SELECT a.employee_id, a.month FROM attendance_monthly a WHERE NOT EXISTS (SELECT 1 FROM employment_spells s WHERE s.employee_id=a.employee_id AND s.hire_date <= date(a.month||'-01','+1 month','-1 day') AND (s.exit_date IS NULL OR s.exit_date > a.month||'-01'))")),
        ("LEAVE_IN_EMPLOYMENT", "FAIL", "휴직은 재직기간 안", lambda: _rows(conn, "SELECT l.leave_id FROM leave_records l WHERE l.status<>'CANCELLED' AND NOT EXISTS (SELECT 1 FROM employment_spells s WHERE s.employee_id=l.employee_id AND s.hire_date<=l.start_date AND (s.exit_date IS NULL OR COALESCE(l.actual_return_date,l.planned_return_date) <= s.exit_date))")),
        ("SEED_SNAPSHOT_RECONCILE", "FAIL", "DB 파생 현재값 = 시드 employees.csv 스냅샷", lambda: _seed_reconcile(conn, exclude=("position",))),
        ("SEED_POSITION_CONFLICT", "INFO", "시드 employees.position ≠ org_leadership 직책 — 확인 완료: HR은 팀 단위, 리더 이력(Team Lead)이 정답", lambda: _seed_reconcile(conn, fields=("position",))),
        ("STOCK_VESTING_FORMULA", "FAIL", "스케줄 계산 베스팅 = 시드 vested_shares_at_cutoff", lambda: _vesting_reconcile(conn)),
        # V2 performance <-> compensation (0008)
        ("COMP_DETAIL_EMPLOYEE_MATCH", "FAIL", "보상 변경 상세·연계 평가의 직원 = 보상 이력 직원", lambda: _rows(conn, """SELECT d.comp_id FROM comp_change_details d JOIN compensation_history c USING(comp_id)
               LEFT JOIN performance_reviews r ON r.review_id=d.review_id WHERE d.employee_id<>c.employee_id OR (d.review_id IS NOT NULL AND (r.employee_id IS NOT c.employee_id OR r.status IS NOT 'FINAL'))""")),
        ("COMP_DETAIL_REVIEW_YEAR", "FAIL", "연계 평가연도 < 보상 반영(효력)연도 또는 같은 해 (평가연도·반영연도 구분)", lambda: _rows(conn, """SELECT d.comp_id FROM comp_change_details d JOIN compensation_history c USING(comp_id)
               JOIN performance_reviews r ON r.review_id=d.review_id WHERE CAST(substr(c.valid_from,1,4) AS INTEGER) < r.year""")),
        ("COMP_DETAIL_PCT_INPUT", "FAIL", "사유별 금액 합 = 기본연봉 변경액(입력된 경우)", lambda: [x for x in _rows(conn, """SELECT d.comp_id, d.reason_amounts, c.annual_base - p.annual_base delta FROM comp_change_details d
               JOIN compensation_history c USING(comp_id) JOIN compensation_history p ON p.employee_id=c.employee_id AND p.valid_to=c.valid_from WHERE d.reason_amounts IS NOT NULL""")
               if sum(json.loads(x["reason_amounts"]).values()) != x["delta"]]),
        ("ROUND_APPLIED_MATCH", "FAIL", "반영 완료 연봉조정: 변경 대상자마다 효력일 보상 이력 = 입력값", lambda: _rows(conn, """SELECT l.round_id, l.employee_id FROM salary_round_lines l JOIN salary_rounds s USING(round_id)
               LEFT JOIN compensation_history c ON c.comp_id=l.result_comp_id WHERE s.status='APPLIED' AND (l.new_base IS NOT NULL OR l.new_pbb_target IS NOT NULL)
               AND (c.comp_id IS NULL OR c.valid_from<>s.effective_date OR c.annual_base<>COALESCE(l.new_base,l.current_base) OR c.annual_pbb_target<>COALESCE(l.new_pbb_target,l.current_pbb))""")),
        ("ROUND_NOT_APPLIED_NO_COMP", "FAIL", "승인 전(초안·검토·취소) 연봉조정은 보상 이력을 만들지 않음", lambda: _rows(conn, """SELECT d.comp_id FROM comp_change_details d JOIN salary_rounds s USING(round_id) WHERE s.status<>'APPLIED'
               UNION ALL SELECT l.round_id FROM salary_round_lines l JOIN salary_rounds s USING(round_id) WHERE s.status<>'APPLIED' AND l.result_comp_id IS NOT NULL""")),
        ("BONUS_TARGET_ACTUAL_SPLIT", "FAIL", "PBB 실지급 기록은 평가 1건당 1건, 목표액은 보상 이력/등록값으로 별도 보관", lambda: _rows(conn, "SELECT review_id FROM bonus_payments GROUP BY review_id HAVING COUNT(*)>1")),
        ("EVIDENCE_LINK_MEMBER", "FAIL", "평가 참조 성과자료에 평가 대상자가 참여", lambda: _rows(conn, """SELECT l.review_id, l.evidence_type, l.evidence_id FROM review_evidence_links l JOIN performance_reviews r USING(review_id) WHERE NOT (
               (l.evidence_type='PATENT' AND EXISTS (SELECT 1 FROM patent_inventors x WHERE x.patent_id=l.evidence_id AND x.employee_id=r.employee_id)) OR
               (l.evidence_type='PUBLICATION' AND EXISTS (SELECT 1 FROM publication_authors x WHERE x.publication_id=l.evidence_id AND x.employee_id=r.employee_id)) OR
               (l.evidence_type='PROJECT' AND EXISTS (SELECT 1 FROM project_members x WHERE x.project_id=l.evidence_id AND x.employee_id=r.employee_id)) OR
               (l.evidence_type='ACHIEVEMENT' AND EXISTS (SELECT 1 FROM achievement_members x WHERE x.achievement_id=l.evidence_id AND x.employee_id=r.employee_id)) OR
               (l.evidence_type='AWARD' AND EXISTS (SELECT 1 FROM awards x WHERE x.award_id=l.evidence_id AND x.employee_id=r.employee_id)))""")),
        ("RESEARCH_NO_DUPLICATE", "FAIL", "같은 특허·논문 중복 등록 없음(공동 참여는 한 기록에 연결)", lambda: _rows(conn, """SELECT lower(trim(title)) t, filed_date FROM patents GROUP BY 1,2 HAVING COUNT(*)>1
               UNION ALL SELECT lower(trim(title)), published_date FROM publications GROUP BY 1,2 HAVING COUNT(*)>1""")),
        ("DISCIPLINE_STATE", "FAIL", "확정 징계는 의결일·효력일·결정권자 보유, 변경 차수 = 변경 이력 수", lambda: _rows(conn, """SELECT c.case_id FROM disciplinary_cases c WHERE (c.stage='CONFIRMED' AND (c.decision_date IS NULL OR c.effective_date IS NULL OR c.decided_by IS NULL))
               OR c.revision_no <> (SELECT COUNT(*) FROM disciplinary_revisions r WHERE r.case_id=c.case_id)""")),
        ("TO_GROUP_COUNT", "FAIL", "TO 그룹의 채용 건수 = 승인 인원, 그룹 조직·직무 = 소속 채용 건", lambda: _rows(conn, """SELECT g.group_id FROM to_groups g
               WHERE g.approved_count <> (SELECT COUNT(*) FROM req_group_members m WHERE m.group_id=g.group_id)
               OR EXISTS (SELECT 1 FROM req_group_members m JOIN requisitions r USING(requisition_id) WHERE m.group_id=g.group_id AND (r.org_id<>g.org_id OR r.job_title<>g.job_title))""")),
        ("OFFER_ACCEPTED_MATCH", "FAIL", "수락 오퍼의 후보자 = TO의 수락 후보자, 수락·충원 TO는 수락 오퍼 1건 이하", lambda: _rows(conn, """SELECT o.offer_id FROM offers o JOIN requisitions r USING(requisition_id)
               WHERE o.status='ACCEPTED' AND o.post_accept_status IS NOT 'NO_SHOW' AND (r.accepted_candidate_id IS NOT o.candidate_id OR r.status NOT IN ('Accepted','Filled'))
               UNION ALL SELECT requisition_id FROM offers WHERE status='ACCEPTED' AND post_accept_status IS NOT 'NO_SHOW' GROUP BY requisition_id HAVING COUNT(*)>1""")),
        ("OFFER_NO_SHOW_SEPARATE", "FAIL", "오퍼 수락 후 입사 포기는 거절과 구분되고, 해당 후보자는 입사·TO 충원 기록이 없음", lambda: _rows(conn, """SELECT o.offer_id FROM offers o
               JOIN candidates c USING(candidate_id) JOIN requisitions r ON r.requisition_id=o.requisition_id
               WHERE o.post_accept_status='NO_SHOW' AND (o.status<>'ACCEPTED' OR c.current_stage IN ('Joined','Accepted')
                     OR r.accepted_candidate_id IS o.candidate_id OR o.decline_reason IS NOT NULL OR o.no_show_reason IS NULL)""")),
        ("REFUND_CONFIRMED_ONLY", "FAIL", "순비용에서 차감되는 환급 = HR 확정 환급액만 (예상 환급은 차감 안 함), 확정액 ≤ 비용", lambda: _rows(conn, """SELECT f.refund_case_id FROM recruit_refund_cases f
               JOIN recruit_costs k ON k.cost_id=f.cost_id
               WHERE COALESCE(f.confirmed_refund_krw,0) > k.amount
                  OR COALESCE(f.confirmed_refund_krw,0) <> COALESCE((SELECT SUM(x.amount) FROM recruit_costs x WHERE x.refund_case_id=f.refund_case_id AND x.cost_type='REFUND' AND x.status='ACTIVE'),0)""")),
        ("REQ_HOLD_SEQUENCE", "FAIL", "TO 보류·재개 기록이 번갈아 있음 (보류 중 재보류·보류 없는 재개 없음), 승인일 이후", lambda: _hold_sequence(conn)),
        ("RECRUIT_COST_TARGET", "FAIL", "직접 비용·환불은 TO 귀속, 공통 비용은 미귀속, 취소 건은 사유 보유", lambda: _rows(conn, """SELECT cost_id FROM recruit_costs
               WHERE (cost_type IN ('DIRECT','REFUND') AND requisition_id IS NULL) OR (cost_type='SHARED' AND requisition_id IS NOT NULL) OR (status='CANCELLED' AND cancel_reason IS NULL)""")),
        ("REVIEW_FINAL_SNAPSHOT", "INFO", "앱에서 확정한 평가는 당시 조직 스냅샷 보유 (시드 확정 평가는 발령 이력에서 파생 표시)", lambda: _rows(conn, """SELECT r.review_id FROM performance_reviews r LEFT JOIN review_details d USING(review_id)
               WHERE r.status='FINAL' AND d.review_id IS NULL AND r.data_source<>'SYNTHETIC' AND r.review_id IN (SELECT entity_id FROM audit_logs WHERE action='REVIEW_FINAL')""")),
        # warnings / info
        ("OT_OVER_FIXED_CAP", "WARN", "월 OT > 기본급 포함 고정 OT 한도(주 12h × 소정근무일/5) → 별도 정산 대상", lambda: _rows(conn, "SELECT employee_id, month, overtime_hours FROM attendance_monthly WHERE overtime_hours > CAST((SELECT value FROM app_settings WHERE key='base_includes_fixed_ot_hours_per_week') AS REAL) * scheduled_weekdays / 5.0")),
        ("ATTENDANCE_LEAVE_MISMATCH", "WARN", "근태 leave_days < 실제 휴직 평일 (시드 한계 B1, 근태는 조회 전용)", lambda: _leave_weekdays(conn, cutoff)),
        ("VISA_EXPIRING_90D", "WARN", "재직자 비자 90일 내 만료", lambda: _rows(conn, f"SELECT r.employee_id, r.visa_expiry FROM restricted_personal r WHERE r.visa_expiry IS NOT NULL AND r.visa_expiry < date(:d,'+90 day') AND r.employee_id IN ({M.ACTIVE})", {"d": cutoff})),
        ("ORG_LEADER_GAP", "INFO", "신설 후 첫 리더 전 공백(미확인 표시 대상)", lambda: _rows(conn, "SELECT o.org_id, o.established_date, MIN(l.valid_from) first_leader FROM organizations o LEFT JOIN org_leadership l USING(org_id) GROUP BY o.org_id HAVING first_leader IS NULL OR first_leader > o.established_date")),
        ("LEAVE_POLICY_PARAMS_MISSING", "INFO", "휴직 정책 파라미터 미입력(HR 입력 필요)", lambda: _rows(conn, "SELECT policy_id FROM leave_policies WHERE max_days IS NULL OR paid IS NULL")),
    ]


def _hold_sequence(conn):
    bad, state = [], {}
    for e in conn.execute("""SELECT e.requisition_id, e.event, e.event_date, r.approved_date FROM req_status_events e JOIN requisitions r USING(requisition_id)
                             WHERE e.event IN ('HOLD','RESUME') ORDER BY e.requisition_id, e.event_date, e.changed_at"""):
        on = state.get(e["requisition_id"], False)
        if (e["event"] == "HOLD") == on or e["event_date"] < e["approved_date"]:
            bad.append({"requisition_id": e["requisition_id"], "event": e["event"], "date": e["event_date"]})
        state[e["requisition_id"]] = e["event"] == "HOLD"
    return bad


def run_quality(conn, persist: bool = False, as_of: str | None = None) -> dict:
    cutoff = as_of or M.setting(conn, "cutoff")
    results = []
    for rid, sev, desc, fn in rules(conn, cutoff):
        bad = fn()
        status = "PASS" if not bad else sev
        results.append({"rule_id": rid, "severity": sev, "description": desc, "status": status,
                        "error_count": len(bad), "sample": bad[:5]})
    summary = {"as_of": cutoff, "ruleset": RULESET, "rules": len(results),
               "fail": sum(r["status"] == "FAIL" for r in results), "warn": sum(r["status"] == "WARN" for r in results),
               "info": sum(r["status"] == "INFO" for r in results)}
    if persist:
        run_id = "QR-" + uuid.uuid4().hex[:12]
        with transaction(conn):
            conn.execute("INSERT INTO quality_runs VALUES (?,?,?,?,?,?)",
                         (run_id, cutoff, RULESET, now_utc(), summary["fail"], summary["warn"]))
            conn.executemany("INSERT INTO quality_results VALUES (?,?,?,?,?,?,?)",
                             [(run_id, r["rule_id"], r["description"], r["severity"], r["status"], r["error_count"],
                               json.dumps(r["sample"], ensure_ascii=False, default=str)) for r in results])
        summary["run_id"] = run_id
    return {"summary": summary, "results": results}
