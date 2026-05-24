from __future__ import annotations

import asyncio
import contextlib
from datetime import UTC, datetime

import pytest

from agent_eval_harness.engine import (
    EvalReturn,
    EvalRunner,
    clear_registry,
    evaluator,
)
from agent_eval_harness.schema import Span, Trace
from agent_eval_harness.storage.duckdb_store import DuckDBStore


@pytest.fixture(autouse=True)
def _clean_registry():
    clear_registry()
    yield
    clear_registry()


def _trace(trace_id: str, duration_ms: float = 1000.0) -> Trace:
    span = Span(
        span_id=trace_id[:16],
        trace_id=trace_id,
        name="tool.call",
        start_time_unix_nano=1,
        end_time_unix_nano=2,
        status_code="OK",
    )
    return Trace(
        trace_id=trace_id,
        spans=[span],
        root_span_id=span.span_id,
        agent_name="demo",
        agent_run_id="r1",
        started_at=datetime(2026, 1, 1, tzinfo=UTC),
        ended_at=datetime(2026, 1, 1, 0, 0, 1, tzinfo=UTC),
        duration_ms=duration_ms,
        span_count=1,
    )


async def test_online_pipeline_persists_results(store: DuckDBStore) -> None:
    @evaluator(name="online_ok", version="1.0")
    def online_ok(trace: Trace) -> EvalReturn:
        return EvalReturn.passed_("hi")

    runner = EvalRunner(store)
    task = asyncio.create_task(runner.run_online())
    try:
        traces = [_trace(f"{i:032x}") for i in range(3)]
        for tr in traces:
            await store.insert_spans(tr.spans)
            await store.upsert_trace(tr)

        for _ in range(100):
            await asyncio.sleep(0.02)
            rows = await store.list_eval_results(eval_name="online_ok")
            if len(rows) >= 3:
                break

        rows = await store.list_eval_results(eval_name="online_ok")
        assert len(rows) == 3
        assert {r.trace_id for r in rows} == {tr.trace_id for tr in traces}
        assert all(r.passed for r in rows)
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


async def test_online_pipeline_with_builtin_tool_call(store: DuckDBStore) -> None:
    from agent_eval_harness.engine.builtin import register_all

    register_all()

    runner = EvalRunner(store)
    task = asyncio.create_task(runner.run_online())
    try:
        tr = _trace("a" * 32)
        await store.insert_spans(tr.spans)
        await store.upsert_trace(tr)
        for _ in range(100):
            await asyncio.sleep(0.02)
            rows = await store.list_eval_results(eval_name="tool_call_succeeded")
            if rows:
                break
        rows = await store.list_eval_results(eval_name="tool_call_succeeded")
        assert len(rows) == 1
        assert rows[0].passed is True
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
