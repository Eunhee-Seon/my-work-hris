"""SQLite connection, migrations runner and transaction helper."""
from __future__ import annotations

import hashlib
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MIGRATIONS = ROOT / "migrations"
DEFAULT_DB = ROOT / "var" / "hris.db"


def db_path() -> Path:
    from . import readonly
    if readonly.READONLY:
        return readonly.db_path()
    return Path(os.environ.get("HRIS_DB", DEFAULT_DB))


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def connect(path: str | Path | None = None) -> sqlite3.Connection:
    """Autocommit connection; use `transaction()` for writes. FK enforcement always on."""
    p = str(path) if path is not None else str(db_path())
    if p != ":memory:":
        Path(p).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(p, isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn


@contextmanager
def transaction(conn: sqlite3.Connection):
    """BEGIN IMMEDIATE ... COMMIT, rollback on any exception (all-or-nothing writes)."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    else:
        conn.execute("COMMIT")


def migrate(conn: sqlite3.Connection) -> list[str]:
    """Apply migrations/NNNN_*.sql in order. Refuses if an applied file was edited."""
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations("
        "version TEXT PRIMARY KEY, sha256 TEXT NOT NULL, applied_at TEXT NOT NULL)"
    )
    applied = {r["version"]: r["sha256"] for r in conn.execute("SELECT version, sha256 FROM schema_migrations")}
    done = []
    for f in sorted(MIGRATIONS.glob("[0-9][0-9][0-9][0-9]_*.sql")):
        sql = f.read_text(encoding="utf-8")
        digest = hashlib.sha256(sql.encode("utf-8")).hexdigest()
        if f.name in applied:
            if applied[f.name] != digest:
                raise RuntimeError(f"migration {f.name} changed after being applied; add a new migration instead")
            continue
        # executescript commits implicitly; wrap the file in its own transaction
        try:
            conn.executescript("BEGIN;\n" + sql + "\nCOMMIT;")
        except sqlite3.Error:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        conn.execute("INSERT INTO schema_migrations VALUES (?,?,?)", (f.name, digest, now_utc()))
        done.append(f.name)
    return done


def schema_version(conn: sqlite3.Connection) -> str | None:
    row = conn.execute("SELECT max(version) v FROM schema_migrations").fetchone()
    return row["v"] if row else None
