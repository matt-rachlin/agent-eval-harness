"""Benchmark: per-evaluator execution latency.

Registers five deterministic evaluators of varying shapes (constant, span
filter, attribute scan, arithmetic over spans, status aggregation), then runs
them against N synthetic traces. Reports p50/p95/p99 and mean latency per
evaluator and overall.

The harness uses ``EvalRunner._run_one`` directly so it measures the path
that ``runner.run_online`` actually exercises, including the
``EvalReturn -> EvalResult`` conversion and store persistence.

Run::

    uv run python -m benchmarks.eval_latency
"""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import UTC, datetime
from typing import Any

from agent_eval_harness.engine.decorator import (
    EvalReturn,
    clear_registry,
    evaluator,
    get_registry,
)
from agent_eval_harness.engine.runner import EvalRunner
from agent_eval_harness.schema import Span, Trace
from agent_eval_harness.storage.duckdb_store import DuckDBStore

from ._common import percentile

DEFAULT_N_TRACES = 1000
DEFAULT_SPANS_PER_TRACE = 8


def _register_evaluators() -> list[str]:
    clear_registry()

    @evaluator(name="bench_constant", version="1.0")
    def bench_constant(_: Trace) -> EvalReturn:
        return EvalReturn.passed_()

    @evaluator(name="bench_span_filter", version="1.0")
    def bench_span_filter(trace: Trace) -> EvalReturn:
        tool_spans = [s for s in trace.spans if s.name == "tool.call"]
        return EvalReturn.scored(1.0 if tool_spans else 0.0)

    @evaluator(name="bench_attribute_scan", version="1.0")
    def bench_attribute_scan(trace: Trace) -> EvalReturn:
        hit = 0
        for s in trace.spans:
            for k in s.attributes:
                if k.startswith("agent."):
                    hit += 1
        return EvalReturn.scored(min(1.0, hit / max(1, len(trace.spans))))

    @evaluator(name="bench_arithmetic", version="1.0")
    def bench_arithmetic(trace: Trace) -> EvalReturn:
        total = sum((s.cost_usd or 0.0) for s in trace.spans)
        return EvalReturn.scored(1.0 if total < 0.05 else 0.0)

    @evaluator(name="bench_status_agg", version="1.0")
    def bench_status_agg(trace: Trace) -> EvalReturn:
        ok = sum(1 for s in trace.spans if s.status_code == "OK")
        return EvalReturn.scored(ok / max(1, len(trace.spans)))

    return sorted(get_registry())


def _synthetic_trace(idx: int, n_spans: int) -> Trace:
    base = 1_700_000_000_000_000_000 + idx * 1_000_000_000
    trace_id = f"{idx:032x}"
    spans = []
    root_id = f"{idx:016x}"
    for i in range(n_spans):
        span_id = root_id if i == 0 else f"{(idx * 100 + i):016x}"
        start = base + i * 1_000_000
        spans.append(
            Span(
                span_id=span_id,
                trace_id=trace_id,
                parent_span_id=None if i == 0 else root_id,
                name="agent.run" if i == 0 else "tool.call",
                start_time_unix_nano=start,
                end_time_unix_nano=start + 500_000,
                status_code="OK",
                attributes={
                    "agent.name": "bench",
                    "agent.run_id": "bench-run",
                    "tool.input": f"q-{idx}",
                },
                agent_name="bench",
                agent_run_id="bench-run",
                cost_usd=0.001,
            )
        )
    started = datetime.fromtimestamp(base / 1e9, tz=UTC)
    ended = datetime.fromtimestamp((base + n_spans * 1_000_000) / 1e9, tz=UTC)
    return Trace(
        trace_id=trace_id,
        spans=spans,
        root_span_id=root_id,
        agent_name="bench",
        agent_run_id="bench-run",
        started_at=started,
        ended_at=ended,
        duration_ms=(n_spans * 1.0),
        span_count=n_spans,
    )


async def _measure(runner: EvalRunner, traces: list[Trace]) -> dict[str, list[float]]:
    """Run each evaluator against each trace, returning per-eval latency lists."""
    per_eval: dict[str, list[float]] = {name: [] for name in get_registry()}
    registry = get_registry()
    for trace in traces:
        for name, entry in registry.items():
            t0 = time.perf_counter()
            execution = await runner._run_one(entry, trace)
            elapsed_ms = (time.perf_counter() - t0) * 1000
            if execution.status not in {"ok", "skipped"}:
                raise RuntimeError(
                    f"evaluator {name} status={execution.status} error={execution.error}"
                )
            per_eval[name].append(elapsed_ms)
    return per_eval


def _summary(latencies: list[float]) -> dict[str, float]:
    return {
        "n": len(latencies),
        "mean_ms": sum(latencies) / len(latencies) if latencies else 0.0,
        "p50_ms": percentile(latencies, 50),
        "p95_ms": percentile(latencies, 95),
        "p99_ms": percentile(latencies, 99),
    }


def run(
    n_traces: int = DEFAULT_N_TRACES,
    spans_per_trace: int = DEFAULT_SPANS_PER_TRACE,
) -> dict[str, Any]:
    """Run the benchmark and return a structured result."""
    logging.getLogger("agent_eval_harness").setLevel(logging.ERROR)
    eval_names = _register_evaluators()
    store = DuckDBStore(":memory:")
    asyncio.run(store.init_schema())
    runner = EvalRunner(store)
    traces = [_synthetic_trace(i, spans_per_trace) for i in range(n_traces)]
    per_eval = asyncio.run(_measure(runner, traces))
    store.close()

    overall: list[float] = []
    by_eval: dict[str, dict[str, float]] = {}
    for name in eval_names:
        by_eval[name] = _summary(per_eval[name])
        overall.extend(per_eval[name])
    return {
        "n_traces": n_traces,
        "spans_per_trace": spans_per_trace,
        "evaluators": eval_names,
        "per_eval": by_eval,
        "overall": _summary(overall),
    }


def main() -> None:
    result = run()
    print("eval_latency")
    print("------------")
    print(f"  traces:          {result['n_traces']}")
    print(f"  spans/trace:     {result['spans_per_trace']}")
    print(f"  evaluators:      {', '.join(result['evaluators'])}")
    overall = result["overall"]
    print(
        f"  overall  n={overall['n']:>5}  mean={overall['mean_ms']:6.3f} ms  "
        f"p50={overall['p50_ms']:6.3f}  p95={overall['p95_ms']:6.3f}  p99={overall['p99_ms']:6.3f}"
    )
    for name, stats in result["per_eval"].items():
        print(
            f"  {name:24s}  mean={stats['mean_ms']:6.3f} ms  "
            f"p50={stats['p50_ms']:6.3f}  p95={stats['p95_ms']:6.3f}  p99={stats['p99_ms']:6.3f}"
        )


if __name__ == "__main__":
    main()
