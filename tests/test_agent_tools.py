"""Offline tests for MythosExplorer's 3 agent tool wrappers (Docs, SQL, Web)."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock

from sql.init_db import init_database
from src.agent.sql_retriever import SQLRetriever
from src.agent.tools import (
    build_all_tools,
    build_doc_search_tool,
    build_local_sql_tools,
    build_web_search_tool,
)
from src.document_retriever import RetrievedChunk


def test_doc_search_tool_returns_structured_citations():
    fake_chunk = RetrievedChunk(
        rank=1,
        chunk_id="c1",
        content="Chaos came into being first, and next wide-bosomed Gaia.",
        document_name="hesiod_theogony.pdf",
        page=3,
        source="http://example.com",
        source_url="http://example.com",
        title="Theogony (Hesiod)",
        mythology="Mythologie grecque",
        similarity_score=0.88,
        distance=0.12,
        metadata={},
    )
    mock_retriever = MagicMock()
    mock_retriever.retrieve.return_value = [fake_chunk]

    doc_tool = build_doc_search_tool(retriever=mock_retriever)
    raw = doc_tool.invoke(
        {"query": "primordial entities Chaos", "mythology_filter": "Mythologie grecque", "top_k": 3}
    )
    data = json.loads(raw)

    assert data["source_type"] == "documents"
    assert data["result_count"] == 1
    assert data["results"][0]["document_name"] == "hesiod_theogony.pdf"
    assert data["results"][0]["page"] == 3
    mock_retriever.retrieve.assert_called_once_with(
        query="primordial entities Chaos",
        top_k=3,
        mythology_filter="Mythologie grecque",
    )


def test_web_search_tool_returns_urls_and_handles_missing_key(monkeypatch):
    mock_tavily = MagicMock()
    mock_tavily.search.return_value = {
        "results": [
            {
                "title": "New Isis Temple Discovery",
                "url": "https://example.org/isis",
                "content": "Archaeologists uncovered an inscription dedicated to Isis.",
                "score": 0.92,
            }
        ]
    }
    web_tool = build_web_search_tool(tavily_client=mock_tavily)
    data = json.loads(web_tool.invoke({"query": "recent Isis archaeological discovery", "max_results": 2}))

    assert data["source_type"] == "web"
    assert data["result_count"] == 1
    assert data["results"][0]["url"] == "https://example.org/isis"

    # Missing API key returns a clean JSON error instead of crashing
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    unconfigured_tool = build_web_search_tool(tavily_client=None)
    err_data = json.loads(unconfigured_tool.invoke({"query": "test"}))
    assert err_data["result_count"] == 0
    assert "TAVILY_API_KEY" in err_data["error"]


def test_local_sql_tools_and_bundle(tmp_path: Path):
    db_path = tmp_path / "mythos.db"
    init_database(db_path)
    sql_ret = SQLRetriever(db_path=db_path)

    sql_tools = build_local_sql_tools(sql_ret)
    schema_data = json.loads(sql_tools[0].invoke({}))
    assert set(schema_data.keys()) == {"civilizations", "deities", "myths"}

    query_data = json.loads(sql_tools[1].invoke({"query": "SELECT COUNT(*) AS n FROM deities"}))
    assert query_data["ok"] is True
    assert query_data["rows"] == [{"n": 21}]

    blocked = json.loads(sql_tools[1].invoke({"query": "DROP TABLE myths"}))
    assert blocked["ok"] is False

    all_tools = build_all_tools(
        retriever=MagicMock(retrieve=MagicMock(return_value=[])),
        sql_retriever=sql_ret,
        tavily_client=MagicMock(search=MagicMock(return_value={"results": []})),
    )
    tool_names = [t.name for t in all_tools]
    assert tool_names == [
        "search_mythology_docs",
        "get_mythology_schema",
        "execute_readonly_sql",
        "search_web",
    ]
