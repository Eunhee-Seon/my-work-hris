"""Command line: py -m app.cli init [--reset] | quality | verify | all  [--profile baseline|synthetic_v2] [--db PATH]

  baseline (default): var/hris.db from data/ + data_extension/
  synthetic_v2      : separate demo DB var/hris_synthetic_v2.db (baseline + NEXORA_DATA_V2 + realism overlay)
"""
from __future__ import annotations

import argparse
import json
import sys

from . import db as dbm
from .seed import seed


def build(path=None, reset=False, profile="baseline") -> dict:
    p = dbm.Path(path) if path else dbm.db_path()
    if profile == "synthetic_v2" and p.resolve() == dbm.DEFAULT_DB.resolve():
        raise SystemExit("synthetic_v2 is a separate demo DB: refusing to load it into var/hris.db (use --db var/hris_synthetic_v2.db)")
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
    out_v2 = None
    if profile == "synthetic_v2":
        from .seed_v2 import load_synthetic_v2
        out_v2 = load_synthetic_v2(conn)
    elif conn.execute("SELECT value FROM app_settings WHERE key='seed_profile'").fetchone()[0] != "baseline":
        raise SystemExit("this DB holds the synthetic_v2 profile; pass --profile synthetic_v2")
    return {"profile": profile, "synthetic_v2": out_v2,"db": str(p), "migrations_applied": applied, "schema_version": dbm.schema_version(conn), "seed": status, "demo_users": users}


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
    ap.add_argument("command", choices=["init", "quality", "verify", "publish", "public", "all", "demo-history"])
    ap.add_argument("--reset", action="store_true", help="delete var/hris.db and rebuild from the CSV seed")
    ap.add_argument("--db", help="DB path (default var/hris.db or $HRIS_DB)")
    ap.add_argument("--profile", choices=["baseline", "synthetic_v2"], default="baseline",
                    help="synthetic_v2 = separate demo DB (default path var/hris_synthetic_v2.db)")
    a = ap.parse_args(argv)
    if a.profile == "synthetic_v2" and not a.db:
        from .seed_v2 import PROFILE_DB
        a.db = str(PROFILE_DB)
    out = {}
    if a.command in ("init", "all"):
        out["init"] = build(a.db, a.reset, a.profile)
    if a.command == "demo-history":   # opt-in, synthetic_v2 only: labelled example rounds + grade paths (app/demo_history.py)
        from .demo_history import load as load_demo
        out["demo_history"] = load_demo(dbm.connect(a.db))
    if a.command in ("quality", "all"):
        from verify.quality import run_quality
        out["quality"] = run_quality(dbm.connect(a.db), persist=True)["summary"]
    if a.command in ("verify", "all"):
        from verify.reference import compare_with_reference
        res = compare_with_reference(dbm.connect(a.db), write=a.profile == "baseline")
        out["verify"] = {"checked": res["checked"], "mismatches": res["mismatches"]}
        if a.profile == "synthetic_v2":
            from verify.synthetic_v2 import run as run_v2
            r2 = run_v2(dbm.connect(a.db))
            out["verify"]["note"] = "baseline 기준값 대비 차이는 V2 의도 변경(휴직 추가)만 허용 — verify_synthetic_v2에서 CSV 재계산으로 검증"
            out["verify_synthetic_v2"] = {k: r2[k] for k in ("checked", "failed", "expected_v2_deltas")}
    if a.command in ("publish", "all"):
        from .services.analytics import publish
        out["publish"] = publish(dbm.connect(a.db))
    if a.command in ("public", "all"):
        out["public"] = export_public(dbm.connect(a.db)) if a.profile == "baseline" else \
            {"status": "skipped: the public snapshot is built from the baseline profile only"}
    print(json.dumps(out, ensure_ascii=False, indent=2))
    ref_bad = out.get("verify_synthetic_v2", {}).get("failed", 0) if a.profile == "synthetic_v2" else out.get("verify", {}).get("mismatches", 0)
    bad = out.get("quality", {}).get("fail", 0) or ref_bad \
        or out.get("publish", {}).get("status") == "FAILED"
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
