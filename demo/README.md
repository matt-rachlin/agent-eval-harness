# Demo: catching a regression in 30 seconds

This directory ships a tiny deterministic agent and four evaluators. Together they
demonstrate the **point of the harness**: a single bad deploy gets flagged by an
online eval within a handful of traces, and the regression dashboard surfaces it
against a 7-day baseline.

## The story

1. We ship `demo-agent` v1.0. It answers questions using three tools:
   `web_search`, `calculator`, `summarize`. The harness collects traces and
   runs `calculator_correctness` on every one. Score: ~1.00.
2. We ship v2.0 of `calculator`. Someone "fixed" the modulo edge case by
   adding `result += 1` whenever the expression contains `%`. The unit tests
   that shipped with `calculator` didn't cover `%`, so it lands in prod.
3. Within ~30 new traces, `calculator_correctness` drops from 1.00 to ~0.25.
   `/v1/regressions` flags the eval (p < 0.05, delta > 5%, n >= 30). The web
   UI shows a sharp cliff on the timeseries chart.

The whole loop runs end-to-end in under 30 seconds after `docker compose up`.

## Quickstart

```bash
# 1. Start the harness (collector :4318, api :8000, web :3000)
docker compose up -d

# 2. Seed 7 days of v1 history and the recent v2 regression window
python -m demo.seed_data --base-url http://localhost:8000 --count 300 --days 7

# 3. (Optional) Fire off a fresh buggy run to watch the live eval trigger
DEMO_CALC_VERSION=2.0 python -m demo.agent --question "what is 10 % 3 plus 2"

# 4. See the regression
open http://localhost:3000/regressions
curl http://localhost:8000/v1/evals/calculator_correctness/timeseries | jq
```

## What's in here

| File | Purpose |
|---|---|
| `agent.py` | Sample agent, emits OTLP/JSON spans directly to the collector. |
| `tools.py` | `web_search`, `calculator`, `summarize`. `calculator` v2 has the bug. |
| `evals.py` | Four evaluators registered via `@evaluator`. |
| `scenarios.py` | Pre-canned questions plus the gold-standard calculator answers. |
| `seed_data.py` | Backfills history so the regression chart has something to draw. |
| `docker-compose.yml` | Overlay to run the agent inside the compose network. |

## The four evals

- **`tool_call_succeeded`** — every `tool.call` span ended `OK`. Catches tool
  exceptions and timeouts. Threshold 1.0.
- **`answer_addresses_question`** — LLM-as-judge. Skips if no judge is
  configured (so the demo works offline).
- **`calculator_correctness`** — when a calculator span used an expression in
  the gold table, the result must match. **This is the eval that catches the
  planted bug.** Threshold 1.0.
- **`cost_per_run_under_threshold`** — total `gen_ai.cost.usd` across the
  trace stays under $0.05. Threshold 1.0.

## Design notes

- **No external network.** `web_search` returns canned strings, `summarize`
  is local, `calculator` is `ast`-parsed arithmetic. The demo never talks to
  a real LLM or search engine, so it can run in CI and offline.
- **No `opentelemetry-sdk` dependency.** The agent builds an OTLP/JSON payload
  and POSTs it with `httpx`. The collector already understands OTLP/JSON.
- **Deterministic by construction.** Tool selection is keyword-matched in
  `FakeLLM`. Same question -> same tool, same answer. Tests rely on this.
- **The bug is small and real-looking.** A one-line "fix" that breaks one
  operator. The kind of thing a code review would miss and a unit test
  wouldn't cover unless someone happened to test `%`.

## Running the unit tests

```bash
uv run pytest tests/unit/test_demo_agent.py tests/unit/test_demo_evals.py -v
```

These confirm:

- The agent produces the expected three-span structure (`agent.run`, `agent.plan`, `tool.call`).
- `calculator_correctness` returns `passed=False` against a v2.0 trace and `passed=True` against a v1.0 trace.
