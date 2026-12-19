import os
import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("HRIS_FX_LIVE", "0")   # tests never call the external FX source (browser servers inherit this)

from app import db as dbm  # noqa: E402
from app.cli import build  # noqa: E402


@pytest.fixture(scope="session")
def db_file(tmp_path_factory):
    p = tmp_path_factory.mktemp("db") / "hris.db"
    build(p, reset=True)
    return p


@pytest.fixture(scope="session")
def conn(db_file):
    c = dbm.connect(db_file)
    yield c
    c.close()


@pytest.fixture()
def scratch(conn):
    """Writable in-memory copy of the seeded DB (constraints and triggers active)."""
    c = sqlite3.connect(":memory:", isolation_level=None)
    c.row_factory = sqlite3.Row
    conn.backup(c)
    c.execute("PRAGMA foreign_keys = ON")
    yield c
    c.close()
