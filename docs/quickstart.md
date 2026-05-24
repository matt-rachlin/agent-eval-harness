# Quickstart

About ten minutes from clone to first eval result. You'll install the
harness, scaffold a project, write one evaluator, and watch it score a
trace.

## Prerequisites

- Python 3.12 or newer.
- `uv` for the local install (or `pip` if you prefer).
- Optional: Docker, if you want to use `docker compose up` instead of
  running the server directly.

## 1. Install

```bash
pip install agent-eval-harness
# or
uv tool install agent-eval-harness
```

Confirm it works:

```bash
aeh version
# 0.1.0
```

## 2. Scaffold a project

```bash
mkdir my-agent-evals && cd my-agent-evals
aeh init
```

This creates:

- `evals/example.py` — a sample evaluator you can keep or replace.
- `aeh.toml` — server config (port, db path, CORS, evals directory).
- `.gitignore` — ignores the local DuckDB file and a `.env`.

## 3. Run the server

```bash
aeh serve --db aeh.duckdb --evals evals
```

That boots the FastAPI app on `:8000` and starts the online eval runner.
On boot it imports every `*.py` file under `evals/` so any `@evaluator`-
decorated functions get registered.

Sanity check the API:

```bash
curl -s http://localhost:8000/healthz | jq
# {"status": "ok"}

curl -s http://localhost:8000/v1/evals | jq '.data[] | .name'
# "example_trace_not_empty"
```

## 4. Send it a trace

Point any OTel-compatible agent's HTTP OTLP exporter at
`http://localhost:8000/v1/traces`. The simplest possible smoke test
sends raw JSON:

```bash
curl -X POST http://localhost:8000/v1/traces \
  -H 'Content-Type: application/json' \
  -d '{
    "resourceSpans": [{
      "resource": {"attributes": []},
      "scopeSpans": [{
        "scope": {"name": "hello"},
        "spans": [{
          "traceId":  "00000000000000000000000000000001",
          "spanId":   "0000000000000001",
          "name":     "agent.run",
          "startTimeUnixNano": "1700000000000000000",
          "endTimeUnixNano":   "1700000000050000000",
          "status":   {"code": 1},
          "attributes": [
            {"key": "agent.name",   "value": {"stringValue": "hello-bot"}},
            {"key": "agent.run_id", "value": {"stringValue": "run-1"}}
          ]
        }]
      }]
    }]
  }'
```

The trace lands in DuckDB, the online runner picks it up, the
`example_trace_not_empty` evaluator runs, and the result is persisted.

## 5. See the result

```bash
curl -s http://localhost:8000/v1/evals/example_trace_not_empty/results \
  | jq '.data[] | {trace_id, score, reasoning}'
```

You should see one row with `score: 1.0`.

## 6. Write your own evaluator

Replace `evals/example.py` with whatever you actually care about. Here
is a slightly less trivial example that checks tool error rates:

```python
from agent_eval_harness import Trace
from agent_eval_harness.engine import EvalReturn, evaluator


@evaluator(
    name="all_tools_ok",
    version="1.0",
    trigger="on_trace",
    threshold=1.0,
    description="Pass when every tool.call span ended status_code=OK.",
)
def all_tools_ok(trace: Trace) -> EvalReturn:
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

Restart `aeh serve` (or run it with `--reload` while you iterate) and the
new evaluator is registered. Every new trace that lands will be scored
against it. See the [cookbook](evals-cookbook.md) for more shapes.

## 7. Watch for regressions

After enough trace volume has accumulated (the gate is `n_current >= 30`
in the last seven days), regression alerts start firing:

```bash
curl -s http://localhost:8000/v1/regressions | jq
```

If anything looks suspicious, dig into the affected evaluator's
timeseries:

```bash
curl -s "http://localhost:8000/v1/evals/all_tools_ok/timeseries?since=2026-05-01T00:00:00Z" \
  | jq
```

## 8. Backfill an evaluator

When you write a new evaluator, you usually want it scored against
recent history too. Run it:

```bash
aeh replay --eval all_tools_ok --since 7d
```

Same persistence path as the online runner, so the dashboard charts
backfill cleanly.

## Next steps

- The [evaluator cookbook](evals-cookbook.md) has seven worked examples.
- The [REST API reference](api.md) lists every endpoint.
- For Docker Compose, env vars, and operational concerns, see
  [deployment.md](deployment.md).
