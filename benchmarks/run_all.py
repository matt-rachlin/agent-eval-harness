"""Run all benchmarks, print a summary, and write ``benchmarks/RESULTS.md``.

Run::

    uv run python -m benchmarks.run_all
"""

from __future__ import annotations

import platform
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from . import eval_latency, ingest_throughput, storage_size
from ._common import hardware_label

RESULTS_PATH = Path(__file__).parent / "RESULTS.md"


def _format_throughput(result: dict[str, Any]) -> list[str]:
    lines = []
    for r in result["runs"]:
        lines.append(
            f"| Ingest ({r['n_requests']:,} requests, {r['spans_per_req']} spans each) | "
            f"{r['requests_per_s']:,.0f} req/s, {r['spans_per_s']:,.0f} spans/s | "
            f"{r['elapsed_s']:.2f} s total |"
        )
    return lines


def _format_latency(r: dict[str, Any]) -> list[str]:
    o = r["overall"]
    lines = [
        f"| Eval latency overall (n={o['n']}) | "
        f"p50 {o['p50_ms']:.2f} ms, p95 {o['p95_ms']:.2f} ms, p99 {o['p99_ms']:.2f} ms | "
        f"mean {o['mean_ms']:.3f} ms |"
    ]
    for name, s in r["per_eval"].items():
        lines.append(
            f"| Eval `{name}` | "
            f"p50 {s['p50_ms']:.2f} ms, p95 {s['p95_ms']:.2f} ms, p99 {s['p99_ms']:.2f} ms | "
            f"mean {s['mean_ms']:.3f} ms |"
        )
    return lines


def _format_storage(r: dict[str, Any]) -> list[str]:
    lines = []
    for row in r["results"]:
        lines.append(
            f"| Storage (10k spans, padding={row['padding_bytes']} B) | "
            f"{row['bytes_per_span']:.1f} bytes/span | "
            f"{row['file_bytes'] / 1024:.1f} KiB file |"
        )
    return lines


def _render_results_md(
    throughput: dict[str, Any],
    latency: dict[str, Any],
    storage: dict[str, Any],
) -> str:
    now = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    rows: list[str] = [
        *_format_throughput(throughput),
        *_format_latency(latency),
        *_format_storage(storage),
    ]
    body = (
        "# Benchmarks\n\n"
        f"Run on: {now}\n\n"
        f"Host: {hardware_label()}\n\n"
        f"Python: {platform.python_version()} ({platform.platform()})\n\n"
        "Methodology: all benchmarks use the in-process FastAPI TestClient and an "
        "in-memory or temp-file DuckDB store. No network involved. Numbers will be "
        "very different on a hosted VM vs a laptop; treat them as order-of-magnitude.\n\n"
        "Reproduce with `uv run python -m benchmarks.run_all`.\n\n"
        "## Summary\n\n"
        "| Benchmark | Metric | Detail |\n"
        "|---|---|---|\n" + "\n".join(rows) + "\n"
    )
    return body


def main() -> int:
    print("=== ingest_throughput ===")
    throughput = ingest_throughput.run()
    ingest_throughput.main()
    print()

    print("=== eval_latency ===")
    latency = eval_latency.run()
    eval_latency.main()
    print()

    print("=== storage_size ===")
    storage = storage_size.run()
    storage_size.main()
    print()

    md = _render_results_md(throughput, latency, storage)
    RESULTS_PATH.write_text(md)
    print(f"wrote {RESULTS_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
