from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient

from agent_eval_harness.storage.duckdb_store import DuckDBStore


def _hex(n: int, length: int) -> str:
    return f"{n:0{length}x}"


def _payload(trace_id: str) -> dict[str, Any]:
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
                                    {"key": "agent.name", "value": {"stringValue": "demo"}},
                                    {"key": "agent.run_id", "value": {"stringValue": "r1"}},
                                ],
                            },
                            {
                                "traceId": trace_id,
                                "spanId": _hex(2, 16),
                                "parentSpanId": _hex(1, 16),
                                "name": "tool.call",
                                "startTimeUnixNano": 1_700_000_000_200_000_000,
                                "endTimeUnixNano": 1_700_000_000_800_000_000,
                                "status": {"code": 1},
                                "attributes": [
                                    {
                                        "key": "agent.tool_name",
                                        "value": {"stringValue": "calculator"},
                                    }
                                ],
                            },
                        ]
                    }
                ]
            }
        ]
    }


def test_healthz(collector_client: TestClient) -> None:
    r = collector_client.get("/healthz")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_readyz(collector_client: TestClient) -> None:
    r = collector_client.get("/readyz")
    assert r.status_code == 200


async def test_ingest_creates_trace(collector_client: TestClient, store: DuckDBStore) -> None:
    trace_id = _hex(42, 32)
    r = collector_client.post("/v1/traces", json=_payload(trace_id))
    assert r.status_code == 200, r.text

    got = await store.get_trace(trace_id)
    assert got is not None
    assert got.trace_id == trace_id
    assert got.span_count == 2
    assert got.agent_name == "demo"
    assert got.agent_run_id == "r1"
    assert got.root_span_id == _hex(1, 16)


def test_malformed_payload_returns_400(collector_client: TestClient) -> None:
    r = collector_client.post("/v1/traces", json={"bogus": True})
    assert r.status_code == 400


def test_invalid_json_returns_400(collector_client: TestClient) -> None:
    r = collector_client.post(
        "/v1/traces", content=b"not json", headers={"content-type": "application/json"}
    )
    assert r.status_code == 400


def test_empty_payload_returns_200(collector_client: TestClient) -> None:
    r = collector_client.post("/v1/traces", json={"resourceSpans": []})
    assert r.status_code == 200
