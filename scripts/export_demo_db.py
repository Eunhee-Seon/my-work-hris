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
d.execute("VACUUM")
d.close()
print(f"{src} -> {dst} ({dst.stat().st_size:,} bytes)")
