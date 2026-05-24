"""Benchmark: bytes-per-span in the DuckDB store.

Inserts N spans into a freshly-created DuckDB file and reports the resulting
file size, both in absolute bytes and as a per-span average. Run three times
with attribute padding sizes (8, 64, 512 bytes) to show the effect of
attribute volume on storage.

Run::

    uv run python -m benchmarks.storage_size
"""

from __future__ import annotations

import asyncio
import logging
import tempfile
from pathlib import Path
from typing import Any

from agent_eval_harness.schema import Span
from agent_eval_harness.storage.duckdb_store import DuckDBStore

from ._common import next_ns

DEFAULT_N_SPANS = 10_000
DEFAULT_PADDING_SIZES = (8, 64, 512)
_BATCH = 500


def _make_spans(n: int, padding_bytes: int) -> list[Span]:
    pad = "x" * padding_bytes
    spans: list[Span] = []
    for i in range(n):
        span_id = f"{i:016x}"
        trace_id = f"{(i // 5):032x}"
        start = next_ns()
        spans.append(
            Span(
                span_id=span_id,
                trace_id=trace_id,
                parent_span_id=None,
                name="tool.call",
                start_time_unix_nano=start,
                end_time_unix_nano=start + 1_000_000,
                status_code="OK",
                attributes={
                    "agent.name": "bench",
                    "tool.input": pad,
                    "tool.output": pad,
                },
                agent_name="bench",
                agent_run_id=f"run-{i // 50}",
                cost_usd=0.0001,
                tokens_input=10,
                tokens_output=20,
            )
        )
    return spans


async def _populate(db_path: Path, n: int, padding_bytes: int) -> None:
    store = DuckDBStore(db_path)
    try:
        await store.init_schema()
        spans = _make_spans(n, padding_bytes)
        for i in range(0, len(spans), _BATCH):
            await store.insert_spans(spans[i : i + _BATCH])
        # Force a checkpoint so the file size reflects committed data.
        # DuckDB persists on close, but CHECKPOINT makes it explicit.
        await asyncio.to_thread(store._conn.execute, "CHECKPOINT")
    finally:
        store.close()


def _measure_one(n: int, padding_bytes: int) -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "bench.duckdb"
        asyncio.run(_populate(path, n, padding_bytes))
        size = path.stat().st_size
    return {
        "n_spans": n,
        "padding_bytes": padding_bytes,
        "file_bytes": size,
        "bytes_per_span": size / n,
    }


def run(
    n_spans: int = DEFAULT_N_SPANS,
    padding_sizes: tuple[int, ...] = DEFAULT_PADDING_SIZES,
) -> dict[str, Any]:
    logging.getLogger("agent_eval_harness").setLevel(logging.ERROR)
    results = [_measure_one(n_spans, p) for p in padding_sizes]
    return {"n_spans": n_spans, "results": results}


def main() -> None:
    result = run()
    print("storage_size")
    print("------------")
    print(f"  spans:    {result['n_spans']}")
    for row in result["results"]:
        size_kib = row["file_bytes"] / 1024
        print(
            f"  padding={row['padding_bytes']:>4} B  "
            f"file={size_kib:8.1f} KiB  bytes/span={row['bytes_per_span']:7.1f}"
        )


if __name__ == "__main__":
    main()
