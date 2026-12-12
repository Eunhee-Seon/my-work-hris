"""Seed profile `synthetic_v2`: baseline seed + NEXORA_DATA_V2/enrichment + data_synthetic_v2 realism overlay.

Runs ONLY on a separate demo DB (default var/hris_synthetic_v2.db). Never on var/hris.db.
Source CSVs are read only. Every rule / mapping is documented in SYNTHETIC_V2_MAPPING.md.

Not loaded on purpose:
- NEXORA_DATA_V2/review_views/*        derived review copies (README: never load)
- enrichment/refund_test_fixtures      independent fixtures, used only by tests (aggregate_exclusion=YES)
- enrichment/recruiting_funnel         derived from stage events (re-computed and cross-checked instead)
- enrichment/validation_results        generator self-check (re-checked in verify/synthetic_v2.py)
- enrichment/education_details, career_details   placeholder institutions; superseded by the realism overlay (§4)
"""
from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

from .db import ROOT, now_utc, transaction
from .seed import _read, n

V2 = ROOT / "NEXORA_DATA_V2"
ENR = V2 / "enrichment"
OVL = ROOT / "data_synthetic_v2"
SYS_USER = "SYS-SYNTHETIC-V2"
PROFILE_DB = ROOT / "var" / "hris_synthetic_v2.db"

LOADED = ["attendance_reconciled", "awards", "candidate_additions", "candidate_event_additions", "channel_override_proposals",
          "comp_change_details", "contract_refund_bands", "discipline_records", "employee_profiles", "exit_interviews",
          "leave_additions", "offer_additions", "offers", "org_version_proposals", "performance_evidence", "recruiting_bottlenecks",
          "recruiting_participants", "recruitment_channels", "recruitment_costs", "recruitment_refunds", "requisition_details",
          "review_details", "reviewers", "role_specific_goals", "training_additions", "vendor_contracts"]
NOT_LOADED = {"refund_test_fixtures": "독립 테스트 픽스처 (운영 집계 제외, tests에서만 사용)",
              "recruiting_funnel": "단계 이벤트에서 파생 → 재계산 후 대조",
              "validation_results": "생성기 자체 검증 결과 → verify/synthetic_v2.py에서 재검증",
              "education_details": "가상 학교 placeholder → 현실화 오버레이(data_synthetic_v2/education_profile.csv)로 대체",
              "career_details": "가상 회사 placeholder → 현실화 오버레이(data_synthetic_v2/career_profile.csv)로 대체"}

CHANNEL_TYPE = {"Agency": "AGENCY", "Direct sourcing": "DIRECT", "Job board": "JOB_BOARD", "Referral": "REFERRAL", "University": "UNIVERSITY"}
FEE_BASIS = {"PERCENT_BASE": "PCT_OF_BASE", "FIXED_PER_HIRE": "FIXED_PER_HIRE", "ANNUAL_SUBSCRIPTION": "SUBSCRIPTION"}
DROP_REASON = {"COMPENSATION": "COMP", "COMPETING_OFFER": "OTHER_OFFER", "COUNTER_OFFER": "COUNTER_OFFER", "ROLE": "ROLE",
               "WORK_ENVIRONMENT": "ENVIRONMENT", "COMPANY": "COMPANY", "DECISION_DELAY": "PROCESS", "UNKNOWN": "UNKNOWN"}
COMP_TYPE = {"MERIT": "PERF_MERIT", "OFF_CYCLE": "ADHOC", "EQUITY": "EQUITY", "MARKET": "MARKET", "GENERAL": "GENERAL", "ROLE_CHANGE": "ROLE"}
COMP_REASON = {"PERF_MERIT": "정기 성과 인상", "ADHOC": "수시 연봉조정", "EQUITY": "내부 보상 형평성 조정", "MARKET": "시장 보상 조정",
               "GENERAL": "전사 공통 인상", "ROLE": "직무·직책 변경에 따른 조정"}
