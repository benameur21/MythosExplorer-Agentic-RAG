from __future__ import annotations

import json
import sys
from pathlib import Path

# Ensure project root is importable when launched via stdio by an MCP client
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from mcp.server.fastmcp import FastMCP

from src.agent.sql_retriever import SQLRetriever

mcp = FastMCP("MythosExplorer-SQL")
_sql_retriever = SQLRetriever()


@mcp.tool()
def get_mythology_schema() -> str:
    """Return the SQLite schema (tables, columns, types, row counts, and foreign keys)."""
    try:
        return json.dumps(_sql_retriever.get_schema(), indent=2, ensure_ascii=False)
    except Exception as exc:
        return json.dumps({"error": str(exc)}, ensure_ascii=False)


@mcp.tool()
def execute_readonly_sql(query: str) -> str:
    """Execute a single safe read-only SELECT or WITH SQL query on the mythology database."""
    return _sql_retriever.execute_json(query)


if __name__ == "__main__":
    mcp.run(transport="stdio")
