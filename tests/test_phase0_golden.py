"""Phase 0 acceptance numbers (03_WORKFLOWS_TESTS.md) + full cross-check with the CSV reference engine."""
from app.services import metrics as M
from verify.reference import compare_with_reference

CUT = "2026-12-12"
PLAN = "2027-Q1-41"


def test_year_end_headcount(conn):
    assert [M.headcount(conn, d) for d in ("2022-12-31", "2023-12-31", "2024-12-31", "2025-12-31")] == [22, 50, 80, 120]


def test_cutoff_headcount_country_exits(conn):
    assert M.headcount(conn, CUT) == 180
    assert M.by_country(conn, CUT) == {"KR": 144, "US": 36}
    assert conn.execute("SELECT COUNT(*) FROM employment_spells WHERE exit_date <= ?", (CUT,)).fetchone()[0] == 45


def test_exit_effective_date_excludes(conn):
    # exit_date is the first day NOT employed
    eid, exit_date = conn.execute("SELECT employee_id, exit_date FROM employment_spells WHERE exit_date IS NOT NULL LIMIT 1").fetchone()
    day_before = conn.execute("SELECT date(?, '-1 day')", (exit_date,)).fetchone()[0]
    active = lambda d: {r[0] for r in conn.execute(M.ACTIVE, {"d": d})}  # noqa: E731
    assert eid in active(day_before) and eid not in active(exit_date)


def test_concurrent_does_not_add_headcount(conn):
    assert conn.execute("SELECT COUNT(*) FROM assignments WHERE assignment_type='CONCURRENT' AND valid_to IS NULL").fetchone()[0] == 8
    assert sum(M.by_group(conn, CUT).values()) == M.headcount(conn, CUT)


def test_transfer_day_before_and_on(conn):
    t = conn.execute("SELECT * FROM transfer_events ORDER BY event_id LIMIT 1").fetchone()
    before = conn.execute("SELECT date(?, '-1 day')", (t["effective_date"],)).fetchone()[0]
    org = lambda d: conn.execute("SELECT org_id FROM assignments WHERE employee_id=? AND assignment_type='PRIMARY' AND valid_from<=? AND (valid_to IS NULL OR ?<valid_to)", (t["employee_id"], d, d)).fetchone()[0]  # noqa: E731
    assert (org(before), org(t["effective_date"])) == (t["from_org_id"], t["to_org_id"])
    assert M.headcount(conn, before) - M.headcount(conn, t["effective_date"]) == \
        conn.execute("SELECT COUNT(*) FROM employment_spells WHERE exit_date=?", (t["effective_date"],)).fetchone()[0] - \
        conn.execute("SELECT COUNT(*) FROM employment_spells WHERE hire_date=?", (t["effective_date"],)).fetchone()[0]


def test_stock_and_plan(conn):
    assert M.stock_holders(conn, CUT) == 120
    rec = M.recruitment(conn, PLAN, CUT)
    assert rec["approved"] == 41 and rec["filled"] == 0
    assert rec["status_counts"] == {"Accepted": 7, "Offer": 6, "Interview": 15, "Sourcing": 13}


def test_forecast_is_scenario(conn):
    fc = M.forecast(conn, PLAN, CUT)
    assert (fc["confirmed_headcount"], fc["expected_headcount"], fc["full_plan_headcount"]) == (183, 194.1, 217)
    assert fc["is_assumption"] is True


def test_patent_counts_unique_vs_participation(conn):
    patents = conn.execute("SELECT COUNT(*) FROM patents").fetchone()[0]
    joined = conn.execute("SELECT COUNT(DISTINCT p.patent_id) FROM patents p JOIN patent_inventors i USING(patent_id)").fetchone()[0]
    participations = conn.execute("SELECT COUNT(*) FROM patent_inventors").fetchone()[0]
    assert patents == joined == 80 and participations == 206


def test_matches_csv_reference_engine(conn):
    res = compare_with_reference(conn, write=False)
    assert res["checked"] >= 600
    assert res["mismatches"] == 0, [i for i in res["items"] if not i["pass"]][:5]
