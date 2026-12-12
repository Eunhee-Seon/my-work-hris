-- 0002 extension domains: performance, pay-outs, research, L&D/compliance, attendance.
-- Seed "status=SYNTHETIC" values are split: business status vs data_source.

CREATE TABLE performance_reviews(
  review_id         TEXT PRIMARY KEY,
  employee_id       TEXT NOT NULL REFERENCES employees(employee_id),
  year              INTEGER NOT NULL CHECK (year BETWEEN 2000 AND 2100),
  status            TEXT NOT NULL CHECK (status IN ('DRAFT','IN_REVIEW','CALIBRATION','FINAL')),
  final_grade       TEXT CHECK (final_grade IS NULL OR final_grade IN ('S','A','B','C','D')),
  performance_score INTEGER CHECK (performance_score IS NULL OR performance_score BETWEEN 1 AND 5),
  competency_score  INTEGER CHECK (competency_score IS NULL OR competency_score BETWEEN 1 AND 5),
  finalized_date    TEXT CHECK (finalized_date IS NULL OR finalized_date = date(finalized_date)),
  note              TEXT,
  revision_no       INTEGER NOT NULL DEFAULT 0 CHECK (revision_no >= 0),
  data_source       TEXT NOT NULL,
  UNIQUE (employee_id, year),
  CHECK ((status = 'FINAL') = (final_grade IS NOT NULL)),
  CHECK ((status = 'FINAL') = (finalized_date IS NOT NULL))
);

-- A FINAL review may only change together with a matching approved revision row (correction history).
CREATE TABLE performance_review_revisions(
  review_id    TEXT NOT NULL REFERENCES performance_reviews(review_id),
  revision_no  INTEGER NOT NULL CHECK (revision_no >= 1),
  before_json  TEXT NOT NULL,
  after_json   TEXT NOT NULL,
  reason       TEXT NOT NULL,
  approved_by  TEXT NOT NULL,
  approved_at  TEXT NOT NULL,
  PRIMARY KEY (review_id, revision_no)
);

CREATE TABLE performance_goals(
  goal_id    TEXT PRIMARY KEY,
  review_id  TEXT NOT NULL REFERENCES performance_reviews(review_id),
  goal_name  TEXT NOT NULL,
  unit       TEXT NOT NULL,
  target     REAL NOT NULL,
  actual     REAL,
  weight_pct REAL NOT NULL CHECK (weight_pct > 0 AND weight_pct <= 100)
);

-- Actual (synthetic) payout, distinct from compensation_history.annual_pbb_target.
-- Eligibility policy (decision D3): employed on Jan 1 of (review year + 1). Checked by quality rule BONUS_ELIGIBILITY.
CREATE TABLE bonus_payments(
  payment_id     TEXT PRIMARY KEY,
  employee_id    TEXT NOT NULL REFERENCES employees(employee_id),
  review_id      TEXT NOT NULL UNIQUE REFERENCES performance_reviews(review_id),
  payment_date   TEXT NOT NULL CHECK (payment_date = date(payment_date)),
  currency       TEXT NOT NULL CHECK (currency IN ('KRW','USD')),
  amount         INTEGER NOT NULL CHECK (amount >= 0),
  payment_status TEXT NOT NULL CHECK (payment_status IN ('SCHEDULED','PAID','CANCELLED')),
  data_source    TEXT NOT NULL
);

