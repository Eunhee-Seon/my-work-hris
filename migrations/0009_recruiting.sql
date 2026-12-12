-- 0009 Recruiting (lightweight; not an ATS). Seed requisitions/candidates stay as loaded; new facts live in side tables.
-- One requisition row = one headcount (seed model). A TO request for N people creates N requisitions sharing a to_group.
-- Seed requisitions have no to_group row: their group id is their own requisition id.

-- ------------------------------------------------------------ approval inbox: TO opening goes through the same 4-eyes flow
CREATE TABLE hr_change_requests_v4(
  request_id      TEXT PRIMARY KEY,
  type            TEXT NOT NULL CHECK (type IN ('HIRE','TERMINATE','TRANSFER','LEAVE_START','LEAVE_RETURN','COMP_CHANGE','ORG_REORG','SALARY_ROUND','TO_OPEN')),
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
  CHECK (decided_by IS NULL OR decided_by <> requested_by)
);
INSERT INTO hr_change_requests_v4 SELECT * FROM hr_change_requests;
DROP TRIGGER trg_nodelete_hr_change_requests;
DROP INDEX ix_hcr_status;
DROP TABLE hr_change_requests;
ALTER TABLE hr_change_requests_v4 RENAME TO hr_change_requests;
CREATE TRIGGER trg_nodelete_hr_change_requests BEFORE DELETE ON hr_change_requests
BEGIN SELECT RAISE(ABORT, 'NO_DELETE: hr_change_requests rows are never deleted; close or cancel instead'); END;
CREATE INDEX ix_hcr_status ON hr_change_requests(status, requested_at);

-- ------------------------------------------------------------ TO groups (request-level facts) and per-requisition link
CREATE TABLE to_groups(
  group_id             TEXT PRIMARY KEY,
  plan_id              TEXT NOT NULL,
  org_id               TEXT NOT NULL REFERENCES organizations(org_id),
  job_title            TEXT NOT NULL,
  work_country         TEXT NOT NULL CHECK (work_country IN ('KR','US')),
  req_type             TEXT NOT NULL CHECK (req_type IN ('NEW','REPLACEMENT')),
  replaces_employee_id TEXT REFERENCES employees(employee_id),
  requested_count      INTEGER NOT NULL CHECK (requested_count >= 1),
  approved_count       INTEGER NOT NULL CHECK (approved_count >= 1 AND approved_count <= requested_count),
  request_date         TEXT NOT NULL CHECK (request_date = date(request_date)),
  approved_date        TEXT NOT NULL CHECK (approved_date = date(approved_date) AND approved_date >= request_date),
  open_date            TEXT CHECK (open_date IS NULL OR (open_date = date(open_date) AND open_date >= approved_date)),
  target_start_date    TEXT NOT NULL CHECK (target_start_date = date(target_start_date)),
  priority             TEXT NOT NULL CHECK (priority IN ('High','Normal')),
  budget_base_krw      INTEGER NOT NULL CHECK (budget_base_krw >= 0),
  hiring_manager_id    TEXT REFERENCES employees(employee_id),
  hr_owner             TEXT,
  approver             TEXT,
  jd_link              TEXT,
  ats_link             TEXT,
  reason               TEXT NOT NULL,
  request_id           TEXT NOT NULL,
  requested_by         TEXT NOT NULL REFERENCES users(user_id),
  approved_by          TEXT NOT NULL REFERENCES users(user_id),
  created_at           TEXT NOT NULL,
  CHECK (req_type <> 'REPLACEMENT' OR replaces_employee_id IS NOT NULL),
  CHECK (requested_by <> approved_by)
);
CREATE TABLE req_group_members(
  requisition_id TEXT PRIMARY KEY REFERENCES requisitions(requisition_id),
  group_id       TEXT NOT NULL REFERENCES to_groups(group_id),
  seq            INTEGER NOT NULL,
  UNIQUE (group_id, seq)
);
CREATE TRIGGER trg_nodelete_to_groups BEFORE DELETE ON to_groups BEGIN SELECT RAISE(ABORT, 'NO_DELETE: cancel the requisitions instead'); END;
CREATE TRIGGER trg_nodelete_req_group_members BEFORE DELETE ON req_group_members BEGIN SELECT RAISE(ABORT, 'NO_DELETE'); END;