EXIT_REASON = {"BUSINESS": "BUSINESS", "WORK_ENVIRONMENT": "ENVIRONMENT", "CAREER": "GROWTH", "UNKNOWN": "UNKNOWN", "ROLE": "ROLE",
               "PERSONAL": "PERSONAL"}
EXIT_STATUS = {"COMPLETED": "CONDUCTED", "DECLINED": "DECLINED", "NOT_CONDUCTED": "NOT_CONDUCTED"}
LEAVE_STATUS = {"ON_LEAVE": "APPROVED", "SCHEDULED": "APPROVED", "RETURNED": "RETURNED"}
AWARD_TYPE_KO = {"TECHNICAL_CONTRIBUTION": "기술 기여상", "PROJECT_CONTRIBUTION": "프로젝트 기여상", "PROCESS_IMPROVEMENT": "업무 개선상",
                 "TEAM_COLLABORATION": "협업상"}
ACTION_KO = {"WRITTEN_WARNING": "서면 경고", "REPRIMAND": "견책"}
REFUND_STATUS = {"OUTSIDE_GUARANTEE": "OUTSIDE_GUARANTEE", "REVIEW_REQUIRED": "UNDER_REVIEW"}


def E(name):
    return _read(ENR / f"{name}.csv")


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def check_sources() -> dict:
    """V2 manifest hashes match, baseline copy == project seed (byte-identical). Raises on any problem."""
    man = json.loads((V2 / "manifest.json").read_text(encoding="utf-8"))
    probs = []
    for m in man:
        p = V2 / m["path"]
        if not p.exists() or _sha(p) != m["sha256"]:
            probs.append(f"hash {m['path']}")
        if m["path"].startswith("baseline/"):
            rel = m["path"][len("baseline/"):]
            if _sha(ROOT / rel) != m["sha256"]:
                probs.append(f"baseline differs from project seed: {rel}")
    if probs:
        raise RuntimeError("NEXORA_DATA_V2 source check failed: " + "; ".join(probs))
    return {"manifest_entries": len(man), "problems": 0}


def _weekdays(month: str) -> int:
    import calendar
    y, m = map(int, month.split("-"))
    return sum(1 for d in range(1, calendar.monthrange(y, m)[1] + 1) if calendar.weekday(y, m, d) < 5)


def _with_triggers_off(conn, names):
    """Bulk seed into FINAL reviews: the FINAL-lock triggers guard runtime edits, not the initial load. Re-created verbatim."""
    sqls = {r[0]: r[1] for r in conn.execute(
        f"SELECT name, sql FROM sqlite_master WHERE type='trigger' AND name IN ({','.join('?' * len(names))})", names)}
    for nm in sqls:
        conn.execute(f"DROP TRIGGER {nm}")
    return sqls


