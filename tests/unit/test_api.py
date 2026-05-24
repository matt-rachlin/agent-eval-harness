"""Unit tests for the REST API with a mocked TraceStore."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from agent_eval_harness.api.app import create_app
from agent_eval_harness.schema import (
    EvalDefinition,
    EvalResult,
    RegressionAlert,
    Span,
    Trace,
)


def _make_span(trace_id: str, span_id: str, parent: str | None = None) -> Span:
    return Span(
        span_id=span_id,
        trace_id=trace_id,
        parent_span_id=parent,
        name="agent.step",
        start_time_unix_nano=1_700_000_000_000_000_000,
        end_time_unix_nano=1_700_000_001_000_000_000,
        status_code="OK",
        agent_name="demo",
        agent_run_id="run-1",
    )


def _make_trace(trace_id: str, run_id: str = "run-1") -> Trace:
    span = _make_span(trace_id, "a" * 16)
    span.agent_run_id = run_id
    return Trace(
        trace_id=trace_id,
        spans=[span],
        root_span_id=span.span_id,
        agent_name="demo",
        agent_run_id=run_id,
        started_at=datetime(2026, 1, 1, tzinfo=UTC),
        ended_at=datetime(2026, 1, 1, 0, 0, 1, tzinfo=UTC),
        duration_ms=1000.0,
        span_count=1,
    )


def _make_eval_result(trace_id: str, name: str = "demo_eval") -> EvalResult:
    return EvalResult(
        id=uuid4(),
        eval_name=name,
        eval_version="1.0",
        trace_id=trace_id,
        span_id=None,
        score=0.9,
        passed=True,
        reasoning="ok",
        metadata={},
        evaluated_at=datetime(2026, 1, 1, tzinfo=UTC),
        execution_ms=12.5,
    )


class _AsyncEmptyIter:
    def __aiter__(self) -> AsyncIterator[Trace]:
        return self

    async def __anext__(self) -> Trace:
        raise StopAsyncIteration


def _make_store() -> AsyncMock:
    store = AsyncMock()
    store.list_traces = AsyncMock(return_value=[])
    store.get_trace = AsyncMock(return_value=None)
    store.insert_spans = AsyncMock(return_value=None)
    store.upsert_trace = AsyncMock(return_value=None)
    store.upsert_agent_run = AsyncMock(return_value=None)
    store.insert_eval_result = AsyncMock(return_value=None)
    store.register_eval = AsyncMock(return_value=None)
    store.list_eval_results = AsyncMock(return_value=[])
    store.aggregate_eval_scores = AsyncMock(return_value=[])
    store.init_schema = AsyncMock(return_value=None)
    store.stream_new_traces = _AsyncEmptyIter
    return store


@pytest.fixture
def store() -> AsyncMock:
    return _make_store()


@pytest.fixture
def client(store: AsyncMock) -> TestClient:
    app = create_app(store)
    return TestClient(app)


def test_healthz(client: TestClient) -> None:
    r = client.get("/healthz")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_readyz_ok(client: TestClient, store: AsyncMock) -> None:
    r = client.get("/readyz")
    assert r.status_code == 200
    store.list_traces.assert_awaited()


def test_readyz_failure(store: AsyncMock) -> None:
    store.list_traces.side_effect = RuntimeError("db down")
    client = TestClient(create_app(store))
    r = client.get("/readyz")
    assert r.status_code == 503
    body = r.json()
    assert body["error"]["code"] == "service_unavailable"


def test_openapi_present(client: TestClient) -> None:
    r = client.get("/openapi.json")
    assert r.status_code == 200
    spec: dict[str, Any] = r.json()
    assert spec["info"]["title"] == "agent-eval-harness"
    # Confirm route registration sanity.
    assert "/v1/traces" in spec["paths"]
    assert "/v1/regressions" in spec["paths"]
    assert "/v1/replay" in spec["paths"]


def test_list_traces_empty(client: TestClient) -> None:
    r = client.get("/v1/traces")
    assert r.status_code == 200
    body = r.json()
    assert body == {"data": [], "next_offset": None, "total": 0}


def test_list_traces_pagination(client: TestClient, store: AsyncMock) -> None:
    traces = [_make_trace(f"{i:032x}") for i in range(3)]
    store.list_traces.return_value = traces
    r = client.get("/v1/traces?limit=3")
    assert r.status_code == 200
    body = r.json()
    assert len(body["data"]) == 3
    assert body["next_offset"] == 3  # full page → may be more


def test_list_traces_validation(client: TestClient) -> None:
    r = client.get("/v1/traces?limit=0")
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "validation_error"


def test_get_trace_found(client: TestClient, store: AsyncMock) -> None:
    trace = _make_trace("a" * 32)
    store.get_trace.return_value = trace
    r = client.get(f"/v1/traces/{trace.trace_id}")
    assert r.status_code == 200
    assert r.json()["trace_id"] == trace.trace_id


def test_get_trace_404(client: TestClient) -> None:
    r = client.get(f"/v1/traces/{'0' * 32}")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "not_found"


def test_trace_evals_found(client: TestClient, store: AsyncMock) -> None:
    trace = _make_trace("b" * 32)
    store.get_trace.return_value = trace
    store.list_eval_results.return_value = [_make_eval_result(trace.trace_id)]
    r = client.get(f"/v1/traces/{trace.trace_id}/evals")
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == 1
    assert body["data"][0]["eval_name"] == "demo_eval"


def test_trace_evals_missing_trace(client: TestClient) -> None:
    r = client.get(f"/v1/traces/{'c' * 32}/evals")
    assert r.status_code == 404


def test_list_runs_groups_traces(client: TestClient, store: AsyncMock) -> None:
    t1 = _make_trace("d" * 32, run_id="r-A")
    t2 = _make_trace("e" * 32, run_id="r-A")
    t3 = _make_trace("f" * 32, run_id="r-B")
    store.list_traces.return_value = [t1, t2, t3]
    r = client.get("/v1/runs")
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == 2
    run_ids = {row["run_id"] for row in body["data"]}
    assert run_ids == {"r-A", "r-B"}


def test_get_run_found(client: TestClient, store: AsyncMock) -> None:
    t = _make_trace("d" * 32, run_id="r-A")
    store.list_traces.return_value = [t]
    r = client.get("/v1/runs/r-A")
    assert r.status_code == 200
    assert r.json()["run_id"] == "r-A"


def test_get_run_404(client: TestClient) -> None:
    r = client.get("/v1/runs/missing")
    assert r.status_code == 404


def test_list_evals_storage_fallback(store: AsyncMock, monkeypatch: pytest.MonkeyPatch) -> None:
    # When the engine import fails, the route should fall back to
    # store.list_eval_definitions() if present.
    import builtins
    import sys

    for k in [k for k in list(sys.modules) if k.startswith("agent_eval_harness.engine")]:
        monkeypatch.delitem(sys.modules, k, raising=False)
    real_import = builtins.__import__

    def _fail_import(name: str, *args: Any, **kwargs: Any) -> Any:
        if name.startswith("agent_eval_harness.engine"):
            raise ImportError(name)
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _fail_import)

    defs = [
        EvalDefinition(
            name="x",
            version="1.0",
            description="d",
            trigger="on_trace",
            module_path="demo.x",
        )
    ]
    store.list_eval_definitions = AsyncMock(return_value=defs)
    client = TestClient(create_app(store))
    r = client.get("/v1/evals")
    assert r.status_code == 200
    assert r.json()["data"][0]["name"] == "x"


def test_list_evals_returns_registry_or_empty(client: TestClient) -> None:
    # The engine module is present in this repo; the live registry may be empty
    # under test isolation. We only check shape, not contents.
    from agent_eval_harness.engine import clear_registry

    clear_registry()
    r = client.get("/v1/evals")
    assert r.status_code == 200
    assert r.json()["data"] == []


def test_eval_results(client: TestClient, store: AsyncMock) -> None:
    store.list_eval_results.return_value = [_make_eval_result("a" * 32, name="latency")]
    r = client.get("/v1/evals/latency/results")
    assert r.status_code == 200
    assert r.json()["total"] == 1


def test_eval_timeseries(client: TestClient, store: AsyncMock) -> None:
    bucket = datetime(2026, 1, 1, tzinfo=UTC)
    store.aggregate_eval_scores.return_value = [(bucket, 0.8, 5)]
    r = client.get(
        "/v1/evals/latency/timeseries",
        params={"since": "2026-01-01T00:00:00Z", "bucket_seconds": 60},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["data"][0]["mean"] == 0.8
    assert body["data"][0]["n"] == 5


def test_timeseries_requires_since(client: TestClient) -> None:
    r = client.get("/v1/evals/latency/timeseries")
    assert r.status_code == 422


def test_regressions_503_when_engine_missing(
    store: AsyncMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Force regressions import to fail so the route reports 503.
    import builtins
    import sys

    for k in [k for k in list(sys.modules) if k.startswith("agent_eval_harness.engine")]:
        monkeypatch.delitem(sys.modules, k, raising=False)

    real_import = builtins.__import__

    def _fail_import(name: str, *args: Any, **kwargs: Any) -> Any:
        if name.startswith("agent_eval_harness.engine"):
            raise ImportError(name)
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _fail_import)

    client = TestClient(create_app(store))
    r = client.get("/v1/regressions")
    assert r.status_code == 503
    assert r.json()["error"]["code"] == "service_unavailable"


def test_regressions_uses_real_engine(store: AsyncMock) -> None:
    # Engine module is present; with an empty store we expect no alerts.
    client = TestClient(create_app(store))
    r = client.get("/v1/regressions")
    assert r.status_code == 200
    assert isinstance(r.json()["data"], list)


def test_regressions_uses_injected_detector(
    store: AsyncMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    import sys
    import types

    alert = RegressionAlert(
        eval_name="x",
        baseline_window=(
            datetime(2026, 1, 1, tzinfo=UTC),
            datetime(2026, 1, 8, tzinfo=UTC),
        ),
        current_window=(
            datetime(2026, 1, 8, tzinfo=UTC),
            datetime(2026, 1, 15, tzinfo=UTC),
        ),
        baseline_mean=0.9,
        current_mean=0.5,
        delta_pct=-44.4,
        p_value=0.001,
        n_baseline=100,
        n_current=100,
        is_significant=True,
    )

    fake = types.ModuleType("agent_eval_harness.engine.regression")

    async def detect_regressions(_store: Any) -> list[RegressionAlert]:
        return [alert]

    fake.detect_regressions = detect_regressions  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "agent_eval_harness.engine.regression", fake)

    client = TestClient(create_app(store))
    r = client.get("/v1/regressions")
    assert r.status_code == 200
    assert r.json()["data"][0]["eval_name"] == "x"


def test_replay_without_runner_marks_failed(store: AsyncMock) -> None:
    client = TestClient(create_app(store))
    body = {
        "eval_names": ["foo"],
        "since": "2026-01-01T00:00:00Z",
        "until": None,
    }
    r = client.post("/v1/replay", json=body)
    assert r.status_code == 202
    job_id = r.json()["job_id"]
    r2 = client.get(f"/v1/replay/{job_id}")
    assert r2.status_code == 200
    state = r2.json()
    assert state["state"] == "failed"
    assert state["error"] == "eval engine not available"


def test_replay_requires_eval_names(store: AsyncMock) -> None:
    client = TestClient(create_app(store))
    r = client.post(
        "/v1/replay",
        json={"eval_names": [], "since": "2026-01-01T00:00:00Z"},
    )
    assert r.status_code == 400


def test_replay_with_runner(store: AsyncMock) -> None:
    class FakeResult:
        n_traces = 7
        n_results = 14

    class FakeRunner:
        async def replay(self, **_kwargs: Any) -> FakeResult:
            return FakeResult()

    client = TestClient(create_app(store, runner=FakeRunner()))
    r = client.post(
        "/v1/replay",
        json={"eval_names": ["foo"], "since": "2026-01-01T00:00:00Z"},
    )
    assert r.status_code == 202
    job_id = r.json()["job_id"]
    r2 = client.get(f"/v1/replay/{job_id}")
    assert r2.status_code == 200
    body = r2.json()
    assert body["state"] in {"running", "completed"}


def test_replay_job_not_found(client: TestClient) -> None:
    r = client.get(f"/v1/replay/{uuid4()}")
    assert r.status_code == 404


def test_invalid_json_on_ingest(client: TestClient) -> None:
    r = client.post(
        "/v1/traces", content=b"{not json", headers={"content-type": "application/json"}
    )
    assert r.status_code == 400


def test_error_envelope_shape(client: TestClient) -> None:
    r = client.get(f"/v1/traces/{'9' * 32}")
    body = r.json()
    assert set(body["error"].keys()) == {"code", "message", "details"}


def test_ns_to_trace_grouping_via_runs(client: TestClient, store: AsyncMock) -> None:
    t = _make_trace("4" * 32, run_id="run-X")
    t.ended_at = t.started_at + timedelta(seconds=5)
    store.list_traces.return_value = [t]
    r = client.get("/v1/runs/run-X")
    assert r.status_code == 200
    assert r.json()["ended_at"].startswith("2026-01-01")
