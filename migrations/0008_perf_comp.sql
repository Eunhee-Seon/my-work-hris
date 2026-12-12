-- 0008 Performance <-> compensation linkage, evidence, awards, discipline, allowances, salary-adjustment rounds.
-- Seed tables stay as they are; new facts live in side tables. Links are explicit only (never inferred from adjacent years).

-- ------------------------------------------------------------ approval inbox: salary rounds go through the same 4-eyes flow
CREATE TABLE hr_change_requests_v3(
  request_id      TEXT PRIMARY KEY,
  type            TEXT NOT NULL CHECK (type IN ('HIRE','TERMINATE','TRANSFER','LEAVE_START','LEAVE_RETURN','COMP_CHANGE','ORG_REORG','SALARY_ROUND')),
  employee_id     TEXT REFERENCES employees(employee_id),
  payload_json    TEXT NOT NULL,
  status          TEXT NOT NULL CHECK (status IN ('PENDING','APPLIED','REJECTED','FAILED','CANCELLED')),
  requested_by    TEXT NOT NULL REFERENCES users(user_id),
  requested_at    TEXT NOT NULL,
  decided_by      TEXT REFERENCES users(user_id),
  decided_at      TEXT,
  decision_reason TEXT,
  result_json     TEXT,
  correlation_id  TEXT NOT NULL,
  CHECK (status <> 'REJECTED' OR decision_reason IS NOT NULL),
  CHECK (decided_by IS NULL OR decided_by <> requested_by)
);
INSERT INTO hr_change_requests_v3 SELECT * FROM hr_change_requests;
DROP TRIGGER trg_nodelete_hr_change_requests;
DROP INDEX ix_hcr_status;
DROP TABLE hr_change_requests;
ALTER TABLE hr_change_requests_v3 RENAME TO hr_change_requests;
CREATE TRIGGER trg_nodelete_hr_change_requests BEFORE DELETE ON hr_change_requests
BEGIN SELECT RAISE(ABORT, 'NO_DELETE: hr_change_requests rows are never deleted; close or cancel instead'); END;
CREATE INDEX ix_hcr_status ON hr_change_requests(status, requested_at);

-- ------------------------------------------------------------ compensation change reasons (types are a label list, not a policy)
CREATE TABLE comp_change_types(
  code       TEXT PRIMARY KEY,
  name_ko    TEXT NOT NULL,
  sort_order INTEGER NOT NULL
);
INSERT INTO comp_change_types VALUES
 ('PERF_MERIT','성과평가 인상',1),('GENERAL','전사 공통 인상',2),('MARKET','시장 보상 조정',3),('EQUITY','내부 보상 형평성 조정',4),
 ('ROLE','직무·직책 변경',5),('RETENTION','리텐션',6),('ADHOC','수시 연봉조정',7),('CORRECTION','오류 정정',8),('OTHER','기타',9);

