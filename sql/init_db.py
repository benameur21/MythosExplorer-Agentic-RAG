"""Build or rebuild the MythosExplorer SQLite database from schema.sql and seed.sql.

Usage:
    python sql/init_db.py
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
SQL_DIR = BASE_DIR / "sql"
SCHEMA_FILE = SQL_DIR / "schema.sql"
SEED_FILE = SQL_DIR / "seed.sql"
DEFAULT_DB_PATH = BASE_DIR / "data" / "mythos.db"


def init_database(db_path: Path = DEFAULT_DB_PATH) -> Path:
    """Create and populate the SQLite database deterministically."""
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)

    schema_sql = SCHEMA_FILE.read_text(encoding="utf-8")
    seed_sql = SEED_FILE.read_text(encoding="utf-8")

    with sqlite3.connect(str(db_path)) as conn:
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.executescript(schema_sql)
        conn.executescript(seed_sql)
        conn.commit()

    return db_path


def get_table_counts(db_path: Path = DEFAULT_DB_PATH) -> dict[str, int]:
    """Return row counts for all core tables."""
    with sqlite3.connect(str(db_path)) as conn:
        counts = {}
        for table in ("civilizations", "deities", "myths"):
            counts[table] = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        return counts


if __name__ == "__main__":
    path = init_database()
    counts = get_table_counts(path)
    print(f"SQLite database initialized at: {path}")
    for table, count in counts.items():
        print(f"  - {table}: {count} rows")
