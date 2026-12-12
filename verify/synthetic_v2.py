"""Synthetic V2 cross-verification (SYNTHETIC_V2_VALIDATION.md).

Three independent sides are compared, never adjusted to each other:
  CSV   = NEXORA_DATA_V2 / data / data_extension files, recomputed here in plain Python
  DB    = SQL on the synthetic_v2 demo DB (app.services.metrics + direct SQL)
  VIEW  = NEXORA_DATA_V2/review_views (read-only derived copies; compared, never loaded)
Baseline expectations stay in verify/reference.py (output/snapshot.json). Deltas that V2 introduces on purpose
(e.g. on_leave after leave_additions) are listed as EXPECTED_V2_DELTA and each is re-derived from CSV, not waived.
"""
from __future__ import annotations

import csv
import json
import statistics
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

from app.services import metrics as M
from app.services.refunds import estimate, months_elapsed
from verify.reference import compare_with_reference

ROOT = Path(__file__).resolve().parents[1]
V2 = ROOT / "NEXORA_DATA_V2"
OUT = ROOT / "output" / "verify_synthetic_v2.json"
PLAN = "2027-Q1-41"
NONRESEARCH = {"Sales Engineer", "Procurement Specialist", "Strategy Manager", "Talent Acquisition", "FP&A Analyst", "Account Executive",
               "Product Marketing Manager", "Partner Manager", "Accountant", "Business Development Manager", "HR Generalist",
               "Demand Generation Specialist", "CEO", "CFO"}
DEG = {"Bachelor": 1, "Master": 2, "PhD": 3}