-- ------------------------------------------------------------ salary-adjustment rounds (declared before details: FK target)
CREATE TABLE salary_rounds(
  round_id      TEXT PRIMARY KEY,
  year          INTEGER NOT NULL CHECK (year BETWEEN 2000 AND 2100),
  name          TEXT NOT NULL,
  effective_date TEXT NOT NULL CHECK (effective_date = date(effective_date)),
  review_year   INTEGER,                                   -- evaluation year shown as reference (not an automatic rule)
  budget_krw    INTEGER CHECK (budget_krw IS NULL OR budget_krw >= 0),
  fx_usd_krw    REAL CHECK (fx_usd_krw IS NULL OR fx_usd_krw > 0),
  fx_basis_date TEXT CHECK (fx_basis_date IS NULL OR fx_basis_date = date(fx_basis_date)),
  status        TEXT NOT NULL CHECK (status IN ('DRAFT','REVIEW','APPLIED','CANCELLED')),
  note          TEXT,
  request_id    TEXT REFERENCES hr_change_requests(request_id),
  created_by    TEXT NOT NULL,
  created_at    TEXT NOT NULL,
  applied_at    TEXT,
  row_version   INTEGER NOT NULL DEFAULT 1,
  CHECK ((fx_usd_krw IS NULL) = (fx_basis_date IS NULL))
);
CREATE TABLE salary_round_lines(
  round_id        TEXT NOT NULL REFERENCES salary_rounds(round_id),
  employee_id     TEXT NOT NULL REFERENCES employees(employee_id),
  base_comp_id    TEXT NOT NULL REFERENCES compensation_history(comp_id),
  currency        TEXT NOT NULL CHECK (currency IN ('KRW','USD')),
  current_base    INTEGER NOT NULL CHECK (current_base >= 0),
  current_pbb     INTEGER NOT NULL CHECK (current_pbb >= 0),
  review_id       TEXT REFERENCES performance_reviews(review_id),   -- latest FINAL review shown for reference
  link_review     INTEGER NOT NULL DEFAULT 0 CHECK (link_review IN (0,1)),  -- 1 = HR states this review is a basis
  new_base        INTEGER CHECK (new_base IS NULL OR new_base >= 0),
  new_pbb_target  INTEGER CHECK (new_pbb_target IS NULL OR new_pbb_target >= 0),
  change_types    TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(change_types)),
  comment         TEXT,
  result_comp_id  TEXT REFERENCES compensation_history(comp_id),
  PRIMARY KEY (round_id, employee_id),
  CHECK (link_review = 0 OR review_id IS NOT NULL)
);
CREATE TRIGGER trg_round_lines_locked_upd BEFORE UPDATE ON salary_round_lines
WHEN (SELECT status FROM salary_rounds WHERE round_id = OLD.round_id) <> 'DRAFT'
     AND NOT (NEW.result_comp_id IS NOT OLD.result_comp_id AND NEW.new_base IS OLD.new_base AND NEW.new_pbb_target IS OLD.new_pbb_target)
BEGIN SELECT RAISE(ABORT, 'LOCKED: salary round lines change only while DRAFT'); END;
CREATE TRIGGER trg_round_lines_locked_ins BEFORE INSERT ON salary_round_lines
WHEN (SELECT status FROM salary_rounds WHERE round_id = NEW.round_id) <> 'DRAFT'
BEGIN SELECT RAISE(ABORT, 'LOCKED: salary round lines change only while DRAFT'); END;
CREATE TRIGGER trg_round_lines_locked_del BEFORE DELETE ON salary_round_lines
WHEN (SELECT status FROM salary_rounds WHERE round_id = OLD.round_id) <> 'DRAFT'
BEGIN SELECT RAISE(ABORT, 'LOCKED: salary round lines change only while DRAFT'); END;
CREATE TRIGGER trg_nodelete_salary_rounds BEFORE DELETE ON salary_rounds
BEGIN SELECT RAISE(ABORT, 'NO_DELETE: cancel the round instead'); END;

CREATE TABLE comp_change_details(
  comp_id        TEXT PRIMARY KEY REFERENCES compensation_history(comp_id),
  employee_id    TEXT NOT NULL REFERENCES employees(employee_id),
  change_types   TEXT NOT NULL CHECK (json_valid(change_types) AND json_array_length(change_types) >= 1),
  reason         TEXT,
  reason_amounts TEXT CHECK (reason_amounts IS NULL OR json_valid(reason_amounts)),   -- {type: amount} only when actually known
  review_id      TEXT REFERENCES performance_reviews(review_id),                      -- explicit basis; NULL = 평가 미연계
  round_id       TEXT REFERENCES salary_rounds(round_id),
  request_id     TEXT REFERENCES hr_change_requests(request_id),
  requested_by   TEXT,
  approved_by    TEXT,
  doc_link       TEXT,
  created_at     TEXT NOT NULL
);
CREATE TRIGGER trg_comp_detail_match BEFORE INSERT ON comp_change_details
BEGIN
  SELECT RAISE(ABORT, 'COMP_DETAIL: comp row must belong to the same employee')
  WHERE NOT EXISTS (SELECT 1 FROM compensation_history c WHERE c.comp_id = NEW.comp_id AND c.employee_id = NEW.employee_id);
  SELECT RAISE(ABORT, 'COMP_DETAIL: linked review must be FINAL and belong to the same employee')
  WHERE NEW.review_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM performance_reviews r
        WHERE r.review_id = NEW.review_id AND r.employee_id = NEW.employee_id AND r.status = 'FINAL');
