"""End-to-end API tests using the real DuckDB store."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from agent_eval_harness.api.app import create_app
from agent_eval_harness.schema import EvalResult, Trace
from agent_eval_harness.storage.duckdb_store import DuckDBStore


@pytest.fixture
def api_client(store: DuckDBStore) -> TestClient:
    return TestClient(create_app(store))


def _hex(n: int, length: int) -> str:
    return f"{n:0{length}x}"


def _otlp_payload(trace_id: str, *, run_id: str = "run-1", agent: str = "demo") -> dict[str, Any]:
    return {
        "resourceSpans": [
            {
                "scopeSpans": [
                    {
                        "spans": [
                            {
                                "traceId": trace_id,
                                "spanId": _hex(1, 16),
                                "name": "agent.step",
                                "startTimeUnixNano": 1_700_000_000_000_000_000,
                                "endTimeUnixNano": 1_700_000_001_000_000_000,
                                "status": {"code": 1},
                                "attributes": [
                                    {"key": "agent.name", "value": {"stringValue": agent}},
                                    {"key": "agent.run_id", "value": {"stringValue": run_id}},
                                ],
                            }
                        ]
                    }
                ]
            }
        ]
    }


def test_healthz_readyz(api_client: TestClient) -> None:
    assert api_client.get("/healthz").status_code == 200
    assert api_client.get("/readyz").status_code == 200


def test_full_ingest_and_read(api_client: TestClient) -> None:
    trace_id = _hex(1, 32)
    r = api_client.post("/v1/traces", json=_otlp_payload(trace_id))
    assert r.status_code == 200, r.text

    r = api_client.get("/v1/traces")
    assert r.status_code == 200
    body = r.json()
    assert body["total"] >= 1
    assert any(t["trace_id"] == trace_id for t in body["data"])

    r = api_client.get(f"/v1/traces/{trace_id}")
    assert r.status_code == 200
    assert r.json()["span_count"] == 1


def test_get_trace_404(api_client: TestClient) -> None:
    r = api_client.get(f"/v1/traces/{'0' * 32}")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "not_found"


def test_runs_from_ingested_traces(api_client: TestClient) -> None:
    for i in range(3):
        trace_id = _hex(i + 10, 32)
        api_client.post("/v1/traces", json=_otlp_payload(trace_id, run_id="run-int"))
    r = api_client.get("/v1/runs")
    assert r.status_code == 200
    runs = r.json()["data"]
    assert any(run["run_id"] == "run-int" for run in runs)
    target = next(run for run in runs if run["run_id"] == "run-int")
    assert len(target["trace_ids"]) == 3


def test_run_404(api_client: TestClient) -> None:
    r = api_client.get("/v1/runs/missing")
    assert r.status_code == 404


async def test_eval_results_for_trace(api_client: TestClient, store: DuckDBStore) -> None:
    trace_id = _hex(99, 32)
    api_client.post("/v1/traces", json=_otlp_payload(trace_id))
    result = EvalResult(
        id=uuid4(),
        eval_name="latency_p95",
        eval_version="1.0",
        trace_id=trace_id,
        span_id=None,
        score=0.5,
        passed=False,
        reasoning="too slow",
        metadata={},
        evaluated_at=datetime(2026, 1, 5, tzinfo=UTC),
        execution_ms=2.0,
    )
    await store.insert_eval_result(result)

    r = api_client.get(f"/v1/traces/{trace_id}/evals")
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == 1
    assert body["data"][0]["eval_name"] == "latency_p95"

    r = api_client.get("/v1/evals/latency_p95/results")
    assert r.status_code == 200
    assert r.json()["total"] == 1


async def test_timeseries(api_client: TestClient, store: DuckDBStore) -> None:
    trace_id = _hex(7, 32)
    api_client.post("/v1/traces", json=_otlp_payload(trace_id))
    base = datetime(2026, 1, 1, 0, 0, 0, tzinfo=UTC)
    for i in range(3):
        await store.insert_eval_result(
            EvalResult(
                id=uuid4(),
                eval_name="series_eval",
                eval_version="1.0",
                trace_id=trace_id,
                span_id=None,
                score=0.5 + i * 0.1,
                passed=True,
                evaluated_at=base.replace(hour=i),
                execution_ms=1.0,
            )
        )
    r = api_client.get(
        "/v1/evals/series_eval/timeseries",
        params={"since": base.isoformat(), "bucket_seconds": 3600},
    )
    assert r.status_code == 200
    assert len(r.json()["data"]) == 3


def test_regressions_returns_list(api_client: TestClient) -> None:
    # Engine ships with the repo; this just verifies wiring + envelope shape.
    r = api_client.get("/v1/regressions")
    assert r.status_code in {200, 503}
    body = r.json()
    if r.status_code == 200:
        assert isinstance(body["data"], list)
    else:
        assert body["error"]["code"] == "service_unavailable"


def test_replay_without_runner(api_client: TestClient) -> None:
    body = {
        "eval_names": ["any"],
        "since": "2026-01-01T00:00:00Z",
        "until": None,
    }
    r = api_client.post("/v1/replay", json=body)
    assert r.status_code == 202
    job_id = r.json()["job_id"]
    poll = api_client.get(f"/v1/replay/{job_id}")
    assert poll.status_code == 200
    assert poll.json()["state"] == "failed"


def test_openapi_lists_routes(api_client: TestClient) -> None:
    spec = api_client.get("/openapi.json").json()
    expected = [
        "/healthz",
        "/readyz",
        "/v1/traces",
        "/v1/traces/{trace_id}",
        "/v1/traces/{trace_id}/evals",
        "/v1/runs",
        "/v1/runs/{run_id}",
        "/v1/evals",
        "/v1/evals/{eval_name}/results",
        "/v1/evals/{eval_name}/timeseries",
        "/v1/regressions",
        "/v1/replay",
        "/v1/replay/{job_id}",
    ]
    for path in expected:
        assert path in spec["paths"], f"missing path {path}"


def test_list_traces_filters(api_client: TestClient) -> None:
    for i, agent in enumerate(("alpha", "beta", "alpha")):
        api_client.post(
            "/v1/traces",
            json=_otlp_payload(_hex(i + 200, 32), run_id=f"r-{i}", agent=agent),
        )
    r = api_client.get("/v1/traces", params={"agent_name": "alpha"})
    assert r.status_code == 200
    data = r.json()["data"]
    assert all(t["agent_name"] == "alpha" for t in data)


def test_cors_preflight(api_client: TestClient) -> None:
    r = api_client.options(
        "/v1/traces",
        headers={
            "origin": "http://localhost:5173",
            "access-control-request-method": "GET",
            "access-control-request-headers": "content-type",
        },
    )
    assert r.status_code in {200, 204}
    assert "access-control-allow-origin" in {k.lower() for k in r.headers}


def test_error_envelope(api_client: TestClient) -> None:
    r = api_client.get(f"/v1/traces/{'z' * 32}")
    # 'z' is not a hex char but routing still matches; we get 404 from the lookup.
    assert r.status_code == 404
    body = r.json()
    assert "error" in body
    assert {"code", "message", "details"} <= set(body["error"].keys())


def test_invalid_otlp_payload(api_client: TestClient) -> None:
    r = api_client.post("/v1/traces", json={"resourceSpans": "not-a-list"})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "bad_request"


def test_pagination_consistency(api_client: TestClient, store: DuckDBStore) -> None:
    del store
    for i in range(5):
        api_client.post("/v1/traces", json=_otlp_payload(_hex(i + 500, 32), run_id=f"p-{i}"))

    r = api_client.get("/v1/traces", params={"limit": 2})
    body = r.json()
    assert len(body["data"]) == 2
    assert body["next_offset"] == 2

    r2 = api_client.get("/v1/traces", params={"limit": 2, "offset": 2})
    body2 = r2.json()
    assert len(body2["data"]) == 2


def test_trace_payload_includes_spans(api_client: TestClient) -> None:
    trace_id = _hex(800, 32)
    api_client.post("/v1/traces", json=_otlp_payload(trace_id))
    body = api_client.get(f"/v1/traces/{trace_id}").json()
    assert isinstance(body["spans"], list)
    assert len(body["spans"]) == 1
    assert body["spans"][0]["agent_name"] == "demo"


def test_trace_evals_missing_trace(api_client: TestClient) -> None:
    r = api_client.get(f"/v1/traces/{_hex(0, 32)}/evals")
    assert r.status_code == 404


def test_eval_results_unknown_eval(api_client: TestClient) -> None:
    r = api_client.get("/v1/evals/unknown_xyz/results")
    assert r.status_code == 200
    assert r.json()["total"] == 0


def _ensure_real_trace_class_used() -> None:
    # Sanity guard so test grouping doesn't accidentally regress to a stub.
    assert hasattr(Trace, "model_validate")
