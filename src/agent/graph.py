"""LangGraph Single-Agent workflow (Architecture 1) for MythosExplorer.

Graph topology:
    input_guardrail -> (blocked: END | allowed: agent)
    agent           -> (tool_calls: tools | draft answer: reflect)
    tools           -> agent
    reflect         -> (approved or max retries: END | retry: agent)

Features satisfying the cahier des charges:
    - Autonomous selection, chaining, and combination of Docs, SQL (MCP), and Web
    - Reflection + query reformulation when answers are incomplete or ungrounded
    - Conversational memory (MemorySaver checkpointer keyed by thread_id)
    - Input/output guardrails & iteration limits
    - Full action/observation/source traceability and token/latency metrics
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import json
import os
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import BaseTool
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, StateGraph

from config.settings import DEFAULT_LLM_MODEL, GROQ_API_KEY, LLM_TEMPERATURE
from src.agent.guardrails import (
    check_input_guardrail,
    deduplicate_sources,
    extract_sources_from_tool_output,
    summarize_tool_observation,
)
from src.agent.state import AgentMetrics, AgentState, SourceReference, TraceEvent, empty_metrics
from src.agent.tools import build_all_tools, load_mcp_sql_tools
from utils.helpers import get_logger

logger = get_logger(__name__)

_SYSTEM_PROMPT = """You are MythosExplorer Agentic, an autonomous academic research assistant specialized in ancient mythologies (Greek, Egyptian, and Norse).

You have access to 3 complementary information sources via tools:
1. **search_mythology_docs** — Local primary-source PDF corpus (ChromaDB + BGE-M3): Hesiod's Theogony, Plutarch's Isis & Osiris, Budge's Book of the Dead, Snorri's Prose Edda, and the Poetic Edda (Voluspa). Always use this for textual passages, quotes, myths, symbols, and exact page references `[document_name, p. X]`.
2. **get_mythology_schema** & **execute_readonly_sql** — Structured read-only SQLite database (`civilizations`, `deities`, `myths`). Always use this for counts, lists, comparisons across tables, filters, lineage (`parent_deity_id`), and aggregations. Call `get_mythology_schema` first if you are unsure of column names.
3. **search_web** — Live Tavily web search. Use this for modern cultural references, recent archaeological discoveries, or external mythology facts absent from the local PDFs and SQLite database. Always cite web URLs.

OPERATING RULES:
- Match the user's language (French if the user writes in French, English if in English).
- Choose ONLY the tool(s) genuinely needed for the question. Combine 2 or 3 tools whenever the question requires it.
- If a tool returns empty or weak results, reformulate your query and try again (or consult another complementary source).
- NEVER invent facts, quotes, document names, page numbers, SQL counts, or URLs.
- Clearly label every source used:
  - Documents: `[document_name, p. X]`
  - SQL: mention the SQL result/table clearly
  - Web: include the URL `[title](url)`
- If the question is completely outside mythology/history and none of the sources apply, politely state that it is outside MythosExplorer's scope without fabricating an answer.
"""

_REFLECTION_PROMPT = """You are the strict quality-control Reflector for MythosExplorer.
Evaluate the agent's DRAFT ANSWER against the USER QUESTION and the SOURCES CONSULTED.

Check:
1. Does the answer actually address the user's question?
2. Is it written in the requested language ({lang})?
3. If mythology facts are stated, are they grounded in the tool sources consulted (no obvious hallucination)?
4. Are sources/citations mentioned when tools returned data?
5. If a tool failed or returned empty results, did the agent acknowledge it or should it retry with a reformulated query?

