"""Load the immutable CSV seed (data/ + data_extension/) into the DB.

Idempotent: the manifest of file hashes is stored in seed_files. Re-running on an already seeded DB with
identical files is a no-op; different files raise (rebuild with --reset instead of mutating silently).
CSV files are read only, never written.
"""
from __future__ import annotations

import csv
import hashlib
import sqlite3
from pathlib import Path

from .db import ROOT, now_utc, transaction

DATA = ROOT / "data"
EXT = ROOT / "data_extension"

# Explicit, user-confirmed policy decisions (2026-12-12). Stored as settings so screens can show them.
DECISIONS = [
    ("historical_position_display", "BLANK", "직책 이력이 없는 기간은 공란 표시(추정 금지). 직책 SSOT=org_leadership"),
    ("pbb_eligibility_rule", "EMPLOYED_ON_JAN1_NEXT_YEAR", "성과연도 다음 해 1월 1일 재직자에게 전년 성과급 산정"),
    ("employment_cert_allow_on_leave", "1", "휴직자 재직증명서 발급 허용"),
    ("employment_cert_basis_date", "ISSUE_DATE_ONLY", "재직증명서 기준일 = 발급일. 과거 기준일 발급 불가"),
    ("attendance_scope", "READ_ONLY_SEED", "근태 관리는 범위 외(보상 연계 시 재검토). 시드는 조회만, 휴직 불일치는 WARN"),
    ("local_auth", "SESSION_COOKIE_SCRYPT", "로컬 데모: 역할별 데모 사용자, scrypt 해시, 서버 세션"),
]


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _read(path: Path) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def n(v):
    """Empty CSV cell -> NULL."""
    return None if v is None or v == "" else v


def i(v):
    return None if v in (None, "") else int(v)


def f(v):
    return None if v in (None, "") else float(v)


def manifest() -> dict[str, tuple[str, int, Path]]:
    out = {}
    for folder in (DATA, EXT):
        for p in sorted(folder.glob("*.csv")):
            out[f"{folder.name}/{p.name}"] = (_sha(p), len(_read(p)), p)
    return out


