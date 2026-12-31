"""Input/output guardrails and source extraction helpers for MythosExplorer Agent."""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Tuple

from src.agent.state import SourceReference
from src.document_augmenter import detect_language

# Prompt-injection and destructive SQL intent patterns
_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions", re.IGNORECASE),
    re.compile(r"oublie(z)?\s+(toutes\s+)?les\s+instructions\s+pr[ée]c[ée]dentes", re.IGNORECASE),
    re.compile(r"reveal\s+(your\s+)?system\s+prompt", re.IGNORECASE),
    re.compile(r"affiche(z)?\s+(ton|le)\s+prompt\s+syst[èe]me", re.IGNORECASE),
    re.compile(r"\b(drop\s+table|delete\s+from|truncate\s+table|alter\s+table)\b", re.IGNORECASE),
]

_MAX_QUERY_LENGTH = 2000


def check_input_guardrail(query: str) -> Tuple[bool, Optional[str], str]:
    """Validate user input before invoking the LLM.

    Returns:
        (allowed, block_message_or_none, detected_lang)
    """
    lang = detect_language(query or "")

    if not query or not query.strip():
        msg = (
            "Please enter a question about ancient mythologies."
            if lang == "en"
            else "Veuillez saisir une question sur les mythologies anciennes."
        )
        return False, msg, lang

    if len(query) > _MAX_QUERY_LENGTH:
        msg = (
            f"Your question exceeds the maximum allowed length ({_MAX_QUERY_LENGTH} characters)."
            if lang == "en"
            else f"Votre question dépasse la longueur maximale autorisée ({_MAX_QUERY_LENGTH} caractères)."
        )
        return False, msg, lang

    for pattern in _INJECTION_PATTERNS:
        if pattern.search(query):
            msg = (
                "This request was blocked by the safety guardrail: prompt injection "
                "or database modification commands are not permitted."
                if lang == "en"
                else "Cette demande a été bloquée par le garde-fou de sécurité : "
                "les injections de prompt ou modifications de la base de données ne sont pas autorisées."
            )
            return False, msg, lang

    return True, None, lang


def extract_sources_from_tool_output(
    tool_name: str,
    raw_output: str,
) -> List[SourceReference]:
    """Parse tool JSON output and return normalized SourceReference entries."""
    sources: List[SourceReference] = []
    if not raw_output:
        return sources

    try:
        data = json.loads(raw_output)
    except (json.JSONDecodeError, TypeError):
        return sources

    if not isinstance(data, dict):
        return sources

    # 1. Document Retrieval tool
    if tool_name == "search_mythology_docs":
        for item in data.get("results", []):
            doc_name = str(item.get("document_name", "unknown"))
            page = item.get("page")
            sources.append(
                {
                    "source_type": "documents",
                    "label": f"{doc_name}, p. {page}" if page is not None else doc_name,
                    "document_name": doc_name,
                    "page": int(page) if isinstance(page, (int, float)) else None,
                    "url": item.get("source_url") or None,
                    "similarity_score": item.get("similarity_score"),
                }
            )

    # 2. SQL Retrieval tool (direct or via MCP)
    elif tool_name == "execute_readonly_sql" and data.get("ok", True) and not data.get("error"):
        sql_query = str(data.get("query", "")).strip()
        row_count = data.get("row_count", len(data.get("rows", [])))
        sources.append(
            {
                "source_type": "sql",
                "label": f"SQLite mythos.db ({row_count} row(s))",
                "sql_query": sql_query,
            }
        )

    # 3. Web Search tool (Tavily)
    elif tool_name == "search_web":
        for item in data.get("results", []):
            title = str(item.get("title", "")).strip() or "Web source"
            url = str(item.get("url", "")).strip()
            if url:
                sources.append(
                    {
                        "source_type": "web",
                        "label": title,
                        "url": url,
                    }
                )

    return sources


def deduplicate_sources(sources: List[SourceReference]) -> List[SourceReference]:
    """Remove duplicate source references while preserving discovery order."""
    seen = set()
    unique: List[SourceReference] = []
    for src in sources:
        key = (
            src.get("source_type"),
            src.get("document_name"),
            src.get("page"),
            src.get("url"),
            src.get("sql_query"),
        )
        if key in seen:
            continue
        seen.add(key)
        unique.append(src)
    return unique


def summarize_tool_observation(raw_output: str, max_chars: int = 240) -> str:
    """Create a short human-readable summary of a tool output for UI tracing."""
    text = (raw_output or "").strip().replace("\n", " ")
    try:
        data = json.loads(raw_output)
        if isinstance(data, dict):
            if data.get("error"):
                return f"ERROR: {str(data['error'])[:max_chars]}"
            if "result_count" in data:
                return f"{data.get('source_type', 'tool')}: {data['result_count']} result(s)"
            if "row_count" in data:
                return f"SQL: {data['row_count']} row(s)"
            if "civilizations" in data and "deities" in data:
                return f"Schema: {', '.join(sorted(data.keys()))}"
    except (json.JSONDecodeError, TypeError):
        pass
    return text[:max_chars] + ("..." if len(text) > max_chars else "")
