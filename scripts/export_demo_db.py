"""Copy a local DB into deploy/hris_demo.db for the read-only showcase deployment.

  python scripts/export_demo_db.py [source_db]        (default var/hris_synthetic_v2.db)

Sessions are removed and the file is vacuumed. Synthetic data only — never point this at a DB with real personal data.
"""
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
src = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "var" / "hris_synthetic_v2.db"
dst = ROOT / "deploy" / "hris_demo.db"
dst.parent.mkdir(exist_ok=True)
if dst.exists():
    dst.unlink()
s = sqlite3.connect(src)
assert s.execute("SELECT value FROM app_settings WHERE key='data_status'").fetchone() is not None
d = sqlite3.connect(dst)
s.backup(d)
s.close()
d.execute("DELETE FROM sessions")
d.commit()
# Showcase only: example headcount targets so the 인원 목표 page has something to show. Written to the exported copy only,
# labelled as synthetic examples; the local source DB keeps no targets (targets are HR-lead input, no defaults).
sys.path.insert(0, str(ROOT))
from app.auth import Principal  # noqa: E402
from app import db as dbm  # noqa: E402
from app.services import execdash as ED, hcpace as HP, people as PE  # noqa: E402
d.row_factory = sqlite3.Row
print("migrations applied to the copy:", dbm.migrate(d))
# Report runs are frozen (no delete), and email rows are operator input: the showcase must not inherit local ones.
for t in ("report_runs", "email_recipients", "email_schedules", "email_send_log"):
    if d.execute(f"SELECT 1 FROM {t}").fetchone():
        d.close(); dst.unlink()
        sys.exit(f"{src} has rows in {t}; export from a DB without report runs or email settings (the copy gets its own example run)")
if not d.execute("SELECT 1 FROM headcount_targets").fetchone():
    asof = PE.business_date(d)
    year = int(asof[:4]) + (1 if asof[5:7] == "12" else 0)
    pace = HP.build(d, Principal("export", "", "", None, [("HR_LEAD", "ALL")]), year, asof)
    note = "합성 예시 — 데모 화면용 (현재 인원 × 1.15, 실제 계획 아님)"
    rows = [(None, pace["total"]["headcount"])] + [(u["unit"], u["headcount"]) for u in pace["units"] if u["org_type"] == "GROUP" and not u["small"]]
    for org, hc in rows:
        d.execute("INSERT INTO headcount_targets(year, org_id, target_hc, note, set_by, set_at) VALUES (?,?,?,?, 'U-HRLEAD', ?)",
                  (year, org, round(hc * 1.15), note, asof + "T00:00:00+00:00"))
    d.commit()
    print(f"example targets: {year}, {len(rows)} rows")
# Labelled example past rounds + grade paths (app/demo_history.py); no-op if the source already has them.
from app.demo_history import load as load_demo  # noqa: E402
print("demo history:", load_demo(d))
# One Executive Report run so the read-only showcase has a report to open; built by the same aggregator from the synthetic data.
run = ED.create_run(d, Principal("U-HRLEAD", "", "", None, [("HR_LEAD", "ALL")]))
d.commit()
print("example report run:", run["run_id"], run["as_of"])
d.execute("VACUUM")
d.close()
print(f"{src} -> {dst} ({dst.stat().st_size:,} bytes)")
