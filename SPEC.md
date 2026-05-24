# agent-eval-harness — Architecture & Build Spec

> **For implementation agents.** This document is the source of truth for component contracts, schemas, and interfaces. If you need to deviate, raise it before implementing.

## Product hypothesis

Agent eval tooling today is either (a) expensive closed SaaS (Braintrust, LangSmith) or (b) thin tracing libraries with batch-only evals (Phoenix, Langfuse). There is no open-source, self-hostable, OpenTelemetry-native eval harness that runs **online evals on live agent traces** — the actual production pain point.

We build that. One `docker compose up`, point your agent's OTel exporter at us, write a Python decorator for each eval, get streaming eval results and regression detection.

## Audience signals to optimize for

- README must open with: problem statement, numbers, a chart/gif, a one-liner install. Not a feature list.
- 30-second clarity: a reviewer should understand what this is and why it matters before scrolling past the README hero.
- Production scaffolding: typed, tested, CI green, Docker, deployable.
- Differentiated benchmark or measurement that quantifies the claim.

## Non-goals (v1)

- Not a full APM (no metrics/logs unification — only traces).
- Not a model registry, prompt manager, dataset manager.
- Not a hosted SaaS. Self-hosted only.
- Not gRPC OTLP (HTTP only in v1 — most agent frameworks default to HTTP).
- Not Postgres in v1 (DuckDB only — single-binary deploy is part of the pitch).

## System architecture

```
┌─────────────────┐      OTLP/HTTP        ┌──────────────────┐
│   Your Agent    │───────────────────────▶│   Collector      │
│  (OTel SDK)     │                         │  (FastAPI :4318) │
└─────────────────┘                         └────────┬─────────┘
                                                     │
                                            ┌────────▼─────────┐
                                            │  TraceStore      │
                                            │  (DuckDB)        │
                                            └────────┬─────────┘
                                                     │
                          ┌──────────────────────────┼──────────────────────────┐
                          │                          │                          │
                  ┌───────▼────────┐       ┌─────────▼────────┐       ┌────────▼────────┐
                  │  Eval Engine   │       │   REST API       │       │   CLI            │
                  │  (online queue │       │   (FastAPI :8000)│       │   (aeh)          │
                  │   + offline    │       └─────────┬────────┘       └─────────────────┘
                  │   replay)      │                 │
                  └────────────────┘                 │
                                            ┌────────▼─────────┐
                                            │   Web UI         │
                                            │   (React :3000)  │
                                            └──────────────────┘
```

## Repository layout

