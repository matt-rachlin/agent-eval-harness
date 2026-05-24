from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from agent_eval_harness.schema import (
    AgentRun,
    EvalDefinition,
    EvalResult,
    Span,
    Trace,
)
from agent_eval_harness.storage.duckdb_store import DuckDBStore


def _span(span_id: str, trace_id: str, parent: str | None = None, **extra: object) -> Span:
    base: dict[str, object] = {
        "span_id": span_id,
        "trace_id": trace_id,
        "parent_span_id": parent,
        "name": "tool.call",
        "start_time_unix_nano": 1_700_000_000_000_000_000,
        "end_time_unix_nano": 1_700_000_000_500_000_000,
        "attributes": {"agent.name": "demo", "agent.run_id": "r1"},
    }
    base.update(extra)
    return Span(**base)  # type: ignore[arg-type]


def _trace(trace_id: str, spans: list[Span]) -> Trace:
    return Trace(
        trace_id=trace_id,
        spans=spans,
        root_span_id=spans[0].span_id,
        agent_name="demo",
        agent_run_id="r1",
        started_at=datetime(2026, 1, 1, tzinfo=UTC),
        ended_at=datetime(2026, 1, 1, 0, 0, 1, tzinfo=UTC),
        duration_ms=1000.0,
        span_count=len(spans),
    )


async def test_insert_and_get_trace(store: DuckDBStore) -> None:
    spans = [_span("a" * 16, "t" * 32), _span("c" * 16, "t" * 32, parent="a" * 16)]
    await store.insert_spans(spans)
    await store.upsert_trace(_trace("t" * 32, spans))
    got = await store.get_trace("t" * 32)
    assert got is not None
    assert got.trace_id == "t" * 32
    assert len(got.spans) == 2
    assert {s.span_id for s in got.spans} == {"a" * 16, "c" * 16}
    assert got.spans[0].agent_name == "demo"


async def test_get_trace_missing_returns_none(store: DuckDBStore) -> None:
    assert await store.get_trace("nope") is None


async def test_list_traces_filters(store: DuckDBStore) -> None:
    t1_id = "1" * 32
    t2_id = "2" * 32
    t1 = _trace(t1_id, [_span("a" * 16, t1_id)])
    t2 = _trace(t2_id, [_span("b" * 16, t2_id)])
    t2 = t2.model_copy(update={"agent_name": "other"})
    await store.insert_spans([*t1.spans, *t2.spans])
    await store.upsert_trace(t1)
    await store.upsert_trace(t2)

    all_traces = await store.list_traces(limit=10)
    assert len(all_traces) == 2

    only_demo = await store.list_traces(agent_name="demo")
    assert len(only_demo) == 1
    assert only_demo[0].trace_id == t1_id

    future = await store.list_traces(since=datetime(2030, 1, 1, tzinfo=UTC))
    assert future == []


async def test_stream_new_traces_yields_inserts(store: DuckDBStore) -> None:
    stream = store.stream_new_traces()
    t_id = "f" * 32
    t = _trace(t_id, [_span("a" * 16, t_id)])
    await store.upsert_trace(t)
    got = await asyncio.wait_for(stream.__anext__(), timeout=1.0)
    assert got.trace_id == t_id


async def test_stream_queue_overflow_drops_oldest(store: DuckDBStore) -> None:
    # Push more than the max to trigger overflow handling.
    from agent_eval_harness.storage import duckdb_store as ds_module

    original = ds_module._STREAM_QUEUE_MAX
    ds_module._STREAM_QUEUE_MAX = 3
    try:
        s = DuckDBStore(":memory:")
        await s.init_schema()
        try:
            for i in range(5):
                hex_id = f"{i:032x}"
                t = _trace(hex_id, [_span(f"{i:016x}", hex_id)])
                await s.upsert_trace(t)
            # Queue should hold at most 3 items.
            assert s._stream_queue.qsize() <= 3
        finally:
            s.close()
    finally:
        ds_module._STREAM_QUEUE_MAX = original


async def test_agent_run_upsert(store: DuckDBStore) -> None:
    run = AgentRun(
        run_id="r1",
        agent_name="demo",
        started_at=datetime(2026, 1, 1, tzinfo=UTC),
        ended_at=datetime(2026, 1, 1, 0, 1, tzinfo=UTC),
        trace_ids=["t1", "t2"],
        metadata={"key": "val"},
    )
    await store.upsert_agent_run(run)
    # Idempotent
    await store.upsert_agent_run(run)


async def test_eval_results_insert_and_list(store: DuckDBStore) -> None:
    defn = EvalDefinition(
        name="latency_under_5s",
        version="1.0",
        description="x",
        trigger="on_trace",
        module_path="m",
    )
    await store.register_eval(defn)
    base_time = datetime(2026, 1, 1, tzinfo=UTC)
    for i in range(3):
        r = EvalResult(
            id=uuid4(),
            eval_name="latency_under_5s",
            eval_version="1.0",
            trace_id=f"t{i}",
            score=0.9,
            passed=True,
            evaluated_at=base_time + timedelta(minutes=i),
            execution_ms=1.0,
        )
        await store.insert_eval_result(r)

    results = await store.list_eval_results(eval_name="latency_under_5s")
    assert len(results) == 3
    only_t0 = await store.list_eval_results(trace_id="t0")
    assert len(only_t0) == 1
    since_now = await store.list_eval_results(since=base_time + timedelta(hours=1))
    assert since_now == []


async def test_aggregate_eval_scores(store: DuckDBStore) -> None:
    defn = EvalDefinition(
        name="ev",
        version="1.0",
        description="",
        trigger="on_trace",
        module_path="m",
    )
    await store.register_eval(defn)
    base = datetime(2026, 1, 1, tzinfo=UTC)
    for i, score in enumerate([0.5, 0.5, 1.0]):
        await store.insert_eval_result(
            EvalResult(
                id=uuid4(),
                eval_name="ev",
                eval_version="1.0",
                trace_id=f"t{i}",
                score=score,
                passed=score >= 0.5,
                evaluated_at=base + timedelta(seconds=i),
                execution_ms=1.0,
            )
        )
    buckets = await store.aggregate_eval_scores("ev", since=base, bucket_seconds=3600)
    assert len(buckets) == 1
    _, mean, n = buckets[0]
    assert n == 3
    assert mean == pytest.approx((0.5 + 0.5 + 1.0) / 3)
