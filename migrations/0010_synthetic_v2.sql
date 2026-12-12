-- 0010 Synthetic V2 support. Only the fields the V2 demo profile needs and the schema could not hold.
-- Every new table is EMPTY in the baseline profile; baseline seed, golden values and tests are untouched.
-- Mapping and rationale: SYNTHETIC_V2_MAPPING.md

-- ------------------------------------------------------------ profile / education / career detail (1:1 extensions)
CREATE TABLE employee_profiles(
  employee_id    TEXT PRIMARY KEY REFERENCES employees(employee_id),
  english_name   TEXT,
  birth_date     TEXT CHECK (birth_date IS NULL OR birth_date = date(birth_date)),   -- RESTRICTED (personal)
  work_email     TEXT,                                                                -- fictional, *.invalid only
  personal_email TEXT,                                                                -- RESTRICTED, *.invalid only
  mobile         TEXT,                                                                -- RESTRICTED, TEST token only
  data_source    TEXT NOT NULL,
  CHECK (work_email IS NULL OR work_email LIKE '%.invalid'),
  CHECK (personal_email IS NULL OR personal_email LIKE '%.invalid')
);
CREATE TABLE education_details(
  education_id   TEXT PRIMARY KEY REFERENCES education(education_id),
  school_name    TEXT NOT NULL,
  school_country TEXT,
  department     TEXT,
  major          TEXT,
  specialization TEXT,
  lab_name       TEXT,
  advisor_name   TEXT,            -- fictional
  data_source    TEXT NOT NULL
);
CREATE TABLE career_details(
  career_id       TEXT PRIMARY KEY REFERENCES career_history(career_id),
  company_name    TEXT NOT NULL,
  company_type    TEXT,
  company_country TEXT,
  org_name        TEXT,
  job_title       TEXT,
  rank_title      TEXT,
  responsibility  TEXT,
  relevance       TEXT,
  data_source     TEXT NOT NULL
);

-- ------------------------------------------------------------ recruiting: requisition facts for seed TOs, bottlenecks, interview stage
CREATE TABLE requisition_details(
  requisition_id          TEXT PRIMARY KEY REFERENCES requisitions(requisition_id),
  purpose                 TEXT NOT NULL CHECK (purpose IN ('GROWTH','REPLACEMENT')),
  replaced_employee_id    TEXT REFERENCES employees(employee_id),
  hiring_manager_id       TEXT REFERENCES employees(employee_id),
  requested_date          TEXT CHECK (requested_date IS NULL OR requested_date = date(requested_date)),
  recruiting_started_date TEXT CHECK (recruiting_started_date IS NULL OR recruiting_started_date = date(recruiting_started_date)),
  actual_start_date       TEXT CHECK (actual_start_date IS NULL OR actual_start_date = date(actual_start_date)),
  ats_reference           TEXT,
  data_source             TEXT NOT NULL,
  CHECK (purpose <> 'REPLACEMENT' OR replaced_employee_id IS NOT NULL)
);
CREATE TABLE req_bottlenecks(
  bottleneck_id     TEXT PRIMARY KEY,
  requisition_id    TEXT NOT NULL REFERENCES requisitions(requisition_id),
  category          TEXT NOT NULL CHECK (category IN ('INTERVIEW_SCHEDULING','REQUIREMENT_CHANGE','DECISION_DELAY','HM_REVIEW','SOURCING','OTHER')),
  start_date        TEXT NOT NULL CHECK (start_date = date(start_date)),
  end_date          TEXT CHECK (end_date IS NULL OR (end_date = date(end_date) AND end_date >= start_date)),
  owner_employee_id TEXT REFERENCES employees(employee_id),
  note              TEXT,
  data_source       TEXT NOT NULL
);
ALTER TABLE req_participants ADD COLUMN stage TEXT;          -- INTERVIEW_1 / INTERVIEW_2 (panel assignment, not attendance)
ALTER TABLE candidates ADD COLUMN channel_id TEXT REFERENCES recruit_channels(channel_id);   -- specific vendor; NULL = by channel label

-- ------------------------------------------------------------ offers: accepted-then-no-show kept apart from declines
ALTER TABLE offers ADD COLUMN post_accept_status TEXT CHECK (post_accept_status IS NULL OR post_accept_status IN ('JOINED','NO_SHOW'));
ALTER TABLE offers ADD COLUMN post_accept_date TEXT CHECK (post_accept_date IS NULL OR post_accept_date = date(post_accept_date));
ALTER TABLE offers ADD COLUMN no_show_reason TEXT REFERENCES offer_decline_reasons(code);
ALTER TABLE offers ADD COLUMN external_ref TEXT;
DROP INDEX ux_offer_open;
CREATE UNIQUE INDEX ux_offer_open ON offers(requisition_id)
  WHERE status = 'OFFERED' OR (status = 'ACCEPTED' AND post_accept_status IS NOT 'NO_SHOW');
INSERT INTO offer_decline_reasons VALUES ('ENVIRONMENT','근무 환경',11),('COMPANY','회사·사업 우려',12),('UNKNOWN','미확인',13);