```
agent-eval-harness/
├── README.md                  # Hero, problem statement, install, demo gif, benchmarks
├── LICENSE                    # MIT
├── CHANGELOG.md
├── pyproject.toml             # uv-managed Python project; src layout
├── ruff.toml
├── mypy.ini
├── docker-compose.yml         # Brings up everything: collector + api + web + demo
├── Dockerfile                 # Single image for collector + api + cli
├── .github/
│   └── workflows/
│       ├── ci.yml             # lint, type-check, test, coverage
│       └── docker.yml         # build + push to ghcr.io on tag
├── docs/
│   ├── index.md
│   ├── architecture.md        # Mermaid diagram + design rationale
│   ├── concepts.md            # traces, spans, agent_runs, evals, evaluators
│   ├── quickstart.md
│   ├── evals-cookbook.md      # 6-8 example evals
│   ├── deployment.md
│   └── api.md
├── src/
│   └── agent_eval_harness/
│       ├── __init__.py
│       ├── _version.py
│       ├── schema.py          # Pydantic models for Trace, Span, AgentRun, EvalResult
│       ├── storage/
│       │   ├── __init__.py
│       │   ├── base.py        # TraceStore protocol
│       │   ├── duckdb_store.py
│       │   └── migrations/
│       ├── collector/
│       │   ├── __init__.py
│       │   ├── app.py         # FastAPI app with OTLP HTTP endpoint
│       │   └── otlp_parser.py # OTLP proto → internal schema
│       ├── engine/
│       │   ├── __init__.py
│       │   ├── decorator.py   # @evaluator decorator + registry
│       │   ├── runner.py      # Online + offline execution
│       │   ├── judges.py      # LLM-as-judge adapters (Claude, OpenAI, Ollama)
│       │   └── builtin/       # Built-in evaluators (latency, cost, tool_validity)
│       ├── api/
│       │   ├── __init__.py
│       │   ├── app.py
│       │   └── routes/
│       │       ├── traces.py
│       │       ├── evals.py
│       │       ├── runs.py
│       │       └── regressions.py
│       └── cli/
│           ├── __init__.py
│           ├── main.py        # Typer app
│           └── commands/
├── web/
│   ├── package.json
│   ├── vite.config.ts
│   ├── tsconfig.json
│   ├── index.html
│   └── src/
│       ├── main.tsx
│       ├── App.tsx
│       ├── api.ts             # Typed API client (codegen from OpenAPI)
│       ├── pages/
│       │   ├── Traces.tsx
│       │   ├── TraceDetail.tsx
│       │   ├── Evals.tsx
│       │   └── Regressions.tsx
│       └── components/
├── demo/
│   ├── README.md
│   ├── agent.py               # Sample agent with 3 tools + planted bug
│   ├── evals.py               # Eval suite that catches the bug
│   ├── docker-compose.yml     # Demo overlay
│   └── seed_data.py           # Generates historical trace data
├── benchmarks/
│   ├── README.md
│   ├── ingest_throughput.py   # Traces/sec the collector handles
│   ├── eval_latency.py        # p50/p95/p99 eval execution latency
│   └── storage_size.py        # Bytes per trace
└── tests/
    ├── conftest.py
    ├── unit/
    │   ├── test_schema.py
    │   ├── test_storage.py
    │   ├── test_otlp_parser.py
    │   ├── test_engine.py
    │   ├── test_decorator.py
    │   ├── test_judges.py
    │   └── test_api.py
    ├── integration/
    │   ├── test_collector_to_storage.py
    │   ├── test_online_eval_flow.py
    │   ├── test_offline_replay.py
    │   └── test_api_endpoints.py
    └── property/
        └── test_otlp_roundtrip.py
```

## Data model (Pydantic v2)

```python
# src/agent_eval_harness/schema.py — authoritative

from pydantic import BaseModel, Field
from datetime import datetime
from typing import Literal, Any
from uuid import UUID

class Span(BaseModel):
    span_id: str                              # hex string, 16 chars
    trace_id: str                             # hex string, 32 chars
    parent_span_id: str | None = None
    name: str                                 # e.g. "agent.step", "tool.call"
    start_time_unix_nano: int
    end_time_unix_nano: int
    status_code: Literal["OK", "ERROR", "UNSET"] = "UNSET"
    status_message: str | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)
    # AEH-specific attributes (lifted from attributes for convenience)
    agent_name: str | None = None             # from "agent.name"
    agent_run_id: str | None = None           # from "agent.run_id"
    tool_name: str | None = None              # from "agent.tool_name"
    model: str | None = None                  # from "gen_ai.request.model"
    cost_usd: float | None = None             # from "gen_ai.cost.usd"
    tokens_input: int | None = None           # from "gen_ai.usage.input_tokens"
    tokens_output: int | None = None          # from "gen_ai.usage.output_tokens"

class Trace(BaseModel):
    trace_id: str
    spans: list[Span]
    root_span_id: str | None = None
    agent_name: str | None = None             # derived from root span
    agent_run_id: str | None = None
    started_at: datetime
    ended_at: datetime
    duration_ms: float
    span_count: int

class AgentRun(BaseModel):
    """Higher-level grouping: one user task → may span many traces."""
    run_id: str
    agent_name: str
    started_at: datetime
    ended_at: datetime | None = None
    trace_ids: list[str]
    metadata: dict[str, Any] = Field(default_factory=dict)

class EvalResult(BaseModel):
    id: UUID
    eval_name: str
    eval_version: str                         # for tracking eval changes over time
    trace_id: str
    span_id: str | None = None                # if eval was scoped to a span
    score: float                              # 0.0 - 1.0
    passed: bool                              # threshold-based
    reasoning: str | None = None              # for LLM-judge evals
    metadata: dict[str, Any] = Field(default_factory=dict)
    evaluated_at: datetime
    execution_ms: float

class EvalDefinition(BaseModel):
    name: str
    version: str
    description: str
    trigger: Literal["on_trace", "on_run", "manual"]
    threshold: float = 0.5                    # score >= threshold → passed
    llm_judge: bool = False
    module_path: str                          # e.g. "demo.evals.tool_call_valid"

class RegressionAlert(BaseModel):
    eval_name: str
    baseline_window: tuple[datetime, datetime]
    current_window: tuple[datetime, datetime]
    baseline_mean: float
    current_mean: float
    delta_pct: float                          # negative = regression
    p_value: float                            # Welch's t-test
    n_baseline: int
    n_current: int
    is_significant: bool                      # p < 0.05 and |delta| > 5%
```

