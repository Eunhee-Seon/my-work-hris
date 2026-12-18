-- 0017 Grade decision history per review: self-assessment -> leader (evaluator) -> calibration round 1, 2, ... -> final.
-- review_calibrations keeps the current value of each step; review_grade_steps keeps every entry and is append-only.

ALTER TABLE review_calibrations ADD COLUMN self_grade TEXT CHECK (self_grade IS NULL OR self_grade IN ('S','A','B','C','D'));

CREATE TABLE review_grade_steps(
  step_id     INTEGER PRIMARY KEY AUTOINCREMENT,
  review_id   TEXT NOT NULL REFERENCES performance_reviews(review_id),
  stage       TEXT NOT NULL CHECK (stage IN ('SELF','LEADER','CALIBRATION','FINAL')),
  round_no    INTEGER NOT NULL DEFAULT 1 CHECK (round_no >= 1),   -- calibration round (1차, 2차 ...); 1 for other stages
  grade       TEXT CHECK (grade IS NULL OR grade IN ('S','A','B','C','D')),   -- NULL = entry cleared
  note        TEXT,
  entered_by  TEXT NOT NULL,
  entered_at  TEXT NOT NULL
);
CREATE INDEX ix_review_grade_steps_review ON review_grade_steps(review_id, step_id);
CREATE TRIGGER trg_review_grade_steps_no_update BEFORE UPDATE ON review_grade_steps BEGIN SELECT RAISE(ABORT, 'review_grade_steps is append-only'); END;
CREATE TRIGGER trg_review_grade_steps_no_delete BEFORE DELETE ON review_grade_steps BEGIN SELECT RAISE(ABORT, 'review_grade_steps is append-only'); END;
