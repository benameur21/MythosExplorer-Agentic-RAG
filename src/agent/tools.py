"""LangChain tool wrappers for MythosExplorer's 3 mandatory sources:
    1. Document Retrieval (existing ChromaDB + BGE-M3 retriever)
    2. SQL Retrieval (read-only SQLite via MCP server, with direct fallback)
    3. Web Search (Tavily Search API)
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from langchain_core.tools import BaseTool, tool

from config.settings import BASE_DIR, DEFAULT_TOP_K, VECTORSTORE_DIR
from src.agent.sql_retriever import DEFAULT_SQL_DB_PATH, SQLRetriever
from src.document_embeddings import EmbeddingGenerator
from src.document_index import VectorStoreIndex
from src.document_retriever import DocumentRetriever
from utils.helpers import get_logger

logger = get_logger(__name__)

MCP_SERVER_PATH = BASE_DIR / "mcp_server" / "server.py"


def build_doc_search_tool(
    retriever: Optional[DocumentRetriever] = None,
    default_top_k: int = DEFAULT_TOP_K,
) -> BaseTool:
    """Create the Document Retrieval tool wrapping the existing ChromaDB RAG retriever."""
    _retriever = retriever

    def _get_retriever() -> DocumentRetriever:
        nonlocal _retriever
        if _retriever is None:
            embedder = EmbeddingGenerator()
            vector_store = VectorStoreIndex(persist_dir=VECTORSTORE_DIR)
            _retriever = DocumentRetriever(embedder=embedder, vector_store=vector_store)
        return _retriever

    @tool
    def search_mythology_docs(
        query: str,
        mythology_filter: Optional[str] = None,
        top_k: int = default_top_k,
    ) -> str:
        """Search the local primary-source mythology PDF corpus (ChromaDB).

        Use this tool for ancient primary-source quotes, myths, symbols, and exact page
        citations from Hesiod's Theogony (Greek), Plutarch / Book of the Dead (Egyptian),
        and the Prose/Poetic Eddas (Norse).

        Args:
            query: Search query describing the myth, deity, concept, or passage (English works best).
            mythology_filter: Optional exact filter: 'Mythologie grecque', 'Mythologie égyptienne', or 'Mythologie nordique'.
            top_k: Number of chunks to retrieve (1-10, default 6).
        """
        try:
            k = max(1, min(int(top_k), 10))
            chunks = _get_retriever().retrieve(
                query=query,
                top_k=k,
                mythology_filter=mythology_filter or None,
            )
            results = [
                {
                    "rank": c.rank,
                    "document_name": c.document_name,
                    "page": c.page,
                    "mythology": c.mythology,
                    "similarity_score": c.similarity_score,
                    "content": (c.content[:650] + "...") if len(c.content) > 650 else c.content,
                }
                for c in chunks
            ]
            return json.dumps(
                {
                    "source_type": "documents",
                    "query": query,
                    "mythology_filter": mythology_filter,
                    "result_count": len(results),
                    "results": results,
                },
                ensure_ascii=False,
            )
        except Exception as exc:
            logger.error("Document retrieval tool error: %s", exc)
            return json.dumps(
                {
                    "source_type": "documents",
                    "query": query,
                    "result_count": 0,
                    "results": [],
                    "error": str(exc),
                },
                ensure_ascii=False,
            )

    return search_mythology_docs


def build_web_search_tool(
    tavily_client: Any = None,
    max_results_default: int = 5,
) -> BaseTool:
    """Create the Web Search tool backed by the Tavily API."""

    @tool
    def search_web(query: str, max_results: int = max_results_default) -> str:
        """Search the live web using Tavily for external, modern, or recent information.

        Use this tool when the user asks about recent archaeological discoveries, modern
        cultural references (movies, games, books), or external mythology facts not
        covered by the 5 ancient primary-source PDFs or the SQLite database.

        Args:
            query: Clear web search query.
            max_results: Maximum number of web results to return (1-8, default 5).
        """
        api_key = os.getenv("TAVILY_API_KEY", "").strip()
        if tavily_client is None and (not api_key or api_key == "your_tavily_api_key_here"):
            return json.dumps(
                {
                    "source_type": "web",
                    "query": query,
                    "result_count": 0,
                    "results": [],
                    "error": "TAVILY_API_KEY is not configured in .env.",
                },
                ensure_ascii=False,
            )

        try:
            k = max(1, min(int(max_results), 8))
            if tavily_client is not None:
                client = tavily_client
            else:
                from tavily import TavilyClient

                client = TavilyClient(api_key=api_key)

            response = client.search(query=query, max_results=k, search_depth="basic")
            raw_results = response.get("results", []) if isinstance(response, dict) else []
            results = [
                {
                    "title": r.get("title", ""),
                    "url": r.get("url", ""),
                    "content": (str(r.get("content", ""))[:500] + "...") if len(str(r.get("content", ""))) > 500 else str(r.get("content", "")),
                    "score": r.get("score"),
                }
                for r in raw_results
            ]
            return json.dumps(
                {
                    "source_type": "web",
                    "query": query,
                    "result_count": len(results),
                    "results": results,
                },
                ensure_ascii=False,
            )
        except Exception as exc:
            logger.error("Tavily web search error: %s", exc)
            return json.dumps(
                {
                    "source_type": "web",
                    "query": query,
                    "result_count": 0,
                    "results": [],
                    "error": str(exc),
                },
                ensure_ascii=False,
            )

    return search_web


def build_local_sql_tools(
    sql_retriever: Optional[SQLRetriever] = None,
) -> List[BaseTool]:
    """Create direct read-only SQLite LangChain tools (used as fallback or in unit tests)."""
    _sql = sql_retriever or SQLRetriever(db_path=DEFAULT_SQL_DB_PATH)

    @tool
    def get_mythology_schema() -> str:
        """Return the SQLite database schema (tables, columns, row counts, and foreign keys)."""
        try:
            return json.dumps(_sql.get_schema(), indent=2, ensure_ascii=False)
        except Exception as exc:
            return json.dumps({"error": str(exc)}, ensure_ascii=False)

    @tool
    def execute_readonly_sql(query: str) -> str:
        """Execute a single safe read-only SELECT or WITH SQL query on the mythology database.

        Always inspect the schema first with get_mythology_schema if unsure of column names.
        Supports JOIN, WHERE, GROUP BY, COUNT, and CTEs (WITH). Writes are strictly blocked.
        """
        return _sql.execute_json(query)

    return [get_mythology_schema, execute_readonly_sql]


async def load_mcp_sql_tools(server_path: Path = MCP_SERVER_PATH) -> List[BaseTool]:
    """Load the read-only SQLite tools from the FastMCP server over stdio."""
    from langchain_mcp_adapters.client import MultiServerMCPClient

    client = MultiServerMCPClient(
        {
            "mythos_sql": {
                "command": sys.executable,
                "args": [str(server_path.resolve())],
                "transport": "stdio",
            }
        }
    )
    return await client.get_tools()


def build_all_tools(
    retriever: Optional[DocumentRetriever] = None,
    sql_retriever: Optional[SQLRetriever] = None,
    tavily_client: Any = None,
    sql_tools_override: Optional[List[BaseTool]] = None,
) -> List[BaseTool]:
    """Assemble all 3 mandatory source tools for the LangGraph Single Agent."""
    doc_tool = build_doc_search_tool(retriever=retriever)
    web_tool = build_web_search_tool(tavily_client=tavily_client)
    sql_tools = sql_tools_override if sql_tools_override is not None else build_local_sql_tools(sql_retriever)
    return [doc_tool, *sql_tools, web_tool]