-- ------------------------------------------------------------ status history: status changes, hold / resume, cancel (bottleneck analysis)
CREATE TABLE req_status_events(
  event_id       TEXT PRIMARY KEY,
  requisition_id TEXT NOT NULL REFERENCES requisitions(requisition_id),
  event          TEXT NOT NULL CHECK (event IN ('OPEN','STATUS','HOLD','RESUME','CANCEL')),
  from_status    TEXT,
  to_status      TEXT,
  event_date     TEXT NOT NULL CHECK (event_date = date(event_date)),
  reason         TEXT,
  changed_by     TEXT NOT NULL REFERENCES users(user_id),
  changed_at     TEXT NOT NULL,
  CHECK (event NOT IN ('HOLD','CANCEL') OR reason IS NOT NULL)
);
CREATE INDEX ix_rse_req ON req_status_events(requisition_id, event_date);
CREATE TRIGGER trg_nodelete_req_status_events BEFORE DELETE ON req_status_events BEGIN SELECT RAISE(ABORT, 'NO_DELETE'); END;
CREATE TRIGGER trg_noupdate_req_status_events BEFORE UPDATE ON req_status_events BEGIN SELECT RAISE(ABORT, 'APPEND_ONLY'); END;

-- ------------------------------------------------------------ interviewers: planned (DEFAULT) vs actually took part (ACTUAL), kept apart
CREATE TABLE req_participants(
  group_id    TEXT NOT NULL,
  employee_id TEXT NOT NULL REFERENCES employees(employee_id),
  role        TEXT NOT NULL CHECK (role IN ('DEFAULT','ACTUAL')),
  added_by    TEXT NOT NULL REFERENCES users(user_id),
  added_at    TEXT NOT NULL,
  PRIMARY KEY (group_id, employee_id, role)
);

-- ------------------------------------------------------------ aggregate funnel counts when per-candidate data is not kept
CREATE TABLE req_funnel_agg(
  group_id   TEXT NOT NULL,
  stage      TEXT NOT NULL CHECK (stage IN ('Applied','Screen','Interview','Offer')),
  n          INTEGER NOT NULL CHECK (n >= 0),
  as_of_date TEXT NOT NULL CHECK (as_of_date = date(as_of_date)),
  entered_by TEXT NOT NULL REFERENCES users(user_id),
  entered_at TEXT NOT NULL,
  PRIMARY KEY (group_id, stage)
);

-- ------------------------------------------------------------ offers (one row per offer; no versioning)
CREATE TABLE offer_decline_reasons(code TEXT PRIMARY KEY, name_ko TEXT NOT NULL, sort_order INTEGER NOT NULL);
INSERT INTO offer_decline_reasons VALUES
 ('COMP','보상 수준',1),('COUNTER_OFFER','현 직장 카운터오퍼',2),('OTHER_OFFER','타사 오퍼 수락',3),('ROLE','직무·역할 불일치',4),
 ('LOCATION','근무지·이주',5),('TIMING','입사 시기',6),('PERSONAL','개인·가족 사정',7),('PROCESS','채용 절차·기간',8),
 ('CULTURE','조직·문화 우려',9),('OTHER','기타',10);
CREATE TABLE offers(
  offer_id          TEXT PRIMARY KEY,
  requisition_id    TEXT NOT NULL REFERENCES requisitions(requisition_id),
  candidate_id      TEXT NOT NULL REFERENCES candidates(candidate_id),
  offered_date      TEXT NOT NULL CHECK (offered_date = date(offered_date)),
  currency          TEXT NOT NULL CHECK (currency IN ('KRW','USD')),
  annual_base       INTEGER NOT NULL CHECK (annual_base > 0),
  annual_pbb_target INTEGER CHECK (annual_pbb_target IS NULL OR annual_pbb_target >= 0),
  stock_shares      INTEGER CHECK (stock_shares IS NULL OR stock_shares >= 0),
  monthly_allowance INTEGER CHECK (monthly_allowance IS NULL OR monthly_allowance >= 0),
  signing_bonus     INTEGER CHECK (signing_bonus IS NULL OR signing_bonus >= 0),
  status            TEXT NOT NULL CHECK (status IN ('OFFERED','ACCEPTED','DECLINED','WITHDRAWN')),
  response_date     TEXT CHECK (response_date IS NULL OR (response_date = date(response_date) AND response_date >= offered_date)),
  decline_reason    TEXT REFERENCES offer_decline_reasons(code),
  decline_detail    TEXT,
  note              TEXT,
  created_by        TEXT NOT NULL REFERENCES users(user_id),
  created_at        TEXT NOT NULL,
  row_version       INTEGER NOT NULL DEFAULT 1,
  CHECK ((status = 'OFFERED') = (response_date IS NULL)),
  CHECK ((status = 'DECLINED') = (decline_reason IS NOT NULL))
);
CREATE UNIQUE INDEX ux_offer_open ON offers(requisition_id) WHERE status IN ('OFFERED','ACCEPTED');
CREATE TRIGGER trg_nodelete_offers BEFORE DELETE ON offers BEGIN SELECT RAISE(ABORT, 'NO_DELETE: withdraw the offer instead'); END;
CREATE TRIGGER trg_offer_final BEFORE UPDATE ON offers WHEN OLD.status <> 'OFFERED'
BEGIN SELECT RAISE(ABORT, 'LOCKED: offer already answered'); END;

