-- 0004 integrity triggers (generated once from a spec list; edit by hand afterwards).
-- SQLite has no exclusion constraints and forbids CTEs in triggers: org-tree cycles are checked
-- in the service layer + quality rule ORG_TREE_VALID.

CREATE TRIGGER trg_overlap_organization_versions_org_id_insert BEFORE INSERT ON organization_versions
BEGIN
  SELECT RAISE(ABORT, 'OVERLAP: organization_versions interval overlaps for same org_id')
  WHERE EXISTS (SELECT 1 FROM organization_versions x WHERE x.org_id = NEW.org_id
    AND x.valid_from < COALESCE(NEW.valid_to, '9999-12-31')
    AND NEW.valid_from < COALESCE(x.valid_to, '9999-12-31'));
END;

CREATE TRIGGER trg_overlap_organization_versions_org_id_update BEFORE UPDATE ON organization_versions
BEGIN
  SELECT RAISE(ABORT, 'OVERLAP: organization_versions interval overlaps for same org_id')
  WHERE EXISTS (SELECT 1 FROM organization_versions x WHERE x.org_id = NEW.org_id AND x.org_version_id <> NEW.org_version_id
    AND x.valid_from < COALESCE(NEW.valid_to, '9999-12-31')
    AND NEW.valid_from < COALESCE(x.valid_to, '9999-12-31'));
END;

CREATE TRIGGER trg_overlap_employment_spells_employee_id_insert BEFORE INSERT ON employment_spells
BEGIN
  SELECT RAISE(ABORT, 'OVERLAP: employment_spells interval overlaps for same employee_id')
  WHERE EXISTS (SELECT 1 FROM employment_spells x WHERE x.employee_id = NEW.employee_id
    AND x.hire_date < COALESCE(NEW.exit_date, '9999-12-31')
    AND NEW.hire_date < COALESCE(x.exit_date, '9999-12-31'));
END;

CREATE TRIGGER trg_overlap_employment_spells_employee_id_update BEFORE UPDATE ON employment_spells
BEGIN
  SELECT RAISE(ABORT, 'OVERLAP: employment_spells interval overlaps for same employee_id')
  WHERE EXISTS (SELECT 1 FROM employment_spells x WHERE x.employee_id = NEW.employee_id AND x.spell_id <> NEW.spell_id
    AND x.hire_date < COALESCE(NEW.exit_date, '9999-12-31')
    AND NEW.hire_date < COALESCE(x.exit_date, '9999-12-31'));
END;

CREATE TRIGGER trg_overlap_work_location_history_employee_id_insert BEFORE INSERT ON work_location_history
BEGIN
  SELECT RAISE(ABORT, 'OVERLAP: work_location_history interval overlaps for same employee_id')
  WHERE EXISTS (SELECT 1 FROM work_location_history x WHERE x.employee_id = NEW.employee_id
    AND x.valid_from < COALESCE(NEW.valid_to, '9999-12-31')
    AND NEW.valid_from < COALESCE(x.valid_to, '9999-12-31'));
END;

CREATE TRIGGER trg_overlap_work_location_history_employee_id_update BEFORE UPDATE ON work_location_history
BEGIN
  SELECT RAISE(ABORT, 'OVERLAP: work_location_history interval overlaps for same employee_id')
  WHERE EXISTS (SELECT 1 FROM work_location_history x WHERE x.employee_id = NEW.employee_id AND x.location_id <> NEW.location_id
    AND x.valid_from < COALESCE(NEW.valid_to, '9999-12-31')
    AND NEW.valid_from < COALESCE(x.valid_to, '9999-12-31'));
END;

CREATE TRIGGER trg_overlap_assignments_employee_id_primary_insert BEFORE INSERT ON assignments
  WHEN NEW.assignment_type='PRIMARY'
BEGIN
  SELECT RAISE(ABORT, 'OVERLAP: assignments interval overlaps for same employee_id')
  WHERE EXISTS (SELECT 1 FROM assignments x WHERE x.employee_id = NEW.employee_id AND x.assignment_type='PRIMARY'
    AND x.valid_from < COALESCE(NEW.valid_to, '9999-12-31')
    AND NEW.valid_from < COALESCE(x.valid_to, '9999-12-31'));
