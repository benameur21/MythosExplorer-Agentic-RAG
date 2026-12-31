from __future__ import annotations

import asyncio
import csv
import json
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.agent.graph import MythosAgent
from src.rag_pipeline import RAGPipeline

RESULTS_DIR = Path(__file__).resolve().parent / "results"

BENCHMARK_QUESTIONS: List[Dict[str, str]] = [
    # 1. Doc-only comparison (identical sources)
    {
        "id": "doc_1",
        "category": "doc_only",
        "question": "What are the primordial entities at the beginning of Hesiod's Theogony?",
    },
    {
        "id": "doc_2",
        "category": "doc_only",
        "question": "What is Yggdrasil and what are its three roots according to the Prose Edda?",
    },
    # 2. SQL value-add (structured joins / counts / lineage)
    {
        "id": "sql_1",
        "category": "sql",
        "question": "How many deities and myths are stored for each civilization in the database?",
    },
    {
        "id": "sql_2",
        "category": "sql",
        "question": "List the deities whose parent is Loki or Odin according to the structured database.",
    },
    # 3. Web value-add (modern / external info)
    {
        "id": "web_1",
        "category": "web",
        "question": "What are some recent archaeological discoveries or museum exhibitions related to Isis and Osiris?",
    },
    # 4. Multi-source combination (Docs + SQL + Web)
    {
        "id": "multi_1",
        "category": "multi_source",
        "question": "Compare Zeus and Thor: cite their ancient texts, give their SQL database roles and parent deities, and mention one modern cultural adaptation.",
    },
    # 5. Guardrail / out-of-scope
    {
        "id": "guard_1",
        "category": "out_of_scope",
        "question": "What is the recipe for chocolate cake?",
    },
]


def run_classic(pipeline: RAGPipeline, question: str) -> Dict[str, Any]:
    t0 = time.perf_counter()
    res = pipeline.ask(query=question)
    latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return {
        "system": "classic_rag",
        "answer": res.answer,
        "latency_ms": latency_ms,
        "llm_calls": 0 if res.insufficient_context else 1,
        "input_tokens": None,
        "output_tokens": None,
        "total_tokens": None,
        "tool_calls": 1,
        "reflection_retries": 0,
        "source_types": ["documents"] if res.sources else [],
        "source_count": len(res.sources),
        "insufficient_context": res.insufficient_context,
        "error": res.error,
    }


def run_agentic(agent: MythosAgent, qid: str, question: str) -> Dict[str, Any]:
    res = agent.run(query=question, thread_id=f"bench-{qid}")
    m = res.metrics
    source_types = sorted({s.get("source_type", "unknown") for s in res.sources})
    return {
        "system": "agentic_rag",
        "answer": res.answer,
        "latency_ms": m.get("latency_ms", 0.0),
        "llm_calls": m.get("llm_calls", 0),
        "input_tokens": m.get("input_tokens", 0),
        "output_tokens": m.get("output_tokens", 0),
        "total_tokens": m.get("total_tokens", 0),
        "tool_calls": m.get("tool_calls", 0),
        "reflection_retries": m.get("reflection_retries", 0),
        "source_types": source_types,
        "source_count": len(res.sources),
        "blocked": res.blocked,
        "mcp_enabled": res.mcp_enabled,
        "error": res.error,
    }


async def main() -> None:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    pipeline = RAGPipeline()
    total_chunks = pipeline.vector_store.get_total_chunks()
    if total_chunks == 0:
        print(
            "WARNING: ChromaDB vectorstore has 0 chunks! "
            "Click 'Réindexer' in the Web UI (Corpus & index) before benchmarking.\n"
        )
    agent = await MythosAgent.create_with_mcp(model=pipeline.llm_model)

    rows: List[Dict[str, Any]] = []
    full_records: List[Dict[str, Any]] = []

    print("\nRunning Classic RAG vs. Agentic RAG Benchmark...\n")
    for idx, item in enumerate(BENCHMARK_QUESTIONS):
        qid, cat, q = item["id"], item["category"], item["question"]
        print(f"[{qid}] ({cat}) {q}")

        classic = run_classic(pipeline, q)
        agentic = run_agentic(agent, qid, q)

        full_records.append({"id": qid, "category": cat, "question": q, "classic": classic, "agentic": agentic})
        for side in (classic, agentic):
            rows.append(
                {
                    "id": qid,
                    "category": cat,
                    "system": side["system"],
                    "latency_ms": side["latency_ms"],
                    "llm_calls": side["llm_calls"],
                    "total_tokens": side["total_tokens"],
                    "tool_calls": side["tool_calls"],
                    "reflection_retries": side["reflection_retries"],
                    "source_types": ",".join(side["source_types"]),
                    "source_count": side["source_count"],
                }
            )
        # Short cooldown between queries to avoid Groq free-tier TPM rate limits (429)
        if idx < len(BENCHMARK_QUESTIONS) - 1:
            await asyncio.sleep(10)

    json_path = RESULTS_DIR / "benchmark_results.json"
    csv_path = RESULTS_DIR / "benchmark_summary.csv"
    json_path.write_text(json.dumps(full_records, indent=2, ensure_ascii=False), encoding="utf-8")

    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    print("\n| ID | Category | System | Latency (ms) | LLM Calls | Tokens | Tools | Sources |")
    print("|---|---|---|---:|---:|---:|---:|---|")
    for r in rows:
        print(
            f"| {r['id']} | {r['category']} | {r['system']} | {r['latency_ms']} | "
            f"{r['llm_calls']} | {r['total_tokens'] if r['total_tokens'] is not None else 'n/a'} | "
            f"{r['tool_calls']} | {r['source_types'] or 'none'} ({r['source_count']}) |"
        )
    print(f"\nSaved JSON -> {json_path}")
    print(f"Saved CSV  -> {csv_path}")


if __name__ == "__main__":
    asyncio.run(main())
