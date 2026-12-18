-- 0016 Year-end headcount targets (전사 + 본부/직속 단위) entered by the HR lead, kept as history: a change closes the live row
-- (superseded_at) and inserts a new one with a reason. No defaults. Pace settings = the method the team uses as its meeting basis.

CREATE TABLE headcount_targets(
  target_id      INTEGER PRIMARY KEY AUTOINCREMENT,
  year           INTEGER NOT NULL CHECK (year BETWEEN 2000 AND 2100),
  org_id         TEXT REFERENCES organizations(org_id),          -- NULL = company total
  target_hc      INTEGER NOT NULL CHECK (target_hc >= 0),
  note           TEXT,
  change_reason  TEXT,                                            -- required for every row after the first of (year, org)
  set_by         TEXT NOT NULL,
  set_at         TEXT NOT NULL,
  superseded_at  TEXT
);
CREATE UNIQUE INDEX ux_headcount_targets_live ON headcount_targets(year, COALESCE(org_id, '*')) WHERE superseded_at IS NULL;

CREATE TABLE headcount_pace_settings(
  year          INTEGER PRIMARY KEY,
  basis_method  TEXT NOT NULL CHECK (basis_method IN ('RECENT12', 'SEASONAL')),
  updated_by    TEXT NOT NULL,
  updated_at    TEXT NOT NULL
);
