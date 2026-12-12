"""Phase 0: seed contract, idempotency, determinism."""
import csv
import hashlib

from app import db as dbm
from app.cli import build
from app.seed import DATA, EXT, ROW_CONTRACT

VOLATILE = {"seed_files": {"loaded_at"}, "schema_migrations": {"applied_at"}, "users": {"password_hash", "created_at"}}


def logical_hash(c):
    h = hashlib.sha256()
    for (t,) in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"):
        cols = [r[1] for r in c.execute(f'PRAGMA table_info("{t}")') if r[1] not in VOLATILE.get(t, set())]
        h.update(t.encode())
        for row in c.execute(f'SELECT {",".join(cols)} FROM "{t}" ORDER BY {",".join(cols)}'):
            h.update(repr(tuple(row)).encode())
    return h.hexdigest()


def test_row_counts_match_csv(conn):
    for f, table in ROW_CONTRACT.items():
        folder = DATA if f.startswith("data/") else EXT
        with (folder / f.split("/")[1]).open(encoding="utf-8-sig", newline="") as fh:
            n = sum(1 for _ in csv.DictReader(fh))
        assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == n, f


def test_all_csv_in_manifest(conn):
    # README says 19 + 22; the package actually ships 19 + 23 (8 empty runtime templates)
    rows = dict(conn.execute("SELECT substr(file_name,1,instr(file_name,'/')-1), COUNT(*) FROM seed_files GROUP BY 1").fetchall())
    assert rows == {"data": 19, "data_extension": 23}


def test_rerun_is_noop(db_file, conn):
    before = logical_hash(conn)
    res = build(db_file)
    assert res["seed"] == "already-seeded" and res["migrations_applied"] == []
    assert logical_hash(conn) == before


def test_fresh_builds_identical(tmp_path, conn):
    other = tmp_path / "b.db"
    build(other, reset=True)
    c2 = dbm.connect(other)
    try:
        assert logical_hash(c2) == logical_hash(conn)
    finally:
        c2.close()


def test_csv_files_untouched_by_build(tmp_path):
    def snap():
        return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for d in (DATA, EXT) for p in d.glob("*.csv")}
    s = snap()
    build(tmp_path / "c.db", reset=True)
    assert snap() == s


def test_user_decisions_recorded(conn):
    keys = {r[0] for r in conn.execute("SELECT key FROM app_settings WHERE source='USER_DECISION_2026-12-12'")}
    assert {"historical_position_display", "pbb_eligibility_rule", "employment_cert_allow_on_leave",
            "employment_cert_basis_date", "attendance_scope", "local_auth"} <= keys


def test_visa_na_normalised(conn):
    assert conn.execute("SELECT COUNT(*) FROM restricted_personal WHERE visa_type='N/A'").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM restricted_personal WHERE visa_type IS NOT NULL").fetchone()[0] == 28
