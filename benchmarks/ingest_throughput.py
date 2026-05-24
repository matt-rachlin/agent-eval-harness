"""Benchmark: OTLP ingest throughput through the collector.

Sends N OTLP/JSON requests through the in-process FastAPI TestClient. Each
request contains S spans. Reports requests/sec and spans/sec end-to-end,
including JSON parsing, schema validation, and the DuckDB write.

Run::

    uv run python -m benchmarks.ingest_throughput
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

from fastapi.testclient import TestClient

from agent_eval_harness.api.app import create_app
from agent_eval_harness.storage.duckdb_store import DuckDBStore

from ._common import make_otlp_payload


def _silence_logs() -> None:
    """Quiet the harness's per-request access logs during the benchmark."""
    logging.getLogger("agent_eval_harness.api").setLevel(logging.WARNING)
    logging.getLogger("agent_eval_harness.storage.duckdb_store").setLevel(logging.ERROR)


DEFAULT_CONFIGS: tuple[tuple[int, int], ...] = (
    # (n_requests, spans_per_request)
    (10_000, 5),  # spec ask: 10k req, 5 spans
    (2_000, 50),  # realistic OTLP batch size
)


def _run_one(n_requests: int, spans_per_req: int) -> dict[str, Any]:
    store = DuckDBStore(":memory:")
    asyncio.run(store.init_schema())
    app = create_app(store)
    _silence_logs()

    # Pre-build payloads so the timing loop only measures the server path.
    payloads = [make_otlp_payload(n_spans_per_req=spans_per_req) for _ in range(n_requests)]

    with TestClient(app) as client:
        t0 = time.perf_counter()
        for payload in payloads:
            resp = client.post("/v1/traces", json=payload)
            if resp.status_code != 200:
                raise RuntimeError(f"ingest failed: {resp.status_code} {resp.text}")
        elapsed = time.perf_counter() - t0

    store.close()
    total_spans = n_requests * spans_per_req
    return {
        "n_requests": n_requests,
        "spans_per_req": spans_per_req,
        "total_spans": total_spans,
        "elapsed_s": elapsed,
        "requests_per_s": n_requests / elapsed,
        "spans_per_s": total_spans / elapsed,
    }


def run(
    configs: tuple[tuple[int, int], ...] = DEFAULT_CONFIGS,
) -> dict[str, Any]:
    """Run the benchmark at one or more configurations."""
    runs = [_run_one(n, s) for n, s in configs]
    return {"runs": runs, "best_spans_per_s": max(r["spans_per_s"] for r in runs)}


def main() -> None:
    result = run()
    print("ingest_throughput")
    print("-----------------")
    for r in result["runs"]:
        print(
            f"  n_req={r['n_requests']:>6}  spans/req={r['spans_per_req']:>3}  "
            f"elapsed={r['elapsed_s']:6.2f} s  "
            f"requests/sec={r['requests_per_s']:7.0f}  "
            f"spans/sec={r['spans_per_s']:8.0f}"
        )


if __name__ == "__main__":
    main()
