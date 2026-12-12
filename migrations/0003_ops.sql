-- 0003 operations: users/roles/sessions, audit, certificates, imports, actions, snapshots, quality.

CREATE TABLE users(
  user_id       TEXT PRIMARY KEY,
  login         TEXT NOT NULL UNIQUE,
  display_name  TEXT NOT NULL,
  employee_id   TEXT REFERENCES employees(employee_id),
  password_hash TEXT NOT NULL,             -- scrypt$N$r$p$salt$hash
  is_active     INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0,1)),
  created_at    TEXT NOT NULL
);
-- scope: 'ALL' | 'ORG:<org_id>' (org subtree) | 'SELF'
CREATE TABLE role_assignments(
  user_id    TEXT NOT NULL REFERENCES users(user_id),
  role       TEXT NOT NULL CHECK (role IN ('HR_ADMIN','HR_OPS','COMP_HR','RECRUITER','MANAGER','EXEC_FINANCE','EMPLOYEE','PUBLIC')),
  scope      TEXT NOT NULL CHECK (scope = 'ALL' OR scope = 'SELF' OR scope GLOB 'ORG:*'),
  valid_from TEXT NOT NULL CHECK (valid_from = date(valid_from)),
  valid_to   TEXT CHECK (valid_to IS NULL OR valid_to > valid_from),
  PRIMARY KEY (user_id, role, scope)
);
CREATE TABLE sessions(
  session_hash TEXT PRIMARY KEY,           -- sha256 of the cookie token; raw token never stored
  user_id      TEXT NOT NULL REFERENCES users(user_id),
  created_at   TEXT NOT NULL,
  expires_at   TEXT NOT NULL,
  revoked_at   TEXT
);

CREATE TABLE audit_logs(
  audit_id       INTEGER PRIMARY KEY AUTOINCREMENT,
  actor_user_id  TEXT,
  action         TEXT NOT NULL,
  entity         TEXT NOT NULL,
  entity_id      TEXT,
  before_json    TEXT,
  after_json     TEXT,
  reason         TEXT,
  recorded_at    TEXT NOT NULL,
  correlation_id TEXT NOT NULL
);
CREATE INDEX ix_audit_entity ON audit_logs(entity, entity_id);

CREATE TABLE certificate_requests(
  request_id         TEXT PRIMARY KEY,
  employee_id        TEXT NOT NULL REFERENCES employees(employee_id),
  type               TEXT NOT NULL CHECK (type IN ('EMPLOYMENT','CAREER')),
  purpose            TEXT NOT NULL,
  language           TEXT NOT NULL CHECK (language IN ('KO','EN')),
  period_start       TEXT CHECK (period_start IS NULL OR period_start = date(period_start)),
  period_end         TEXT CHECK (period_end IS NULL OR period_end = date(period_end)),
  include_concurrent INTEGER NOT NULL DEFAULT 0 CHECK (include_concurrent IN (0,1)),
  show_leave_status  INTEGER NOT NULL DEFAULT 0 CHECK (show_leave_status IN (0,1)),
  status             TEXT NOT NULL CHECK (status IN ('REQUESTED','APPROVED','REJECTED','ISSUED','CANCELLED')),
  requester_user_id  TEXT NOT NULL REFERENCES users(user_id),
  requested_at       TEXT NOT NULL,
  reviewer_user_id   TEXT REFERENCES users(user_id),
  reviewed_at        TEXT,
  decision_reason    TEXT,
  row_version        INTEGER NOT NULL DEFAULT 1,
  CHECK (status <> 'REJECTED' OR decision_reason IS NOT NULL),
  CHECK (period_start IS NULL OR period_end IS NULL OR period_end >= period_start)
);
CREATE TABLE certificate_issues(
  issue_id          TEXT PRIMARY KEY,
  request_id        TEXT NOT NULL REFERENCES certificate_requests(request_id),
  certificate_no    TEXT NOT NULL UNIQUE,
  issued_at         TEXT NOT NULL,
  issuer_user_id    TEXT NOT NULL REFERENCES users(user_id),
  payload_json      TEXT NOT NULL,
  template_version  TEXT NOT NULL,
  document_hash     TEXT NOT NULL,
  status            TEXT NOT NULL CHECK (status IN ('ISSUED','REVOKED','SUPERSEDED')),
  replaces_issue_id TEXT REFERENCES certificate_issues(issue_id),
  revoked_at        TEXT,
  reason            TEXT,
  CHECK ((status = 'REVOKED') = (revoked_at IS NOT NULL))
);

