"""Independent re-computation of published snapshot numbers with differently formulated SQL (event counting instead of
interval logic, direct counts instead of service helpers). Any mismatch blocks publishing."""
from __future__ import annotations


def _hc_by_events(conn, d):
    # cumulative hires minus cumulative exits (exit effective on exit_date)
    return conn.execute("SELECT (SELECT COUNT(*) FROM employment_spells WHERE hire_date <= ?) - (SELECT COUNT(*) FROM employment_spells WHERE exit_date <= ?)",
                        (d, d)).fetchone()[0]


def verify_snapshot(conn, p: dict) -> dict:
    items = []

    def chk(metric, snap, sql):
        items.append({"metric": metric, "snapshot": snap, "independent": sql, "pass": snap == sql})

    d = p["as_of"]
    chk("overview.headcount", p["overview"]["headcount"], _hc_by_events(conn, d))
    for m in p["trends"]:
        chk(f"trends.{m['as_of']}.headcount", m["headcount"], _hc_by_events(conn, m["as_of"]))
        chk(f"trends.{m['as_of']}.hires", m["hires"], conn.execute("SELECT COUNT(*) FROM employment_spells WHERE substr(hire_date,1,7)=? AND hire_date<=?", (m["start"][:7], m["as_of"])).fetchone()[0])
        chk(f"trends.{m['as_of']}.exits", m["exits"], conn.execute("SELECT COUNT(*) FROM employment_spells WHERE substr(exit_date,1,7)=? AND exit_date<=?", (m["start"][:7], m["as_of"])).fetchone()[0])
    c = p["contribution_ytd"]
    chk("contribution.net_total", c["total"]["net"], _hc_by_events(conn, c["end"]) - _hc_by_events(conn, conn.execute("SELECT date(?,'-1 day')", (c["start"],)).fetchone()[0]))
    chk("contribution.transfers_balance", c["total"]["transfer_in"], c["total"]["transfer_out"])
    chk("contribution.rows_reconcile", all(r["reconciles"] for r in c["rows"]), True)
    base = conn.execute("""SELECT SUM(CASE c.currency WHEN 'USD' THEN c.annual_base*1400 ELSE c.annual_base END) FROM compensation_history c
        JOIN employment_spells s ON s.employee_id=c.employee_id AND s.hire_date<=:d AND (s.exit_date IS NULL OR s.exit_date>:d)
        WHERE c.valid_from<=:d AND (c.valid_to IS NULL OR c.valid_to>:d)""", {"d": d}).fetchone()[0]
    chk("compensation.total_base_run_rate_krw", p["compensation"]["total_base_run_rate_krw"], int(base))
    grp = [r for r in p["compensation"]["by_group"]]
    chk("compensation.group_n_sum", sum(r["n"] for r in grp), p["overview"]["headcount"])
    chk("recruiting.approved", p["recruiting"]["approved"], conn.execute("SELECT COUNT(*) FROM requisitions WHERE plan_id='2027-Q1-41' AND approved_date<=?", (d,)).fetchone()[0])
    chk("rnd.patents_unique", p["rnd"]["patents_unique"], conn.execute("SELECT COUNT(DISTINCT patent_id) FROM patents WHERE filed_date<=?", (d,)).fetchone()[0])
    chk("rnd.inventor_participations", p["rnd"]["inventor_participations"], conn.execute("SELECT COUNT(*) FROM patent_inventors WHERE patent_id IN (SELECT patent_id FROM patents WHERE filed_date<=?)", (d,)).fetchone()[0])
    chk("rnd.publications_unique", p["rnd"]["publications_unique"], conn.execute("SELECT COUNT(*) FROM publications WHERE published_date<=?", (d,)).fetchone()[0])
    chk("performance.final_total", sum(r["n"] for r in p["performance"]["final_distribution"]), conn.execute("SELECT COUNT(*) FROM performance_reviews WHERE final_grade IS NOT NULL").fetchone()[0])
    fc = p["forecast"]
    chk("forecast.confirmed_headcount", fc["confirmed_headcount"],
        _hc_by_events(conn, fc["horizon"]) + conn.execute("SELECT COALESCE(SUM(headcount_delta),0) FROM planned_events WHERE status='Scheduled' AND certainty='Confirmed' AND effective_date>? AND effective_date<=?", (d, fc["horizon"])).fetchone()[0])
    return {"checked": len(items), "mismatches": sum(not i["pass"] for i in items), "items": items}
