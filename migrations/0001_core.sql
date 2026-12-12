-- 0001 core HR schema. Dates are ISO TEXT (YYYY-MM-DD). Intervals are half-open [valid_from, valid_to);
-- NULL valid_to / exit_date = open-ended. History rows are never deleted (see 0003 no-delete triggers).

CREATE TABLE seed_files(
  file_name TEXT PRIMARY KEY,
  sha256    TEXT NOT NULL,
  row_count INTEGER NOT NULL,
  loaded_at TEXT NOT NULL
);

CREATE TABLE app_settings(
  key         TEXT PRIMARY KEY,
  value       TEXT NOT NULL,
  description TEXT,
  source      TEXT NOT NULL DEFAULT 'SEED_ASSUMPTION'
);

-- ---------------------------------------------------------------- organization
CREATE TABLE organizations(
  org_id           TEXT PRIMARY KEY,
  group_code       TEXT NOT NULL,
  function         TEXT NOT NULL,
  org_type         TEXT NOT NULL CHECK (org_type IN ('EXEC','GROUP','TEAM')),
  established_date TEXT NOT NULL CHECK (established_date = date(established_date)),
  closed_date      TEXT CHECK (closed_date IS NULL OR (closed_date = date(closed_date) AND closed_date > established_date))
);

-- SSOT for name / parent over time
CREATE TABLE organization_versions(
  org_version_id TEXT PRIMARY KEY,
  org_id         TEXT NOT NULL REFERENCES organizations(org_id),
  org_name       TEXT NOT NULL,
  parent_org_id  TEXT REFERENCES organizations(org_id),
  valid_from     TEXT NOT NULL CHECK (valid_from = date(valid_from)),
  valid_to       TEXT CHECK (valid_to IS NULL OR (valid_to = date(valid_to) AND valid_to > valid_from)),
  data_source    TEXT NOT NULL,
  CHECK (parent_org_id IS NULL OR parent_org_id <> org_id)
);
CREATE INDEX ix_orgver_org ON organization_versions(org_id, valid_from);

-- ---------------------------------------------------------------- people
CREATE TABLE employees(
  employee_id     TEXT PRIMARY KEY CHECK (employee_id GLOB 'NX[0-9][0-9][0-9][0-9]'),
  display_name    TEXT NOT NULL,
  nationality     TEXT NOT NULL,
  employment_type TEXT NOT NULL,
  data_source     TEXT NOT NULL,
  row_version     INTEGER NOT NULL DEFAULT 1
);

-- Employment periods. One employee may have several (rehire) but never overlapping.
CREATE TABLE employment_spells(
  spell_id    TEXT PRIMARY KEY,
  employee_id TEXT NOT NULL REFERENCES employees(employee_id),
  hire_date   TEXT NOT NULL CHECK (hire_date = date(hire_date)),
  exit_date   TEXT CHECK (exit_date IS NULL OR (exit_date = date(exit_date) AND exit_date > hire_date)),
  exit_type   TEXT,
  exit_reason TEXT,
  row_version INTEGER NOT NULL DEFAULT 1,
  CHECK ((exit_date IS NULL) = (exit_type IS NULL))
);
CREATE INDEX ix_spell_emp ON employment_spells(employee_id, hire_date);

-- Verbatim copy of employees.csv used only to reconcile DB-derived values. Never read by features.
CREATE TABLE seed_employee_snapshot(
  employee_id TEXT PRIMARY KEY REFERENCES employees(employee_id),
  display_name TEXT, hire_date TEXT, exit_date TEXT, employment_status TEXT, work_country TEXT, office TEXT,
  nationality TEXT, employment_type TEXT, current_org_id TEXT, job_title TEXT, position TEXT, highest_degree TEXT,
  education_months INTEGER, prior_experience_months INTEGER, total_experience_months INTEGER, as_of_date TEXT
);

CREATE TABLE work_location_history(
  location_id  TEXT PRIMARY KEY,
  employee_id  TEXT NOT NULL REFERENCES employees(employee_id),
  work_country TEXT NOT NULL CHECK (work_country IN ('KR','US')),
  office       TEXT NOT NULL,
  valid_from   TEXT NOT NULL CHECK (valid_from = date(valid_from)),
  valid_to     TEXT CHECK (valid_to IS NULL OR (valid_to = date(valid_to) AND valid_to > valid_from)),
  data_source  TEXT NOT NULL
);
CREATE INDEX ix_loc_emp ON work_location_history(employee_id, valid_from);