def load_synthetic_v2(conn) -> dict:
    if conn.execute("SELECT value FROM app_settings WHERE key='seed_profile'").fetchone()[0] == "synthetic_v2":
        return {"status": "already-loaded"}
    src = check_sources()
    ts = now_utc()
    counts: dict[str, int] = {}

    def ins(table, sql, rows):
        rows = list(rows)
        conn.executemany(sql, rows)
        counts[table] = counts.get(table, 0) + len(rows)

    emp = {r["employee_id"]: dict(r) for r in conn.execute(
        "SELECT e.employee_id, s.hire_date, s.exit_date, s.spell_id FROM employees e JOIN employment_spells s USING(employee_id)")}

    with transaction(conn):
        conn.execute("UPDATE app_settings SET value='synthetic_v2', source='SYNTHETIC_V2_LOADER' WHERE key='seed_profile'")
        conn.execute("INSERT INTO users VALUES (?,?,?,NULL,'!disabled-system-account',0,?)",
                     (SYS_USER, "system-synthetic-v2", "Synthetic V2 loader (system)", ts))
        files = [ENR / f"{x}.csv" for x in LOADED] + sorted(OVL.glob("*.csv"))
        conn.executemany("INSERT INTO seed_files VALUES (?,?,?,?)",
                         [(str(p.relative_to(ROOT)).replace("\\", "/"), _sha(p), len(_read(p)), ts) for p in files])

        # ---------------- people: names / profile / emergency contact tokens
        prof = E("employee_profiles")
        conn.executemany("UPDATE employees SET display_name=?, name_en=?, row_version=row_version+1 WHERE employee_id=?",
                         [(p["display_name"], p["english_name"], p["employee_id"]) for p in prof])
        ins("employee_profiles", "INSERT INTO employee_profiles(employee_id,english_name,birth_date,work_email,personal_email,mobile,data_source) VALUES (?,?,?,?,?,?,?)",
            [(p["employee_id"], p["english_name"], p["birth_date"], p["work_email"], p["personal_email"], p["mobile"], "SYNTHETIC_V2")
             for p in prof])
        conn.executemany("UPDATE employee_profiles SET gender=? WHERE employee_id=?",          # overlay: fictional, name-consistent
                         [(g["gender"], g["employee_id"]) for g in _read(OVL / "gender_profile.csv")])
        for p in prof:
            conn.execute("""UPDATE restricted_personal SET emergency_contact_name=?, emergency_contact_number=?, row_version=row_version+1
                            WHERE employee_id=?""", (p["emergency_contact_name"], p["emergency_contact_number"], p["employee_id"]))

        # ---------------- education / career realism overlay (keys = baseline rows; dates unchanged)
        ed_id = {(r["employee_id"], r["degree"], r["start_date"]): r["education_id"] for r in conn.execute("SELECT * FROM education")}
        ca_id = {(r["employee_id"], r["start_date"]): r["career_id"] for r in conn.execute("SELECT * FROM career_history")}
        eo, co = _read(OVL / "education_profile.csv"), _read(OVL / "career_profile.csv")
        ins("education_details", "INSERT INTO education_details VALUES (?,?,?,?,?,?,?,?,?)",
            [(ed_id[(r["employee_id"], r["degree"], r["start_date"])], r["school_name"], r["school_country"], r["department"], r["major"],
              n(r["specialization"]), n(r["lab_name"]), n(r["advisor_name"]), r["data_source"]) for r in eo])
        conn.executemany("UPDATE education SET lab_name=? WHERE education_id=?",
                         [(n(r["lab_name"]), ed_id[(r["employee_id"], r["degree"], r["start_date"])]) for r in eo])
        ins("career_details", "INSERT INTO career_details VALUES (?,?,?,?,?,?,?,?,?,?)",
            [(ca_id[(r["employee_id"], r["start_date"])], r["company_name"], r["company_type"], r["company_country"], r["org_name"],
              r["job_title"], n(r["rank_title"]), r["responsibility"], r["relevance"], r["data_source"]) for r in co])

        # ---------------- org renames (end the old version at the effective date, add the new one)
        for k, r in enumerate([x for x in E("org_version_proposals") if x["change_type"] == "RENAME"], 1):
            cur = conn.execute("SELECT * FROM organization_versions WHERE org_id=? AND valid_to IS NULL", (r["org_id"],)).fetchone()
            conn.execute("UPDATE organization_versions SET valid_to=? WHERE org_version_id=?", (r["valid_from"], cur["org_version_id"]))
            ins("organization_versions", "INSERT INTO organization_versions VALUES (?,?,?,?,?,NULL,'SYNTHETIC_V2_RENAME_PROPOSAL')",
                [(f"OV-V2-{k:02}", r["org_id"], r["org_name"], cur["parent_org_id"], r["valid_from"])])

        # ---------------- leave (+13), attendance (replacement), goals (replacement), training (+)
        ins("leave_records", """INSERT INTO leave_records(leave_id,employee_id,leave_type,policy_id,start_date,planned_return_date,actual_return_date,status,data_source)
            VALUES (?,?,?,?,?,?,?,?,'SYNTHETIC_V2')""",
            [(r["leave_id"], r["employee_id"], r["leave_type"], f"LP-{r['leave_type']}-V1", r["start_date"], r["planned_return_date"],
              n(r["actual_return_date"]), LEAVE_STATUS[r["status"]]) for r in E("leave_additions")])
        conn.execute("DELETE FROM attendance_monthly")
        ins("attendance_monthly", "INSERT INTO attendance_monthly VALUES (?,?,?,?,?,?,?,?)",
            [(r["employee_id"], r["month"], int(r["scheduled_weekdays"]), int(r["worked_days"]), int(r["leave_days"]),
              float(r["overtime_hours"]), int(int(r["scheduled_weekdays"]) < _weekdays(r["month"])), r["source"]) for r in E("attendance_reconciled")])
        conn.execute("DELETE FROM performance_goals")
        ins("performance_goals", "INSERT INTO performance_goals VALUES (?,?,?,?,?,?,?)",
            [(r["goal_id"], r["review_id"], r["goal_name"], r["unit"], float(r["target"]), float(r["actual"]) if r["actual"] else None,
              float(r["weight_pct"])) for r in E("role_specific_goals")])
        ins("training_history", "INSERT INTO training_history VALUES (?,?,?,?,?,?,?)",
            [(r["training_id"], r["employee_id"], r["course"], r["completed_date"], float(r["hours"]), r["status"], r["source"])
             for r in E("training_additions")])

        # ---------------- reviews: details, evaluator, evidence (FINAL locks re-created after the bulk load)
        locks = _with_triggers_off(conn, ["trg_review_participants_ins", "trg_evidence_links_ins"])
        try:
            orgname = lambda o, d: (conn.execute(  # noqa: E731
                "SELECT org_name FROM organization_versions WHERE org_id=? AND valid_from<=? ORDER BY valid_from DESC LIMIT 1", (o, d)).fetchone() or [o])[0]
            jt = lambda e, d: (conn.execute(  # noqa: E731
                """SELECT job_title FROM assignments WHERE employee_id=? AND assignment_type='PRIMARY' AND valid_from<=?
                   ORDER BY valid_from DESC LIMIT 1""", (e, d)).fetchone() or [None])[0]
            ins("review_details", """INSERT INTO review_details(review_id,review_type,period_start,period_end,org_id_at_review,org_name_at_review,
                job_title_at_review,comments,strengths,development,doc_link,updated_by,updated_at) VALUES (?, 'ANNUAL',?,?,?,?,?,?,?,?,?,?,?)""",
                [(r["review_id"], r["period_start"], r["period_end"], r["org_id_at_review"], orgname(r["org_id_at_review"], r["period_end"]),
                  jt(r["employee_id"], r["period_end"]), r["review_comment"], r["strengths"], r["development"], None, SYS_USER, ts)
                 for r in E("review_details")])
            ins("review_participants", "INSERT INTO review_participants VALUES (?,?, 'EVALUATOR', ?, ?)",
                [(r["review_id"], r["reviewer_employee_id"], SYS_USER, r["participation_date"] + "T00:00:00+00:00") for r in E("reviewers")])
            ev = E("performance_evidence")
            for r in ev:
                if r["evidence_type"] == "WORK_ACHIEVEMENT":
                    conn.execute("""INSERT INTO achievements(achievement_id,type,title,occurred_date,status,description,link,note,created_by,created_at)
                                    VALUES (?, 'BUSINESS', ?, ?, 'COMPLETED', ?, ?, 'SYNTHETIC_V2', ?, ?)""",
                                 (r["evidence_id"], r["title"], r["event_date"], r["description"], r["document_ref"], SYS_USER, ts))
                    conn.execute("INSERT INTO achievement_members VALUES (?,?, 'OWNER', 1)", (r["evidence_id"], r["employee_id"]))
                    counts["achievements"] = counts.get("achievements", 0) + 1
            ins("review_evidence_links", "INSERT INTO review_evidence_links VALUES (?,?,?,?,?,?)",
                [(r["review_id"], {"WORK_ACHIEVEMENT": "ACHIEVEMENT", "PATENT": "PATENT", "PUBLICATION": "PUBLICATION"}[r["evidence_type"]],
                  r["evidence_id"] if r["evidence_type"] == "WORK_ACHIEVEMENT" else r["reference_id"], r["title"], SYS_USER, ts) for r in ev])
        finally:
            for sql in locks.values():
                conn.execute(sql)

        # ---------------- compensation reasons (amounts already in compensation_history; never re-written)
        ins("comp_change_details", """INSERT INTO comp_change_details(comp_id,employee_id,change_types,reason,reason_amounts,review_id,round_id,request_id,
            requested_by,approved_by,doc_link,created_at) VALUES (?,?,?,?,NULL,?,NULL,NULL,?,?,NULL,?)""",
            [(r["comp_id"], r["employee_id"], json.dumps([COMP_TYPE[r["change_type"]]]),
              f"{COMP_REASON[COMP_TYPE[r['change_type']]]} (가상 사유)", n(r["review_id"]), SYS_USER, SYS_USER, ts)
             for r in E("comp_change_details")])

        # ---------------- awards / discipline (discipline never touches reviews or pay)
        ins("awards", """INSERT INTO awards(award_id,employee_id,award_date,award_type,reason,related,currency,amount,benefit,approved_by,doc_link,status,created_by,created_at)
            VALUES (?,?,?,?,?,NULL,?,?,?,NULL,?, 'ACTIVE', ?, ?)""",
            [(r["award_id"], r["employee_id"], r["award_date"], AWARD_TYPE_KO.get(r["award_type"], r["award_type"]), r["reason"],
              r["currency"] if int(r["amount"]) else None, int(r["amount"]) or None, None if int(r["amount"]) else "비금전 포상(상장)",
              r["document_ref"], SYS_USER, ts) for r in E("awards")])
        for r in E("discipline_records"):
            base = {"stage": "CONFIRMED", "appeal_status": "NONE"}
            conn.execute("""INSERT INTO disciplinary_cases(case_id,employee_id,stage,action_type,opened_date,decision_date,effective_date,reason,rule_basis,
                            decided_by,appeal_status,doc_link,created_by,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                         (r["discipline_id"], r["employee_id"], "CONFIRMED", ACTION_KO[r["action_type"]], r["decision_date"], r["decision_date"],
                          r["effective_date"], r["reason"], r["policy_reference"], "HR (가상)", "NONE", r["document_ref"], SYS_USER, ts))
            counts["disciplinary_cases"] = counts.get("disciplinary_cases", 0) + 1
            after = {"UNDER_APPEAL": {"appeal_status": "FILED", "appeal_result": None},
                     "REVOKED": {"stage": "CANCELLED", "appeal_status": "OVERTURNED", "appeal_result": "재심 결과 취소 (가상)"},
                     "CORRECTED": {"appeal_status": "MODIFIED", "appeal_result": "재심 결과 정정 (가상)"}}.get(r["status"])
            if after:
                conn.execute("INSERT INTO disciplinary_revisions VALUES (?,1,?,?,?,?,?)",
                             (r["discipline_id"], json.dumps(base, ensure_ascii=False), json.dumps(after, ensure_ascii=False),
                              f"V2 상태 {r['status']} ({r['status_changed_date'] or r['decision_date']})", SYS_USER, ts))
                sets = ", ".join(f"{k}=?" for k in after)
                conn.execute(f"UPDATE disciplinary_cases SET {sets}, revision_no=1 WHERE case_id=?", (*after.values(), r["discipline_id"]))

        # ---------------- exit details + interviews (official reason stays in employment_spells)
        for r in E("exit_interviews"):
            sp = emp[r["employee_id"]]
            conn.execute("UPDATE employment_spells SET notice_date=?, last_working_day=?, row_version=row_version+1 WHERE spell_id=?",
                         (n(r["notice_date"]), n(r["last_working_day"]), sp["spell_id"]))
            st = EXIT_STATUS[r["interview_status"]]
            ra = {"YES": 1, "NO": 0}.get(r["retention_attempt"])
            conn.execute("""INSERT INTO exit_interviews(spell_id,employee_id,status,interview_date,interviewer_id,primary_reason,secondary_reasons,stated_reason,
                            detail_notes,improvement_feedback,hr_review_note,retention_attempted,retention_offer,retention_result,regrettable,regrettable_basis,
                            rehire_eligible,rehire_basis,updated_by,updated_at) VALUES (?,?,?,?,NULL,?,'[]',?,NULL,NULL,?,?,NULL,?,NULL,NULL,NULL,NULL,?,?)""",
                         (sp["spell_id"], r["employee_id"], st, n(r["interview_date"]), EXIT_REASON[r["primary_reason"]] if st == "CONDUCTED" else None,
                          n(r["employee_statement"]) if st == "CONDUCTED" else None, n(r["hr_note"]), ra,
                          n(r["retention_result"]) if ra == 1 else None, SYS_USER, ts))
            counts["exit_interviews"] = counts.get("exit_interviews", 0) + 1

        # ---------------- recruiting: vendor channels + contract versions + bands
        chans = E("recruitment_channels")
        ins("recruit_channels", "INSERT INTO recruit_channels(channel_id,name,channel_type,active,note) VALUES (?,?,?,1,'SYNTHETIC_V2 업체·채널')",
            [(c["channel_id"], c["channel_name"], CHANNEL_TYPE[c["channel_type"]]) for c in chans])
        conn.execute("UPDATE recruit_channels SET note='채널 유형(업체 미상 기록용). V2 세부 업체는 별도 행' WHERE channel_id IN ('CH-AGENCY','CH-DIRECT','CH-BOARD','CH-REFERRAL','CH-UNIV')")
        vname = {c["channel_id"]: c["channel_name"] for c in chans}
        ins("channel_contracts", """INSERT INTO channel_contracts(contract_id,channel_id,vendor,fee_basis,fee_value,currency,start_date,end_date,guarantee_days,
            doc_link,note,created_by,created_at,guarantee_months,remedy,notice_days,eligibility) VALUES (?,?,?,?,?,?,?,?,NULL,?,?,?,?,?,?,?,?)""",
            [(k["contract_id"], k["channel_id"], vname[k["channel_id"]], FEE_BASIS[k["fee_type"]],
              float(k["fee_rate_pct"]) if k["fee_type"] == "PERCENT_BASE" else float(k["fixed_fee_krw"]),
              k["currency"], k["valid_from"], k["valid_to"], k["contract_document_ref"], "가상 계약 (외부 링크 없음)", SYS_USER, ts,
              int(k["guarantee_months"]), k["remedy"], int(k["notice_days"]) if k["notice_days"] else None, k["eligibility"])
             for k in E("vendor_contracts")])
        ins("contract_refund_bands", "INSERT INTO contract_refund_bands VALUES (?,?,?,?)",
            [(b["contract_id"], int(b["from_month_inclusive"]), int(b["to_month_exclusive"]), float(b["refund_pct"])) for b in E("contract_refund_bands")])

        # requisition facts, bottlenecks, panel
        ins("requisition_details", "INSERT INTO requisition_details VALUES (?,?,?,?,?,?,?,?,'SYNTHETIC_V2')",
            [(r["requisition_id"], r["purpose"], n(r["replaced_employee_id"]), n(r["hiring_manager_id"]), n(r["requested_date"]),
              n(r["recruiting_started_date"]), n(r["actual_start_date"]), n(r["ats_reference"])) for r in E("requisition_details")])
        ins("req_bottlenecks", "INSERT INTO req_bottlenecks VALUES (?,?,?,?,?,?,?,'SYNTHETIC_V2')",
            [(r["bottleneck_id"], r["requisition_id"], r["category"], r["start_date"], n(r["end_date"]), n(r["owner_employee_id"]), r["note"])
             for r in E("recruiting_bottlenecks")])
        ins("req_participants", "INSERT INTO req_participants(group_id,employee_id,role,added_by,added_at,stage) VALUES (?,?, 'DEFAULT', ?, ?, ?)",
            [(r["requisition_id"], r["employee_id"], SYS_USER, r["participation_date"] + "T00:00:00+00:00", r["stage"])
             for r in E("recruiting_participants") if r["role"] == "INTERVIEWER"])

        # candidates: V2 drops (separate IDs, never hired) + channel overrides (V2 only, explicit)
        ins("candidates", "INSERT INTO candidates(candidate_id,requisition_id,channel,application_date,current_stage) VALUES (?,?,?,?,?)",
            [(r["candidate_id"], r["requisition_id"], r["channel"], r["application_date"], r["current_stage"]) for r in E("candidate_additions")])
        ins("candidate_stage_events", "INSERT INTO candidate_stage_events VALUES (?,?,?,?,?)",
            [(f"CE-V2-{k:04}", r["candidate_id"], r["requisition_id"], r["stage"], r["event_date"]) for k, r in enumerate(E("candidate_event_additions"), 1)])
        for o in E("channel_override_proposals"):
            conn.execute("UPDATE candidates SET channel=? WHERE candidate_id=? AND channel=?", (o["proposed_channel"], o["candidate_id"], o["baseline_channel"]))
        offers = E("offers") + E("offer_additions")
        ch_of = {o["candidate_id"]: o["channel_id"] for o in offers}
        ch_of.update({c["candidate_id"]: c["channel_id"] for c in E("recruitment_costs") if c["candidate_id"]})
        by_label = {c["channel_type"]: c["channel_id"] for c in chans if c["channel_type"] != "Agency"}
        for c in conn.execute("SELECT candidate_id, channel FROM candidates").fetchall():
            cid = ch_of.get(c["candidate_id"]) or by_label.get(c["channel"])
            if cid:
                conn.execute("UPDATE candidates SET channel_id=? WHERE candidate_id=?", (cid, c["candidate_id"]))

        # offers: accepted / pending / declined / accepted-then-no-show (kept apart)
        ev = {}
        for r in conn.execute("SELECT candidate_id, stage, MIN(event_date) d FROM candidate_stage_events GROUP BY candidate_id, stage"):
            ev[(r["candidate_id"], r["stage"])] = r["d"]
        rows = []
        for o in sorted(offers, key=lambda x: (x["offer_date"], x["offer_id"])):
            st = {"ACCEPTED": "ACCEPTED", "PENDING": "OFFERED", "DECLINED": "DECLINED", "WITHDREW_AFTER_ACCEPTANCE": "ACCEPTED"}[o["outcome"]]
            post = post_d = ns = None
            if o["outcome"] == "ACCEPTED" and ev.get((o["candidate_id"], "Joined")):
                post, post_d = "JOINED", ev[(o["candidate_id"], "Joined")]
            if o["outcome"] == "WITHDREW_AFTER_ACCEPTANCE":
                post, post_d, ns = "NO_SHOW", ev.get((o["candidate_id"], "Withdrawn")) or o["outcome_date"], DROP_REASON[o["drop_reason"]]
            rows.append((o["offer_id"], o["requisition_id"], o["candidate_id"], o["offer_date"], o["currency"], int(o["proposed_base"]),
                         int(o["target_pbb"]) if o["target_pbb"] else None, int(o["stock_options"]) if o["stock_options"] else None,
                         st, None if st == "OFFERED" else (ev.get((o["candidate_id"], "Accepted")) if st == "ACCEPTED" else None) or o["outcome_date"],
                         DROP_REASON[o["drop_reason"]] if st == "DECLINED" else None, "SYNTHETIC_V2", SYS_USER, ts, post, post_d, ns, o["offer_id"]))
        ins("offers", """INSERT INTO offers(offer_id,requisition_id,candidate_id,offered_date,currency,annual_base,annual_pbb_target,stock_shares,status,
            response_date,decline_reason,note,created_by,created_at,post_accept_status,post_accept_date,no_show_reason,external_ref)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", rows)

        # costs: paid direct fees + shared subscriptions (NO_DIRECT_FEE rows carry no money -> no cost row, kept in mapping doc)
        ins("recruit_costs", """INSERT INTO recruit_costs(cost_id,cost_date,cost_type,channel_id,requisition_id,contract_id,amount,currency,description,
            created_by,created_at,candidate_id,employee_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            [(c["cost_id"], c["incurred_date"], c["cost_type"], c["channel_id"], n(c["requisition_id"]), n(c["contract_id"]), int(c["amount"]),
              c["currency"], ("입사 수수료" if c["cost_type"] == "DIRECT" else "연간 구독료") + (f" ({c['contract_id']})" if c["contract_id"] else ""),
              SYS_USER, ts, n(c["candidate_id"]), n(c["employee_id"]))
             for c in E("recruitment_costs") if c["status"] == "PAID" and int(c["amount"]) > 0])

        # early-exit refund cases: estimate (review only) vs confirmed (only confirmed reduces net cost)
        from .services.refunds import estimate
        fee = {c["cost_id"]: int(c["amount"]) for c in E("recruitment_costs")}
        for r in E("recruitment_refunds"):
            est = estimate(conn, r["contract_id"], r["hire_date"], r["exit_effective_date"], fee[r["cost_id"]])
            actual = int(r["actual_refund_krw"])
            if r["status"] == "REFUNDED":
                st = "REFUNDED" if actual >= fee[r["cost_id"]] else "PARTIAL_REFUNDED"
            else:
                st = REFUND_STATUS[r["status"]]
            conn.execute("""INSERT INTO recruit_refund_cases(refund_case_id,employee_id,cost_id,contract_id,hire_date,exit_date,guarantee_end_exclusive,
                            notice_deadline,remedy,nominal_rate_pct,estimated_refund_krw,status,confirmed_refund_krw,confirmed_by,confirmed_at,note,data_source)
                            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'SYNTHETIC_V2')""",
                         (r["refund_id"], r["employee_id"], r["cost_id"], r["contract_id"], r["hire_date"], r["exit_effective_date"],
                          r["guarantee_end_exclusive"], n(r["notice_deadline"]), r["remedy"], est["nominal_rate_pct"], int(r["estimated_refund_krw"]),
                          st, actual or None, SYS_USER if actual else None, ts if actual else None,
                          "검토 필요: 계약 적격성·통지 기한 확인" if r["review_required"] == "YES" and not actual else None))
            counts["recruit_refund_cases"] = counts.get("recruit_refund_cases", 0) + 1
            if actual:
                cost = conn.execute("SELECT * FROM recruit_costs WHERE cost_id=?", (r["cost_id"],)).fetchone()
                conn.execute("""INSERT INTO recruit_costs(cost_id,cost_date,cost_type,channel_id,requisition_id,contract_id,amount,currency,description,
                                created_by,created_at,candidate_id,employee_id,refund_case_id) VALUES (?,?, 'REFUND', ?,?,?,?, 'KRW', ?,?,?,?,?,?)""",
                             (f"REF-{r['refund_id']}", r["notice_deadline"] or r["exit_effective_date"], cost["channel_id"], cost["requisition_id"],
                              r["contract_id"], actual, f"조기퇴사 환급 확정 ({r['refund_id']})", SYS_USER, ts, cost["candidate_id"], r["employee_id"],
                              r["refund_id"]))
                counts["recruit_costs"] += 1
    with transaction(conn):
        # Action Center follow-ups for open refund reviews (closed automatically when HR confirms the outcome)
        owner = conn.execute("SELECT user_id FROM users WHERE login='recruiter'").fetchone()
        for f in conn.execute("""SELECT f.*, e.display_name FROM recruit_refund_cases f JOIN employees e USING(employee_id)
                                 WHERE f.status IN ('UNDER_REVIEW','REPLACEMENT_PENDING')""").fetchall():
            conn.execute("INSERT INTO hr_actions VALUES (?,?,?,?,?,?,'OPEN',?,?)",
                         (f"ACT-RF-{f['employee_id']}", f"조기퇴사 환급 확정 검토 — {f['display_name']} ({f['contract_id']})", "RECRUIT_REFUND", "synthetic_v2",
                          owner and owner[0], f["notice_deadline"], f["refund_case_id"], ts))
            counts["hr_actions"] = counts.get("hr_actions", 0) + 1
    return {"status": "loaded", "sources": src, "rows": counts, "not_loaded": NOT_LOADED}