END;
CREATE TRIGGER trg_nodelete_comp_change_details BEFORE DELETE ON comp_change_details
BEGIN SELECT RAISE(ABORT, 'NO_DELETE: comp_change_details'); END;

-- ------------------------------------------------------------ allowances (직책수당 등; free-text type, no policy assumed)
CREATE TABLE allowances(
  allowance_id   TEXT PRIMARY KEY,
  employee_id    TEXT NOT NULL REFERENCES employees(employee_id),
  allowance_type TEXT NOT NULL,
  currency       TEXT NOT NULL CHECK (currency IN ('KRW','USD')),
  monthly_amount INTEGER NOT NULL CHECK (monthly_amount >= 0),
  valid_from     TEXT NOT NULL CHECK (valid_from = date(valid_from)),
  valid_to       TEXT CHECK (valid_to IS NULL OR (valid_to = date(valid_to) AND valid_to > valid_from)),
  note           TEXT,
  created_by     TEXT NOT NULL,
  created_at     TEXT NOT NULL,
  row_version    INTEGER NOT NULL DEFAULT 1
);
CREATE TRIGGER trg_nodelete_allowances BEFORE DELETE ON allowances
BEGIN SELECT RAISE(ABORT, 'NO_DELETE: end the allowance with valid_to'); END;

-- ------------------------------------------------------------ PBB payout details (target vs confirmed amount stay separate)
CREATE TABLE bonus_payment_details(
  payment_id    TEXT PRIMARY KEY REFERENCES bonus_payments(payment_id),
  target_amount INTEGER CHECK (target_amount IS NULL OR target_amount >= 0),
  planned_date  TEXT CHECK (planned_date IS NULL OR planned_date = date(planned_date)),
  paid_date     TEXT CHECK (paid_date IS NULL OR paid_date = date(paid_date)),
  approved_by   TEXT,
  note          TEXT,
  created_by    TEXT NOT NULL,
  created_at    TEXT NOT NULL
);

-- ------------------------------------------------------------ review details, participants, evidence
CREATE TABLE review_details(
  review_id           TEXT PRIMARY KEY REFERENCES performance_reviews(review_id),
  review_type         TEXT NOT NULL DEFAULT 'ANNUAL',
  period_start        TEXT NOT NULL CHECK (period_start = date(period_start)),
  period_end          TEXT NOT NULL CHECK (period_end = date(period_end) AND period_end > period_start),
  org_id_at_review    TEXT,             -- snapshot: never replaced by the current org
  org_name_at_review  TEXT,
  job_title_at_review TEXT,
  comments            TEXT,
  strengths           TEXT,
  development         TEXT,
  doc_link            TEXT,
  updated_by          TEXT NOT NULL,
  updated_at          TEXT NOT NULL
);
CREATE TRIGGER trg_review_details_lock BEFORE UPDATE ON review_details
WHEN (SELECT status FROM performance_reviews WHERE review_id = OLD.review_id) = 'FINAL'
BEGIN SELECT RAISE(ABORT, 'LOCKED: review details are frozen once the review is FINAL'); END;

CREATE TABLE review_participants(
  review_id   TEXT NOT NULL REFERENCES performance_reviews(review_id),
  employee_id TEXT NOT NULL REFERENCES employees(employee_id),
  role        TEXT NOT NULL CHECK (role IN ('EVALUATOR','REVIEWER','APPROVER')),
  added_by    TEXT NOT NULL,
  added_at    TEXT NOT NULL,
  PRIMARY KEY (review_id, employee_id, role)
);
CREATE TRIGGER trg_review_participants_ins BEFORE INSERT ON review_participants
WHEN (SELECT status FROM performance_reviews WHERE review_id = NEW.review_id) = 'FINAL'
BEGIN SELECT RAISE(ABORT, 'LOCKED: participants are frozen once the review is FINAL'); END;
CREATE TRIGGER trg_review_participants_del BEFORE DELETE ON review_participants
WHEN (SELECT status FROM performance_reviews WHERE review_id = OLD.review_id) = 'FINAL'
BEGIN SELECT RAISE(ABORT, 'LOCKED: participants are frozen once the review is FINAL'); END;