END;

CREATE TRIGGER trg_overlap_assignments_employee_id_primary_update BEFORE UPDATE ON assignments
  WHEN NEW.assignment_type='PRIMARY'
BEGIN
  SELECT RAISE(ABORT, 'OVERLAP: assignments interval overlaps for same employee_id')
  WHERE EXISTS (SELECT 1 FROM assignments x WHERE x.employee_id = NEW.employee_id AND x.assignment_type='PRIMARY' AND x.assignment_id <> NEW.assignment_id
    AND x.valid_from < COALESCE(NEW.valid_to, '9999-12-31')
    AND NEW.valid_from < COALESCE(x.valid_to, '9999-12-31'));
END;

CREATE TRIGGER trg_overlap_assignments_employee_id_org_id_concurrent_insert BEFORE INSERT ON assignments
  WHEN NEW.assignment_type='CONCURRENT'
BEGIN
  SELECT RAISE(ABORT, 'OVERLAP: assignments interval overlaps for same employee_id/org_id')
  WHERE EXISTS (SELECT 1 FROM assignments x WHERE x.employee_id = NEW.employee_id AND x.org_id = NEW.org_id AND x.assignment_type='CONCURRENT'
    AND x.valid_from < COALESCE(NEW.valid_to, '9999-12-31')
    AND NEW.valid_from < COALESCE(x.valid_to, '9999-12-31'));
END;

CREATE TRIGGER trg_overlap_assignments_employee_id_org_id_concurrent_update BEFORE UPDATE ON assignments
  WHEN NEW.assignment_type='CONCURRENT'
BEGIN
  SELECT RAISE(ABORT, 'OVERLAP: assignments interval overlaps for same employee_id/org_id')
  WHERE EXISTS (SELECT 1 FROM assignments x WHERE x.employee_id = NEW.employee_id AND x.org_id = NEW.org_id AND x.assignment_type='CONCURRENT' AND x.assignment_id <> NEW.assignment_id
    AND x.valid_from < COALESCE(NEW.valid_to, '9999-12-31')
    AND NEW.valid_from < COALESCE(x.valid_to, '9999-12-31'));
END;

CREATE TRIGGER trg_overlap_org_leadership_org_id_insert BEFORE INSERT ON org_leadership
BEGIN
  SELECT RAISE(ABORT, 'OVERLAP: org_leadership interval overlaps for same org_id')
  WHERE EXISTS (SELECT 1 FROM org_leadership x WHERE x.org_id = NEW.org_id
    AND x.valid_from < COALESCE(NEW.valid_to, '9999-12-31')
    AND NEW.valid_from < COALESCE(x.valid_to, '9999-12-31'));
END;

CREATE TRIGGER trg_overlap_org_leadership_org_id_update BEFORE UPDATE ON org_leadership
BEGIN
  SELECT RAISE(ABORT, 'OVERLAP: org_leadership interval overlaps for same org_id')
  WHERE EXISTS (SELECT 1 FROM org_leadership x WHERE x.org_id = NEW.org_id AND x.leadership_id <> NEW.leadership_id
    AND x.valid_from < COALESCE(NEW.valid_to, '9999-12-31')
    AND NEW.valid_from < COALESCE(x.valid_to, '9999-12-31'));
END;

CREATE TRIGGER trg_overlap_compensation_history_employee_id_insert BEFORE INSERT ON compensation_history
BEGIN
  SELECT RAISE(ABORT, 'OVERLAP: compensation_history interval overlaps for same employee_id')
  WHERE EXISTS (SELECT 1 FROM compensation_history x WHERE x.employee_id = NEW.employee_id
    AND x.valid_from < COALESCE(NEW.valid_to, '9999-12-31')
    AND NEW.valid_from < COALESCE(x.valid_to, '9999-12-31'));
END;