-- ------------------------------------------------------------ vendor contract terms (versioned by contract row; past hires keep their version)
ALTER TABLE channel_contracts ADD COLUMN guarantee_months INTEGER CHECK (guarantee_months IS NULL OR guarantee_months >= 0);
ALTER TABLE channel_contracts ADD COLUMN remedy TEXT CHECK (remedy IS NULL OR remedy IN ('REFUND','REPLACEMENT','FIXED','SUBSCRIPTION','NONE'));
ALTER TABLE channel_contracts ADD COLUMN notice_days INTEGER CHECK (notice_days IS NULL OR notice_days >= 0);
ALTER TABLE channel_contracts ADD COLUMN eligibility TEXT;
CREATE TABLE contract_refund_bands(
  contract_id         TEXT NOT NULL REFERENCES channel_contracts(contract_id),
  from_month_inclusive INTEGER NOT NULL CHECK (from_month_inclusive >= 0),
  to_month_exclusive   INTEGER NOT NULL,
  refund_pct           REAL NOT NULL CHECK (refund_pct BETWEEN 0 AND 100),
  PRIMARY KEY (contract_id, from_month_inclusive),
  CHECK (to_month_exclusive > from_month_inclusive)
);
CREATE TRIGGER trg_nodelete_refund_bands BEFORE DELETE ON contract_refund_bands BEGIN SELECT RAISE(ABORT, 'NO_DELETE: add a new contract version'); END;
CREATE TRIGGER trg_noupdate_refund_bands BEFORE UPDATE ON contract_refund_bands BEGIN SELECT RAISE(ABORT, 'LOCKED: add a new contract version'); END;

ALTER TABLE recruit_costs ADD COLUMN candidate_id TEXT REFERENCES candidates(candidate_id);
ALTER TABLE recruit_costs ADD COLUMN employee_id TEXT REFERENCES employees(employee_id);
ALTER TABLE recruit_costs ADD COLUMN refund_case_id TEXT;

-- ------------------------------------------------------------ early-exit refund cases: estimate (review only) vs HR-confirmed amount
CREATE TABLE recruit_refund_cases(
  refund_case_id          TEXT PRIMARY KEY,
  employee_id             TEXT NOT NULL REFERENCES employees(employee_id),
  cost_id                 TEXT NOT NULL REFERENCES recruit_costs(cost_id),
  contract_id             TEXT NOT NULL REFERENCES channel_contracts(contract_id),
  hire_date               TEXT NOT NULL CHECK (hire_date = date(hire_date)),
  exit_date               TEXT NOT NULL CHECK (exit_date = date(exit_date) AND exit_date > hire_date),
  guarantee_end_exclusive TEXT NOT NULL CHECK (guarantee_end_exclusive = date(guarantee_end_exclusive)),
  notice_deadline         TEXT CHECK (notice_deadline IS NULL OR notice_deadline = date(notice_deadline)),
  remedy                  TEXT NOT NULL,
  nominal_rate_pct        REAL NOT NULL CHECK (nominal_rate_pct BETWEEN 0 AND 100),
  estimated_refund_krw    INTEGER NOT NULL CHECK (estimated_refund_krw >= 0),      -- calculated; review only, never netted
  status                  TEXT NOT NULL CHECK (status IN ('UNDER_REVIEW','REFUNDED','PARTIAL_REFUNDED','REPLACEMENT_PENDING',
                                                          'REPLACED','EXCLUDED_BY_CONTRACT','OUTSIDE_GUARANTEE','NO_REFUND')),
  confirmed_refund_krw    INTEGER CHECK (confirmed_refund_krw IS NULL OR confirmed_refund_krw >= 0),   -- only this reduces net cost
  confirmed_by            TEXT,
  confirmed_at            TEXT,
  note                    TEXT,
  data_source             TEXT NOT NULL,
  row_version             INTEGER NOT NULL DEFAULT 1,
  CHECK (status NOT IN ('REFUNDED','PARTIAL_REFUNDED') OR confirmed_refund_krw > 0),
  CHECK (status IN ('REFUNDED','PARTIAL_REFUNDED') OR COALESCE(confirmed_refund_krw, 0) = 0)
);
CREATE TRIGGER trg_nodelete_refund_cases BEFORE DELETE ON recruit_refund_cases BEGIN SELECT RAISE(ABORT, 'NO_DELETE: refund cases'); END;

INSERT INTO app_settings(key, value, description, source) VALUES
 ('seed_profile', 'baseline', '데이터 프로필. baseline = 원본 42 CSV. synthetic_v2 = 별도 데모 DB(NEXORA_DATA_V2 + 현실화 오버레이)', 'SYNTHETIC_V2_SPEC'),
 ('refund_month_basis', 'CALENDAR_MONTH_UPPER_EXCLUSIVE', '환급 구간 = 입사일 기준 경과 달력 월, 상한 미포함. 예상 환급은 검토용이며 HR 확정액만 순비용에서 차감', 'NEXORA_DATA_V2_README');
