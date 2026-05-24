from __future__ import annotations

import asyncio
import contextlib
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from agent_eval_harness.engine.decorator import (
    EvalReturn,
    clear_registry,
    evaluator,
)
from agent_eval_harness.engine.runner import EvalRunner
from agent_eval_harness.schema import (
    AgentRun,
    EvalDefinition,
    EvalResult,
    Span,
    Trace,
)


@pytest.fixture(autouse=True)
def _clean_registry():
    clear_registry()
    yield
    clear_registry()


def _trace(trace_id: str = "t" * 32, duration_ms: float = 1000.0) -> Trace:
    return Trace(
        trace_id=trace_id,
        spans=[],
        started_at=datetime(2026, 1, 1, tzinfo=UTC),
        ended_at=datetime(2026, 1, 1, 0, 0, 1, tzinfo=UTC),
        duration_ms=duration_ms,
        span_count=0,
    )


class FakeStore:
    """Minimal in-memory TraceStore for runner unit tests."""

    def __init__(self) -> None:
        self.traces: list[Trace] = []
        self.results: list[EvalResult] = []
        self._queue: asyncio.Queue[Trace] = asyncio.Queue()

    async def init_schema(self) -> None: ...

    async def insert_spans(self, spans: list[Span]) -> None: ...

    async def upsert_trace(self, trace: Trace) -> None:
        self.traces.append(trace)
        await self._queue.put(trace)

    async def upsert_agent_run(self, run: AgentRun) -> None: ...

    async def get_trace(self, trace_id: str) -> Trace | None:
        for t in self.traces:
            if t.trace_id == trace_id:
                return t
        return None

    async def list_traces(
        self,
        agent_name: str | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[Trace]:
        return list(self.traces)[offset : offset + limit]

    async def stream_new_traces(self) -> AsyncIterator[Trace]:
        while True:
            yield await self._queue.get()

    async def insert_eval_result(self, result: EvalResult) -> None:
        self.results.append(result)

    async def register_eval(self, definition: EvalDefinition) -> None: ...

    async def list_eval_results(
        self,
        eval_name: str | None = None,
        trace_id: str | None = None,
        since: datetime | None = None,
        limit: int = 100,
    ) -> list[EvalResult]:
        out = [
            r
            for r in self.results
            if (eval_name is None or r.eval_name == eval_name)
            and (trace_id is None or r.trace_id == trace_id)
            and (since is None or r.evaluated_at >= since)
        ]
        return out[:limit]

    async def aggregate_eval_scores(
        self, eval_name: str, since: datetime, bucket_seconds: int = 3600
    ) -> list[tuple[datetime, float, int]]:
        return []


async def test_runner_replay_records_results() -> None:
    @evaluator(name="always_pass", version="1.0")
    def always_pass(trace: Trace) -> EvalReturn:
        return EvalReturn.passed_("ok")

    store = FakeStore()
    await store.upsert_trace(_trace("a" * 32))
    await store.upsert_trace(_trace("b" * 32))

    runner = EvalRunner(store)
    report = await runner.replay(since=datetime(2025, 1, 1, tzinfo=UTC))

    assert report.n_traces == 2
    assert report.n_results == 2
    assert report.n_errors == 0
    assert len(store.results) == 2
    assert {r.passed for r in store.results} == {True}


async def test_runner_replay_filters_by_eval_names() -> None:
    @evaluator(name="a", version="1.0")
    def a(trace: Trace) -> EvalReturn:
        return EvalReturn.passed_()

    @evaluator(name="b", version="1.0")
    def b(trace: Trace) -> EvalReturn:
        return EvalReturn.passed_()

    store = FakeStore()
    await store.upsert_trace(_trace("a" * 32))
    runner = EvalRunner(store)
    report = await runner.replay(since=datetime(2025, 1, 1, tzinfo=UTC), eval_names=["a"])
    assert report.n_results == 1
    assert store.results[0].eval_name == "a"


async def test_runner_skipped_results_not_persisted() -> None:
    @evaluator(name="skipper", version="1.0")
    def skipper(trace: Trace) -> EvalReturn:
        return EvalReturn.skip("nothing here")

    store = FakeStore()
    await store.upsert_trace(_trace("a" * 32))
    runner = EvalRunner(store)
    report = await runner.replay(since=datetime(2025, 1, 1, tzinfo=UTC))
    assert report.n_skipped == 1
    assert report.n_results == 0
    assert store.results == []


async def test_runner_passed_derived_from_threshold() -> None:
    @evaluator(name="t05", version="1.0", threshold=0.5)
    def t05(trace: Trace) -> EvalReturn:
        return EvalReturn.scored(0.4)

    store = FakeStore()
    await store.upsert_trace(_trace("a" * 32))
    runner = EvalRunner(store)
    await runner.replay(since=datetime(2025, 1, 1, tzinfo=UTC))
    assert store.results[0].passed is False
    assert store.results[0].score == 0.4


async def test_runner_evaluator_exception_isolated() -> None:
    @evaluator(name="boom", version="1.0")
    def boom(trace: Trace) -> EvalReturn:
        raise RuntimeError("nope")

    @evaluator(name="ok", version="1.0")
    def ok(trace: Trace) -> EvalReturn:
        return EvalReturn.passed_()

    store = FakeStore()
    await store.upsert_trace(_trace("a" * 32))
    runner = EvalRunner(store)
    report = await runner.replay(since=datetime(2025, 1, 1, tzinfo=UTC))
    assert report.n_errors == 1
    assert report.n_results == 1
    statuses = {e.eval_name: e.status for e in report.executions}
    assert statuses == {"boom": "error", "ok": "ok"}


async def test_runner_async_evaluator() -> None:
    @evaluator(name="aev", version="1.0")
    async def aev(trace: Trace) -> EvalReturn:
        await asyncio.sleep(0)
        return EvalReturn.passed_()

    store = FakeStore()
    await store.upsert_trace(_trace("a" * 32))
    runner = EvalRunner(store)
    report = await runner.replay(since=datetime(2025, 1, 1, tzinfo=UTC))
    assert report.n_results == 1


async def test_runner_timeout() -> None:
    @evaluator(name="slow", version="1.0")
    async def slow(trace: Trace) -> EvalReturn:
        await asyncio.sleep(1.0)
        return EvalReturn.passed_()

    store = FakeStore()
    await store.upsert_trace(_trace("a" * 32))
    runner = EvalRunner(store, timeout_s=0.05)
    report = await runner.replay(since=datetime(2025, 1, 1, tzinfo=UTC))
    assert report.n_errors == 1
    assert report.executions[0].status == "timeout"


async def test_runner_judge_required_but_missing() -> None:
    @evaluator(name="j", version="1.0", llm_judge=True, judge_model="x")
    def j(trace: Trace, judge: Any) -> EvalReturn:
        return EvalReturn.passed_()

    store = FakeStore()
    await store.upsert_trace(_trace("a" * 32))
    runner = EvalRunner(store)
    report = await runner.replay(since=datetime(2025, 1, 1, tzinfo=UTC))
    assert report.n_errors == 1
    assert "judge" in (report.executions[0].error or "").lower()


async def test_runner_on_trace_trigger_only_default() -> None:
    @evaluator(name="manual", version="1.0", trigger="manual")
    def manual(trace: Trace) -> EvalReturn:
        return EvalReturn.passed_()

    @evaluator(name="online", version="1.0", trigger="on_trace")
    def online(trace: Trace) -> EvalReturn:
        return EvalReturn.passed_()

    store = FakeStore()
    await store.upsert_trace(_trace("a" * 32))
    runner = EvalRunner(store)
    report = await runner.replay(since=datetime(2025, 1, 1, tzinfo=UTC))
    assert report.n_results == 1
    assert store.results[0].eval_name == "online"


async def test_runner_replay_explicit_name_runs_manual_eval() -> None:
    @evaluator(name="manual_explicit", version="1.0", trigger="manual")
    def manual(trace: Trace) -> EvalReturn:
        return EvalReturn.passed_()

    store = FakeStore()
    await store.upsert_trace(_trace("a" * 32))
    runner = EvalRunner(store)
    report = await runner.replay(
        since=datetime(2025, 1, 1, tzinfo=UTC), eval_names=["manual_explicit"]
    )
    assert report.n_results == 1


async def test_runner_online_loop_dispatches() -> None:
    @evaluator(name="online_loop", version="1.0")
    def online_loop(trace: Trace) -> EvalReturn:
        return EvalReturn.passed_()

    store = FakeStore()
    runner = EvalRunner(store)
    task = asyncio.create_task(runner.run_online())
    try:
        await store.upsert_trace(_trace("a" * 32))
        for _ in range(50):
            await asyncio.sleep(0.01)
            if store.results:
                break
        assert store.results
        assert store.results[0].eval_name == "online_loop"
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


async def test_builtin_latency_evaluator_pass_and_fail() -> None:
    # Importing registers the built-ins
    from agent_eval_harness.engine.builtin import register_all

    register_all()

    store = FakeStore()
    fast = _trace("a" * 32, duration_ms=100.0)
    slow = _trace("b" * 32, duration_ms=10_000.0)
    await store.upsert_trace(fast)
    await store.upsert_trace(slow)
    runner = EvalRunner(store)
    report = await runner.replay(
        since=datetime(2025, 1, 1, tzinfo=UTC), eval_names=["trace_latency_under_5s"]
    )
    by_trace = {r.trace_id: r for r in store.results}
    assert by_trace[fast.trace_id].passed is True
    assert by_trace[slow.trace_id].passed is False
    assert report.n_errors == 0


async def test_builtin_tool_call_succeeded_skip_and_score() -> None:
    from agent_eval_harness.engine.builtin import register_all

    register_all()

    def _span(span_id: str, status: str) -> Span:
        return Span(
            span_id=span_id,
            trace_id="t" * 32,
            name="tool.call",
            start_time_unix_nano=1,
            end_time_unix_nano=2,
            status_code=status,  # type: ignore[arg-type]
        )

    no_tools = _trace("a" * 32)
    with_tools = Trace(
        trace_id="b" * 32,
        spans=[_span("1" * 16, "OK"), _span("2" * 16, "ERROR")],
        started_at=datetime(2026, 1, 1, tzinfo=UTC),
        ended_at=datetime(2026, 1, 1, 0, 0, 1, tzinfo=UTC),
        duration_ms=1000.0,
        span_count=2,
    )

    store = FakeStore()
    await store.upsert_trace(no_tools)
    await store.upsert_trace(with_tools)
    runner = EvalRunner(store)
    report = await runner.replay(
        since=datetime(2025, 1, 1, tzinfo=UTC), eval_names=["tool_call_succeeded"]
    )
    assert report.n_skipped == 1
    assert report.n_results == 1
    assert store.results[0].score == 0.5
    assert store.results[0].passed is False  # threshold=1.0


async def test_builtin_cost_evaluator(monkeypatch: pytest.MonkeyPatch) -> None:
    from agent_eval_harness.engine.builtin import register_all

    register_all()

    monkeypatch.setenv("AEH_COST_THRESHOLD_USD", "0.01")

    span = Span(
        span_id="1" * 16,
        trace_id="c" * 32,
        name="gen_ai.call",
        start_time_unix_nano=1,
        end_time_unix_nano=2,
        cost_usd=0.05,
    )
    trace = Trace(
        trace_id="c" * 32,
        spans=[span],
        started_at=datetime(2026, 1, 1, tzinfo=UTC),
        ended_at=datetime(2026, 1, 1, 0, 0, 1, tzinfo=UTC),
        duration_ms=100.0,
        span_count=1,
    )
    store = FakeStore()
    await store.upsert_trace(trace)
    runner = EvalRunner(store)
    report = await runner.replay(
        since=datetime(2025, 1, 1, tzinfo=UTC), eval_names=["trace_cost_under_threshold"]
    )
    assert report.n_results == 1
    assert store.results[0].passed is False


# silence unused-import warnings
_ = timedelta
