"""Cross-engine check: DB/SQL engine (app.services.metrics) vs CSV/Python reference engine (build_snapshot.py).

The reference output is output/snapshot.json, produced by `py build_snapshot.py` from the untouched CSVs.
Writes output/verify_db.json.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from app.services import metrics as M

ROOT = Path(__file__).resolve().parents[1]
REF = ROOT / "output" / "snapshot.json"
OUT = ROOT / "output" / "verify_db.json"
PLAN = "2027-Q1-41"


def compare_with_reference(conn, write: bool = True) -> dict:
    ref = json.loads(REF.read_text(encoding="utf-8"))
    cut = M.setting(conn, "cutoff")
    items = []

    def check(metric, ref_v, db_v):
        items.append({"metric": metric, "reference_csv": ref_v, "db_sql": db_v, "pass": ref_v == db_v})

    snap = M.snapshot(conn, cut)
    for k in ("headcount", "groups", "countries", "annual_base_run_rate_krw", "annual_pbb_target_krw", "on_leave"):
        check(f"summary.{k}", ref["summary"][k], snap[k])
    db_monthly = {r["as_of"]: r for r in M.monthly(conn, 2022, cut)}
    check("monthly.count", len(ref["monthly"]), len(db_monthly))
    for r in ref["monthly"]:
        d = db_monthly.get(r["as_of"], {})
        for k in ("headcount", "opening", "hires", "exits", "turnover_pct", "groups", "countries",
                  "annual_base_run_rate_krw", "annual_pbb_target_krw", "on_leave"):
            check(f"monthly.{r['as_of']}.{k}", r[k], d.get(k))
    rec = M.recruitment(conn, PLAN, cut)
    for k in ("approved", "status_counts", "filled", "fill_rate_pct", "median_approval_to_acceptance_days"):
        check(f"recruitment.{k}", ref["recruitment"][k], rec[k])
    fc = M.forecast(conn, PLAN, cut)
    for k, v in ref["forecast"].items():
        if k != "limitation":
            check(f"forecast.{k}", v, fc[k])
    result = {"reference": str(REF.relative_to(ROOT)), "reference_sha256": hashlib.sha256(REF.read_bytes()).hexdigest(),
              "cutoff": cut, "checked": len(items), "mismatches": sum(not x["pass"] for x in items), "items": items}
    if write:
        OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result
