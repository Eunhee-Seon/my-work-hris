-- Synthetic V2 demo: fictional gender on the V2 profile (empty in the baseline profile; the source data has no gender field).
-- Personal attribute: shown with the restricted personal fields; aggregates are suppressed for small groups.
ALTER TABLE employee_profiles ADD COLUMN gender TEXT CHECK (gender IS NULL OR gender IN ('F','M'));