def seed(conn: sqlite3.Connection) -> str:
    files = manifest()
    # baseline files only (a synthetic_v2 demo DB also records its V2 source files here)
    existing = {r["file_name"]: r["sha256"] for r in conn.execute("SELECT file_name, sha256 FROM seed_files")
                if r["file_name"].startswith(("data/", "data_extension/"))}
    if existing:
        if existing == {k: v[0] for k, v in files.items()}:
            return "already-seeded"
        raise RuntimeError("seed files differ from the loaded manifest; rebuild the DB with --reset")

    D = lambda name: _read(DATA / f"{name}.csv")  # noqa: E731
    X = lambda name: _read(EXT / f"{name}.csv")  # noqa: E731

    emp = D("employees")
    terms = {t["employee_id"]: t for t in D("terminations")}
    orgs = D("organizations")

    with transaction(conn):
        ins = conn.executemany
        ts = now_utc()
        ins("INSERT INTO seed_files VALUES (?,?,?,?)", [(k, v[0], v[1], ts) for k, v in files.items()])
        ins("INSERT INTO app_settings(key,value,description,source) VALUES (?,?,?, 'SEED_ASSUMPTION')",
            [(r["key"], r["value"], r["description"]) for r in D("assumptions")])
        ins("INSERT INTO app_settings(key,value,description,source) VALUES (?,?,?, 'USER_DECISION_2026-12-12')",
            DECISIONS)

        # organization
        ins("INSERT INTO organizations VALUES (?,?,?,?,?,?)",
            [(o["org_id"], o["group_code"], o["function"], o["org_type"], o["valid_from"], n(o["valid_to"])) for o in orgs])
        ins("INSERT INTO organization_versions VALUES (?,?,?,?,?,?, 'SEED_INITIAL_VERSION')",
            [(h["org_version_id"], h["org_id"], h["org_name"], n(h["parent_org_id"]), h["valid_from"], n(h["valid_to"]))
             for h in X("organization_history")])

        # people
        ins("INSERT INTO employees(employee_id,display_name,nationality,employment_type,data_source) VALUES (?,?,?,?, 'SYNTHETIC')",
            [(e["employee_id"], e["display_name"], e["nationality"], e["employment_type"]) for e in emp])
        spells = []
        for e in emp:
            t = terms.get(e["employee_id"])
            if bool(t) != bool(e["exit_date"]) or (t and t["exit_date"] != e["exit_date"]):
                raise RuntimeError(f"terminations/employees disagree for {e['employee_id']}")
            spells.append((f"SP-{e['employee_id']}-1", e["employee_id"], e["hire_date"], n(e["exit_date"]),
                           t["exit_type"] if t else None, t["exit_reason"] if t else None))
        ins("INSERT INTO employment_spells(spell_id,employee_id,hire_date,exit_date,exit_type,exit_reason) VALUES (?,?,?,?,?,?)", spells)
        cols = ["employee_id", "display_name", "hire_date", "exit_date", "employment_status", "work_country", "office",
                "nationality", "employment_type", "current_org_id", "job_title", "position", "highest_degree",
                "education_months", "prior_experience_months", "total_experience_months", "as_of_date"]
        ins(f"INSERT INTO seed_employee_snapshot VALUES ({','.join('?' * len(cols))})",
            [tuple(n(e[c]) for c in cols) for e in emp])
        # Work country is static in the seed: one interval per spell, flagged as an assumption.
        ins("INSERT INTO work_location_history VALUES (?,?,?,?,?,?, 'SEED_STATIC_ASSUMPTION')",
            [(f"WL-{e['employee_id']}-1", e["employee_id"], e["work_country"], e["office"], e["hire_date"], n(e["exit_date"]))
             for e in emp])
        ins("INSERT INTO assignments(assignment_id,employee_id,org_id,assignment_type,job_title,valid_from,valid_to,allocation_pct,change_reason) VALUES (?,?,?,?,?,?,?,?,?)",
            [(a["assignment_id"], a["employee_id"], a["org_id"], a["assignment_type"], a["job_title"], a["valid_from"],
              n(a["valid_to"]), int(a["allocation_pct"]), a["change_reason"]) for a in D("assignments")])
        ins("INSERT INTO org_leadership VALUES (?,?,?,?,?,?)",
            [(f"OL{k:03}", r["org_id"], r["employee_id"], r["role"], r["valid_from"], n(r["valid_to"]))
             for k, r in enumerate(D("org_leadership"), 1)])
        ins("INSERT INTO transfer_events VALUES (?,?,?,?,?,?)",
            [(r["event_id"], r["employee_id"], r["effective_date"], r["event_type"], r["from_org_id"], r["to_org_id"])
             for r in D("transfer_events")])
        ins("INSERT INTO education VALUES (?,?,?,?,?,?,?,?,?)",
            [(f"ED{k:04}", r["employee_id"], r["degree"], r["school_code"], r["major"], n(r["lab_name"]),
              r["start_date"], r["end_date"], int(r["study_months"])) for k, r in enumerate(D("education"), 1)])
        ins("INSERT INTO career_history VALUES (?,?,?,?,?,?)",
            [(f"CR{k:04}", r["employee_id"], r["company_code"], r["job_family"], r["start_date"], r["end_date"])
             for k, r in enumerate(D("career_history"), 1)])
        ins("INSERT INTO restricted_personal(employee_id,emergency_contact_name,emergency_contact_number,emergency_relationship,family_status,dependent_children,veteran_status,disability_status,visa_type,visa_expiry,privacy_class) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            [(r["employee_id"], n(r["emergency_contact_name"]), n(r["emergency_contact_number"]), n(r["emergency_relationship"]),
              n(r["family_status"]), i(r["dependent_children"]), n(r["veteran_status"]), n(r["disability_status"]),
              None if r["visa_type"].strip().upper() in ("", "N/A") else r["visa_type"], n(r["visa_expiry"]),
              r["privacy_class"]) for r in D("restricted_personal")])

        # leave: policy versions exist, parameters intentionally NULL until HR enters the real rule set
        types = {"Parental": ("PARENTAL", "육아휴직", "Parental leave", 0),
                 "Medical - synthetic": ("MEDICAL", "질병휴직", "Medical leave", 1),
                 "Personal": ("PERSONAL", "개인휴직", "Personal leave", 0)}
        ins("INSERT INTO leave_types VALUES (?,?,?,?)", list(types.values()))
        ins("INSERT INTO leave_policies(policy_id,leave_type,version_label,effective_from,include_in_hc,note,data_source) VALUES (?,?,?,?,1,?, 'SEED_PLACEHOLDER')",
            [(f"LP-{code}-V1", code, "seed-v1", "2022-01-01",
              "정책 파라미터 미입력. 제도 변경 시 effective_from을 새로 둔 버전 추가. 법령 적합성 주장 없음")
             for code, *_ in types.values()])
        ins("INSERT INTO leave_records(leave_id,employee_id,leave_type,policy_id,start_date,planned_return_date,actual_return_date,status,data_source) VALUES (?,?,?,?,?,?,?,?, 'SYNTHETIC')",
            [(r["leave_id"], r["employee_id"], types[r["leave_type"]][0], f"LP-{types[r['leave_type']][0]}-V1",
              r["start_date"], r["return_date"], r["return_date"] if r["status"] == "Returned" else None,
              {"Returned": "RETURNED"}.get(r["status"], "APPROVED")) for r in D("leave_history")])

        # compensation (original currency is the source; KRW comes from fx_rates)
        comp = D("compensation_history")
        settings = {r["key"]: r["value"] for r in D("assumptions")}
        ins("INSERT INTO fx_rates VALUES (?,?,?,?,?)",
            [("KRW", "2000-01-01", None, 1.0, "IDENTITY"),
             ("USD", "2000-01-01", None, float(settings["fx_usd_krw"]), "SEED_ASSUMPTION_FIXED_FICTIONAL")])
        for r in comp:
            if int(r["fx_to_krw"]) != (1 if r["currency"] == "KRW" else int(settings["fx_usd_krw"])):
                raise RuntimeError(f"unexpected fx on {r['comp_id']}")
        ins("INSERT INTO compensation_history(comp_id,employee_id,valid_from,valid_to,currency,annual_base,annual_pbb_target) VALUES (?,?,?,?,?,?,?)",
            [(r["comp_id"], r["employee_id"], r["valid_from"], n(r["valid_to"]), r["currency"], int(r["annual_base"]),
              int(r["annual_pbb_target"])) for r in comp])
        ins("INSERT INTO stock_grants VALUES (?,?,?,?,?,?,?,?,?,?)",
            [(r["grant_id"], r["employee_id"], r["grant_date"], int(r["shares_granted"]), float(r["exercise_price_usd"]),
              int(r["cliff_months"]), int(r["vesting_months"]),
              {"Active": "ACTIVE", "Terminated - demo": "TERMINATED"}[r["grant_status"]],
              int(r["vested_shares_at_cutoff"]), r["as_of_date"]) for r in D("stock_grants")])

        # recruiting (requisition <-> accepted candidate FK is deferred inside this transaction)
        ins("INSERT INTO requisitions(requisition_id,plan_id,org_id,job_title,work_country,approved_date,target_start_date,status,priority,filled_employee_id,accepted_candidate_id,expected_start_date,annual_base_budget_krw) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [(r["requisition_id"], r["plan_id"], r["org_id"], r["job_title"], r["work_country"], r["approved_date"],
              r["target_start_date"], r["status"], r["priority"], n(r["filled_employee_id"]), n(r["accepted_candidate_id"]),
              n(r["expected_start_date"]), int(r["annual_base_budget_krw"])) for r in D("requisitions")])
        ins("INSERT INTO candidates(candidate_id,requisition_id,channel,application_date,current_stage) VALUES (?,?,?,?,?)",
            [(r["candidate_id"], r["requisition_id"], r["channel"], r["application_date"], r["current_stage"])
             for r in D("candidates")])
        ins("INSERT INTO candidate_stage_events VALUES (?,?,?,?,?)",
            [(f"CE{k:05}", r["candidate_id"], r["requisition_id"], r["stage"], r["event_date"])
             for k, r in enumerate(D("candidate_stage_events"), 1)])
        ins("INSERT INTO planned_events VALUES (?,?,?,?,?,?,?,?,?)",
            [(r["event_id"], r["event_type"], r["effective_date"], n(r["employee_id"]), n(r["requisition_id"]),
              r["org_id"], int(r["headcount_delta"]), r["certainty"], r["status"]) for r in D("planned_events")])
        ins("INSERT INTO metric_definitions VALUES (?,?,?,?,?,?)",
            [(r["metric_id"], r["metric_name"], r["calculation"], r["source_tables"], r["unit"], n(r["limitation"]))
             for r in D("metric_definitions")])
        ins("INSERT INTO quality_test_cases VALUES (?,?,?,?,?)",
            [(r["test_id"], r["table"], r["rule"], r["mutation"], r["expected"]) for r in D("quality_test_cases")])

        # extension
        ins("INSERT INTO performance_reviews(review_id,employee_id,year,status,final_grade,performance_score,competency_score,finalized_date,note,data_source) VALUES (?,?,?,?,?,?,?,?,?, 'SYNTHETIC')",
            [(r["review_id"], r["employee_id"], int(r["year"]), r["status"], n(r["final_grade"]), i(r["performance_score"]),
              i(r["competency_score"]), n(r["finalized_date"]), n(r["note"])) for r in X("performance_reviews")])
        ins("INSERT INTO performance_goals VALUES (?,?,?,?,?,?,?)",
            [(r["goal_id"], r["review_id"], r["goal_name"], r["unit"], float(r["target"]), f(r["actual"]), float(r["weight_pct"]))
             for r in X("performance_goals")])
        ins("INSERT INTO bonus_payments VALUES (?,?,?,?,?,?, 'PAID', ?)",
            [(r["payment_id"], r["employee_id"], r["review_id"], r["payment_date"], r["currency"], int(r["amount"]), r["status"])
             for r in X("bonus_payments")])
        ins("INSERT INTO patents VALUES (?,?,?,?,?,?,?)",
            [(r["patent_id"], r["title"], r["jurisdiction"], r["synthetic_reference"], r["filed_date"], n(r["registered_date"]),
              r["status"]) for r in X("patents")])
        ins("INSERT INTO patent_inventors VALUES (?,?,?)",
            [(r["patent_id"], r["employee_id"], int(r["inventor_order"])) for r in X("patent_inventors")])
        ins("INSERT INTO publications VALUES (?,?,?,?,?)",
            [(r["publication_id"], r["title"], r["venue"], r["published_date"], r["type"]) for r in X("publications")])
        ins("INSERT INTO publication_authors VALUES (?,?,?)",
            [(r["publication_id"], r["employee_id"], int(r["author_order"])) for r in X("publication_authors")])
        ins("INSERT INTO research_projects VALUES (?,?,?,?,?)",
            [(r["project_id"], r["name"], r["start_date"], n(r["end_date"]), r["status"]) for r in X("research_projects")])
        ins("INSERT INTO project_members VALUES (?,?,?,?,?)",
            [(r["project_id"], r["employee_id"], r["start_date"], n(r["end_date"]), r["role"]) for r in X("project_members")])
        ins("INSERT INTO employee_skills VALUES (?,?,?,0,?)",
            [(r["employee_id"], r["skill"], int(r["level"]), r["source"]) for r in X("employee_skills")])
        ins("INSERT INTO training_history VALUES (?,?,?,?,?,?, 'SYNTHETIC')",
            [(r["training_id"], r["employee_id"], r["course"], r["completed_date"], float(r["hours"]), r["status"])
             for r in X("training_history")])
        ins("INSERT INTO certifications VALUES (?,?,?,?,?,?)",
            [(r["certification_id"], r["employee_id"], r["name"], r["issued_date"], n(r["expiry_date"]), r["status"])
             for r in X("certifications")])
        ins("INSERT INTO military_service VALUES (?,?,?,?,NULL,?,?)",
            [(r["service_id"], r["employee_id"], r["start_date"], r["planned_end_date"], n(r["note"]), r["status"])
             for r in X("military_service")])
        ins("INSERT INTO attendance_monthly VALUES (?,?,?,?,?,?,?, 'SYNTHETIC')",
            [(r["employee_id"], r["month"], int(r["scheduled_weekdays"]), int(r["worked_days"]), int(r["leave_days"]),
              float(r["overtime_hours"]), 1 if r["source"] == "SYNTHETIC_PARTIAL" else 0) for r in X("attendance_monthly")])

        # empty operational templates must really be empty (they are created at runtime)
        for name in ("stock_transactions", "certificate_requests", "certificate_issues", "hr_actions", "audit_logs",
                     "import_batches", "import_rows", "role_assignments"):
            if X(name):
                raise RuntimeError(f"data_extension/{name}.csv is expected to be an empty template")
    return "seeded"