CREATE TABLE assignments(
  assignment_id   TEXT PRIMARY KEY,
  employee_id     TEXT NOT NULL REFERENCES employees(employee_id),
  org_id          TEXT NOT NULL REFERENCES organizations(org_id),
  assignment_type TEXT NOT NULL CHECK (assignment_type IN ('PRIMARY','CONCURRENT')),
  job_title       TEXT NOT NULL,
  valid_from      TEXT NOT NULL CHECK (valid_from = date(valid_from)),
  valid_to        TEXT CHECK (valid_to IS NULL OR (valid_to = date(valid_to) AND valid_to > valid_from)),
  allocation_pct  INTEGER NOT NULL CHECK (allocation_pct BETWEEN 0 AND 100),
  change_reason   TEXT NOT NULL,
  row_version     INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX ix_asg_emp ON assignments(employee_id, valid_from);
CREATE INDEX ix_asg_org ON assignments(org_id, valid_from);

-- Leadership = SSOT for 직책. Periods without a row are shown blank (decision D1).
CREATE TABLE org_leadership(
  leadership_id TEXT PRIMARY KEY,
  org_id        TEXT NOT NULL REFERENCES organizations(org_id),
  employee_id   TEXT NOT NULL REFERENCES employees(employee_id),
  role          TEXT NOT NULL,
  valid_from    TEXT NOT NULL CHECK (valid_from = date(valid_from)),
  valid_to      TEXT CHECK (valid_to IS NULL OR (valid_to = date(valid_to) AND valid_to > valid_from)),
  UNIQUE (org_id, employee_id, valid_from)
);

CREATE TABLE transfer_events(
  event_id       TEXT PRIMARY KEY,
  employee_id    TEXT NOT NULL REFERENCES employees(employee_id),
  effective_date TEXT NOT NULL CHECK (effective_date = date(effective_date)),
  event_type     TEXT NOT NULL,
  from_org_id    TEXT NOT NULL REFERENCES organizations(org_id),
  to_org_id      TEXT NOT NULL REFERENCES organizations(org_id),
  CHECK (from_org_id <> to_org_id)
);

CREATE TABLE education(
  education_id TEXT PRIMARY KEY,
  employee_id  TEXT NOT NULL REFERENCES employees(employee_id),
  degree       TEXT NOT NULL CHECK (degree IN ('Bachelor','Master','PhD')),
  school_code  TEXT NOT NULL,
  major        TEXT NOT NULL,
  lab_name     TEXT,
  start_date   TEXT NOT NULL CHECK (start_date = date(start_date)),
  end_date     TEXT NOT NULL CHECK (end_date = date(end_date) AND end_date > start_date),
  study_months INTEGER NOT NULL CHECK (study_months >= 0)
);

CREATE TABLE career_history(
  career_id    TEXT PRIMARY KEY,
  employee_id  TEXT NOT NULL REFERENCES employees(employee_id),
  company_code TEXT NOT NULL,
  job_family   TEXT NOT NULL,
  start_date   TEXT NOT NULL CHECK (start_date = date(start_date)),
  end_date     TEXT NOT NULL CHECK (end_date = date(end_date) AND end_date > start_date)
);

-- RESTRICTED. Not exposed without dedicated permission; never in public snapshot.
CREATE TABLE restricted_personal(
  employee_id              TEXT PRIMARY KEY REFERENCES employees(employee_id),
  emergency_contact_name   TEXT,
  emergency_contact_number TEXT,
  emergency_relationship   TEXT,
  family_status            TEXT,
  dependent_children       INTEGER CHECK (dependent_children IS NULL OR dependent_children >= 0),
  veteran_status           TEXT,
  disability_status        TEXT,
  visa_type                TEXT CHECK (visa_type IS NULL OR (visa_type <> '' AND upper(visa_type) <> 'N/A')),
  visa_expiry              TEXT CHECK (visa_expiry IS NULL OR visa_expiry = date(visa_expiry)),
  privacy_class            TEXT NOT NULL,
  row_version              INTEGER NOT NULL DEFAULT 1
);

-- ---------------------------------------------------------------- leave (policy-versioned)
CREATE TABLE leave_types(
  leave_type  TEXT PRIMARY KEY,
  name_ko     TEXT NOT NULL,
  name_en     TEXT NOT NULL,
  restricted  INTEGER NOT NULL DEFAULT 0 CHECK (restricted IN (0,1))  -- e.g. medical detail
);

-- Rules change over time (e.g. parental leave reform) -> new policy version with effective dates.
-- NULL parameter = not yet entered by HR; the system must not invent legal values.
CREATE TABLE leave_policies(
  policy_id        TEXT PRIMARY KEY,
  leave_type       TEXT NOT NULL REFERENCES leave_types(leave_type),
  version_label    TEXT NOT NULL,
  effective_from   TEXT NOT NULL CHECK (effective_from = date(effective_from)),
  effective_to     TEXT CHECK (effective_to IS NULL OR (effective_to = date(effective_to) AND effective_to > effective_from)),
  max_days         INTEGER CHECK (max_days IS NULL OR max_days > 0),
  max_splits       INTEGER CHECK (max_splits IS NULL OR max_splits > 0),
  paid             INTEGER CHECK (paid IS NULL OR paid IN (0,1)),
  include_in_hc    INTEGER NOT NULL DEFAULT 1 CHECK (include_in_hc IN (0,1)),
  evidence_required INTEGER CHECK (evidence_required IS NULL OR evidence_required IN (0,1)),
  note             TEXT,
  data_source      TEXT NOT NULL,
  UNIQUE (leave_type, effective_from)
);

CREATE TABLE leave_records(
  leave_id            TEXT PRIMARY KEY,
  employee_id         TEXT NOT NULL REFERENCES employees(employee_id),
  leave_type          TEXT NOT NULL REFERENCES leave_types(leave_type),
  policy_id           TEXT REFERENCES leave_policies(policy_id),
  start_date          TEXT NOT NULL CHECK (start_date = date(start_date)),
  planned_return_date TEXT NOT NULL CHECK (planned_return_date = date(planned_return_date) AND planned_return_date > start_date),
  actual_return_date  TEXT CHECK (actual_return_date IS NULL OR (actual_return_date = date(actual_return_date) AND actual_return_date > start_date)),
  status              TEXT NOT NULL CHECK (status IN ('REQUESTED','APPROVED','RETURNED','CANCELLED')),
  parent_leave_id     TEXT REFERENCES leave_records(leave_id),   -- extension / split continuation
  split_seq           INTEGER NOT NULL DEFAULT 1 CHECK (split_seq >= 1),
  data_source         TEXT NOT NULL,
  row_version         INTEGER NOT NULL DEFAULT 1,
  CHECK ((status = 'RETURNED') = (actual_return_date IS NOT NULL))
);
CREATE INDEX ix_leave_emp ON leave_records(employee_id, start_date);

-- ---------------------------------------------------------------- compensation
CREATE TABLE fx_rates(
  currency    TEXT NOT NULL,
  valid_from  TEXT NOT NULL CHECK (valid_from = date(valid_from)),
  valid_to    TEXT CHECK (valid_to IS NULL OR (valid_to = date(valid_to) AND valid_to > valid_from)),
  rate_to_krw REAL NOT NULL CHECK (rate_to_krw > 0),
  data_source TEXT NOT NULL,
  PRIMARY KEY (currency, valid_from)
);

CREATE TABLE compensation_history(
  comp_id           TEXT PRIMARY KEY,
  employee_id       TEXT NOT NULL REFERENCES employees(employee_id),
  valid_from        TEXT NOT NULL CHECK (valid_from = date(valid_from)),
  valid_to          TEXT CHECK (valid_to IS NULL OR (valid_to = date(valid_to) AND valid_to > valid_from)),
  currency          TEXT NOT NULL CHECK (currency IN ('KRW','USD')),
  annual_base       INTEGER NOT NULL CHECK (annual_base >= 0),
  annual_pbb_target INTEGER NOT NULL CHECK (annual_pbb_target >= 0),
  row_version       INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX ix_comp_emp ON compensation_history(employee_id, valid_from);

CREATE TABLE stock_grants(
  grant_id                     TEXT PRIMARY KEY,
  employee_id                  TEXT NOT NULL REFERENCES employees(employee_id),
  grant_date                   TEXT NOT NULL CHECK (grant_date = date(grant_date)),
  shares_granted               INTEGER NOT NULL CHECK (shares_granted > 0),
  exercise_price_usd           REAL NOT NULL CHECK (exercise_price_usd >= 0),
  cliff_months                 INTEGER NOT NULL CHECK (cliff_months >= 0),
  vesting_months               INTEGER NOT NULL CHECK (vesting_months > 0),
  grant_status                 TEXT NOT NULL CHECK (grant_status IN ('ACTIVE','TERMINATED')),
  seed_vested_shares_at_cutoff INTEGER NOT NULL,
  seed_as_of_date              TEXT NOT NULL,
  CHECK (seed_vested_shares_at_cutoff BETWEEN 0 AND shares_granted)
);

CREATE TABLE stock_transactions(
  transaction_id   TEXT PRIMARY KEY,
  grant_id         TEXT NOT NULL REFERENCES stock_grants(grant_id),
  transaction_date TEXT NOT NULL CHECK (transaction_date = date(transaction_date)),
  type             TEXT NOT NULL CHECK (type IN ('EXERCISE','CANCEL','ADJUST')),
  shares           INTEGER NOT NULL CHECK (shares <> 0),
  note             TEXT
);

-- ---------------------------------------------------------------- recruiting
CREATE TABLE requisitions(
  requisition_id        TEXT PRIMARY KEY,
  plan_id               TEXT NOT NULL,
  org_id                TEXT NOT NULL REFERENCES organizations(org_id),
  job_title             TEXT NOT NULL,
  work_country          TEXT NOT NULL CHECK (work_country IN ('KR','US')),
  approved_date         TEXT NOT NULL CHECK (approved_date = date(approved_date)),
  target_start_date     TEXT NOT NULL CHECK (target_start_date = date(target_start_date)),
  status                TEXT NOT NULL CHECK (status IN ('Sourcing','Interview','Offer','Accepted','Filled','Cancelled')),
  priority              TEXT NOT NULL,
  filled_employee_id    TEXT UNIQUE REFERENCES employees(employee_id),
  accepted_candidate_id TEXT REFERENCES candidates(candidate_id) DEFERRABLE INITIALLY DEFERRED,
  expected_start_date   TEXT CHECK (expected_start_date IS NULL OR expected_start_date = date(expected_start_date)),
  annual_base_budget_krw INTEGER NOT NULL CHECK (annual_base_budget_krw >= 0),
  row_version           INTEGER NOT NULL DEFAULT 1,
  CHECK (status NOT IN ('Accepted','Filled') OR accepted_candidate_id IS NOT NULL),
  CHECK ((status = 'Filled') = (filled_employee_id IS NOT NULL))
);

CREATE TABLE candidates(
  candidate_id     TEXT PRIMARY KEY,
  requisition_id   TEXT NOT NULL REFERENCES requisitions(requisition_id),
  channel          TEXT NOT NULL,
  application_date TEXT NOT NULL CHECK (application_date = date(application_date)),
  current_stage    TEXT NOT NULL CHECK (current_stage IN ('Applied','Screen','Interview','Offer','Accepted','Joined','Rejected','Withdrawn'))
);

CREATE TABLE candidate_stage_events(
  stage_event_id TEXT PRIMARY KEY,
  candidate_id   TEXT NOT NULL REFERENCES candidates(candidate_id),
  requisition_id TEXT NOT NULL REFERENCES requisitions(requisition_id),
  stage          TEXT NOT NULL CHECK (stage IN ('Applied','Screen','Interview','Offer','Accepted','Joined','Rejected','Withdrawn')),
  event_date     TEXT NOT NULL CHECK (event_date = date(event_date))
);
CREATE INDEX ix_cse_cand ON candidate_stage_events(candidate_id, event_date);

CREATE TABLE planned_events(
  event_id        TEXT PRIMARY KEY,
  event_type      TEXT NOT NULL CHECK (event_type IN ('Planned hire','Planned exit')),
  effective_date  TEXT NOT NULL CHECK (effective_date = date(effective_date)),
  employee_id     TEXT REFERENCES employees(employee_id),
  requisition_id  TEXT UNIQUE REFERENCES requisitions(requisition_id),
  org_id          TEXT NOT NULL REFERENCES organizations(org_id),
  headcount_delta INTEGER NOT NULL CHECK (headcount_delta IN (1,-1)),
  certainty       TEXT NOT NULL,
  status          TEXT NOT NULL CHECK (status IN ('Scheduled','Completed','Cancelled')),
  CHECK (event_type <> 'Planned hire' OR (requisition_id IS NOT NULL AND headcount_delta = 1)),
  CHECK (event_type <> 'Planned exit' OR (employee_id IS NOT NULL AND headcount_delta = -1))
);

-- ---------------------------------------------------------------- reference
CREATE TABLE metric_definitions(
  metric_id TEXT PRIMARY KEY, metric_name TEXT NOT NULL, calculation TEXT NOT NULL,
  source_tables TEXT NOT NULL, unit TEXT NOT NULL, limitation TEXT
);
CREATE TABLE quality_test_cases(
  test_id TEXT PRIMARY KEY, table_name TEXT NOT NULL, rule TEXT NOT NULL, mutation TEXT NOT NULL, expected TEXT NOT NULL
);
