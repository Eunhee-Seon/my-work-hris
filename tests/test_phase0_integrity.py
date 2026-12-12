"""Phase 0: DB rejects invalid writes; quality rules and Q01–Q08 fixtures detect bad data."""
import sqlite3

import pytest

from verify.fixtures import run_fixtures
from verify.quality import run_quality


def rejects(c, sql, params=(), match=""):
    with pytest.raises(sqlite3.IntegrityError, match=match):
        c.execute(sql, params)


def test_overlapping_compensation_rejected(scratch):
    rejects(scratch, "INSERT INTO compensation_history(comp_id,employee_id,valid_from,valid_to,currency,annual_base,annual_pbb_target) VALUES ('X','NX0001','2026-06-01',NULL,'USD',1,0)", match="OVERLAP")


def test_unknown_fk_rejected(scratch):
    rejects(scratch, "INSERT INTO assignments VALUES ('X','NX9999','HW','PRIMARY','t','2026-01-01',NULL,100,'x',1)", match="FOREIGN KEY")


def test_bad_date_rejected(scratch):
    rejects(scratch, "UPDATE compensation_history SET valid_from='2026-13-01' WHERE comp_id='CP0001'", match="CHECK")


def test_history_cannot_be_deleted(scratch):
    rejects(scratch, "DELETE FROM assignments WHERE assignment_id='AS0001'", match="NO_DELETE")
    rejects(scratch, "DELETE FROM employment_spells WHERE spell_id='SP-NX0005-1'", match="NO_DELETE")


def test_audit_log_append_only(scratch):
    scratch.execute("INSERT INTO audit_logs(action,entity,recorded_at,correlation_id) VALUES ('T','x','2026-12-12T00:00:00Z','c')")
    rejects(scratch, "UPDATE audit_logs SET action='Y'", match="APPEND_ONLY")
    rejects(scratch, "DELETE FROM audit_logs", match="APPEND_ONLY")


def test_final_review_locked_without_revision(scratch):
    rid = scratch.execute("SELECT review_id FROM performance_reviews WHERE status='FINAL' LIMIT 1").fetchone()[0]
    rejects(scratch, "UPDATE performance_reviews SET final_grade='S' WHERE review_id=?", (rid,), match="LOCKED")
    scratch.execute("INSERT INTO performance_review_revisions VALUES (?,1,'{}','{}','calibration fix','u','2026-12-12')", (rid,))
    scratch.execute("UPDATE performance_reviews SET final_grade='S', revision_no=1 WHERE review_id=?", (rid,))


def test_bonus_requires_final_review(scratch):
    rid, eid = scratch.execute("SELECT review_id, employee_id FROM performance_reviews WHERE status='IN_REVIEW' LIMIT 1").fetchone()
    rejects(scratch, "INSERT INTO bonus_payments VALUES ('X',?,?,'2027-03-31','KRW',1,'SCHEDULED','T')", (eid, rid), match="BONUS")


def test_concurrent_lead_must_be_employed(scratch):
    rejects(scratch, "INSERT INTO org_leadership VALUES ('X','BD','NX0005','Team Lead','2026-01-01',NULL)", match="LEADERSHIP")


def test_issued_certificate_is_frozen(scratch):
    scratch.execute("INSERT INTO users VALUES ('u1','hr','HR',NULL,'x',1,'t')")
    scratch.execute("INSERT INTO certificate_requests(request_id,employee_id,type,purpose,language,status,requester_user_id,requested_at) VALUES ('R1','NX0001','EMPLOYMENT','bank','KO','ISSUED','u1','t')")
    scratch.execute("INSERT INTO certificate_issues VALUES ('I1','R1','DEMO-0001','t','u1','{}','v1','h','ISSUED',NULL,NULL,NULL)")
    rejects(scratch, "UPDATE certificate_issues SET payload_json='{\"x\":1}' WHERE issue_id='I1'", match="FROZEN")
    scratch.execute("UPDATE certificate_issues SET status='REVOKED', revoked_at='t2', reason='wrong purpose' WHERE issue_id='I1'")


def test_same_file_cannot_be_committed_twice(scratch):
    scratch.execute("INSERT INTO users VALUES ('u1','hr','HR',NULL,'x',1,'t')")
    scratch.execute("INSERT INTO import_batches(batch_id,module,file_name,file_hash,template_version,status,actor_user_id,created_at) VALUES ('B1','employees','a.xlsx','h1','v1','COMMITTED','u1','t')")
    rejects(scratch, "INSERT INTO import_batches(batch_id,module,file_name,file_hash,template_version,status,actor_user_id,created_at) VALUES ('B2','employees','b.xlsx','h1','v1','COMMITTED','u1','t')", match="UNIQUE")


def test_org_cycle_detected_by_rule(scratch):
    scratch.execute("UPDATE organization_versions SET valid_to='2026-01-01' WHERE org_id='CEO'")
    scratch.execute("INSERT INTO organization_versions VALUES ('X','CEO','CEO','HWA','2026-01-01',NULL,'T')")
    res = {r["rule_id"]: r for r in run_quality(scratch)["results"]}
    assert res["ORG_TREE_VALID"]["status"] == "FAIL"


def test_bonus_eligibility_rule(scratch):
    # BP-2023-NX0026 paid 2024-03-31; employee left 2024-01-26 -> eligible (employed 2024-01-01).
    # Move the exit before Jan 1 and the rule must fail.
    scratch.execute("UPDATE employment_spells SET exit_date='2023-12-20' WHERE employee_id='NX0026'")
    res = {r["rule_id"]: r for r in run_quality(scratch)["results"]}
    assert res["BONUS_ELIGIBILITY"]["status"] == "FAIL"


def test_clean_baseline_quality(conn):
    res = run_quality(conn)
    by = {r["rule_id"]: r for r in res["results"]}
    assert res["summary"]["fail"] == 0, [r for r in res["results"] if r["status"] == "FAIL"]
    # known, documented seed limitations (04_DESIGN_REVIEW.md)
    assert by["ATTENDANCE_LEAVE_MISMATCH"]["error_count"] == 40
    assert by["SEED_POSITION_CONFLICT"]["error_count"] == 1
    assert by["ORG_LEADER_GAP"]["error_count"] == 27
    assert by["BONUS_ELIGIBILITY"]["status"] == "PASS"


def test_mutation_fixtures_q01_q08(conn):
    out = {r["test_id"]: r for r in run_fixtures(conn)}
    assert sorted(out) == [f"Q0{i}" for i in range(1, 9)]
    assert all(r["detected"] for r in out.values()), out
    assert out["Q07"]["constraint_rejected"] is None and out["Q07"]["rule_status"] == "FAIL"
