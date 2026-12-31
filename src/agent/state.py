"""State schema and helper structures for MythosExplorer's LangGraph Single Agent."""

from __future__ import annotations

from typing import Annotated, Any, Dict, List, Optional, TypedDict

from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages


class TraceEvent(TypedDict, total=False):
    """Single auditable step recorded during an agent execution."""

    step: int
    node: str
    action: str
    tool_name: Optional[str]
    tool_input: Optional[Dict[str, Any]]
    observation: str
    status: str  # "ok", "blocked", "warning", "error"


class SourceReference(TypedDict, total=False):
    """Normalized source citation across Documents, SQL, and Web."""

    source_type: str  # "documents", "sql", "web"
    label: str
    document_name: Optional[str]
    page: Optional[int]
    url: Optional[str]
    sql_query: Optional[str]
    similarity_score: Optional[float]


class AgentMetrics(TypedDict):
    """Performance metrics collected per user query (used for Section 6 evaluation)."""

    llm_calls: int
    input_tokens: int
    output_tokens: int
    total_tokens: int
    latency_ms: float
    tool_calls: int
    reflection_retries: int


class AgentState(TypedDict):
    """Shared state passed through all nodes of the MythosExplorer LangGraph."""

    # Conversation history (persisted across turns via MemorySaver checkpointer)
    messages: Annotated[List[BaseMessage], add_messages]

    # Current turn metadata
    user_query: str
    lang: str
    blocked: bool
    block_reason: Optional[str]

    # Control flow counters (reset at start of each turn)
    iterations: int
    max_iterations: int
    reflection_retries: int
    max_reflections: int
    reflection_feedback: Optional[str]
    reflection_passed: bool

    # Final output and auditability
    draft_answer: str
    final_answer: str
    trace: List[TraceEvent]
    sources: List[SourceReference]
    metrics: AgentMetrics


def empty_metrics() -> AgentMetrics:
    """Return a zeroed metrics dictionary for a new turn."""
    return {
        "llm_calls": 0,
        "input_tokens": 0,
        "output_tokens": 0,
        "total_tokens": 0,
        "latency_ms": 0.0,
        "tool_calls": 0,
        "reflection_retries": 0,
    }