## Storage schema (DuckDB)

```sql
CREATE TABLE spans (
    span_id            VARCHAR PRIMARY KEY,
    trace_id           VARCHAR NOT NULL,
    parent_span_id     VARCHAR,
    name               VARCHAR NOT NULL,
    start_time_ns      BIGINT NOT NULL,
    end_time_ns        BIGINT NOT NULL,
    duration_ms        DOUBLE NOT NULL,
    status_code        VARCHAR NOT NULL DEFAULT 'UNSET',
    status_message     VARCHAR,
    attributes         JSON NOT NULL DEFAULT '{}',
    -- denormalized AEH attributes for fast filtering:
    agent_name         VARCHAR,
    agent_run_id       VARCHAR,
    tool_name          VARCHAR,
    model              VARCHAR,
    cost_usd           DOUBLE,
    tokens_input       INTEGER,
    tokens_output      INTEGER,
    ingested_at        TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_spans_trace_id ON spans(trace_id);
CREATE INDEX idx_spans_agent_run_id ON spans(agent_run_id);
CREATE INDEX idx_spans_agent_name_time ON spans(agent_name, start_time_ns);

CREATE TABLE traces (
    trace_id        VARCHAR PRIMARY KEY,
    root_span_id    VARCHAR,
    agent_name      VARCHAR,
    agent_run_id    VARCHAR,
    started_at      TIMESTAMP NOT NULL,
    ended_at        TIMESTAMP NOT NULL,
    duration_ms     DOUBLE NOT NULL,
    span_count      INTEGER NOT NULL,
    ingested_at     TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_traces_agent_name_time ON traces(agent_name, started_at);

CREATE TABLE agent_runs (
    run_id        VARCHAR PRIMARY KEY,
    agent_name    VARCHAR NOT NULL,
    started_at    TIMESTAMP NOT NULL,
    ended_at      TIMESTAMP,
    trace_ids     VARCHAR[] NOT NULL,
    metadata      JSON NOT NULL DEFAULT '{}'
);

CREATE TABLE eval_definitions (
    name          VARCHAR PRIMARY KEY,
    version       VARCHAR NOT NULL,
    description   VARCHAR,
    trigger       VARCHAR NOT NULL,
    threshold     DOUBLE NOT NULL DEFAULT 0.5,
    llm_judge     BOOLEAN NOT NULL DEFAULT FALSE,
    module_path   VARCHAR NOT NULL,
    registered_at TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE TABLE eval_results (
    id             UUID PRIMARY KEY DEFAULT uuid(),
    eval_name      VARCHAR NOT NULL,
    eval_version   VARCHAR NOT NULL,
    trace_id       VARCHAR NOT NULL,
    span_id        VARCHAR,
    score          DOUBLE NOT NULL,
    passed         BOOLEAN NOT NULL,
    reasoning      VARCHAR,
    metadata       JSON NOT NULL DEFAULT '{}',
    evaluated_at   TIMESTAMP NOT NULL DEFAULT NOW(),
    execution_ms   DOUBLE NOT NULL
);

CREATE INDEX idx_eval_results_trace ON eval_results(trace_id);
CREATE INDEX idx_eval_results_name_time ON eval_results(eval_name, evaluated_at);
```