Reply with STRICT JSON only:
{{"passed": true or false, "feedback": "short actionable instruction if false, else empty string"}}"""


def _invoke_tool_safely(tool_obj: BaseTool, tool_args: Dict[str, Any]) -> Any:
    """Invoke both sync LangChain tools and async-only MCP StructuredTools safely."""
    try:
        return tool_obj.invoke(tool_args)
    except NotImplementedError:
        # MCP adapter tools are async-only; run ainvoke() in a dedicated thread
        # so it works cleanly even inside an active event loop (Starlette/uvicorn).
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(asyncio.run, tool_obj.ainvoke(tool_args)).result()


def _normalize_tool_output(raw_output: Any) -> str:
    """Convert tool output (including MCP list-of-content-blocks) into a plain string."""
    if isinstance(raw_output, str):
        return raw_output
    if isinstance(raw_output, list):
        parts: List[str] = []
        for item in raw_output:
            if isinstance(item, dict) and "text" in item:
                parts.append(str(item["text"]))
            else:
                parts.append(str(item))
        return "\n".join(parts).strip()
    return json.dumps(raw_output, ensure_ascii=False)


def _trim_messages_for_llm(messages: List[BaseMessage], max_tool_chars: int = 2400, keep_recent: int = 12) -> List[BaseMessage]:
    """Keep recent conversation memory (always keeping a HumanMessage) while capping ToolMessages."""
    recent = messages[-keep_recent:] if len(messages) > keep_recent else list(messages)
    # Qwen/chat templates require at least one HumanMessage in the list
    if not any(isinstance(m, HumanMessage) for m in recent):
        for m in reversed(messages):
            if isinstance(m, HumanMessage):
                recent.insert(0, m)
                break
    trimmed: List[BaseMessage] = []
    for idx, msg in enumerate(recent):
        if isinstance(msg, ToolMessage):
            content = str(msg.content or "")
            limit = max_tool_chars if idx >= len(recent) - 4 else 600
            if len(content) > limit:
                content = content[:limit] + "...[truncated for context limit]"
            trimmed.append(
                ToolMessage(content=content, tool_call_id=msg.tool_call_id, name=msg.name)
            )
        else:
            trimmed.append(msg)
    return trimmed


def _extract_usage(ai_message: Any) -> Tuple[int, int, int]:
    """Extract (input_tokens, output_tokens, total_tokens) from a LangChain AIMessage."""
    usage = getattr(ai_message, "usage_metadata", None)
    if isinstance(usage, dict):
        inp = int(usage.get("input_tokens", 0) or 0)
        out = int(usage.get("output_tokens", 0) or 0)
        tot = int(usage.get("total_tokens", inp + out) or (inp + out))
        return inp, out, tot

    resp_meta = getattr(ai_message, "response_metadata", None)
    if isinstance(resp_meta, dict):
        tu = resp_meta.get("token_usage") or {}
        if isinstance(tu, dict):
            inp = int(tu.get("prompt_tokens", 0) or 0)
            out = int(tu.get("completion_tokens", 0) or 0)
            tot = int(tu.get("total_tokens", inp + out) or (inp + out))
            return inp, out, tot
    return 0, 0, 0


def _parse_reflection_json(text: str) -> Tuple[bool, str]:
    """Safely parse the Reflector's JSON verdict; default to approved on parse failure."""
    raw = (text or "").strip()
    if raw.startswith("```"):
        raw = raw.strip("`").lstrip("json").strip()
    start = raw.find("{")
    end = raw.rfind("}")
    if start != -1 and end != -1 and end > start:
        try:
            data = json.loads(raw[start : end + 1])
            passed = bool(data.get("passed", True))
            feedback = str(data.get("feedback", "")).strip()
            return passed, feedback
        except json.JSONDecodeError:
            pass
    return True, ""


@dataclass
class AgentResponse:
    """Clean result object returned to the web server, tests, and evaluation scripts."""

    query: str
    answer: str
    sources: List[SourceReference] = field(default_factory=list)
    trace: List[TraceEvent] = field(default_factory=list)
    metrics: AgentMetrics = field(default_factory=empty_metrics)
    blocked: bool = False
    error: Optional[str] = None
    model: str = ""
    mcp_enabled: bool = False


