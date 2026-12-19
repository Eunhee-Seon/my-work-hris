-- 0020 Forecast log (인사 전망 · 사전 대응). Headcount forecasts are written when an Executive Report run is frozen and are
-- never changed, so they can be compared with what actually happened once the target date passes. Nothing existing is changed.

CREATE TABLE forecast_log(
  log_id          INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id          TEXT,                          -- report_runs.run_id that froze it (NULL if logged by hand)
  as_of_date      TEXT NOT NULL,                 -- data date the forecast was made from
  metric          TEXT NOT NULL CHECK (metric IN ('HC')),
  scope           TEXT NOT NULL,                 -- 'ALL' or a 본부 org_id
  scope_name      TEXT NOT NULL,
  horizon_months  INTEGER NOT NULL,
  target_date     TEXT NOT NULL,
  method          TEXT NOT NULL CHECK (method IN ('TREND','CONFIRMED')),
  value           REAL NOT NULL,
  low             REAL,
  high            REAL,
  created_by      TEXT NOT NULL,
  created_at      TEXT NOT NULL,
  UNIQUE(as_of_date, metric, scope, horizon_months, method)
);
CREATE INDEX ix_forecast_log_target ON forecast_log(target_date);
CREATE TRIGGER trg_forecast_log_no_update BEFORE UPDATE ON forecast_log BEGIN SELECT RAISE(ABORT, 'forecast log is append-only'); END;
CREATE TRIGGER trg_forecast_log_no_delete BEFORE DELETE ON forecast_log BEGIN SELECT RAISE(ABORT, 'forecast log is append-only'); END;