CREATE TRIGGER trg_overlap_compensation_history_employee_id_update BEFORE UPDATE ON compensation_history
BEGIN
  SELECT RAISE(ABORT, 'OVERLAP: compensation_history interval overlaps for same employee_id')
  WHERE EXISTS (SELECT 1 FROM compensation_history x WHERE x.employee_id = NEW.employee_id AND x.comp_id <> NEW.comp_id
    AND x.valid_from < COALESCE(NEW.valid_to, '9999-12-31')
    AND NEW.valid_from < COALESCE(x.valid_to, '9999-12-31'));
END;

CREATE TRIGGER trg_overlap_leave_records_employee_id_cancelled_insert BEFORE INSERT ON leave_records
  WHEN NEW.status<>'CANCELLED'
BEGIN
  SELECT RAISE(ABORT, 'OVERLAP: leave_records interval overlaps for same employee_id')
  WHERE EXISTS (SELECT 1 FROM leave_records x WHERE x.employee_id = NEW.employee_id AND x.status<>'CANCELLED'
    AND x.start_date < COALESCE(COALESCE(NEW.actual_return_date, NEW.planned_return_date), '9999-12-31')
    AND NEW.start_date < COALESCE(COALESCE(x.actual_return_date, x.planned_return_date), '9999-12-31'));
END;

CREATE TRIGGER trg_overlap_leave_records_employee_id_cancelled_update BEFORE UPDATE ON leave_records
  WHEN NEW.status<>'CANCELLED'
BEGIN
  SELECT RAISE(ABORT, 'OVERLAP: leave_records interval overlaps for same employee_id')
  WHERE EXISTS (SELECT 1 FROM leave_records x WHERE x.employee_id = NEW.employee_id AND x.status<>'CANCELLED' AND x.leave_id <> NEW.leave_id
    AND x.start_date < COALESCE(COALESCE(NEW.actual_return_date, NEW.planned_return_date), '9999-12-31')
    AND NEW.start_date < COALESCE(COALESCE(x.actual_return_date, x.planned_return_date), '9999-12-31'));
END;

CREATE TRIGGER trg_overlap_fx_rates_currency_insert BEFORE INSERT ON fx_rates
BEGIN
  SELECT RAISE(ABORT, 'OVERLAP: fx_rates interval overlaps for same currency')
  WHERE EXISTS (SELECT 1 FROM fx_rates x WHERE x.currency = NEW.currency
    AND x.valid_from < COALESCE(NEW.valid_to, '9999-12-31')
    AND NEW.valid_from < COALESCE(x.valid_to, '9999-12-31'));
END;

CREATE TRIGGER trg_overlap_fx_rates_currency_update BEFORE UPDATE ON fx_rates
BEGIN
  SELECT RAISE(ABORT, 'OVERLAP: fx_rates interval overlaps for same currency')
  WHERE EXISTS (SELECT 1 FROM fx_rates x WHERE x.currency = NEW.currency AND x.rowid <> NEW.rowid
    AND x.valid_from < COALESCE(NEW.valid_to, '9999-12-31')
    AND NEW.valid_from < COALESCE(x.valid_to, '9999-12-31'));
END;

CREATE TRIGGER trg_overlap_leave_policies_leave_type_insert BEFORE INSERT ON leave_policies
BEGIN
  SELECT RAISE(ABORT, 'OVERLAP: leave_policies interval overlaps for same leave_type')
  WHERE EXISTS (SELECT 1 FROM leave_policies x WHERE x.leave_type = NEW.leave_type
    AND x.effective_from < COALESCE(NEW.effective_to, '9999-12-31')
    AND NEW.effective_from < COALESCE(x.effective_to, '9999-12-31'));
END;

CREATE TRIGGER trg_overlap_leave_policies_leave_type_update BEFORE UPDATE ON leave_policies
BEGIN
  SELECT RAISE(ABORT, 'OVERLAP: leave_policies interval overlaps for same leave_type')
  WHERE EXISTS (SELECT 1 FROM leave_policies x WHERE x.leave_type = NEW.leave_type AND x.policy_id <> NEW.policy_id
    AND x.effective_from < COALESCE(NEW.effective_to, '9999-12-31')
    AND NEW.effective_from < COALESCE(x.effective_to, '9999-12-31'));
