# Benchmarks

Three microbenchmarks that quantify the harness on a single host. They run
entirely in-process: the OTLP collector is exercised through FastAPI's
`TestClient`, the store is an in-memory or temp-file DuckDB. There is no
network and no external service involvement, so the numbers are an upper
bound on what the same code can do; they do not predict cluster behavior.

## Scripts

| Script | What it measures |
|---|---|
| `ingest_throughput.py` | OTLP requests/sec and spans/sec through `POST /v1/traces`. |
| `eval_latency.py`      | Per-evaluator and overall p50/p95/p99 execution latency. |
| `storage_size.py`      | DuckDB file size and average bytes per span at three attribute sizes. |
| `run_all.py`           | Runs all three, prints a summary, writes `RESULTS.md`. |

## Run

```bash
# All three, with RESULTS.md output
uv run python -m benchmarks.run_all

# Individual benchmarks
uv run python -m benchmarks.ingest_throughput
uv run python -m benchmarks.eval_latency
uv run python -m benchmarks.storage_size
```

The full run takes ~30 seconds on a modern laptop.

## Methodology

- The collector runs through `fastapi.testclient.TestClient`, which serializes
  requests synchronously inside the test process. This isolates the
  server-side parsing, validation, and persistence cost from any HTTP/2 or
  TCP overhead.
- DuckDB runs in-process. `ingest_throughput` and `eval_latency` use
  `":memory:"`; `storage_size` uses a temp file so the OS reports a real
  on-disk size after `CHECKPOINT`.
- The eval latency benchmark calls `EvalRunner._run_one` directly so it
  measures the exact path `run_online` uses, including persistence of each
  `EvalResult`.
- All timing uses `time.perf_counter`.

## Caveats

- These numbers reflect a single Python process. The OTLP HTTP path on a
  real network adds 0.5-2 ms of round-trip overhead per request before
  anything reaches the FastAPI handler.
- DuckDB write throughput on the v0.1 store is bounded by a single async
  write lock. See `docs/deployment.md` for the deployment implications.
- Eval latency is dominated by the cost of converting Pydantic models on
  hot paths and by `EvalResult` persistence. LLM-as-judge evaluators are
  bounded by the judge API, not by the harness; they are excluded from the
  bench on purpose.

## Output

`run_all.py` writes `RESULTS.md` in this directory with a markdown summary
table and host metadata. Commit it if you want to track a baseline; the
README points readers at the latest numbers there.
