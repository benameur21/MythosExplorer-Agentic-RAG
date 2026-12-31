# 🏛️ MythosExplorer — Agentic RAG (Architecture 1 + MCP)

**An Autonomous Multi-Source Agentic RAG Assistant for Exploring & Comparing Ancient Mythologies**

MythosExplorer evolves a classic single-source RAG application into an autonomous **LangGraph Single-Agent system** (Architecture 1) capable of dynamically **selecting, querying, combining, and verifying** three complementary information sources:

1. **📄 Document Retrieval (ChromaDB + `BAAI/bge-m3`)** — 5 authentic public-domain primary-source PDFs (Greek, Egyptian, and Norse mythologies) with exact page citations (`[document_name, p. X]`).
2. **🗄️ Structured SQL Retrieval via MCP (`+1 bonus`)** — Read-only SQLite database (`data/mythos.db`, 3 relational tables with foreign keys) exposed through a **FastMCP** (`stdio`) server with double-layer read-only guardrails.
3. **🌐 Live Web Search (Tavily)** — External and recent information (archaeological discoveries, museum exhibitions, modern adaptations) with clickable source URLs.

---

## 🏗️ Architecture (Single Agent + MCP)

```mermaid
flowchart TD
    U["User Question + Session Memory (thread_id)"] --> G["Input Guardrail<br/>(length, injection, destructive SQL)"]
    G -->|"Blocked"| B["Refusal (0 LLM calls)"]
    G -->|"Valid"| A["Single Agent Node (LangGraph + Groq LLM)"]
    A -->|"Dynamic tool call(s)"| T["Tool Execution + Source Extraction + Trace"]
    T --> D["📄 search_mythology_docs<br/>(ChromaDB + BGE-M3)"]
    T --> M["🗄️ FastMCP Server (stdio)<br/>get_mythology_schema / execute_readonly_sql"]
    T --> W["🌐 search_web<br/>(Tavily Search API)"]
    D --> A
    M --> A
    W --> A
    A -->|"Draft Answer"| R["Reflection Node<br/>(grounding, language & citation check)"]
    R -->|"Needs retry & retries < max"| A
    R -->|"Approved / max retries"| O["Final Answer + Badges [PDF/SQL/WEB] + Trace + Metrics"]
```

### Why Architecture 1 (Single Agent) + MCP?
- **Cross-source synthesis:** Mythology questions benefit from one LLM seeing PDF passages, SQL rows, and web snippets simultaneously without losing exact page or URL citations.
- **Latency & token efficiency:** Lower LLM call overhead than multi-agent orchestration on free-tier Groq rate limits.
- **MCP decoupling:** Exposing the read-only SQLite tools via `mcp_server/server.py` enforces a clean security boundary and lets any MCP-compatible client reuse MythosExplorer's structured database.

---

## ✨ Key Features

- **Autonomous Multi-Source Routing** — Chooses 1, 2, or all 3 tools (`PDF`, `SQL/MCP`, `WEB`) depending on the question.
- **Reflection & Query Reformulation** — Evaluates draft answers for grounding, language matching (FR/EN), and citations; triggers targeted retries when needed.
- **Conversational Memory** — Persistent per-session context via LangGraph `MemorySaver` (`thread_id`).
- **Safety Guardrails** — Blocks prompt injection, empty/oversized inputs, and destructive SQL queries (`DELETE`, `DROP`, `UPDATE`, `PRAGMA`, multi-statement), reinforced by SQLite `?mode=ro` + `PRAGMA query_only = ON`.
- **Full Traceability & Diagnostics** — Toggleable **Diagnostic mode** in the web UI displays `LLM calls`, `Tools`, `Tokens`, `Latency`, `Retries`, `MCP: ON / Fallback`, and every step of the graph trace.
- **Modern Bilingual Web UI** — Zero-build Starlette/Uvicorn web app (`FR / EN`, `Light / Dark`), dynamic per-mode starter questions (`Agentic RAG`, `Chat Q&A`, `Compare`, `Myths`, `Symbols`), and corpus upload/reindex management.
- **Classic RAG Preserved** — All original Part 1 endpoints and modes remain intact for reproducible Before/After benchmarking.

---

## 📁 Project Structure

```text
MythosExplorer/
├── config/
│   └── settings.py                # Centralized config, .env loading, default models
├── data/
│   ├── documents/                 # 5 protected primary-source PDFs + sources_manifest.json
│   └── mythos.db                  # Relational SQLite database (auto-built from sql/)
├── sql/
│   ├── schema.sql                 # 3 tables with foreign keys & indexes
│   ├── seed.sql                   # 3 civilizations, 21 deities, 15 myths
│   └── init_db.py                 # Deterministic DB builder script
├── mcp_server/
│   └── server.py                  # FastMCP (stdio) read-only SQLite server (+1 bonus)
├── src/
│   ├── document_*.py              # Existing 8-stage Classic RAG modules (reused)
│   ├── rag_pipeline.py            # Baseline Classic RAG orchestrator
│   └── agent/
│       ├── sql_retriever.py       # Schema inspector + read-only SQLite validator/executor
│       ├── tools.py               # Doc, SQL (MCP/local), and Tavily Web tool wrappers
│       ├── state.py               # LangGraph AgentState, TraceEvent, AgentMetrics
│       ├── guardrails.py          # Input guardrails, source extraction & dedup
│       └── graph.py               # MythosAgent (LangGraph Single Agent + Reflection + Memory)
├── web/
│   ├── server.py                  # Starlette/Uvicorn API (/api/ask, /api/agent/ask, ...)
│   └── index.html                 # Modern FR/EN + Dark/Light UI with Trace & Metrics
├── eval/
│   ├── benchmark.py               # Section 6 Classic vs. Agentic comparison script
│   └── results/                   # benchmark_results.json & benchmark_summary.csv
├── tests/                         # 33 automated offline pytest checks
├── utils/
│   └── helpers.py                 # Logging, hashing & JSON helpers
├── .env.example
├── requirements.txt
└── README.md
```

