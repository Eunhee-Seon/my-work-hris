-- 0019 Executive Report snapshots and the weekly email bookkeeping (ANALYTICS_REPORT_DESIGN.md §4, §7, §8).
-- report_runs freezes the exec_dashboard() result for one as-of date so the web report and the email show the same numbers.
-- The email side only records: recipients, a schedule, and one log row per (run, recipient) — UNIQUE stops a double send.
-- No sender is configured here; the demo writes DRY_RUN rows only. Nothing existing is changed.

CREATE TABLE report_runs(
  run_id        TEXT PRIMARY KEY,
  kind          TEXT NOT NULL CHECK (kind IN ('EXEC_WEEKLY')),
  as_of_date    TEXT NOT NULL,
  payload_json  TEXT NOT NULL,                 -- aggregates only (no names, no personal pay)
  sha256        TEXT NOT NULL,
  created_by    TEXT NOT NULL,
  created_at    TEXT NOT NULL
);
CREATE INDEX ix_report_runs_kind_date ON report_runs(kind, as_of_date);
CREATE TRIGGER trg_report_runs_no_update BEFORE UPDATE ON report_runs BEGIN SELECT RAISE(ABORT, 'report runs are immutable'); END;
CREATE TRIGGER trg_report_runs_no_delete BEFORE DELETE ON report_runs BEGIN SELECT RAISE(ABORT, 'report runs are immutable'); END;

CREATE TABLE email_recipients(
  recipient_id  INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id       TEXT REFERENCES users(user_id),
  email         TEXT,
  kind          TEXT NOT NULL DEFAULT 'EXEC_WEEKLY' CHECK (kind IN ('EXEC_WEEKLY')),
  active        INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0,1)),
  valid_from    TEXT NOT NULL,
  valid_to      TEXT,
  created_by    TEXT NOT NULL,
  created_at    TEXT NOT NULL,
  CHECK (user_id IS NOT NULL OR email IS NOT NULL)
);

CREATE TABLE email_schedules(
  kind          TEXT PRIMARY KEY CHECK (kind IN ('EXEC_WEEKLY')),
  weekday       INTEGER NOT NULL CHECK (weekday BETWEEN 0 AND 6),     -- 0 = Monday
  hhmm          TEXT NOT NULL CHECK (hhmm GLOB '[0-2][0-9]:[0-5][0-9]'),
  tz            TEXT NOT NULL,
  enabled       INTEGER NOT NULL DEFAULT 0 CHECK (enabled IN (0,1)),
  updated_by    TEXT NOT NULL,
  updated_at    TEXT NOT NULL
);

CREATE TABLE email_send_log(
  log_id        INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id        TEXT NOT NULL REFERENCES report_runs(run_id),
  recipient_id  INTEGER NOT NULL REFERENCES email_recipients(recipient_id),
  status        TEXT NOT NULL CHECK (status IN ('DRY_RUN', 'SENT', 'FAILED')),
  error         TEXT,
  sent_by       TEXT NOT NULL,
  sent_at       TEXT NOT NULL,
  UNIQUE(run_id, recipient_id)
);