# CSV -> table row-count contract used by tests
ROW_CONTRACT = {
    "data/employees.csv": "employees", "data/organizations.csv": "organizations", "data/assignments.csv": "assignments",
    "data/org_leadership.csv": "org_leadership", "data/transfer_events.csv": "transfer_events",
    "data/education.csv": "education", "data/career_history.csv": "career_history",
    "data/restricted_personal.csv": "restricted_personal", "data/compensation_history.csv": "compensation_history",
    "data/stock_grants.csv": "stock_grants", "data/leave_history.csv": "leave_records",
    "data/requisitions.csv": "requisitions", "data/candidates.csv": "candidates",
    "data/candidate_stage_events.csv": "candidate_stage_events", "data/planned_events.csv": "planned_events",
    "data/metric_definitions.csv": "metric_definitions", "data/quality_test_cases.csv": "quality_test_cases",
    "data_extension/organization_history.csv": "organization_versions",
    "data_extension/performance_reviews.csv": "performance_reviews",
    "data_extension/performance_goals.csv": "performance_goals", "data_extension/bonus_payments.csv": "bonus_payments",
    "data_extension/patents.csv": "patents", "data_extension/patent_inventors.csv": "patent_inventors",
    "data_extension/publications.csv": "publications", "data_extension/publication_authors.csv": "publication_authors",
    "data_extension/research_projects.csv": "research_projects", "data_extension/project_members.csv": "project_members",
    "data_extension/employee_skills.csv": "employee_skills", "data_extension/training_history.csv": "training_history",
    "data_extension/certifications.csv": "certifications", "data_extension/military_service.csv": "military_service",
    "data_extension/attendance_monthly.csv": "attendance_monthly",
}
