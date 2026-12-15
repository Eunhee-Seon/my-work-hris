-- 0013 Review calibration: proposed grade (evaluator) and calibrated grade (calibration meeting) per review, kept apart from
-- performance_reviews.final_grade, which is only written when a review is finalized. Plus an optional reference distribution per year
-- (entered by HR; shown for comparison only, never enforced).

CREATE TABLE review_calibrations(
  review_id        TEXT PRIMARY KEY REFERENCES performance_reviews(review_id),
  proposed_grade   TEXT CHECK (proposed_grade IS NULL OR proposed_grade IN ('S','A','B','C','D')),
  calibrated_grade TEXT CHECK (calibrated_grade IS NULL OR calibrated_grade IN ('S','A','B','C','D')),
  note             TEXT,
  updated_by       TEXT NOT NULL,
  updated_at       TEXT NOT NULL
);

CREATE TABLE review_calibration_guides(
  year       INTEGER PRIMARY KEY CHECK (year BETWEEN 2000 AND 2100),
  guide_json TEXT NOT NULL CHECK (json_valid(guide_json)),   -- {"S": 10, "A": 25, ...} percent of reviewees, HR input
  updated_by TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
