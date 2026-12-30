from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from config.settings import BASE_DIR
from utils.helpers import get_logger

logger = get_logger(__name__)

DEFAULT_SQL_DB_PATH = BASE_DIR / "data" / "mythos.db"

_FORBIDDEN_SQL_RE = re.compile(
    r"\b("
    r"INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|REPLACE|TRUNCATE|"
    r"ATTACH|DETACH|VACUUM|PRAGMA|REINDEX|ANALYZE"
    r")\b",
    re.IGNORECASE,
)


def strip_sql_comments(query: str) -> str:
    """Remove single-line (--) and block (/* */) SQL comments."""
    no_line = re.sub(r"--.*?$", "", query, flags=re.MULTILINE)
    no_block = re.sub(r"/\*.*?\*/", "", no_line, flags=re.DOTALL)
    return no_block.strip()


def validate_readonly_sql(query: str) -> Tuple[bool, str]:
    """Ensure a SQL query is a single, read-only SELECT or WITH statement.

    Returns:
        (True, cleaned_sql) if valid, or (False, error_message) if blocked.
    """
    if not query or not query.strip():
        return False, "SQL query is empty."

    cleaned = strip_sql_comments(query)
    if not cleaned:
        return False, "SQL query is empty after removing comments."

    # Allow at most one trailing semicolon; reject multiple statements
    without_trailing = cleaned.rstrip(";").strip()
    if ";" in without_trailing:
        return False, "Multiple SQL statements are not allowed."

    first_token = without_trailing.split(None, 1)[0].upper()
    if first_token not in {"SELECT", "WITH"}:
        return False, f"Only SELECT or WITH queries are allowed (got '{first_token}')."

    forbidden = _FORBIDDEN_SQL_RE.search(without_trailing)
    if forbidden:
        return False, f"Forbidden SQL keyword detected: '{forbidden.group(0).upper()}'."

    return True, without_trailing


class SQLRetriever:
    """Safe, read-only SQLite interface used by the Agentic RAG system and MCP server."""

    def __init__(
        self,
        db_path: Path = DEFAULT_SQL_DB_PATH,
        max_rows: int = 50,
    ) -> None:
        self.db_path = Path(db_path)
        self.max_rows = max(1, int(max_rows))

    def _connect_readonly(self) -> sqlite3.Connection:
        """Open the SQLite database in strict read-only URI mode."""
        if not self.db_path.exists():
            raise FileNotFoundError(
                f"SQLite database not found at '{self.db_path}'. "
                "Run 'python sql/init_db.py' first."
            )
        uri = f"file:{self.db_path.resolve().as_posix()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA query_only = ON;")
        return conn

    def get_schema(self) -> Dict[str, Any]:
        """Return structured schema metadata (tables, row counts, columns, foreign keys)."""
        with self._connect_readonly() as conn:
            tables = conn.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type='table' AND name NOT LIKE 'sqlite_%' "
                "ORDER BY name;"
            ).fetchall()

            schema_info: Dict[str, Any] = {}
            for row in tables:
                tname = row["name"]
                cols = conn.execute(f"PRAGMA table_info('{tname}');").fetchall()
                fks = conn.execute(f"PRAGMA foreign_key_list('{tname}');").fetchall()
                row_count = conn.execute(
                    f"SELECT COUNT(*) AS n FROM '{tname}';"
                ).fetchone()["n"]
                schema_info[tname] = {
                    "row_count": int(row_count),
                    "columns": [
                        {
                            "name": c["name"],
                            "type": c["type"],
                            "not_null": bool(c["notnull"]),
                            "primary_key": bool(c["pk"]),
                        }
                        for c in cols
                    ],
                    "foreign_keys": [
                        {
                            "column": fk["from"],
                            "references_table": fk["table"],
                            "references_column": fk["to"],
                        }
                        for fk in fks
                    ],
                }
            return schema_info

    def get_schema_text(self) -> str:
        """Return a concise, LLM-friendly text summary of the SQLite schema."""
        schema = self.get_schema()
        lines: List[str] = ["SQLite Database Tables (read-only):"]
        for tname, info in schema.items():
            cols = ", ".join(
                f"{c['name']} {c['type']}" + (" PK" if c["primary_key"] else "")
                for c in info["columns"]
            )
            lines.append(f"- {tname} ({info['row_count']} rows): {cols}")
            for fk in info["foreign_keys"]:
                lines.append(
                    f"    FK: {tname}.{fk['column']} -> "
                    f"{fk['references_table']}.{fk['references_column']}"
                )
        return "\n".join(lines)

    def execute(self, query: str) -> Dict[str, Any]:
        """Validate and execute a single read-only SQL query.

        Returns a structured dictionary suitable for tool responses and tracing.
        """
        ok, cleaned_or_err = validate_readonly_sql(query)
        if not ok:
            logger.warning("Blocked unsafe SQL query: %s (%s)", query[:120], cleaned_or_err)
            return {
                "ok": False,
                "query": query,
                "row_count": 0,
                "truncated": False,
                "rows": [],
                "error": f"Blocked by read-only guardrail: {cleaned_or_err}",
            }

        try:
            with self._connect_readonly() as conn:
                cursor = conn.execute(cleaned_or_err)
                fetched = cursor.fetchmany(self.max_rows + 1)
                truncated = len(fetched) > self.max_rows
                rows = [dict(r) for r in fetched[: self.max_rows]]
                logger.info(
                    "Executed read-only SQL (%d row(s), truncated=%s): %s",
                    len(rows),
                    truncated,
                    cleaned_or_err[:120],
                )
                return {
                    "ok": True,
                    "query": cleaned_or_err,
                    "row_count": len(rows),
                    "truncated": truncated,
                    "rows": rows,
                    "error": None,
                }
        except Exception as exc:
            logger.error("SQL execution error: %s | query=%s", exc, cleaned_or_err[:120])
            return {
                "ok": False,
                "query": cleaned_or_err,
                "row_count": 0,
                "truncated": False,
                "rows": [],
                "error": str(exc),
            }

    def execute_json(self, query: str) -> str:
        """Convenience wrapper returning JSON string output for LangChain/MCP tools."""
        return json.dumps(self.execute(query), indent=2, ensure_ascii=False)
