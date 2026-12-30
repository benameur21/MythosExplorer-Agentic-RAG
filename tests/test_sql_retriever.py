"""Offline tests for read-only SQL retrieval and security guardrails."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from sql.init_db import init_database
from src.agent.sql_retriever import SQLRetriever, validate_readonly_sql


@pytest.fixture()
def retriever(tmp_path: Path) -> SQLRetriever:
    """Create a fresh temporary SQLite DB for isolated testing."""
    db_path = tmp_path / "mythos_test.db"
    init_database(db_path)
    return SQLRetriever(db_path=db_path, max_rows=50)


def test_schema_inspection_and_foreign_keys(retriever: SQLRetriever):
    schema = retriever.get_schema()
    assert set(schema.keys()) == {"civilizations", "deities", "myths"}
    assert schema["civilizations"]["row_count"] == 3
    assert schema["deities"]["row_count"] == 21
    assert schema["myths"]["row_count"] == 15

    deity_fks = {(fk["column"], fk["references_table"]) for fk in schema["deities"]["foreign_keys"]}
    assert ("civilization_id", "civilizations") in deity_fks
    assert ("parent_deity_id", "deities") in deity_fks

    text = retriever.get_schema_text()
    assert "civilizations" in text
    assert "deities.parent_deity_id -> deities.id" in text


def test_join_filter_and_aggregation(retriever: SQLRetriever):
    res = retriever.execute(
        """
        SELECT civ.name AS civilization,
               COUNT(DISTINCT d.id) AS deity_count,
               COUNT(DISTINCT m.id) AS myth_count
        FROM civilizations civ
        LEFT JOIN deities d ON d.civilization_id = civ.id
        LEFT JOIN myths m ON m.civilization_id = civ.id
        GROUP BY civ.name
        ORDER BY civ.name
        """
    )
    assert res["ok"] is True
    assert res["row_count"] == 3
    assert res["rows"] == [
        {"civilization": "Egyptian", "deity_count": 7, "myth_count": 5},
        {"civilization": "Greek", "deity_count": 7, "myth_count": 5},
        {"civilization": "Norse", "deity_count": 7, "myth_count": 5},
    ]


def test_self_join_parent_lineage_and_with_cte(retriever: SQLRetriever):
    res = retriever.execute(
        """
        WITH greek_gods AS (
            SELECT d.name, d.parent_deity_id
            FROM deities d
            JOIN civilizations c ON c.id = d.civilization_id
            WHERE c.name = 'Greek'
        )
        SELECT g.name AS deity, p.name AS parent
        FROM greek_gods g
        JOIN deities p ON p.id = g.parent_deity_id
        WHERE g.name = 'Zeus'
        """
    )
    assert res["ok"] is True
    assert res["rows"] == [{"deity": "Zeus", "parent": "Cronus"}]


def test_filter_myths_by_theme(retriever: SQLRetriever):
    res = retriever.execute(
        "SELECT m.title, c.name AS civ FROM myths m "
        "JOIN civilizations c ON c.id = m.civilization_id "
        "WHERE m.theme = 'Chaos Monster' ORDER BY c.name"
    )
    assert res["ok"] is True
    assert res["row_count"] == 3
    assert {r["civ"] for r in res["rows"]} == {"Greek", "Norse"}


@pytest.mark.parametrize(
    "unsafe_sql",
    [
        "",
        "   -- just a comment",
        "DELETE FROM deities;",
        "DROP TABLE myths;",
        "INSERT INTO civilizations (name, region, era, primary_source, description) VALUES ('X','X','X','X','X');",
        "UPDATE deities SET domain = 'hacked' WHERE name = 'Zeus';",
        "PRAGMA writable_schema = ON;",
        "SELECT * FROM deities; DROP TABLE deities;",
        "/* sneaky */ DELETE FROM myths",
        "ALTER TABLE deities ADD COLUMN foo TEXT;",
    ],
)
def test_readonly_guardrail_blocks_unsafe_queries(retriever: SQLRetriever, unsafe_sql: str):
    ok, _ = validate_readonly_sql(unsafe_sql)
    assert ok is False

    res = retriever.execute(unsafe_sql)
    assert res["ok"] is False
    assert "Blocked by read-only guardrail" in res["error"]


def test_execute_json_and_invalid_sql_error(retriever: SQLRetriever):
    payload = json.loads(retriever.execute_json("SELECT name FROM non_existent_table"))
    assert payload["ok"] is False
    assert "no such table" in payload["error"].lower()


def test_max_rows_truncation(tmp_path: Path):
    db_path = tmp_path / "mythos_cap.db"
    init_database(db_path)
    capped = SQLRetriever(db_path=db_path, max_rows=3)
    res = capped.execute("SELECT name FROM deities ORDER BY name")
    assert res["ok"] is True
    assert res["row_count"] == 3
    assert res["truncated"] is True


def test_sqlite_connection_enforces_readonly_even_directly(retriever: SQLRetriever):
    with retriever._connect_readonly() as conn:
        with pytest.raises(sqlite3.OperationalError):
            conn.execute("DELETE FROM deities WHERE name = 'Zeus'")