---

## 🗄️ Relational SQLite Schema (`data/mythos.db`)

| Table | Rows | Key Columns & Foreign Keys |
|---|---|---|
| `civilizations` | 3 | `id` (PK), `name`, `region`, `era`, `primary_source`, `description` |
| `deities` | 21 | `id` (PK), `name`, `civilization_id` (FK → `civilizations.id`), `domain`, `role`, `symbol`, `parent_deity_id` (self-FK → `deities.id`) |
| `myths` | 15 | `id` (PK), `title`, `civilization_id` (FK → `civilizations.id`), `primary_deity_id` (FK → `deities.id`), `theme`, `estimated_period`, `summary`, `primary_source` |

Rebuild the database anytime with:
```powershell
.\venv\Scripts\python.exe sql/init_db.py
```

---

## 🚀 Installation & Running Locally

### 1. Create & activate the virtual environment
```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### 2. Configure API keys in `.env`
```powershell
Copy-Item .env.example .env
```
Fill in `.env` (never commit `.env`):
```env
GROQ_API_KEY=your_groq_api_key_here
TAVILY_API_KEY=your_tavily_api_key_here
```
*(Optional: set `GROQ_MODEL` and `AGENT_MAX_TOKENS` in `.env` to override defaults.)*

### 3. Build the SQLite DB (already included) & start the Web UI
```powershell
.\venv\Scripts\python.exe sql/init_db.py
.\venv\Scripts\python.exe web/server.py
```
Open **[http://127.0.0.1:8000](http://127.0.0.1:8000)**. On first run (if ChromaDB shows `0` chunks), open **Corpus & index** and click **Reindex** (`1–2 min` on CPU for `BAAI/bge-m3`).

### 4. Run the standalone MCP server (optional inspection)
```powershell
.\venv\Scripts\python.exe mcp_server/server.py
```

---

## 🧪 Tests & Verification

Run all **33 offline tests** (no live API keys required):
```powershell
.\venv\Scripts\python.exe -m pytest -v tests/
```
Covers:
- `test_rag_pipeline.py` — loading, parsing, chunking, embeddings, ChromaDB indexing, retrieval, generation, out-of-scope fallback, and comparison/myth/symbol modes.
- `test_sql_retriever.py` — schema & foreign keys, `JOIN`/`GROUP BY`/`WITH` CTEs, self-join lineage, row cap truncation, and blocking unsafe SQL queries.
- `test_agent_tools.py` — Doc, SQL, and Web (Tavily) tool wrappers & error handling.
- `test_agent_graph.py` — 3-source combination, Reflection retry loop, input guardrail blocking, and multi-turn conversational memory.

---

## 📊 Performance Analysis: Classic RAG vs. Agentic RAG

Run the comparative benchmark:
```powershell
.\venv\Scripts\python.exe eval/benchmark.py
```

Latest verified results (from [benchmark_summary.csv](eval/results/benchmark_summary.csv)):

| ID | Category | Classic RAG (Sources / Latency) | Agentic RAG (Sources / Latency / LLM / Tokens / Retries) |
|---|---|---|---|
| `doc_1` | Doc-only (Hesiod) | `documents` (4) • 20.8 s | `documents` (10) • 68.8 s • 8 calls • 18,674 tok • 1 retry |
| `doc_2` | Doc-only (Yggdrasil) | `documents` (4) • 9.1 s | *0 (Groq transient error / rate limit)* |
| `sql_1` | SQL (Counts/civ) | `none` (0) • 1.1 s | **`sql` (1 via MCP)** • 25.5 s • 5 calls • 8,079 tok • 1 retry |
| `sql_2` | SQL (Loki/Odin kids) | `none` (0) • 4.9 s | **`sql` (2 via MCP)** • 47.0 s • 5 calls • 6,845 tok • 0 retries |
| `web_1` | Web (Isis news) | `none` (0) • 1.2 s | **`web` (13 Tavily)** • 104.2 s • 6 calls • 15,959 tok • 1 retry |
| `multi_1` | Multi-source | `none` (0) • 7.4 s | **`documents,sql` (8)** • 66.6 s • 8 calls • 17,069 tok • 1 retry |
| `guard_1` | Out of scope | `none` (0) • 3.1 s | `none` (0 tools) • 14.1 s • 3 calls • 2,464 tok • 1 retry |

### Key Takeaways
- **Multi-source capability:** Classic RAG failed (0 sources) on all structured (`sql_1`, `sql_2`), live (`web_1`), and combined (`multi_1`) questions. Agentic RAG autonomously selected and combined the right tools.
- **Quality vs. Cost/Latency trade-off:** Agentic RAG uses **~6.8k–18.7k tokens** and higher latency (~25–104 s) due to multi-step tool calls and Reflection. For simple doc-only or out-of-scope queries, Classic RAG remains faster and cheaper.
- **Known limits:** Free-tier Groq rate limits (`TPM` / `OTPM` / `RPD`) can interrupt heavy sequential benchmarks (`doc_2`). Raising `max_iterations` or using a higher-tier LLM further improves 3-source completion (`multi_1`).

---

## 👩‍💻 Author

**Islem Ben Ameur**  
*Data Science & AI Engineer*
