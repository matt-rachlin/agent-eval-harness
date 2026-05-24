from __future__ import annotations

from datetime import UTC, datetime, timedelta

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


async def _seed(store: DuckDBStore, n: int) -> list[Trace]:
    traces: list[Trace] = []
    for i in range(n):
        span = Span(
            span_id=f"{i:016x}",
            trace_id=f"{i:032x}",
            name="tool.call",
            start_time_unix_nano=1,
            end_time_unix_nano=2,
            status_code="OK",
        )
        trace = Trace(
            trace_id=span.trace_id,
            spans=[span],
            root_span_id=span.span_id,
            agent_name="demo",
            agent_run_id="r1",
            started_at=datetime(2026, 1, 1, tzinfo=UTC) + timedelta(seconds=i),
            ended_at=datetime(2026, 1, 1, 0, 0, 1, tzinfo=UTC) + timedelta(seconds=i),
            duration_ms=1000.0,
            span_count=1,
        )
        await store.insert_spans([span])
        await store.upsert_trace(trace)
        traces.append(trace)
    return traces


async def test_replay_over_historical_traces(store: DuckDBStore) -> None:
    @evaluator(name="replay_ok", version="1.0")
    def replay_ok(trace: Trace) -> EvalReturn:
        return EvalReturn.passed_()

    await _seed(store, 5)
    runner = EvalRunner(store)
    report = await runner.replay(since=datetime(2025, 12, 1, tzinfo=UTC))
    assert report.n_traces == 5
    assert report.n_results == 5
    rows = await store.list_eval_results(eval_name="replay_ok")
    assert len(rows) == 5


async def test_replay_filters_by_eval_name(store: DuckDBStore) -> None:
    @evaluator(name="want", version="1.0")
    def want(trace: Trace) -> EvalReturn:
        return EvalReturn.passed_()

    @evaluator(name="other", version="1.0")
    def other(trace: Trace) -> EvalReturn:
        return EvalReturn.passed_()

    await _seed(store, 3)
    runner = EvalRunner(store)
    report = await runner.replay(since=datetime(2025, 12, 1, tzinfo=UTC), eval_names=["want"])
    assert report.n_results == 3
    rows = await store.list_eval_results(eval_name="want")
    assert len(rows) == 3
    assert await store.list_eval_results(eval_name="other") == []


async def test_replay_with_loaded_user_eval(store: DuckDBStore, tmp_path) -> None:
    file = tmp_path / "user_evals.py"
    file.write_text(
        "from agent_eval_harness.engine.decorator import evaluator, EvalReturn\n"
        "from agent_eval_harness.schema import Trace\n"
        "\n"
        "@evaluator(name='user_loaded', version='1.0')\n"
        "def user_loaded(trace: Trace) -> EvalReturn:\n"
        "    return EvalReturn.scored(0.7)\n"
    )
    from agent_eval_harness.engine import load_evaluators_from

    load_evaluators_from(file)
    await _seed(store, 2)
    runner = EvalRunner(store)
    report = await runner.replay(since=datetime(2025, 12, 1, tzinfo=UTC))
    assert report.n_results == 2
    rows = await store.list_eval_results(eval_name="user_loaded")
    assert all(r.score == 0.7 for r in rows)