class MythosAgent:
    """Single-Agent LangGraph orchestrator combining Docs, SQL (MCP), and Web."""

    def __init__(
        self,
        tools: Optional[List[BaseTool]] = None,
        llm: Any = None,
        model: str = DEFAULT_LLM_MODEL,
        temperature: float = LLM_TEMPERATURE,
        max_iterations: int = 6,
        max_reflections: int = 1,
        checkpointer: Optional[Any] = None,
        mcp_enabled: bool = False,
    ) -> None:
        self.model_name = model
        self.temperature = temperature
        self.max_iterations = max(1, int(max_iterations))
        self.max_reflections = max(0, int(max_reflections))
        self.mcp_enabled = mcp_enabled

        self.tools: List[BaseTool] = tools if tools is not None else build_all_tools()
        self.tools_by_name: Dict[str, BaseTool] = {t.name: t for t in self.tools}

        if llm is not None:
            self.llm = llm
        else:
            api_key = os.getenv("GROQ_API_KEY", GROQ_API_KEY).strip()
            if not api_key or api_key == "your_groq_api_key_here":
                raise RuntimeError("GROQ_API_KEY is not configured in .env.")
            from langchain_groq import ChatGroq

            self.llm = ChatGroq(
                api_key=api_key,
                model=self.model_name,
                temperature=self.temperature,
                max_tokens=int(os.getenv("AGENT_MAX_TOKENS", "700")),
            )

        self.llm_with_tools = (
            self.llm.bind_tools(self.tools)
            if hasattr(self.llm, "bind_tools")
            else self.llm
        )
        self.checkpointer = checkpointer if checkpointer is not None else MemorySaver()
        self.graph = self._build_graph()

    @classmethod
    async def create_with_mcp(
        cls,
        model: str = DEFAULT_LLM_MODEL,
        temperature: float = LLM_TEMPERATURE,
        max_iterations: int = 6,
        max_reflections: int = 1,
    ) -> "MythosAgent":
        """Build a MythosAgent whose SQLite tools are loaded over stdio from FastMCP."""
        try:
            mcp_sql_tools = await load_mcp_sql_tools()
            tools = build_all_tools(sql_tools_override=mcp_sql_tools)
            logger.info("Loaded %d SQL tools via MCP server.", len(mcp_sql_tools))
            return cls(
                tools=tools,
                model=model,
                temperature=temperature,
                max_iterations=max_iterations,
                max_reflections=max_reflections,
                mcp_enabled=True,
            )
        except Exception as exc:
            logger.warning("MCP SQL loading failed (%s); falling back to local SQL tools.", exc)
            return cls(
                tools=build_all_tools(),
                model=model,
                temperature=temperature,
                max_iterations=max_iterations,
                max_reflections=max_reflections,
                mcp_enabled=False,
            )

    def _build_graph(self):
        workflow = StateGraph(AgentState)

        workflow.add_node("input_guardrail", self._node_input_guardrail)
        workflow.add_node("agent", self._node_agent)
        workflow.add_node("tools", self._node_tools)
        workflow.add_node("reflect", self._node_reflect)

        workflow.set_entry_point("input_guardrail")
        workflow.add_conditional_edges(
            "input_guardrail",
            lambda s: "end" if s.get("blocked") else "agent",
            {"end": END, "agent": "agent"},
        )
        workflow.add_conditional_edges(
            "agent",
            self._route_after_agent,
            {"tools": "tools", "reflect": "reflect"},
        )
        workflow.add_edge("tools", "agent")
        workflow.add_conditional_edges(
            "reflect",
            self._route_after_reflect,
            {"retry": "agent", "end": END},
        )

        return workflow.compile(checkpointer=self.checkpointer)

    def _node_input_guardrail(self, state: AgentState) -> Dict[str, Any]:
        query = state.get("user_query", "")
        allowed, block_msg, lang = check_input_guardrail(query)
        trace = list(state.get("trace", []))

        if not allowed:
            trace.append(
                {
                    "step": len(trace) + 1,
                    "node": "input_guardrail",
                    "action": "Blocked unsafe/invalid query",
                    "observation": block_msg or "Blocked",
                    "status": "blocked",
                }
            )
            return {
                "blocked": True,
                "block_reason": block_msg,
                "lang": lang,
                "final_answer": block_msg or "Request blocked.",
                "trace": trace,
            }

        trace.append(
            {
                "step": len(trace) + 1,
                "node": "input_guardrail",
                "action": f"Validated input (lang={lang})",
                "observation": "OK",
                "status": "ok",
            }
        )
        return {"blocked": False, "block_reason": None, "lang": lang, "trace": trace}

    def _node_agent(self, state: AgentState) -> Dict[str, Any]:
        messages: List[BaseMessage] = list(state.get("messages", []))
        metrics: AgentMetrics = dict(state.get("metrics") or empty_metrics())
        trace: List[TraceEvent] = list(state.get("trace", []))
        iterations = int(state.get("iterations", 0)) + 1

        # Put reflection feedback INSIDE the single leading SystemMessage
        # (Qwen chat templates reject trailing/multiple SystemMessages.)
        system_text = _SYSTEM_PROMPT
        feedback = state.get("reflection_feedback")
        if feedback:
            system_text += (
                f"\n\nREFLECTION FEEDBACK (attempt {state.get('reflection_retries', 0)}): "
                f"{feedback}\n"
                "Reformulate your tool query if needed, gather stronger evidence, and produce an improved final answer."
            )
        prompt_messages: List[BaseMessage] = [SystemMessage(content=system_text)]
        prompt_messages.extend(_trim_messages_for_llm(messages))

        response = self.llm_with_tools.invoke(prompt_messages)
        inp, out, tot = _extract_usage(response)
        metrics["llm_calls"] += 1
        metrics["input_tokens"] += inp
        metrics["output_tokens"] += out
        metrics["total_tokens"] += tot

        tool_calls = getattr(response, "tool_calls", None) or []
        if tool_calls and iterations < state.get("max_iterations", self.max_iterations):
            names = ", ".join(tc.get("name", "?") for tc in tool_calls)
            trace.append(
                {
                    "step": len(trace) + 1,
                    "node": "agent",
                    "action": f"Requested tool(s): {names}",
                    "observation": f"iteration {iterations}/{state.get('max_iterations', self.max_iterations)}",
                    "status": "ok",
                }
            )
            return {
                "messages": [response],
                "iterations": iterations,
                "metrics": metrics,
                "trace": trace,
                "reflection_feedback": None,
            }

        # If max_iterations was reached while the model still requested tools,
        # force one final no-tool synthesis call so draft_answer is never empty.
        if tool_calls:
            # Use HumanMessage (not SystemMessage) so Qwen/Groq templates always render cleanly
            synth_messages = prompt_messages + [
                HumanMessage(
                    content=(
                        "You have reached the maximum number of tool calls. "
                        "Do NOT call any more tools. Synthesize the best possible final answer "
                        "in the user's language using ONLY the evidence gathered above, with citations."
                    )
                )
            ]
            response = self.llm.invoke(synth_messages)
            inp2, out2, tot2 = _extract_usage(response)
            metrics["llm_calls"] += 1
            metrics["input_tokens"] += inp2
            metrics["output_tokens"] += out2
            metrics["total_tokens"] += tot2

        draft = str(getattr(response, "content", "") or "").strip()
        trace.append(
            {
                "step": len(trace) + 1,
                "node": "agent",
                "action": "Generated draft answer",
                "observation": f"{len(draft)} chars",
                "status": "ok",
            }
        )
        return {
            "messages": [response],
            "draft_answer": draft,
            "iterations": iterations,
            "metrics": metrics,
            "trace": trace,
            "reflection_feedback": None,
        }

    def _route_after_agent(self, state: AgentState) -> str:
        messages = state.get("messages", [])
        if not messages:
            return "reflect"
        last = messages[-1]
        tool_calls = getattr(last, "tool_calls", None) or []
        if tool_calls and state.get("iterations", 0) < state.get("max_iterations", self.max_iterations):
            return "tools"
        return "reflect"

    def _node_tools(self, state: AgentState) -> Dict[str, Any]:
        last_msg = state["messages"][-1]
        tool_calls = getattr(last_msg, "tool_calls", None) or []
        trace: List[TraceEvent] = list(state.get("trace", []))
        sources: List[SourceReference] = list(state.get("sources", []))
        metrics: AgentMetrics = dict(state.get("metrics") or empty_metrics())
        new_tool_messages: List[ToolMessage] = []

        for tc in tool_calls:
            t_name = str(tc.get("name", ""))
            t_args = tc.get("args") or {}
            t_id = str(tc.get("id", t_name))
            tool_obj = self.tools_by_name.get(t_name)

            if tool_obj is None:
                err = json.dumps({"error": f"Unknown tool '{t_name}'."}, ensure_ascii=False)
                new_tool_messages.append(ToolMessage(content=err, tool_call_id=t_id, name=t_name))
                trace.append(
                    {
                        "step": len(trace) + 1,
                        "node": "tools",
                        "action": f"Called unknown tool '{t_name}'",
                        "tool_name": t_name,
                        "tool_input": t_args,
                        "observation": err,
                        "status": "error",
                    }
                )
                continue

            try:
                raw_output = _invoke_tool_safely(tool_obj, t_args)
                output_str = _normalize_tool_output(raw_output)
                extracted = extract_sources_from_tool_output(t_name, output_str)
                sources.extend(extracted)
                obs = summarize_tool_observation(output_str)
                status = "warning" if obs.startswith("ERROR:") else "ok"
            except Exception as exc:
                output_str = json.dumps({"error": str(exc)}, ensure_ascii=False)
                obs = f"ERROR: {exc}"
                status = "error"

            metrics["tool_calls"] += 1
            new_tool_messages.append(ToolMessage(content=output_str, tool_call_id=t_id, name=t_name))
            trace.append(
                {
                    "step": len(trace) + 1,
                    "node": "tools",
                    "action": f"Executed {t_name}",
                    "tool_name": t_name,
                    "tool_input": t_args,
                    "observation": obs,
                    "status": status,
                }
            )

        return {
            "messages": new_tool_messages,
            "sources": deduplicate_sources(sources),
            "trace": trace,
            "metrics": metrics,
        }

    def _node_reflect(self, state: AgentState) -> Dict[str, Any]:
        trace: List[TraceEvent] = list(state.get("trace", []))
        metrics: AgentMetrics = dict(state.get("metrics") or empty_metrics())
        draft = state.get("draft_answer", "")
        retries = int(state.get("reflection_retries", 0))
        max_reflections = int(state.get("max_reflections", self.max_reflections))
        sources = state.get("sources", [])
        lang = state.get("lang", "en")

        # Skip extra LLM reflection call if no retries remain or draft is empty
        if retries >= max_reflections:
            final_text = draft or (
                "I could not generate a grounded answer from the available sources."
                if lang == "en"
                else "Je n'ai pas pu générer de réponse fondée à partir des sources disponibles."
            )
            trace.append(
                {
                    "step": len(trace) + 1,
                    "node": "reflect",
                    "action": "Finalized answer (max reflections reached)",
                    "observation": f"{len(sources)} source(s) attached",
                    "status": "ok",
                }
            )
            return {
                "reflection_passed": True,
                "final_answer": final_text,
                "trace": trace,
                "metrics": metrics,
            }

        source_summary = (
            ", ".join(f"{s.get('source_type')}:{s.get('label')}" for s in sources[:12])
            if sources
            else "NONE"
        )
        reflect_messages = [
            SystemMessage(content=_REFLECTION_PROMPT.format(lang=lang)),
            HumanMessage(
                content=(
                    f"USER QUESTION:\n{state.get('user_query', '')}\n\n"
                    f"SOURCES CONSULTED:\n{source_summary}\n\n"
                    f"DRAFT ANSWER:\n{draft}"
                )
            ),
        ]

        try:
            verdict_msg = self.llm.invoke(reflect_messages)
            inp, out, tot = _extract_usage(verdict_msg)
            metrics["llm_calls"] += 1
            metrics["input_tokens"] += inp
            metrics["output_tokens"] += out
            metrics["total_tokens"] += tot
            passed, feedback = _parse_reflection_json(str(getattr(verdict_msg, "content", "")))
        except Exception as exc:
            logger.warning("Reflection step skipped due to error: %s", exc)
            passed, feedback = True, ""

        if passed:
            trace.append(
                {
                    "step": len(trace) + 1,
                    "node": "reflect",
                    "action": "Reflection passed",
                    "observation": f"{len(sources)} source(s) verified",
                    "status": "ok",
                }
            )
            return {
                "reflection_passed": True,
                "reflection_feedback": None,
                "final_answer": draft,
                "trace": trace,
                "metrics": metrics,
            }

        retries += 1
        metrics["reflection_retries"] = retries
        trace.append(
            {
                "step": len(trace) + 1,
                "node": "reflect",
                "action": "Reflection requested retry/reformulation",
                "observation": feedback or "Insufficient grounding or completeness",
                "status": "warning",
            }
        )
        return {
            "reflection_passed": False,
            "reflection_retries": retries,
            "reflection_feedback": feedback or "Reformulate your search and verify citations.",
            "trace": trace,
            "metrics": metrics,
        }

    def _route_after_reflect(self, state: AgentState) -> str:
        if state.get("reflection_passed"):
            return "end"
        if state.get("iterations", 0) >= state.get("max_iterations", self.max_iterations):
            return "end"
        return "retry"

    def run(self, query: str, thread_id: str = "default") -> AgentResponse:
        """Run the LangGraph Single Agent synchronously with conversational memory."""
        t0 = time.perf_counter()
        initial_state: Dict[str, Any] = {
            "messages": [HumanMessage(content=query)],
            "user_query": query,
            "lang": "en",
            "blocked": False,
            "block_reason": None,
            "iterations": 0,
            "max_iterations": self.max_iterations,
            "reflection_retries": 0,
            "max_reflections": self.max_reflections,
            "reflection_feedback": None,
            "reflection_passed": False,
            "draft_answer": "",
            "final_answer": "",
            "trace": [],
            "sources": [],
            "metrics": empty_metrics(),
        }
        config = {
            "configurable": {"thread_id": thread_id},
            "recursion_limit": max(12, self.max_iterations * 4 + 4),
        }

        try:
            final_state = self.graph.invoke(initial_state, config=config)
            metrics: AgentMetrics = dict(final_state.get("metrics") or empty_metrics())
            metrics["latency_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
            answer = (
                final_state.get("final_answer")
                or final_state.get("draft_answer")
                or ""
            )
            return AgentResponse(
                query=query,
                answer=answer,
                sources=final_state.get("sources", []),
                trace=final_state.get("trace", []),
                metrics=metrics,
                blocked=bool(final_state.get("blocked")),
                model=self.model_name,
                mcp_enabled=self.mcp_enabled,
            )
        except Exception as exc:
            logger.error("Agent execution failed: %s", exc)
            metrics = empty_metrics()
            metrics["latency_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
            return AgentResponse(
                query=query,
                answer=f"Agent execution error: {exc}",
                sources=[],
                trace=[
                    {
                        "step": 1,
                        "node": "graph",
                        "action": "Unhandled execution error",
                        "observation": str(exc),
                        "status": "error",
                    }
                ],
                metrics=metrics,
                error=str(exc),
                model=self.model_name,
                mcp_enabled=self.mcp_enabled,
            )