-- generic achievements for evidence that has no source table (patents/publications/projects/awards keep their own tables)
CREATE TABLE achievements(
  achievement_id TEXT PRIMARY KEY,
  type           TEXT NOT NULL CHECK (type IN ('PROJECT','PRODUCT','BUSINESS','IMPROVEMENT','ORG_CONTRIBUTION','PRESENTATION','OTHER')),
  title          TEXT NOT NULL,
  occurred_date  TEXT NOT NULL CHECK (occurred_date = date(occurred_date)),
  status         TEXT NOT NULL CHECK (status IN ('IN_PROGRESS','COMPLETED','CANCELLED')),
  description    TEXT,
  link           TEXT,
  note           TEXT,
  created_by     TEXT NOT NULL,
  created_at     TEXT NOT NULL,
  row_version    INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE achievement_members(
  achievement_id TEXT NOT NULL REFERENCES achievements(achievement_id),
  employee_id    TEXT NOT NULL REFERENCES employees(employee_id),
  role           TEXT NOT NULL,
  member_order   INTEGER NOT NULL CHECK (member_order >= 1),
  PRIMARY KEY (achievement_id, employee_id),
  UNIQUE (achievement_id, member_order)
);
CREATE TRIGGER trg_nodelete_achievements BEFORE DELETE ON achievements
BEGIN SELECT RAISE(ABORT, 'NO_DELETE: set status CANCELLED'); END;

CREATE TABLE review_evidence_links(
  review_id     TEXT NOT NULL REFERENCES performance_reviews(review_id),
  evidence_type TEXT NOT NULL CHECK (evidence_type IN ('PATENT','PUBLICATION','PROJECT','ACHIEVEMENT','AWARD')),
  evidence_id   TEXT NOT NULL,
  note          TEXT,
  linked_by     TEXT NOT NULL,
  linked_at     TEXT NOT NULL,
  PRIMARY KEY (review_id, evidence_type, evidence_id)
);
CREATE TRIGGER trg_evidence_links_ins BEFORE INSERT ON review_evidence_links
WHEN (SELECT status FROM performance_reviews WHERE review_id = NEW.review_id) = 'FINAL'
BEGIN SELECT RAISE(ABORT, 'LOCKED: evidence referenced at finalisation is frozen'); END;
CREATE TRIGGER trg_evidence_links_del BEFORE DELETE ON review_evidence_links
WHEN (SELECT status FROM performance_reviews WHERE review_id = OLD.review_id) = 'FINAL'
BEGIN SELECT RAISE(ABORT, 'LOCKED: evidence referenced at finalisation is frozen'); END;

-- ------------------------------------------------------------ awards
CREATE TABLE awards(
  award_id      TEXT PRIMARY KEY,
  employee_id   TEXT NOT NULL REFERENCES employees(employee_id),
  award_date    TEXT NOT NULL CHECK (award_date = date(award_date)),
  award_type    TEXT NOT NULL,
  reason        TEXT NOT NULL,
  related       TEXT,
  currency      TEXT CHECK (currency IS NULL OR currency IN ('KRW','USD')),
  amount        INTEGER CHECK (amount IS NULL OR amount >= 0),
  benefit       TEXT,
  approved_by   TEXT,
  doc_link      TEXT,
  status        TEXT NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE','CANCELLED')),
  created_by    TEXT NOT NULL,
  created_at    TEXT NOT NULL,
  row_version   INTEGER NOT NULL DEFAULT 1,
  CHECK ((amount IS NULL) = (currency IS NULL))
);
CREATE TRIGGER trg_nodelete_awards BEFORE DELETE ON awards
BEGIN SELECT RAISE(ABORT, 'NO_DELETE: cancel the award instead'); END;

-- ------------------------------------------------------------ discipline (restricted; only CONFIRMED is a disciplinary record)
CREATE TABLE disciplinary_cases(
  case_id        TEXT PRIMARY KEY,
  employee_id    TEXT NOT NULL REFERENCES employees(employee_id),
  stage          TEXT NOT NULL CHECK (stage IN ('CONSULTATION','GRIEVANCE','INVESTIGATION','CONFIRMED','CLOSED_NO_ACTION','CANCELLED')),
  action_type    TEXT,
  opened_date    TEXT NOT NULL CHECK (opened_date = date(opened_date)),
  decision_date  TEXT CHECK (decision_date IS NULL OR decision_date = date(decision_date)),
  effective_date TEXT CHECK (effective_date IS NULL OR effective_date = date(effective_date)),
  end_date       TEXT CHECK (end_date IS NULL OR (end_date = date(end_date) AND end_date >= effective_date)),
  reason         TEXT NOT NULL,
  rule_basis     TEXT,
  decided_by     TEXT,
  appeal_status  TEXT NOT NULL DEFAULT 'NONE' CHECK (appeal_status IN ('NONE','FILED','UPHELD','MODIFIED','OVERTURNED')),
  appeal_result  TEXT,
  doc_link       TEXT,
  retention_until TEXT CHECK (retention_until IS NULL OR retention_until = date(retention_until)),
  revision_no    INTEGER NOT NULL DEFAULT 0,
  created_by     TEXT NOT NULL,
  created_at     TEXT NOT NULL,
  CHECK (stage <> 'CONFIRMED' OR (action_type IS NOT NULL AND decision_date IS NOT NULL AND effective_date IS NOT NULL AND decided_by IS NOT NULL))
);
CREATE TABLE disciplinary_revisions(
  case_id     TEXT NOT NULL REFERENCES disciplinary_cases(case_id),
  revision_no INTEGER NOT NULL CHECK (revision_no >= 1),
  before_json TEXT NOT NULL,
  after_json  TEXT NOT NULL,
  reason      TEXT NOT NULL,
  changed_by  TEXT NOT NULL,
  changed_at  TEXT NOT NULL,
  PRIMARY KEY (case_id, revision_no)
);
CREATE TRIGGER trg_discipline_revision BEFORE UPDATE ON disciplinary_cases
BEGIN
  SELECT RAISE(ABORT, 'DISCIPLINE: every change needs a revision row (revision_no+1)')
  WHERE NOT (NEW.revision_no = OLD.revision_no + 1 AND EXISTS (SELECT 1 FROM disciplinary_revisions r
             WHERE r.case_id = NEW.case_id AND r.revision_no = NEW.revision_no)) OR NEW.employee_id <> OLD.employee_id;
END;
CREATE TRIGGER trg_nodelete_disciplinary_cases BEFORE DELETE ON disciplinary_cases
BEGIN SELECT RAISE(ABORT, 'NO_DELETE: disciplinary_cases (retention rules are company policy)'); END;
CREATE TRIGGER trg_nodelete_disciplinary_revisions BEFORE DELETE ON disciplinary_revisions
BEGIN SELECT RAISE(ABORT, 'NO_DELETE: disciplinary_revisions'); END;

-- ------------------------------------------------------------ settings (decisions confirmed by the user 2026-12-12 as defaults)
INSERT INTO app_settings(key, value, description, source) VALUES
 ('review_cycle', 'ANNUAL_CALENDAR_YEAR', '평가 주기 = 연 1회, 대상기간 1/1~12/31 (기본값, 변경 가능)', 'USER_DEFAULT_2026-12-12'),
 ('review_grade_scale', 'S,A,B,C,D', '평가등급 체계 (시드 기준 사용)', 'USER_DEFAULT_2026-12-12'),
 ('grade_to_comp_policy', 'NONE', '등급별 인상률·PBB 지급률 정책 없음 → 자동 계산/결정 안 함', 'V2_PERF_COMP_SPEC'),
 ('allowance_types', 'FREE_TEXT', '수당 종류 자유 입력', 'USER_DEFAULT_2026-12-12'),
 ('salary_round_approval', 'TWO_STEP', '연봉조정 = 작성(보상 담당) → 승인(다른 사용자, 4-eyes)', 'USER_DEFAULT_2026-12-12'),
 ('discipline_access', 'HR_ADMIN', '징계 상세 열람·수정 = HR 관리자만', 'USER_DEFAULT_2026-12-12'),
 ('discipline_retention', 'UNSET', '징계 기록 보존·파기 기준 미설정 (회사 규정 입력 필요, 자동 파기 없음)', 'V2_PERF_COMP_SPEC');
