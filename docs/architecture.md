# Architecture

## Components and dataflow

```mermaid
flowchart LR
    subgraph Your_Stack["Your stack"]
        AGENT["Your agent\n(OTel SDK)"]
    end

    subgraph AEH["agent-eval-harness (single process)"]
        COLLECTOR["Collector\nPOST /v1/traces\n(OTLP/HTTP)"]
        STORE[("TraceStore\nDuckDB")]
        ENGINE["Eval engine\nstream + replay\n@evaluator registry"]
        API["REST API\nFastAPI :8000"]
    end

    subgraph Clients["Clients"]
        UI["Web UI\nReact :3000"]
        CLI["aeh CLI"]
        JUDGE["LLM judges\nClaude / OpenAI / Ollama"]
    end

    AGENT -- "OTLP/JSON" --> COLLECTOR
    COLLECTOR --> STORE
    STORE -- "stream_new_traces()" --> ENGINE
    ENGINE -- "EvalResult" --> STORE
    ENGINE <-- "judge(prompt)" --> JUDGE
    API <--> STORE
    UI <--> API
    CLI <--> API
```

Everything in the `AEH` box is one Python process. There are no separate
collector / engine / API services to deploy, no queue between them, no
extra config to wire up.

## Request paths

**Ingest.** An agent's OTel SDK exports a batch of spans as an
`ExportTraceServiceRequest` payload to `POST /v1/traces`. The collector
route parses the OTLP envelope into `Span` Pydantic models, persists them
through `TraceStore.insert_spans`, derives one `Trace` summary per
`trace_id`, upserts those, and pushes each new trace onto an in-process
async queue.

**Online evals.** `EvalRunner.run_online()` drives that queue. For each
new trace it gathers every registered evaluator whose trigger is
`on_trace`, runs them in parallel under a bounded semaphore (default 64),
and writes each result back to the store via `insert_eval_result`. A
crashing or timing-out evaluator does not affect siblings or future
traces.

**Reads.** `GET /v1/traces`, `GET /v1/runs`, `GET /v1/evals/{name}/results`,
and `GET /v1/evals/{name}/timeseries` all read directly from DuckDB. The
web UI consumes a typed client generated from the FastAPI OpenAPI 3.1
schema.

**Replay.** `POST /v1/replay` enqueues a background task that calls
`EvalRunner.replay(eval_names=..., since=..., until=...)`. Replay reuses
the same evaluators and persistence path as online execution, so a
historical run produces results indistinguishable from live ones except
for the `evaluated_at` timestamp.

**Regression detection.** `GET /v1/regressions` invokes
`engine.regression.detect_regressions(store)`. For each eval it pulls the
last fourteen days of results from the store, splits them into a current
window (last 7d) and a baseline window (prior 7d), and runs a Welch's
t-test. An alert fires if `p < 0.05`, `|delta_pct| > 5%`, and
`n_current >= 30`. The UI surfaces it on the regressions page.

## Design decisions and why

### DuckDB as the store

We picked DuckDB instead of Postgres or SQLite for three reasons:

1. **Single-binary deploy.** No separate database to install, configure,
   back up, or upgrade in lockstep. The Docker image is one Python
   process that mounts a DuckDB file at `/data/aeh.duckdb`. For a self-
   hosted tool aimed at a small team running a handful of agents, this
   matches the operational budget the user actually has.
2. **Columnar reads.** The hot read path is "score timeseries for one
   evaluator over the last 7 days", which is a `GROUP BY time_bucket`
   over millions of rows. DuckDB does this an order of magnitude faster
   than row-oriented SQLite on the same dataset, with no extra indexing
   work.
3. **JSON columns work.** OTLP attributes are an arbitrary key/value bag.
   We denormalize the AEH-known attributes (`agent.name`, `tool.name`,
   `gen_ai.cost.usd`, ...) into typed columns for fast filtering, and
   keep the raw attribute map as JSON for everything else. DuckDB's JSON
   extension lets us index or query into that without changing schema.

The trade-off is real: DuckDB only supports a single writer per file. We
fence writes with an `asyncio.Lock` in `DuckDBStore`. This is fine for a
single-process deployment but it means horizontal write-scaling is not
on the table without changing stores. Postgres support is on the v0.2
roadmap for exactly this reason.

### Online evals as a first-class path

Most open-source eval tooling is offline-first: emit traces to a file
or a hosted backend, then run evals later in a notebook or CI job. That
is the wrong shape for production agents because the feedback loop is
days long, and by the time anyone runs the eval the bad version is
already deployed.

We make the online loop the default. `run_online()` is the same process
that owns the store; results land in the same table the dashboard reads
from. Latency from "trace ingested" to "eval result visible" is
typically under 10 ms on a laptop (see `benchmarks/eval_latency.py`).

Offline replay is still a first-class operation through `aeh replay` and
`POST /v1/replay`. It is the same evaluator code, just over historical
traces — useful for backfilling a new evaluator, or for re-running an
evaluator with a fixed bug.

### Welch's t-test for regression detection

The eval engine compares the mean score in two windows (last 7d vs prior
7d). A naive comparison ("score dropped by 5%") fires constantly when
sample sizes are small. We use Welch's t-test (unequal variances,
unequal sample sizes) because:

- Eval scores in a window are noisy. Sample size matters as much as the
  point estimate.
- `scipy.stats.ttest_ind(..., equal_var=False)` is one line of code and
  has no extra dependencies beyond what we already need for stats.
- The combined gate (`p < 0.05` AND `|delta_pct| > 5%` AND
  `n_current >= 30`) avoids two failure modes: false positives on small
  samples (the p-value rules them out) and trivially-significant changes
  on large samples (the delta_pct floor rules them out).

The thresholds are not tunable per evaluator in v0.1. The right move
once we have real workloads is to learn them per evaluator, but for now
the fixed gate is honest and reproducible.

### OpenTelemetry as the wire format

We did not invent a trace schema. OTLP is the de facto standard, every
major agent framework (OpenAI Agents SDK, LangChain, LlamaIndex, Pydantic
AI) either ships an OTel exporter or accepts one being attached. By
speaking OTLP/HTTP on `POST /v1/traces`, the integration on the user's
side is a one-line env var change pointing at the harness.

We do not support gRPC OTLP in v0.1. Every agent framework defaults to
HTTP, the gRPC path adds protobuf and HTTP/2 deps for marginal latency
gain at the volume we expect. v0.2 may add it if there is real demand.

### FastAPI and Pydantic v2 for the API

The web UI consumes a typed TypeScript client generated from the FastAPI
OpenAPI 3.1 schema, so the API contract is enforced at compile time on
both sides. Pydantic v2 is fast enough that JSON validation is not the
bottleneck even on the ingest hot path (see the throughput benchmark).

## What's not in the architecture

- **No queue between components.** The trace stream is an in-process
  `asyncio.Queue`. If the process crashes between "insert spans" and
  "dispatch evals" the trace is persisted but its evals will only be
  computed on the next manual replay. This is a deliberate trade-off
  against operational complexity.
- **No auth.** v0.1 assumes the harness sits behind a trusted network
  (a private cluster, your laptop, a VPN). Production deployments should
  put a reverse proxy in front of it.
- **No multi-tenant isolation.** Everything in one DuckDB file. If you
  need per-agent isolation today, run one harness per agent.

See [deployment.md](deployment.md) for the operational implications and
[concepts.md](concepts.md) for the vocabulary used throughout.
