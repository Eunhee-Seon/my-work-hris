-- 0007 Exit processing details + exit interview (integrated into Core HR; no separate approval flow).
-- Official reason (employment_spells.exit_reason) / employee-stated reason / HR interpretation are kept apart.

ALTER TABLE employment_spells ADD COLUMN notice_date TEXT CHECK (notice_date IS NULL OR notice_date = date(notice_date));
ALTER TABLE employment_spells ADD COLUMN last_working_day TEXT CHECK (last_working_day IS NULL OR last_working_day = date(last_working_day));

-- reason taxonomy: 11 top categories (fixed codes) + detail reasons added by admins (parent_code set)
CREATE TABLE exit_reason_categories(
  code        TEXT PRIMARY KEY,
  name_ko     TEXT NOT NULL,
  parent_code TEXT REFERENCES exit_reason_categories(code),
  active      INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0,1)),
  sort_order  INTEGER NOT NULL DEFAULT 100,
  created_by  TEXT,
  created_at  TEXT
);
INSERT INTO exit_reason_categories(code, name_ko, sort_order) VALUES
 ('COMP', '보상', 1), ('GROWTH', '성장 및 경력개발', 2), ('ROLE', '직무 및 역할', 3), ('LEADERSHIP', '리더십', 4), ('CULTURE', '조직문화', 5),
 ('ENVIRONMENT', '업무환경', 6), ('BUSINESS', '사업 및 경영', 7), ('EXTERNAL_OFFER', '외부 이직 기회', 8), ('PERSONAL', '개인 사정', 9),
 ('COMPANY', '회사 사유', 10), ('UNKNOWN', '미확인', 11);

CREATE TABLE exit_interviews(
  spell_id               TEXT PRIMARY KEY REFERENCES employment_spells(spell_id),
  employee_id            TEXT NOT NULL REFERENCES employees(employee_id),
  status                 TEXT NOT NULL CHECK (status IN ('PLANNED','CONDUCTED','NOT_CONDUCTED','DECLINED')),
  interview_date         TEXT CHECK (interview_date IS NULL OR interview_date = date(interview_date)),
  interviewer_id         TEXT REFERENCES employees(employee_id),
  primary_reason         TEXT REFERENCES exit_reason_categories(code),
  secondary_reasons      TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(secondary_reasons)),
  stated_reason          TEXT,      -- employee's own words
  detail_notes           TEXT,      -- interview detail (highest restriction)
  improvement_feedback   TEXT,
  hr_review_note         TEXT,      -- HR interpretation, kept apart from stated reason
  retention_attempted    INTEGER CHECK (retention_attempted IS NULL OR retention_attempted IN (0,1)),
  retention_offer        TEXT,
  retention_result       TEXT CHECK (retention_result IS NULL OR retention_result IN ('RETAINED','DECLINED','WITHDRAWN','NA')),
  regrettable            INTEGER CHECK (regrettable IS NULL OR regrettable IN (0,1)),
  regrettable_basis      TEXT,
  rehire_eligible        TEXT CHECK (rehire_eligible IS NULL OR rehire_eligible IN ('YES','NO','REVIEW')),
  rehire_basis           TEXT,
  updated_by             TEXT NOT NULL,
  updated_at             TEXT NOT NULL,
  row_version            INTEGER NOT NULL DEFAULT 1,
  CHECK (status = 'CONDUCTED' OR (detail_notes IS NULL AND stated_reason IS NULL)),          -- no content without an interview
  CHECK (status <> 'CONDUCTED' OR interview_date IS NOT NULL),
  CHECK (retention_attempted = 1 OR retention_result IS NULL OR retention_result = 'NA')
);
CREATE TRIGGER trg_nodelete_exit_interviews BEFORE DELETE ON exit_interviews
BEGIN SELECT RAISE(ABORT, 'NO_DELETE: exit_interviews rows are never deleted'); END;

INSERT INTO app_settings(key, value, description, source) VALUES
 ('exit_interview_access', 'HR_ADMIN', '퇴사면담 원문(직원 진술·상세·HR 의견)은 HR 관리자만. HR 운영은 실시 여부·주요 사유 분류만. 조직장 비공개. 열람·수정 감사', 'USER_REQUIREMENT_2026-12-12'),
 ('early_exit_months', '12', '조기퇴사 = 입사 후 12개월 미만 퇴사 (분석 기준, 가정)', 'ASSUMPTION');
