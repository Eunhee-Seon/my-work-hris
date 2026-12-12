-- 0006 V2 Core HRIS: org reorganisation requests, English name, record-edit channel.
-- hr_change_requests.type CHECK must grow -> SQLite needs a table rebuild (rows copied 1:1, trigger recreated).

CREATE TABLE hr_change_requests_v2(
  request_id      TEXT PRIMARY KEY,
  type            TEXT NOT NULL CHECK (type IN ('HIRE','TERMINATE','TRANSFER','LEAVE_START','LEAVE_RETURN','COMP_CHANGE','ORG_REORG')),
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
INSERT INTO hr_change_requests_v2 SELECT * FROM hr_change_requests;
DROP TRIGGER trg_nodelete_hr_change_requests;
DROP TABLE hr_change_requests;
ALTER TABLE hr_change_requests_v2 RENAME TO hr_change_requests;
CREATE TRIGGER trg_nodelete_hr_change_requests BEFORE DELETE ON hr_change_requests
BEGIN SELECT RAISE(ABORT, 'NO_DELETE: hr_change_requests rows are never deleted; close or cancel instead'); END;
CREATE INDEX ix_hcr_status ON hr_change_requests(status, requested_at);

-- English name (directory / certificates EN). Nullable: seed has none.
ALTER TABLE employees ADD COLUMN name_en TEXT;

-- org closing must not leave open versions after the close date
CREATE TRIGGER trg_org_close_versions BEFORE UPDATE OF closed_date ON organizations
WHEN NEW.closed_date IS NOT NULL AND EXISTS (SELECT 1 FROM organization_versions v WHERE v.org_id = NEW.org_id
     AND (v.valid_to IS NULL OR v.valid_to > NEW.closed_date))
BEGIN SELECT RAISE(ABORT, 'ORG_CLOSE: close organization_versions at closed_date first'); END;

INSERT INTO app_settings(key, value, description, source) VALUES
 ('write_channel_records', 'DIRECT_WITH_AUDIT', '기록성 정보(인적사항·학력·경력·교육·자격·제한정보·특허)는 권한자가 즉시 저장, 전/후 감사 기록. 인사 이벤트는 요청→승인', 'V2_SPEC'),
 ('hire_direct_requires_reason', '1', 'TO 없이 HR 직접 등록 시 사유 필수(승인 절차 동일)', 'V2_SPEC');