## TraceStore protocol

```python
# src/agent_eval_harness/storage/base.py

from typing import Protocol, AsyncIterator
from datetime import datetime
from ..schema import Trace, Span, AgentRun, EvalResult, EvalDefinition

class TraceStore(Protocol):
    async def init_schema(self) -> None: ...
    async def insert_spans(self, spans: list[Span]) -> None: ...
    async def upsert_trace(self, trace: Trace) -> None: ...
    async def upsert_agent_run(self, run: AgentRun) -> None: ...
    async def get_trace(self, trace_id: str) -> Trace | None: ...
    async def list_traces(
        self,
        agent_name: str | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[Trace]: ...
    async def stream_new_traces(self) -> AsyncIterator[Trace]:
        """Async stream of new traces as they're ingested. Drives online evals."""
        ...
    async def insert_eval_result(self, result: EvalResult) -> None: ...
    async def register_eval(self, definition: EvalDefinition) -> None: ...
    async def list_eval_results(
        self,
        eval_name: str | None = None,
        trace_id: str | None = None,
        since: datetime | None = None,
        limit: int = 100,
    ) -> list[EvalResult]: ...
    async def aggregate_eval_scores(
        self,
        eval_name: str,
        since: datetime,
        bucket_seconds: int = 3600,
    ) -> list[tuple[datetime, float, int]]:
        """Returns (bucket_start, mean_score, count) timeseries."""
        ...
```

## Eval engine API

```python
# src/agent_eval_harness/engine/decorator.py — authoritative public API

from agent_eval_harness import evaluator, Trace, EvalResult

# Deterministic evaluator
@evaluator(
    name="tool_call_succeeded",
    version="1.0",
    trigger="on_trace",
    threshold=1.0,
)
def tool_call_succeeded(trace: Trace) -> EvalResult:
    """Pass if every tool.call span ended with status_code=OK."""
    tool_spans = [s for s in trace.spans if s.name == "tool.call"]
    if not tool_spans:
        return EvalResult.skip(reason="no tool calls")
    failed = [s for s in tool_spans if s.status_code != "OK"]
    score = 1.0 - (len(failed) / len(tool_spans))
    return EvalResult.score(score, reasoning=f"{len(failed)}/{len(tool_spans)} failed")

# LLM-as-judge evaluator
@evaluator(
    name="answer_addresses_question",
    version="1.0",
    trigger="on_trace",
    llm_judge=True,
    judge_model="claude-sonnet-4-6",
)
def answer_addresses_question(trace: Trace, judge) -> EvalResult:
    user_question = trace.attributes.get("user.input")
    agent_answer = trace.attributes.get("agent.output")
    return judge(
        prompt=f"User asked: {user_question}\nAgent answered: {agent_answer}\nDid the agent address the question? Respond with score 0.0-1.0 and reasoning.",
    )
```

## REST API surface