CREATE TABLE import_batches(
  batch_id         TEXT PRIMARY KEY,
  module           TEXT NOT NULL,
  file_name        TEXT NOT NULL,
  file_hash        TEXT NOT NULL,
  template_version TEXT NOT NULL,
  status           TEXT NOT NULL CHECK (status IN ('UPLOADED','VALIDATED','FAILED','COMMITTED','CANCELLED')),
  actor_user_id    TEXT NOT NULL REFERENCES users(user_id),
  row_count        INTEGER NOT NULL DEFAULT 0,
  error_count      INTEGER NOT NULL DEFAULT 0,
  created_at       TEXT NOT NULL,
  committed_at     TEXT,
  correlation_id   TEXT
);
-- same file cannot be committed twice to the same module
CREATE UNIQUE INDEX ux_import_committed ON import_batches(module, file_hash) WHERE status = 'COMMITTED';
CREATE TABLE import_rows(
  batch_id        TEXT NOT NULL REFERENCES import_batches(batch_id),
  row_no          INTEGER NOT NULL,
  entity_key      TEXT,
  action          TEXT NOT NULL CHECK (action IN ('NEW','UPDATE','SAME','ERROR')),
  payload_json    TEXT NOT NULL,
  validation_json TEXT,
  PRIMARY KEY (batch_id, row_no)
);

CREATE TABLE hr_actions(
  action_id      TEXT PRIMARY KEY,
  title          TEXT NOT NULL,
  source_metric  TEXT,
  source_version TEXT,
  owner_user_id  TEXT REFERENCES users(user_id),
  due_date       TEXT CHECK (due_date IS NULL OR due_date = date(due_date)),
  status         TEXT NOT NULL CHECK (status IN ('OPEN','IN_PROGRESS','DONE','CANCELLED')),
  evidence       TEXT,
  created_at     TEXT NOT NULL
);

CREATE TABLE quality_runs(
  run_id          TEXT PRIMARY KEY,
  as_of_date      TEXT NOT NULL,
  ruleset_version TEXT NOT NULL,
  ran_at          TEXT NOT NULL,
  fail_count      INTEGER NOT NULL,
  warn_count      INTEGER NOT NULL
);
CREATE TABLE quality_results(
  run_id      TEXT NOT NULL REFERENCES quality_runs(run_id),
  rule_id     TEXT NOT NULL,
  description TEXT NOT NULL,
  severity    TEXT NOT NULL CHECK (severity IN ('FAIL','WARN','INFO')),
  status      TEXT NOT NULL CHECK (status IN ('PASS','FAIL','WARN','INFO')),
  error_count INTEGER NOT NULL,
  sample_json TEXT NOT NULL,
  PRIMARY KEY (run_id, rule_id)
);

CREATE TABLE snapshot_runs(
  run_id             TEXT PRIMARY KEY,
  as_of_date         TEXT NOT NULL,
  definition_version TEXT NOT NULL,
  created_at         TEXT NOT NULL,
  status             TEXT NOT NULL CHECK (status IN ('PUBLISHED','FAILED')),
  quality_run_id     TEXT REFERENCES quality_runs(run_id),
  verify_json        TEXT NOT NULL,
  payload_json       TEXT NOT NULL      -- aggregates only; no personal rows, no raw pay
);
