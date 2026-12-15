-- 0014 Recruiting cost detail: category (headhunter fee, platform, job ad, subscription, event, referral bonus ...),
-- referrer for internal-referral bonuses, event name and service period. New columns only; existing rows stay as they are
-- (their category is shown as inferred from type / channel / contract, never written back).

ALTER TABLE recruit_costs ADD COLUMN cost_category TEXT CHECK (cost_category IS NULL OR cost_category IN
  ('AGENCY_FEE','PLATFORM_FEE','JOB_AD','SUBSCRIPTION','EVENT','REFERRAL_BONUS','UNIVERSITY','OTHER'));
ALTER TABLE recruit_costs ADD COLUMN referrer_employee_id TEXT REFERENCES employees(employee_id);
ALTER TABLE recruit_costs ADD COLUMN event_name TEXT;
ALTER TABLE recruit_costs ADD COLUMN period_start TEXT CHECK (period_start IS NULL OR period_start = date(period_start));
ALTER TABLE recruit_costs ADD COLUMN period_end TEXT CHECK (period_end IS NULL OR period_end = date(period_end));
