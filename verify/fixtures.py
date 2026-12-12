"""Run the 8 seeded mutation fixtures (data/quality_test_cases.csv Q01–Q08) on in-memory copies of the DB.

Two layers per fixture:
  layer 1 'constraint': with FK/CHECK/triggers active, the mutation must be rejected (sqlite3.IntegrityError).
  layer 2 'rule'      : with constraints bypassed (FK off, CHECK ignored, triggers dropped), the quality rule must FAIL.
A layer marked None is not applicable (e.g. a PRIMARY KEY cannot be bypassed; Q07 is cross-table => rule only).
"""
from __future__ import annotations

import sqlite3

from verify.quality import run_quality

# id: (mutation SQL list, expect constraint rejection?, rule expected to FAIL or None)
FIXTURES = {
    "Q01": (["INSERT INTO employees(employee_id,display_name,nationality,employment_type,data_source) "
             "SELECT employee_id,display_name,nationality,employment_type,data_source FROM employees WHERE employee_id='NX0001'"],
            True, None),
    "Q02": (["UPDATE employment_spells SET exit_date = date(hire_date,'-1 day') WHERE spell_id='SP-NX0005-1'"],
            True, "SPELL_EXIT_AFTER_HIRE"),
    "Q03": (["INSERT INTO assignments(assignment_id,employee_id,org_id,assignment_type,job_title,valid_from,valid_to,allocation_pct,change_reason) "
             "VALUES ('FX-Q03','NX0001','HW','PRIMARY','Fixture','2026-01-01',NULL,100,'fixture')"],
            True, "PRIMARY_ONE_PER_ACTIVE"),
    "Q04": (["UPDATE assignments SET org_id='UNKNOWN' WHERE assignment_id='AS0001'"],
            True, "ASSIGNMENT_FK"),
    "Q05": (["DELETE FROM compensation_history WHERE employee_id='NX0001' AND valid_to IS NULL"],
            True, "COMP_ONE_PER_ACTIVE"),
    "Q06": (["UPDATE requisitions SET accepted_candidate_id=NULL WHERE requisition_id='RQ0223'"],
            True, "ACCEPTED_REQUIRES_CANDIDATE"),
    "Q07": (["UPDATE restricted_personal SET visa_type=NULL WHERE employee_id='NX0001'"],  # KR national working in US
            False, "VISA_NONCITIZEN"),
    "Q08": (["UPDATE stock_grants SET seed_vested_shares_at_cutoff = shares_granted + 1 WHERE grant_id='SG0001'"],
            True, "STOCK_VESTING_BOUNDS"),
}


def _copy(src: sqlite3.Connection) -> sqlite3.Connection:
    dst = sqlite3.connect(":memory:", isolation_level=None)
    dst.row_factory = sqlite3.Row
    src.backup(dst)
    dst.execute("PRAGMA foreign_keys = ON")
    return dst


def _apply(conn, sqls) -> str | None:
    try:
        conn.execute("BEGIN")
        for s in sqls:
            conn.execute(s)
        conn.execute("COMMIT")  # deferred FKs are checked here
        return None
    except sqlite3.IntegrityError as e:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        return str(e)


def _bypass(conn):
    conn.execute("PRAGMA foreign_keys = OFF")
    conn.execute("PRAGMA ignore_check_constraints = ON")
    for (name,) in conn.execute("SELECT name FROM sqlite_master WHERE type='trigger'").fetchall():
        conn.execute(f'DROP TRIGGER "{name}"')


def run_fixtures(src: sqlite3.Connection) -> list[dict]:
    out = []
    for qid, (sqls, expect_reject, rule) in FIXTURES.items():
        c1 = _copy(src)
        err = _apply(c1, sqls)
        layer1 = None if not expect_reject else (err is not None)
        layer2, rule_status = None, None
        if rule:
            c2 = _copy(src)
            _bypass(c2)
            err2 = _apply(c2, sqls)
            if err2:
                raise RuntimeError(f"{qid}: mutation still rejected after bypass: {err2}")
            res = {r["rule_id"]: r for r in run_quality(c2)["results"]}
            rule_status = res[rule]["status"]
            layer2 = rule_status == "FAIL"
        out.append({"test_id": qid, "constraint_rejected": layer1, "constraint_error": err,
                    "rule": rule, "rule_status": rule_status, "rule_detected": layer2,
                    "detected": all(x is not False for x in (layer1, layer2)) and (layer1 or layer2)})
    return out


if __name__ == "__main__":
    import json
    from app.db import connect
    print(json.dumps(run_fixtures(connect()), ensure_ascii=False, indent=2))
