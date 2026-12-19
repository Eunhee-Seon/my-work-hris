-- Real email delivery log (Phase 9 sending). email_send_log (0019) stays as the dry-run record of the web button.
-- mode TEST = a single address given on the command line (address kept only as a hash); LIVE = active email_recipients.
-- One SENT row per (week, mode, address) unless it is a resend with a reason. Append-only.
CREATE TABLE email_deliveries(
  delivery_id   INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id        TEXT NOT NULL REFERENCES report_runs(run_id),
  week_start    TEXT NOT NULL,
  mode          TEXT NOT NULL CHECK (mode IN ('TEST', 'LIVE')),
  recipient_id  INTEGER REFERENCES email_recipients(recipient_id),
  to_hash       TEXT NOT NULL,                 -- sha256 of the lower-cased address
  view_as       TEXT,                          -- whose permissions the body was rendered with
  status        TEXT NOT NULL CHECK (status IN ('SENT', 'FAILED')),
  attempts      INTEGER NOT NULL,
  error         TEXT,
  message_id    TEXT,
  resend_reason TEXT,
  sent_by       TEXT NOT NULL,
  sent_at       TEXT NOT NULL
);
CREATE UNIQUE INDEX ux_email_deliveries_once ON email_deliveries(week_start, mode, to_hash) WHERE status = 'SENT' AND resend_reason IS NULL;
CREATE TRIGGER trg_email_deliveries_no_update BEFORE UPDATE ON email_deliveries BEGIN SELECT RAISE(ABORT, 'delivery log is append-only'); END;
CREATE TRIGGER trg_email_deliveries_no_delete BEFORE DELETE ON email_deliveries BEGIN SELECT RAISE(ABORT, 'delivery log is append-only'); END;
