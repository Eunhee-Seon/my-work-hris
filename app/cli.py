"""Command line: py -m app.cli init [--reset] | quality | verify | all"""
from __future__ import annotations

import argparse
import json
import sys

from . import db as dbm
from .seed import seed


def build(path=None, reset=False) -> dict:
    p = dbm.Path(path) if path else dbm.db_path()
    if reset:
        for suffix in ("", "-wal", "-shm"):
            q = p.with_name(p.name + suffix)
            if q.exists():
                q.unlink()
    conn = dbm.connect(p)
    applied = dbm.migrate(conn)
    status = seed(conn)
    from .auth import seed_demo_users
    users = seed_demo_users(conn)
    return {"db": str(p), "migrations_applied": applied, "schema_version": dbm.schema_version(conn), "seed": status, "demo_users": users}


def export_public(conn) -> dict:
    """Write public/data/snapshot_public.json from the latest PUBLISHED snapshot (synthetic aggregates only)."""
    import re
    from .services.analytics import latest, public_payload
    snap = latest(conn)
    if not snap:
        return {"status": "no published snapshot"}
    pub = public_payload(json.loads(snap["payload_json"]))
    text = json.dumps(pub, ensure_ascii=False, indent=1)
    if re.search(r"NX\d{4}", text):
        raise RuntimeError("public payload contains an employee id")
    out = dbm.ROOT / "public" / "data" / "snapshot_public.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    import shutil
    (dbm.ROOT / "public" / "assets").mkdir(exist_ok=True)
    shutil.copyfile(dbm.ROOT / "web" / "assets" / "app.css", dbm.ROOT / "public" / "assets" / "app.css")
    return {"status": "written", "path": str(out.relative_to(dbm.ROOT)), "snapshot_run": snap["run_id"]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="py -m app.cli")
    ap.add_argument("command", choices=["init", "quality", "verify", "publish", "public", "all"])
    ap.add_argument("--reset", action="store_true", help="delete var/hris.db and rebuild from the CSV seed")
    ap.add_argument("--db", help="DB path (default var/hris.db or $HRIS_DB)")
    a = ap.parse_args(argv)
    out = {}
    if a.command in ("init", "all"):
        out["init"] = build(a.db, a.reset)
    if a.command in ("quality", "all"):
        from verify.quality import run_quality
        out["quality"] = run_quality(dbm.connect(a.db), persist=True)["summary"]
    if a.command in ("verify", "all"):
        from verify.reference import compare_with_reference
        res = compare_with_reference(dbm.connect(a.db))
        out["verify"] = {"checked": res["checked"], "mismatches": res["mismatches"]}
    if a.command in ("publish", "all"):
        from .services.analytics import publish
        out["publish"] = publish(dbm.connect(a.db))
    if a.command in ("public", "all"):
        out["public"] = export_public(dbm.connect(a.db))
    print(json.dumps(out, ensure_ascii=False, indent=2))
    bad = out.get("quality", {}).get("fail", 0) or out.get("verify", {}).get("mismatches", 0) \
        or out.get("publish", {}).get("status") == "FAILED"
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
