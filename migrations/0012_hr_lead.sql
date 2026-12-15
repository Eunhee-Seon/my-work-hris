-- 0012 HR lead role + access management.
-- role_assignments.role CHECK must grow (HR_LEAD) and a role may be granted again after it was revoked,
-- so valid_from joins the primary key. SQLite needs a table rebuild; rows are copied 1:1.

CREATE TABLE role_assignments_v2(
  user_id    TEXT NOT NULL REFERENCES users(user_id),
  role       TEXT NOT NULL CHECK (role IN ('HR_LEAD','HR_ADMIN','HR_OPS','COMP_HR','RECRUITER','MANAGER','EXEC_FINANCE','EMPLOYEE','PUBLIC')),
  scope      TEXT NOT NULL CHECK (scope = 'ALL' OR scope = 'SELF' OR scope GLOB 'ORG:*'),
  valid_from TEXT NOT NULL CHECK (valid_from = date(valid_from)),
  valid_to   TEXT CHECK (valid_to IS NULL OR valid_to > valid_from),
  PRIMARY KEY (user_id, role, scope, valid_from)
);
INSERT INTO role_assignments_v2 SELECT user_id, role, scope, valid_from, valid_to FROM role_assignments;
DROP TABLE role_assignments;
ALTER TABLE role_assignments_v2 RENAME TO role_assignments;
CREATE INDEX ix_roles_user ON role_assignments(user_id);
