# agent-eval-harness

Online evals on live agent traces. Open-source, self-hostable,
OpenTelemetry-native.

[![CI](https://github.com/matt-rachlin/agent-eval-harness/actions/workflows/ci.yml/badge.svg)](https://github.com/matt-rachlin/agent-eval-harness/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](./LICENSE)
[![Python 3.12+](https://img.shields.io/badge/python-3.12+-blue.svg)](https://www.python.org/downloads/)

```
        Your agent                     agent-eval-harness
   (OTel SDK, any lang)        (one Python process, one DuckDB file)
   ┌───────────────────┐       ┌──────────────────────────────────────┐
   │                   │       │                                      │
   │  agent.run        │ OTLP  │  Collector ── DuckDB ── Eval engine  │
   │  ├─ planner       ├──────▶│       │                  │           │
   │  ├─ tool.call     │ HTTP  │       └─────┬────────────┘           │
   │  └─ llm.request   │       │             │                        │
   │                   │       │       REST API + Web UI              │
   └───────────────────┘       │       (regressions, traces, evals)   │
                               └──────────────────────────────────────┘
```

`agent-eval-harness` (`aeh` on the command line) ingests OpenTelemetry
traces from your agent, runs Python-decorated evaluators on each one as
it arrives, and flags statistically significant regressions in eval
scores within minutes of a bad deploy. One `docker compose up` for the
whole thing.

## Why this exists

Agent eval tooling today splits into two camps. Closed SaaS (Braintrust,
LangSmith) is fast to set up but you pay per seat and per trace, and
your production traces leave your infrastructure. Open-source tracing
libraries (Langfuse, Phoenix) are self-hostable but eval is a batch
job you run in a notebook or CI — your feedback loop on a regression is
hours to days.

The harness is what's missing: a self-hostable eval tool that runs
online, on the same traces your agent is producing right now, with a
regression detector that surfaces issues against a rolling baseline.

## 30-second demo

```bash
git clone https://github.com/matt-rachlin/agent-eval-harness
cd agent-eval-harness
docker compose up -d
```

The image boots collector + API + UI on `:8000` and `:3000`. Point your
agent's OTLP/HTTP exporter at `http://localhost:8000/v1/traces` and
open `http://localhost:3000`. Or run the bundled demo:

```bash
python -m demo.seed_data --base-url http://localhost:8000 --count 300 --days 7
open http://localhost:3000/regressions
```

The demo seeds 7 days of "v1" agent history and a recent window of
buggy "v2" traces. The regression dashboard shows the score cliff at
the cutover, flagged with `p < 0.05`.

## What it does

- Accepts OTLP/HTTP traces, the format every major agent framework
  exports.
- Persists spans and trace summaries to a single DuckDB file.
- Runs Python evaluators on every new trace as it arrives, in parallel,
  with bounded concurrency.
- Supports LLM-as-judge evaluators with pluggable judges (Anthropic,
  OpenAI, Ollama).
- Detects regressions with Welch's t-test (last 7d vs prior 7d, gated
  on sample size and effect size).
- Replays evaluators against historical traces from the CLI or API.
- Ships a typed REST API (OpenAPI 3.1) and a React dashboard for trace
  browsing, eval results, and regression alerts.

## Example: writing an evaluator

An evaluator is a Python function and a decorator. The harness imports
every `*.py` under `evals/` on boot.

```python
from agent_eval_harness import Trace
from agent_eval_harness.engine import EvalReturn, evaluator


@evaluator(
    name="tool_call_succeeded",
    version="1.0",
    trigger="on_trace",
    threshold=1.0,
    description="Pass when every tool.call span ended status_code=OK.",
)
def tool_call_succeeded(trace: Trace) -> EvalReturn:
    tool_spans = [s for s in trace.spans if s.name == "tool.call"]
    if not tool_spans:
        return EvalReturn.skip("no tool calls in trace")
    failed = [s for s in tool_spans if s.status_code != "OK"]
    score = 1.0 - (len(failed) / len(tool_spans))
    return EvalReturn.scored(
        score,
        reasoning=f"{len(failed)}/{len(tool_spans)} tool calls failed",
    )
```

That's the whole thing. The runner discovers it, scores every new trace
against it, and persists the result. Six more shapes (latency, cost,
LLM-judge, PII regex, tool order, retry count) are in
[docs/evals-cookbook.md](docs/evals-cookbook.md).

## Benchmarks

Numbers from `uv run python -m benchmarks.run_all` on a 12th Gen Intel
i9-12900K with 62 GB RAM (Linux 6.18, Python 3.13, DuckDB 1.1). All
benchmarks run in-process through `fastapi.testclient.TestClient` — no
network involved, so these are the upper bound for what a single
process can do. Reproduce with the script.

| Benchmark | Metric |
|---|---|
| Ingest, 10k OTLP requests × 5 spans   | ~510 spans/s, ~102 req/s |
| Ingest, 2k OTLP requests × 50 spans   | ~760 spans/s, ~15 req/s |
| Eval execution latency, deterministic | p50 1.04 ms, p95 1.25 ms, p99 1.45 ms |
| Storage on disk, 10k spans, small attrs | ~263 bytes/span (2.5 MiB total) |
| Storage on disk, 10k spans, padded     | ~290 bytes/span (2.8 MiB total) |

Ingest throughput in v0.1 is bounded by DuckDB's single-writer model
and a per-request `anyio.to_thread.run_sync` round-trip — this is a
known limit, see [docs/deployment.md](docs/deployment.md). Eval
latency is well under the time it takes to persist the result. For
the full breakdown and methodology, see
[benchmarks/README.md](benchmarks/README.md) and
[benchmarks/RESULTS.md](benchmarks/RESULTS.md).

## Architecture

```mermaid
flowchart LR
    AGENT["Your agent\n(OTel SDK)"]
    COLLECTOR["Collector\nPOST /v1/traces"]
    STORE[("TraceStore\nDuckDB")]
    ENGINE["Eval engine\nonline + replay"]
    API["REST API\nFastAPI :8000"]
    UI["Web UI\n:3000"]

    AGENT -->|OTLP/JSON| COLLECTOR
    COLLECTOR --> STORE
    STORE --> ENGINE
    ENGINE --> STORE
    API <--> STORE
    UI <--> API
```

Everything inside the harness is one process. There is no queue or
broker between collector and engine — the trace stream is an
in-process async queue. See [docs/architecture.md](docs/architecture.md)
for the dataflow detail and the rationale behind the major design
decisions.

## Documentation

- [Quickstart](docs/quickstart.md) — install, run, write your first
  evaluator.
- [Concepts](docs/concepts.md) — traces, spans, agent runs, evaluators,
  judges, regression alerts.
- [Evaluator cookbook](docs/evals-cookbook.md) — seven worked examples
  with notes on when each shape fits.
- [REST API](docs/api.md) — endpoint reference. Live OpenAPI at
  `/openapi.json`.
- [Architecture](docs/architecture.md) — diagram and design rationale.
- [Deployment](docs/deployment.md) — Docker, env vars, scaling notes,
  known limitations.

## How it compares

What the harness does today (v0.1) vs the tools people most often ask
about. "Online evals" means evaluators run on production traces as they
arrive, not in a notebook or CI.

| Feature                         | aeh v0.1 | Langfuse | Phoenix | Braintrust | OpenLLMetry |
|---------------------------------|:---:|:---:|:---:|:---:|:---:|
| Self-hostable                   | yes | yes | yes | hybrid | yes |
| Open source                     | yes | yes | yes | no  | yes |
| Online evals on live traces     | yes | partial | no  | yes | no  |
| Regression detection (built-in) | yes | no  | no  | yes | no  |
| OTLP-native ingest              | yes | partial | yes | no  | yes |
| Single-binary deploy            | yes | no  | yes | n/a | n/a |
| LLM-as-judge adapters           | yes | yes | yes | yes | no  |
| Web UI                          | yes | yes | yes | yes | no  |
| Postgres backend                | no  | yes | yes | yes | n/a |
| gRPC OTLP                       | no  | no  | yes | no  | yes |
| Hosted SaaS option              | no  | yes | yes | yes | no  |

This is a v0.1 self-hosted tool, not a managed service. If you want a
hosted backend with auth and SSO out of the box, this is not it. If
you want to point your agent at a Docker container, write a few
decorators, and get regression alerts with no contract negotiation, it
is.

## Status and roadmap

v0.1 is the first public release. It is feature-complete against the
[SPEC](SPEC.md): collector, store, engine, REST API, web UI, CLI,
docker image, regression detection, demo agent.

Planned for v0.2:

- Postgres backend, which lifts the single-process write constraint.
- gRPC OTLP receiver in addition to HTTP.
- More judges and a clearer judge configuration story.
- Authentication on the API.
- Per-evaluator regression thresholds.

Tracked at [GitHub issues](https://github.com/matt-rachlin/agent-eval-harness/issues).

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for setup, the conventional
commit format, and what's in scope for v0.1. Security issues should
follow the disclosure process in [SECURITY.md](SECURITY.md).

## License

[MIT](./LICENSE)
