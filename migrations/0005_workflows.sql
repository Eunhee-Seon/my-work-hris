-- 0005 Core HR change requests (request -> approve -> atomic apply), certificate numbering, decisions of 2026-12-12 (2nd).

CREATE TABLE hr_change_requests(
  request_id      TEXT PRIMARY KEY,
  type            TEXT NOT NULL CHECK (type IN ('HIRE','TERMINATE','TRANSFER','LEAVE_START','LEAVE_RETURN','COMP_CHANGE')),
  employee_id     TEXT REFERENCES employees(employee_id),
  payload_json    TEXT NOT NULL,
  status          TEXT NOT NULL CHECK (status IN ('PENDING','APPLIED','REJECTED','FAILED','CANCELLED')),
  requested_by    TEXT NOT NULL REFERENCES users(user_id),
  requested_at    TEXT NOT NULL,
  decided_by      TEXT REFERENCES users(user_id),
  decided_at      TEXT,
  decision_reason TEXT,
  result_json     TEXT,
  correlation_id  TEXT NOT NULL,
  CHECK (status <> 'REJECTED' OR decision_reason IS NOT NULL),
  CHECK (decided_by IS NULL OR decided_by <> requested_by)      -- four-eyes
);
CREATE TRIGGER trg_nodelete_hr_change_requests BEFORE DELETE ON hr_change_requests
BEGIN SELECT RAISE(ABORT, 'NO_DELETE: hr_change_requests rows are never deleted; close or cancel instead'); END;

CREATE TABLE certificate_sequences(
  year     INTEGER PRIMARY KEY,
  last_seq INTEGER NOT NULL
);

INSERT INTO app_settings(key, value, description, source) VALUES
 ('hr_org_level', 'TEAM', 'HR은 팀 단위 조직. NX0095 직책은 Team Lead(employees.csv의 Group Lead는 시드 표기 오류)', 'USER_DECISION_2026-12-12'),
 ('base_includes_fixed_ot_hours_per_week', '12', '급여(기본 연봉)에 주 12시간 한도의 고정 OT 포함. 초과 OT는 별도 정산 대상', 'USER_DECISION_2026-12-12'),
 ('min_group_size_sensitive', '5', '보상·평가 집계 최소 인원. 미만은 억제(보완 억제 포함)', 'DESIGN_01'),
 ('cert_template_version', 'DEMO-A4-v1', '증명서 템플릿 버전(가상, 법적 효력 없음)', 'DESIGN_01');
