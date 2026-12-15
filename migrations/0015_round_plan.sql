-- 0015 Salary round plan: position base rate + grade add-on (both entered by HR per round, no defaults) and an extra pool
-- distributed person by person. Lines keep the components; new_base stays the single value that is applied on approval.

ALTER TABLE salary_rounds ADD COLUMN plan_json TEXT CHECK (plan_json IS NULL OR json_valid(plan_json));   -- {"position": {...}, "grade_bonus": {...}}
ALTER TABLE salary_rounds ADD COLUMN extra_pool_krw INTEGER CHECK (extra_pool_krw IS NULL OR extra_pool_krw >= 0);
ALTER TABLE salary_round_lines ADD COLUMN base_pct REAL CHECK (base_pct IS NULL OR base_pct BETWEEN -20 AND 50);   -- position + grade add-on, %
ALTER TABLE salary_round_lines ADD COLUMN extra_amount INTEGER CHECK (extra_amount IS NULL OR extra_amount >= 0);  -- extra pool share, line currency
