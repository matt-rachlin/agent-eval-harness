"""Ingest traces through the collector, then run an offline replay.

This is a narrower integration test than ``test_full_demo_flow``: it skips the
online queue and exercises the full path of (POST /v1/traces) -> store -> offline
``EvalRunner.replay`` -> ``EvalResult`` rows persisted in the store.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from demo import agent as demo_agent
from demo.scenarios import SCENARIOS
from fastapi.testclient import TestClient

from agent_eval_harness.collector.app import create_app as create_collector
from agent_eval_harness.engine import (
    EvalReturn,
    EvalRunner,
    clear_registry,
    evaluator,
)
from agent_eval_harness.schema import Trace
from agent_eval_harness.storage.duckdb_store import DuckDBStore

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def _clean_registry() -> Iterator[None]:
    clear_registry()
    yield
    clear_registry()


async def test_replay_after_collector_ingest(tmp_path: Path) -> None:
    db_path = tmp_path / "replay.duckdb"
    store = DuckDBStore(db_path)
    await store.init_schema()

    app = create_collector(store)
    client = TestClient(app)

    n = 12
    scenarios = SCENARIOS[: max(1, len(SCENARIOS))]
    for i in range(n):
        scenario = scenarios[i % len(scenarios)]
        result = demo_agent.run_agent(scenario.question)
        payload = demo_agent.build_otlp_payload(result.trace_id, result.spans)
        r = client.post("/v1/traces", json=payload)
        assert r.status_code == 200, r.text

    listed = await store.list_traces(limit=100)
    assert len(listed) == n, f"expected {n} traces ingested, got {len(listed)}"

    # Register a deterministic evaluator that always passes — its role is to
    # produce EvalResult rows we can count.
    @evaluator(name="replay_marker", version="1.0", trigger="on_trace")
    def replay_marker(trace: Trace) -> EvalReturn:
        return EvalReturn.passed_(reasoning=f"trace had {trace.span_count} spans")

    runner = EvalRunner(store)
    report = await runner.replay(
        since=datetime.now(UTC) - timedelta(days=1),
        eval_names=["replay_marker"],
    )
    assert report.n_traces == n
    assert report.n_results == n
    assert report.n_errors == 0

    persisted = await store.list_eval_results(eval_name="replay_marker", limit=100)
    assert len(persisted) == n
    assert all(r.passed for r in persisted)
    # Sanity: results reference actual ingested trace IDs.
    trace_ids = {t.trace_id for t in listed}
    assert {r.trace_id for r in persisted} == trace_ids

    store.close()