END;

-- History is closed or cancelled, never deleted (01_DESIGN: '삭제 대신 종료·취소').
CREATE TRIGGER trg_nodelete_organizations BEFORE DELETE ON organizations BEGIN SELECT RAISE(ABORT, 'NO_DELETE: organizations rows are never deleted; close or cancel instead'); END;
CREATE TRIGGER trg_nodelete_organization_versions BEFORE DELETE ON organization_versions BEGIN SELECT RAISE(ABORT, 'NO_DELETE: organization_versions rows are never deleted; close or cancel instead'); END;
CREATE TRIGGER trg_nodelete_employees BEFORE DELETE ON employees BEGIN SELECT RAISE(ABORT, 'NO_DELETE: employees rows are never deleted; close or cancel instead'); END;
CREATE TRIGGER trg_nodelete_employment_spells BEFORE DELETE ON employment_spells BEGIN SELECT RAISE(ABORT, 'NO_DELETE: employment_spells rows are never deleted; close or cancel instead'); END;
CREATE TRIGGER trg_nodelete_work_location_history BEFORE DELETE ON work_location_history BEGIN SELECT RAISE(ABORT, 'NO_DELETE: work_location_history rows are never deleted; close or cancel instead'); END;
CREATE TRIGGER trg_nodelete_assignments BEFORE DELETE ON assignments BEGIN SELECT RAISE(ABORT, 'NO_DELETE: assignments rows are never deleted; close or cancel instead'); END;
CREATE TRIGGER trg_nodelete_org_leadership BEFORE DELETE ON org_leadership BEGIN SELECT RAISE(ABORT, 'NO_DELETE: org_leadership rows are never deleted; close or cancel instead'); END;
CREATE TRIGGER trg_nodelete_transfer_events BEFORE DELETE ON transfer_events BEGIN SELECT RAISE(ABORT, 'NO_DELETE: transfer_events rows are never deleted; close or cancel instead'); END;
CREATE TRIGGER trg_nodelete_compensation_history BEFORE DELETE ON compensation_history BEGIN SELECT RAISE(ABORT, 'NO_DELETE: compensation_history rows are never deleted; close or cancel instead'); END;
CREATE TRIGGER trg_nodelete_stock_grants BEFORE DELETE ON stock_grants BEGIN SELECT RAISE(ABORT, 'NO_DELETE: stock_grants rows are never deleted; close or cancel instead'); END;
CREATE TRIGGER trg_nodelete_stock_transactions BEFORE DELETE ON stock_transactions BEGIN SELECT RAISE(ABORT, 'NO_DELETE: stock_transactions rows are never deleted; close or cancel instead'); END;
CREATE TRIGGER trg_nodelete_leave_records BEFORE DELETE ON leave_records BEGIN SELECT RAISE(ABORT, 'NO_DELETE: leave_records rows are never deleted; close or cancel instead'); END;
CREATE TRIGGER trg_nodelete_requisitions BEFORE DELETE ON requisitions BEGIN SELECT RAISE(ABORT, 'NO_DELETE: requisitions rows are never deleted; close or cancel instead'); END;
CREATE TRIGGER trg_nodelete_candidates BEFORE DELETE ON candidates BEGIN SELECT RAISE(ABORT, 'NO_DELETE: candidates rows are never deleted; close or cancel instead'); END;
CREATE TRIGGER trg_nodelete_candidate_stage_events BEFORE DELETE ON candidate_stage_events BEGIN SELECT RAISE(ABORT, 'NO_DELETE: candidate_stage_events rows are never deleted; close or cancel instead'); END;
CREATE TRIGGER trg_nodelete_performance_reviews BEFORE DELETE ON performance_reviews BEGIN SELECT RAISE(ABORT, 'NO_DELETE: performance_reviews rows are never deleted; close or cancel instead'); END;
CREATE TRIGGER trg_nodelete_performance_review_revisions BEFORE DELETE ON performance_review_revisions BEGIN SELECT RAISE(ABORT, 'NO_DELETE: performance_review_revisions rows are never deleted; close or cancel instead'); END;
CREATE TRIGGER trg_nodelete_bonus_payments BEFORE DELETE ON bonus_payments BEGIN SELECT RAISE(ABORT, 'NO_DELETE: bonus_payments rows are never deleted; close or cancel instead'); END;
CREATE TRIGGER trg_nodelete_certificate_requests BEFORE DELETE ON certificate_requests BEGIN SELECT RAISE(ABORT, 'NO_DELETE: certificate_requests rows are never deleted; close or cancel instead'); END;
CREATE TRIGGER trg_nodelete_certificate_issues BEFORE DELETE ON certificate_issues BEGIN SELECT RAISE(ABORT, 'NO_DELETE: certificate_issues rows are never deleted; close or cancel instead'); END;
CREATE TRIGGER trg_nodelete_import_batches BEFORE DELETE ON import_batches BEGIN SELECT RAISE(ABORT, 'NO_DELETE: import_batches rows are never deleted; close or cancel instead'); END;