-- ---------------------------------------------------------------- research
CREATE TABLE patents(
  patent_id           TEXT PRIMARY KEY,
  title               TEXT NOT NULL,
  jurisdiction        TEXT NOT NULL,
  synthetic_reference TEXT NOT NULL UNIQUE,
  filed_date          TEXT NOT NULL CHECK (filed_date = date(filed_date)),
  registered_date     TEXT CHECK (registered_date IS NULL OR (registered_date = date(registered_date) AND registered_date >= filed_date)),
  status              TEXT NOT NULL CHECK (status IN ('PENDING','REGISTERED','ABANDONED')),
  CHECK ((status = 'REGISTERED') = (registered_date IS NOT NULL))
);
CREATE TABLE patent_inventors(
  patent_id      TEXT NOT NULL REFERENCES patents(patent_id),
  employee_id    TEXT NOT NULL REFERENCES employees(employee_id),
  inventor_order INTEGER NOT NULL CHECK (inventor_order >= 1),
  PRIMARY KEY (patent_id, employee_id),
  UNIQUE (patent_id, inventor_order)
);
CREATE TABLE publications(
  publication_id TEXT PRIMARY KEY,
  title          TEXT NOT NULL,
  venue          TEXT NOT NULL,
  published_date TEXT NOT NULL CHECK (published_date = date(published_date)),
  type           TEXT NOT NULL
);
CREATE TABLE publication_authors(
  publication_id TEXT NOT NULL REFERENCES publications(publication_id),
  employee_id    TEXT NOT NULL REFERENCES employees(employee_id),
  author_order   INTEGER NOT NULL CHECK (author_order >= 1),
  PRIMARY KEY (publication_id, employee_id),
  UNIQUE (publication_id, author_order)
);
CREATE TABLE research_projects(
  project_id TEXT PRIMARY KEY,
  name       TEXT NOT NULL,
  start_date TEXT NOT NULL CHECK (start_date = date(start_date)),
  end_date   TEXT CHECK (end_date IS NULL OR (end_date = date(end_date) AND end_date > start_date)),
  status     TEXT NOT NULL CHECK (status IN ('PLANNED','ACTIVE','CLOSED'))
);
CREATE TABLE project_members(
  project_id  TEXT NOT NULL REFERENCES research_projects(project_id),
  employee_id TEXT NOT NULL REFERENCES employees(employee_id),
  start_date  TEXT NOT NULL CHECK (start_date = date(start_date)),
  end_date    TEXT CHECK (end_date IS NULL OR (end_date = date(end_date) AND end_date > start_date)),
  role        TEXT NOT NULL,
  PRIMARY KEY (project_id, employee_id, start_date)
);

-- ---------------------------------------------------------------- L&D / compliance
CREATE TABLE employee_skills(
  employee_id TEXT NOT NULL REFERENCES employees(employee_id),
  skill       TEXT NOT NULL,
  level       INTEGER NOT NULL CHECK (level BETWEEN 1 AND 5),
  verified    INTEGER NOT NULL DEFAULT 0 CHECK (verified IN (0,1)),
  data_source TEXT NOT NULL,
  PRIMARY KEY (employee_id, skill)
);
CREATE TABLE training_history(
  training_id    TEXT PRIMARY KEY,
  employee_id    TEXT NOT NULL REFERENCES employees(employee_id),
  course         TEXT NOT NULL,
  completed_date TEXT NOT NULL CHECK (completed_date = date(completed_date)),
  hours          REAL NOT NULL CHECK (hours >= 0),
  status         TEXT NOT NULL CHECK (status IN ('ENROLLED','COMPLETED','DROPPED')),
  data_source    TEXT NOT NULL
);
CREATE TABLE certifications(
  certification_id TEXT PRIMARY KEY,
  employee_id      TEXT NOT NULL REFERENCES employees(employee_id),
  name             TEXT NOT NULL,
  issued_date      TEXT NOT NULL CHECK (issued_date = date(issued_date)),
  expiry_date      TEXT CHECK (expiry_date IS NULL OR (expiry_date = date(expiry_date) AND expiry_date > issued_date)),
  data_source      TEXT NOT NULL      -- validity is derived from dates, not stored
);
-- RESTRICTED. Fictional; no legal service-period calculation.
CREATE TABLE military_service(
  service_id       TEXT PRIMARY KEY,
  employee_id      TEXT NOT NULL REFERENCES employees(employee_id),
  start_date       TEXT NOT NULL CHECK (start_date = date(start_date)),
  planned_end_date TEXT NOT NULL CHECK (planned_end_date = date(planned_end_date) AND planned_end_date > start_date),
  service_status   TEXT CHECK (service_status IS NULL OR service_status IN ('SERVING','COMPLETED','TERMINATED')),
  note             TEXT,
  data_source      TEXT NOT NULL
);
CREATE TABLE attendance_monthly(
  employee_id        TEXT NOT NULL REFERENCES employees(employee_id),
  month              TEXT NOT NULL CHECK (length(month) = 7 AND date(month || '-01') IS NOT NULL),
  scheduled_weekdays INTEGER NOT NULL CHECK (scheduled_weekdays >= 0),
  worked_days        INTEGER NOT NULL CHECK (worked_days >= 0),
  leave_days         INTEGER NOT NULL CHECK (leave_days >= 0),
  overtime_hours     REAL NOT NULL CHECK (overtime_hours >= 0),
  is_partial_month   INTEGER NOT NULL CHECK (is_partial_month IN (0,1)),
  data_source        TEXT NOT NULL,
  PRIMARY KEY (employee_id, month),
  CHECK (worked_days + leave_days = scheduled_weekdays)
);