-- ------------------------------------------------------------ channels, contracts, costs (cost tracking only; not accounting)
CREATE TABLE recruit_channels(
  channel_id   TEXT PRIMARY KEY,
  name         TEXT NOT NULL UNIQUE,
  channel_type TEXT NOT NULL CHECK (channel_type IN ('AGENCY','JOB_BOARD','REFERRAL','DIRECT','UNIVERSITY','OTHER')),
  active       INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0,1)),
  note         TEXT
);
-- names match the channel labels already used by seed candidates
INSERT INTO recruit_channels(channel_id, name, channel_type) VALUES
 ('CH-AGENCY','Agency','AGENCY'),('CH-DIRECT','Direct sourcing','DIRECT'),('CH-BOARD','Job board','JOB_BOARD'),
 ('CH-REFERRAL','Referral','REFERRAL'),('CH-UNIV','University','UNIVERSITY');
CREATE TABLE channel_contracts(
  contract_id    TEXT PRIMARY KEY,
  channel_id     TEXT NOT NULL REFERENCES recruit_channels(channel_id),
  vendor         TEXT NOT NULL,
  fee_basis      TEXT NOT NULL CHECK (fee_basis IN ('PCT_OF_BASE','FIXED_PER_HIRE','SUBSCRIPTION','OTHER')),
  fee_value      REAL CHECK (fee_value IS NULL OR fee_value >= 0),
  currency       TEXT CHECK (currency IS NULL OR currency IN ('KRW','USD')),
  start_date     TEXT NOT NULL CHECK (start_date = date(start_date)),
  end_date       TEXT CHECK (end_date IS NULL OR (end_date = date(end_date) AND end_date > start_date)),
  guarantee_days INTEGER CHECK (guarantee_days IS NULL OR guarantee_days >= 0),
  doc_link       TEXT,
  note           TEXT,
  created_by     TEXT NOT NULL REFERENCES users(user_id),
  created_at     TEXT NOT NULL,
  CHECK (fee_basis NOT IN ('PCT_OF_BASE') OR (fee_value IS NOT NULL AND fee_value <= 100)),
  CHECK (fee_basis NOT IN ('FIXED_PER_HIRE','SUBSCRIPTION') OR (fee_value IS NOT NULL AND currency IS NOT NULL))
);
CREATE TABLE recruit_costs(
  cost_id        TEXT PRIMARY KEY,
  cost_date      TEXT NOT NULL CHECK (cost_date = date(cost_date)),
  cost_type      TEXT NOT NULL CHECK (cost_type IN ('DIRECT','SHARED','REFUND')),
  channel_id     TEXT REFERENCES recruit_channels(channel_id),
  requisition_id TEXT REFERENCES requisitions(requisition_id),
  contract_id    TEXT REFERENCES channel_contracts(contract_id),
  amount         INTEGER NOT NULL CHECK (amount > 0),
  currency       TEXT NOT NULL CHECK (currency IN ('KRW','USD')),
  description    TEXT NOT NULL,
  status         TEXT NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE','CANCELLED')),
  cancel_reason  TEXT,
  created_by     TEXT NOT NULL REFERENCES users(user_id),
  created_at     TEXT NOT NULL,
  CHECK (cost_type NOT IN ('DIRECT','REFUND') OR requisition_id IS NOT NULL),
  CHECK (cost_type <> 'SHARED' OR requisition_id IS NULL),
  CHECK ((status = 'CANCELLED') = (cancel_reason IS NOT NULL))
);
CREATE TRIGGER trg_nodelete_recruit_costs BEFORE DELETE ON recruit_costs BEGIN SELECT RAISE(ABORT, 'NO_DELETE: cancel the cost row instead'); END;
CREATE TRIGGER trg_cost_lock BEFORE UPDATE ON recruit_costs WHEN OLD.status = 'CANCELLED' OR NEW.amount <> OLD.amount OR NEW.cost_type <> OLD.cost_type
BEGIN SELECT RAISE(ABORT, 'LOCKED: cost rows are not edited; cancel and re-enter'); END;

INSERT INTO app_settings(key, value, description, source) VALUES
 ('recruiting_scope', 'LIGHTWEIGHT', '채용 = TO·채널·비용·분석만. 일정·평가표·시장 보상 DB·오퍼 버전·결제 없음 (ATS 아님)', 'V2_PRODUCT_SPEC_10'),
 ('recruit_cost_allocation', 'BY_HIRES_IN_PERIOD', '공통 비용 배분 = 같은 기간 채널 입사자 수 비례 (분석 시 계산, 저장하지 않음 · 회계 아님)', 'V2_PRODUCT_SPEC_10'),
 ('to_open_approval', 'TWO_STEP', 'TO 오픈 = 요청(채용 담당) → 승인(다른 사용자, 4-eyes)', 'V2_PRODUCT_SPEC_10');