-- Audit log is append-only.
CREATE TRIGGER trg_audit_no_update BEFORE UPDATE ON audit_logs BEGIN SELECT RAISE(ABORT, 'APPEND_ONLY: audit_logs'); END;
CREATE TRIGGER trg_audit_no_delete BEFORE DELETE ON audit_logs BEGIN SELECT RAISE(ABORT, 'APPEND_ONLY: audit_logs'); END;

-- FINAL review is locked; a change requires revision_no+1 with a matching approved revision row.
CREATE TRIGGER trg_review_final_lock BEFORE UPDATE ON performance_reviews
  WHEN OLD.status = 'FINAL'
BEGIN
  SELECT RAISE(ABORT, 'LOCKED: FINAL review changes need an approved revision (revision_no+1)')
  WHERE NOT (NEW.revision_no = OLD.revision_no + 1
             AND EXISTS (SELECT 1 FROM performance_review_revisions r
                         WHERE r.review_id = NEW.review_id AND r.revision_no = NEW.revision_no))
     OR NEW.employee_id <> OLD.employee_id OR NEW.year <> OLD.year;
END;

-- Bonus payout must point at a FINAL review of the same employee.
CREATE TRIGGER trg_bonus_review_insert BEFORE INSERT ON bonus_payments
BEGIN
  SELECT RAISE(ABORT, 'BONUS: review must be FINAL and belong to the same employee')
  WHERE NOT EXISTS (SELECT 1 FROM performance_reviews r
                    WHERE r.review_id = NEW.review_id AND r.employee_id = NEW.employee_id AND r.status = 'FINAL');
END;

-- Issued certificate content is frozen.
CREATE TRIGGER trg_cert_issue_frozen BEFORE UPDATE ON certificate_issues
  WHEN NEW.payload_json IS NOT OLD.payload_json OR NEW.document_hash IS NOT OLD.document_hash
    OR NEW.certificate_no IS NOT OLD.certificate_no OR NEW.issued_at IS NOT OLD.issued_at
    OR NEW.request_id IS NOT OLD.request_id OR NEW.template_version IS NOT OLD.template_version
BEGIN
  SELECT RAISE(ABORT, 'FROZEN: issued certificate content cannot change; reissue instead');
END;

-- Concurrent (leadership) assignment never counts as a second primary; leadership must sit inside employment.
CREATE TRIGGER trg_leadership_in_employment BEFORE INSERT ON org_leadership
BEGIN
  SELECT RAISE(ABORT, 'LEADERSHIP: leader must be employed for the whole leadership interval')
  WHERE NOT EXISTS (SELECT 1 FROM employment_spells s WHERE s.employee_id = NEW.employee_id
                    AND s.hire_date <= NEW.valid_from
                    AND COALESCE(NEW.valid_to, '9999-12-31') <= COALESCE(s.exit_date, '9999-12-31'));
END;