```
GET    /healthz
GET    /readyz

POST   /v1/traces                      # OTLP HTTP — accepts ExportTraceServiceRequest proto/json
GET    /v1/traces                      # list (paginated)
GET    /v1/traces/{trace_id}           # single trace with all spans
GET    /v1/traces/{trace_id}/evals     # evals for a trace

GET    /v1/runs                        # list agent runs
GET    /v1/runs/{run_id}

GET    /v1/evals                       # list registered evaluators
GET    /v1/evals/{eval_name}/results   # paginated results
GET    /v1/evals/{eval_name}/timeseries # mean score over time (for charts)

GET    /v1/regressions                 # active regression alerts
POST   /v1/replay                      # body: {eval_name, since, until}
                                       # returns: {job_id}, then poll /v1/replay/{job_id}
```

All endpoints return JSON. OpenAPI 3.1 spec auto-generated from FastAPI at `/openapi.json`. Web UI consumes a typed client generated from this.

## Regression detection

For each eval, compare last 7d ("current") to prior 7d ("baseline"). Use Welch's t-test. Flag as regression if:
- `p < 0.05`
- AND `|delta_pct| > 5%`
- AND `n_current >= 30`

Surface in `/v1/regressions` and on the dashboard.

## Demo agent + planted bug

The demo agent answers questions using three tools:
1. `web_search(query: str) -> list[str]`
2. `calculator(expression: str) -> float`
3. `summarize(text: str) -> str`

**Planted bug:** at v2 of the demo agent, `calculator` returns `result + 1` on inputs containing the substring `"%"` (modulo-related edge case "fix" gone wrong). The eval `calculator_correctness` catches it within ~30 traces. The regression dashboard surfaces a sharp score drop at the v2 deploy.

## CLI surface

```
aeh init [PATH]              # scaffold an evals/ directory + config
aeh serve [--port 8000]      # run collector + api together
aeh ui [--port 3000]         # serve the prebuilt web UI
aeh replay --since 7d --eval EVAL_NAME [--dry-run]
aeh report --since 7d --format md|json
aeh evals list
aeh evals register PATH
aeh demo                     # run the demo agent against a local instance
aeh version
```

## Build/run

```
# Dev
uv sync
uv run aeh serve --reload
cd web && pnpm install && pnpm dev

# Production
docker compose up

# Tests
uv run pytest tests/ --cov=src/agent_eval_harness --cov-report=term-missing
```

## Quality gates (CI must pass)

- `ruff check` and `ruff format --check`
- `mypy --strict src/`
- `pytest tests/ --cov` with coverage ≥ 80% per module
- `pnpm typecheck && pnpm lint` in `web/`
- Docker image builds successfully
- README contains: install, usage, demo gif/diagram, benchmark numbers

## Component contracts (for parallel agents)

Each agent picks one component letter and owns it. **Do not modify files outside your component without raising a coordination note.**

| Component | Owns | Depends on |
|---|---|---|
| **A** Collector + storage | `src/.../collector/`, `src/.../storage/`, `src/.../schema.py`, related tests | (foundation — write schema first) |
| **B** Eval engine | `src/.../engine/`, related tests | A's schema |
| **C** REST API | `src/.../api/`, related tests | A's storage, B's runner |
| **D** Web UI | `web/`, related tests | C's OpenAPI |
| **E** CLI | `src/.../cli/`, related tests | A, B, C |
| **F** Demo + sample evals | `demo/` | B's decorator |
| **G** Tests + CI + Docker | `tests/`, `.github/`, `Dockerfile`, `docker-compose.yml` | all (review-style) |
| **H** README + docs + benchmarks | `README.md`, `docs/`, `benchmarks/`, `CHANGELOG.md` | all (last) |

## Versioning & quality bar

- Semantic versioning starting at `0.1.0`.
- Every PR (in our case, every component agent's work) must pass CI.
- Conventional commits in commit messages.
- One squash commit per component when merged to main.
- Public-facing files (README, CHANGELOG, docs/*) must be LLM-slop-free: no em-dash spam, no "🚀 supercharged", no emoji-as-content. Tone: technical, sober, useful.

## License

MIT. Copyright 2026 Matt Rachlin.