def R(p):
    with open(p, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def E(name):
    return R(V2 / "enrichment" / f"{name}.csv")


def run(conn, write: bool = True) -> dict:
    cut = M.setting(conn, "cutoff")
    items = []

    def check(area, name, expected, actual, note="", kind="CHECK"):
        items.append({"area": area, "check": name, "expected": expected, "actual": actual, "pass": expected == actual,
                      "kind": kind, "note": note})

    q = lambda sql, *a: conn.execute(sql, a).fetchall()  # noqa: E731
    one = lambda sql, *a: conn.execute(sql, a).fetchone()[0]  # noqa: E731
    emp = {e["employee_id"]: e for e in R(ROOT / "data" / "employees.csv")}
    active_csv = [e for e in emp.values() if not e["exit_date"] or e["exit_date"] > cut]

    # ------------------------------------------------------------ §3 invariants (CSV vs DB)
    snap = M.snapshot(conn, cut)
    check("invariant", "직원 수 225", 225, one("SELECT COUNT(*) FROM employees"))
    check("invariant", "재직 180 (CSV)", 180, len(active_csv))
    check("invariant", "재직 180 (DB)", len(active_csv), snap["headcount"])
    check("invariant", "국가 KR144/US36", {"KR": 144, "US": 36}, snap["countries"])
    check("invariant", "국가 CSV=DB", dict(Counter(e["work_country"] for e in active_csv)), snap["countries"])
    check("invariant", "퇴사 45", 45, one("SELECT COUNT(*) FROM employment_spells WHERE exit_date IS NOT NULL AND exit_date <= ?", cut))
    check("invariant", "승인 TO 41 (2027-Q1)", 41, M.recruitment(conn, PLAN, cut)["approved"])
    lv = R(ROOT / "data" / "leave_history.csv")
    leave_csv = [(r["employee_id"], r["start_date"], r["return_date"] if r["status"] != "Returned" else r["return_date"]) for r in lv] + \
                [(r["employee_id"], r["start_date"], r["actual_return_date"] or r["planned_return_date"]) for r in E("leave_additions")]
    on_csv = {e for e, s, rt in leave_csv if s <= cut < rt and e in {x["employee_id"] for x in active_csv}}
    check("invariant", "현재 휴직 4 (CSV 재계산)", 4, len(on_csv))
    check("invariant", "현재 휴직 CSV=DB", len(on_csv), snap["on_leave"])
    check("invariant", "휴직자는 재직 HC 포함", True, all(e in {x["employee_id"] for x in active_csv} for e in on_csv))
    check("invariant", "입사·퇴사일 원본 동일", [], [r[0] for r in q("SELECT employee_id, hire_date, exit_date FROM employment_spells")
                                               if (r[1], r[2] or "") != (emp[r[0]]["hire_date"], emp[r[0]]["exit_date"])])
    comp = R(ROOT / "data" / "compensation_history.csv")
    check("invariant", "보상 이력 원본 동일(금액·기간)", sorted((c["comp_id"], int(c["annual_base"]), int(c["annual_pbb_target"]), c["valid_from"]) for c in comp),
          sorted(tuple(r) for r in q("SELECT comp_id, annual_base, annual_pbb_target, valid_from FROM compensation_history")))
    check("invariant", "겸직 중복 없음(조직 HC 합 = 재직)", snap["headcount"], sum(snap["groups"].values()))

    # baseline reference engine: everything but V2's intended leave delta must still match
    ref = compare_with_reference(conn, write=False)
    bad = [x for x in ref["items"] if not x["pass"]]
    non_leave = [x["metric"] for x in bad if not x["metric"].endswith("on_leave")]
    check("baseline", f"baseline 기준값 {ref['checked']}건 중 휴직 외 불일치", [], non_leave)
    for x in bad:
        if x["metric"].endswith("on_leave"):
            d = cut if x["metric"].startswith("summary") else x["metric"].split(".")[1]
            act = {r[0] for r in conn.execute(f"SELECT employee_id FROM ({M.ACTIVE})", {"d": d})}
            exp = len({e for e, s, rt in leave_csv if s <= d < rt and e in act})
            check("baseline", f"EXPECTED_V2_DELTA {x['metric']} (baseline {x['reference_csv']})", exp, x["db_sql"],
                  "leave_additions 반영. 값은 CSV에서 재계산", kind="EXPECTED_V2_DELTA")

    # ------------------------------------------------------------ §4 education / career
    ed = defaultdict(list)
    for r in q("SELECT e.*, d.school_name, d.advisor_name, d.lab_name lab2 FROM education e LEFT JOIN education_details d USING(education_id) ORDER BY start_date"):
        ed[r["employee_id"]].append(r)
    ca = defaultdict(list)
    for r in q("SELECT c.*, d.company_name FROM career_history c LEFT JOIN career_details d USING(career_id) ORDER BY start_date"):
        ca[r["employee_id"]].append(r)
    research = [e for e in active_csv if e["job_title"] not in NONRESEARCH]
    adv = sum(1 for e in research if e["highest_degree"] in ("Master", "PhD"))
    check("education", "연구 인력 석·박사 ≥ 70%", True, adv / len(research) >= 0.70, f"{adv}/{len(research)} = {adv / len(research):.1%}")
    check("education", "학력 상세(학교) 누락 0", 0, sum(1 for v in ed.values() for r in v if not r["school_name"]))
    check("education", "경력 상세(회사) 누락 0", 0, sum(1 for v in ca.values() for r in v if not r["company_name"]))
    order_bad = [eid for eid, v in ed.items() if [DEG[r["degree"]] for r in v] != sorted(DEG[r["degree"]] for r in v)
                 or any(b["start_date"] < a["end_date"] for a, b in zip(v, v[1:]))]
    check("education", "학위 순서(학사<석사<박사)·기간 겹침 없음", [], order_bad)
    check("education", "최종 학력 = 상세 최고 학위", [], [eid for eid, e in emp.items()
                                                 if max((DEG[r["degree"]] for r in ed[eid]), default=0) != DEG[e["highest_degree"]]])
    check("education", "지도교수 가상 표기", 0, one("SELECT COUNT(*) FROM education_details WHERE advisor_name IS NOT NULL AND advisor_name NOT LIKE '%(가상)%' AND advisor_name NOT LIKE '%(fictional)%'"))
    hire = {r[0]: r[1] for r in q("SELECT employee_id, hire_date FROM employment_spells")}
    check("career", "입사 후 이전 경력 없음", [], [eid for eid, v in ca.items() if any(r["end_date"] > hire[eid] for r in v)])
    check("career", "경력 기간 겹침 없음(중복 산입 없음)", [], [eid for eid, v in ca.items() if any(b["start_date"] < a["end_date"] for a, b in zip(v, v[1:]))])
    pm = lambda v: sum(months_elapsed(r["start_date"], r["end_date"]) for r in v)  # noqa: E731
    check("career", "입사 전 경력 개월 = 원본 prior_experience_months", [],
          [eid for eid, e in emp.items() if abs(pm(ca[eid]) - int(e["prior_experience_months"])) > 1])
    check("career", "입사 시점 경력 ≤ 총 경력", [], [eid for eid, e in emp.items() if int(e["prior_experience_months"]) > int(e["total_experience_months"])])
    check("career", "학위 종료 전 정규 경력 시작 없음(박사후 제외)", [], [eid for eid, v in ca.items() if v and ed[eid]
                                                           and v[0]["start_date"] < max(r["end_date"] for r in ed[eid])])

    # ------------------------------------------------------------ §8 performance / compensation
    cur_pay_db = {r[0]: (r[1], r[2]) for r in q("SELECT employee_id, annual_base, currency FROM compensation_history WHERE valid_from <= ? AND (valid_to IS NULL OR ? < valid_to)", cut, cut)}
    cur_pay_csv = {c["employee_id"]: (int(c["annual_base"]), c["currency"]) for c in comp if c["valid_from"] <= cut and (not c["valid_to"] or cut < c["valid_to"])}
    check("comp", "현재 연봉 = 유효 이력(CSV=DB)", cur_pay_csv, cur_pay_db)
    prev = {c["comp_id"]: c for c in comp}
    raise_bad = []
    for r in E("comp_change_details"):
        c, p = prev[r["comp_id"]], prev.get(r["previous_comp_id"])
        if not p or int(p["annual_base"]) != int(r["previous_base"]) or int(c["annual_base"]) != int(r["new_base"]) \
                or int(r["new_base"]) - int(r["previous_base"]) != int(r["increase_amount"]) \
                or abs((int(r["new_base"]) / int(r["previous_base"]) - 1) * 100 - float(r["increase_pct"])) > 0.001:
            raise_bad.append(r["comp_id"])
    check("comp", "인상액·인상률 = 이력 재계산 (214건)", [], raise_bad)
    check("comp", "평가-보상 연결: 확정 평가·동일 직원 (DB 트리거 + 재검사)", 0, one("""SELECT COUNT(*) FROM comp_change_details d JOIN performance_reviews r USING(review_id)
        WHERE r.status <> 'FINAL' OR r.employee_id <> d.employee_id"""))
    check("comp", "평가 연결 건수 CSV=DB", sum(1 for r in E("comp_change_details") if r["review_id"]),
          one("SELECT COUNT(*) FROM comp_change_details WHERE review_id IS NOT NULL"))
    check("comp", "평가↔PBB: 지급은 같은 직원의 평가에만", 0, one("""SELECT COUNT(*) FROM bonus_payments b JOIN performance_reviews r USING(review_id) WHERE r.employee_id <> b.employee_id"""))
    check("perf", "목표 가중치 합 100% (평가별)", [], [r[0] for r in q("SELECT review_id, SUM(weight_pct) s FROM performance_goals GROUP BY review_id HAVING ABS(s-100) > 0.01")])
    check("perf", "목표 1,182건 (기존 788 대체)", 1182, one("SELECT COUNT(*) FROM performance_goals"))
    check("perf", "평가 상세 394 / 평가자 389", (394, 389), (one("SELECT COUNT(*) FROM review_details"), one("SELECT COUNT(*) FROM review_participants")))
    check("perf", "특허 공동발명 근거 중복 없음(평가×특허 1건)", 0, one("SELECT COUNT(*) FROM (SELECT review_id, evidence_id FROM review_evidence_links GROUP BY 1,2 HAVING COUNT(*)>1)"))
    check("perf", "특허 근거 = 실제 발명자", 0, one("""SELECT COUNT(*) FROM review_evidence_links l JOIN performance_reviews r USING(review_id)
        WHERE l.evidence_type='PATENT' AND NOT EXISTS (SELECT 1 FROM patent_inventors i WHERE i.patent_id=l.evidence_id AND i.employee_id=r.employee_id)"""))
    def in_emp(tbl, dcol):
        return one(f"""SELECT COUNT(*) FROM {tbl} x JOIN employment_spells s USING(employee_id)
                       WHERE x.{dcol} < s.hire_date OR (s.exit_date IS NOT NULL AND x.{dcol} >= s.exit_date)""")
    check("perf", "포상 50건, 재직 중 발생", (50, 0), (one("SELECT COUNT(*) FROM awards"), in_emp("awards", "award_date")))
    check("perf", "징계 8건, 재직 중 발생", (8, 0), (one("SELECT COUNT(*) FROM disciplinary_cases"), in_emp("disciplinary_cases", "effective_date")))
    check("perf", "징계 상태: 확정 7 (취소 1 별도), 재심 1, 정정 1",
          {"CONFIRMED": 7, "CANCELLED": 1, "FILED": 1, "MODIFIED": 1, "OVERTURNED": 1},
          {**{r[0]: r[1] for r in q("SELECT stage, COUNT(*) FROM disciplinary_cases GROUP BY stage")},
           **{r[0]: r[1] for r in q("SELECT appeal_status, COUNT(*) FROM disciplinary_cases WHERE appeal_status<>'NONE' GROUP BY appeal_status")}})
    check("perf", "징계는 평가·보상 자동 연계 없음", 0, one("SELECT COUNT(*) FROM comp_change_details WHERE reason LIKE '%징계%'"))

    # ------------------------------------------------------------ recruiting
    offers = E("offers") + E("offer_additions")
    check("recruit", "오퍼 수락·입사 / 대기 / 거절 / 수락 후 포기",
          {"JOINED": sum(o["outcome"] == "ACCEPTED" for o in offers), "OFFERED": 6, "DECLINED": 15, "NO_SHOW": 3},
          {"JOINED": one("SELECT COUNT(*) FROM offers WHERE status='ACCEPTED' AND post_accept_status IS NOT 'NO_SHOW'"),
           "OFFERED": one("SELECT COUNT(*) FROM offers WHERE status='OFFERED'"), "DECLINED": one("SELECT COUNT(*) FROM offers WHERE status='DECLINED'"),
           "NO_SHOW": one("SELECT COUNT(*) FROM offers WHERE post_accept_status='NO_SHOW'")})
    check("recruit", "추가 후보자 18명 입사 기록 없음", 0, one("SELECT COUNT(*) FROM candidates WHERE candidate_id LIKE 'CA-V2-%' AND current_stage IN ('Joined','Accepted')"))
    check("recruit", "TO 충원 = 입사자 연결", one("SELECT COUNT(*) FROM requisitions WHERE status='Filled'"),
          one("SELECT COUNT(*) FROM requisitions r JOIN employment_spells s ON s.employee_id=r.filled_employee_id"))
    # funnel: baseline-only events vs enrichment/recruiting_funnel; combined vs review view
    def funnel(cands_filter):
        out = {}
        for r in q("SELECT e.requisition_id, e.stage, COUNT(DISTINCT e.candidate_id) n FROM candidate_stage_events e GROUP BY 1,2" if cands_filter is None else
                   "SELECT e.requisition_id, e.stage, COUNT(DISTINCT e.candidate_id) n FROM candidate_stage_events e WHERE e.candidate_id NOT LIKE 'CA-V2-%' GROUP BY 1,2"):
            out.setdefault(r[0], {})[r[1]] = r[2]
        return out
    key = {"applied_ever": "Applied", "screen_ever": "Screen", "interview_ever": "Interview", "offer_ever": "Offer", "accepted_ever": "Accepted", "joined_ever": "Joined"}
    for label, ref_rows, f in (("enrichment funnel(원본 이벤트)", E("recruiting_funnel"), "base"),
                               ("review view funnel(원본+추가)", R(V2 / "review_views" / "funnel_combined_view.csv"), None)):
        db = funnel(f)
        diff = [r["requisition_id"] for r in ref_rows if any(int(r[k]) != db.get(r["requisition_id"], {}).get(s, 0) for k, s in key.items())]
        check("recruit", f"퍼널 재계산 = {label}", [], diff)
    # time to fill vs review view (approved -> accepted, approved -> join)
    tl = R(V2 / "review_views" / "hiring_timeline_view.csv")
    db_tl = {r["requisition_id"]: r for r in q("""SELECT r.requisition_id, r.approved_date,
        (SELECT MIN(e.event_date) FROM candidate_stage_events e WHERE e.candidate_id=r.accepted_candidate_id AND e.stage='Accepted') acc,
        (SELECT s.hire_date FROM employment_spells s WHERE s.employee_id=r.filled_employee_id) j FROM requisitions r""")}
    dd = lambda a, b: (date.fromisoformat(b) - date.fromisoformat(a)).days if a and b else None  # noqa: E731
    check("recruit", "충원 소요일(승인→수락) = review view", [], [r["requisition_id"] for r in tl if r["time_to_fill_days"]
                                                       and dd(db_tl[r["requisition_id"]]["approved_date"], db_tl[r["requisition_id"]]["acc"]) != int(r["time_to_fill_days"])])
    check("recruit", "입사 소요일(승인→입사) = review view", [], [r["requisition_id"] for r in tl if r["time_to_start_days"]
                                                       and dd(db_tl[r["requisition_id"]]["approved_date"], db_tl[r["requisition_id"]]["j"]) != int(r["time_to_start_days"])])
    check("recruit", "병목 구간은 TO 승인 이후", 0, one("SELECT COUNT(*) FROM req_bottlenecks b JOIN requisitions r USING(requisition_id) WHERE b.start_date < r.approved_date"))
    # cost / refund
    costs = E("recruitment_costs")
    direct_csv = defaultdict(int)
    for c in costs:
        if c["status"] == "PAID":
            direct_csv[c["channel_id"]] += int(c["amount"])
    direct_db = {r[0]: r[1] for r in q("SELECT channel_id, SUM(amount) FROM recruit_costs WHERE cost_type IN ('DIRECT','SHARED') AND status='ACTIVE' GROUP BY 1")}
    check("recruit", "채널별 비용 CSV=DB", dict(direct_csv), direct_db)
    refunds = E("recruitment_refunds")
    check("recruit", "확정 환급 합계 (순비용 차감분)", sum(int(r["actual_refund_krw"]) for r in refunds),
          one("SELECT COALESCE(SUM(amount),0) FROM recruit_costs WHERE cost_type='REFUND' AND status='ACTIVE'"))
    check("recruit", "예상 환급은 순비용에 미반영", 0, one("""SELECT COUNT(*) FROM recruit_refund_cases f WHERE f.estimated_refund_krw>0 AND COALESCE(f.confirmed_refund_krw,0)=0
        AND EXISTS (SELECT 1 FROM recruit_costs x WHERE x.refund_case_id=f.refund_case_id)"""))
    fee = {c["cost_id"]: int(c["amount"]) for c in costs}
    est_bad = [r["refund_id"] for r in refunds if estimate(conn, r["contract_id"], r["hire_date"], r["exit_effective_date"], fee[r["cost_id"]])["estimated_refund_krw"]
               != int(r["estimated_refund_krw"]) and r["status"] != "OUTSIDE_GUARANTEE"]
    check("recruit", "예상 환급 재계산(달력 월·상한 미포함) = 원본", [], est_bad)
    fx = R(V2 / "enrichment" / "refund_test_fixtures.csv")
    from app.services.refunds import nominal_rate
    fx_bad = [f["fixture_id"] for f in fx if nominal_rate([{"from_month_inclusive": 0, "to_month_exclusive": 1, "refund_pct": 100},
                                                            {"from_month_inclusive": 1, "to_month_exclusive": 2, "refund_pct": 70},
                                                            {"from_month_inclusive": 2, "to_month_exclusive": 3, "refund_pct": 50}],
                                                           f["hire_date"], f["exit_date"], f["remedy"], 3) != float(f["nominal_rate_pct"])]
    check("recruit", "환급 픽스처 6건 명목 환급률 (운영 집계 제외)", [], fx_bad)
    check("recruit", "픽스처 미적재", 0, one("SELECT COUNT(*) FROM recruit_refund_cases WHERE refund_case_id LIKE 'FX-%'"))
    check("recruit", "계약 갱신이 과거 입사자 조건을 바꾸지 않음(비용=입사일 유효 계약)", 0, one("""SELECT COUNT(*) FROM recruit_costs k JOIN channel_contracts c USING(contract_id)
        WHERE k.cost_type='DIRECT' AND NOT (k.cost_date >= c.start_date AND (c.end_date IS NULL OR k.cost_date < c.end_date))"""))
    check("recruit", "채널 변경 제안 2건만 적용(NX0008, NX0046)", ["CA00014", "CA00136"],
          sorted(r[0] for r in q("SELECT candidate_id FROM candidates WHERE candidate_id IN ('CA00014','CA00136') AND channel='Agency'")))

    # ------------------------------------------------------------ exit
    ex = E("exit_interviews")
    check("exit", "퇴사면담 실시 38 / 거부 4 / 미실시 3", {"CONDUCTED": 38, "DECLINED": 4, "NOT_CONDUCTED": 3},
          {r[0]: r[1] for r in q("SELECT status, COUNT(*) FROM exit_interviews GROUP BY 1")})
    check("exit", "공식 퇴사 사유 = 원본(employment_spells)", [], [x["employee_id"] for x in ex if one(
        "SELECT exit_reason FROM employment_spells WHERE employee_id=?", x["employee_id"]) != x["official_reason"]])
    check("exit", "면담 진술은 실시 건에만", 0, one("SELECT COUNT(*) FROM exit_interviews WHERE status<>'CONDUCTED' AND stated_reason IS NOT NULL"))
    check("exit", "통보일 ≤ 최종근무일 < 퇴사일", 0, one("""SELECT COUNT(*) FROM employment_spells WHERE exit_date IS NOT NULL AND
        NOT (notice_date <= last_working_day AND last_working_day < exit_date)"""))

    # ------------------------------------------------------------ chronology + org renames + contacts
    check("org", "조직명 변경 5건(이전 버전 종료 + 새 버전)", 5, one("SELECT COUNT(*) FROM organization_versions WHERE data_source='SYNTHETIC_V2_RENAME_PROPOSAL'"))
    check("org", "조직 버전 겹침 없음", 0, one("""SELECT COUNT(*) FROM organization_versions a JOIN organization_versions b ON a.org_id=b.org_id AND a.org_version_id<b.org_version_id
        WHERE a.valid_from < COALESCE(b.valid_to,'9999') AND b.valid_from < COALESCE(a.valid_to,'9999')"""))
    check("privacy", "연락처는 가상(.invalid / TEST 토큰)", 0, one("""SELECT COUNT(*) FROM employee_profiles WHERE work_email NOT LIKE '%.invalid'
        OR personal_email NOT LIKE '%.invalid' OR mobile NOT LIKE 'TEST-%'"""))
    gp = {g["employee_id"]: g["gender"] for g in R(ROOT / "data_synthetic_v2" / "gender_profile.csv")}
    check("privacy", "가상 성별 = 오버레이(이름 기준, 225명 전원)", [], [e for e, g in gp.items()
          if one("SELECT gender FROM employee_profiles WHERE employee_id=?", e) != g] + ([] if len(gp) == 225 else ["count"]))
    check("privacy", "review_views 미적재", 0, one("SELECT COUNT(*) FROM seed_files WHERE file_name LIKE '%review_views%'"))

    # ------------------------------------------------------------ employee master review view (columns re-derived from DB)
    mv = {r["employee_id"]: r for r in R(V2 / "review_views" / "employee_master_view.csv")}
    db_master = {r["employee_id"]: dict(r) for r in q(f"""SELECT e.employee_id, e.display_name, e.name_en,
        (SELECT annual_base FROM compensation_history c WHERE c.employee_id=e.employee_id AND c.valid_from<=:d ORDER BY valid_from DESC LIMIT 1) base,
        (SELECT r.final_grade FROM performance_reviews r WHERE r.employee_id=e.employee_id AND r.status='FINAL' ORDER BY year DESC LIMIT 1) grade,
        (SELECT COUNT(*) FROM disciplinary_cases x WHERE x.employee_id=e.employee_id AND x.stage='CONFIRMED' AND x.appeal_status<>'FILED') disc,
        CASE WHEN EXISTS (SELECT 1 FROM requisitions r WHERE r.filled_employee_id=e.employee_id) THEN
          (SELECT COALESCE(SUM(amount),0) FROM recruit_costs k WHERE k.employee_id=e.employee_id AND k.cost_type='DIRECT') END direct,
        CASE WHEN EXISTS (SELECT 1 FROM requisitions r WHERE r.filled_employee_id=e.employee_id) THEN
          (SELECT COALESCE(SUM(amount),0) FROM recruit_costs k WHERE k.employee_id=e.employee_id AND k.cost_type='REFUND') END refund
        FROM employees e""".replace(":d", "?"), cut)}
    cols = {"display_name": "display_name", "english_name": "name_en", "base_salary": "base", "last_final_grade": "grade",
            "confirmed_discipline_count": "disc", "direct_cost_krw": "direct", "refund_krw": "refund"}
    mism = defaultdict(list)
    for eid, v in mv.items():
        for vc, dc in cols.items():
            a, b = str(v[vc] or ""), str(db_master[eid][dc] if db_master[eid][dc] is not None else "")
            if a != b:
                mism[vc].append(eid)
    notes = {"confirmed_discipline_count": "정의: 확정 징계 = CONFIRMED 중 재심 진행(FILED) 제외",
             "direct_cost_krw": "채용 기록 없는 창립 멤버는 공란(0 아님)", "refund_krw": "확정 환급만"}
    for vc in cols:
        check("view", f"employee_master_view.{vc} = DB", [], mism.get(vc, []), notes.get(vc, ""))

    res = {"profile": M.setting(conn, "seed_profile"), "cutoff": cut, "checked": len(items),
           "failed": sum(not x["pass"] for x in items), "expected_v2_deltas": sum(x["kind"] == "EXPECTED_V2_DELTA" for x in items), "items": items}
    if write:
        OUT.parent.mkdir(exist_ok=True)
        OUT.write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    return res


if __name__ == "__main__":
    import sys
    from app import db as dbm
    r = run(dbm.connect(sys.argv[1] if len(sys.argv) > 1 else None))
    for x in r["items"]:
        if not x["pass"]:
            print("FAIL", x["area"], x["check"], "expected", str(x["expected"])[:200], "actual", str(x["actual"])[:200])
    print({k: r[k] for k in ("profile", "checked", "failed", "expected_v2_deltas")})
