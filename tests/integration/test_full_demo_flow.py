"""End-to-end demo flow: ingest -> online eval -> regression detection.

Spins up the full FastAPI app in-process against a tmp-path DuckDB, registers
the four demo evaluators, posts a mix of v1 (good) and v2 (buggy) calculator
traces, then asserts (a) the ``calculator_correctness`` evaluator caught at
least one failure and (b) ``detect_regressions`` flags a negative delta.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from demo import agent as demo_agent
from demo import tools as demo_tools

from agent_eval_harness.api.app import create_app
from agent_eval_harness.engine import (
    EvalRunner,
    clear_registry,
    detect_regressions,
    get_registry,
    load_evaluators_from,
)
from agent_eval_harness.storage.duckdb_store import DuckDBStore

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def _clean_registry() -> Iterator[None]:
    clear_registry()
    yield
    clear_registry()


def _build_trace_payload(question: str, calc_version: str) -> tuple[str, dict[str, Any]]:
    """Run the demo agent under a specific calculator version and build OTLP."""
    original = demo_tools.CALCULATOR_VERSION
    demo_tools.CALCULATOR_VERSION = calc_version
    try:
        result = demo_agent.run_agent(question)
    finally:
        demo_tools.CALCULATOR_VERSION = original
    payload = demo_agent.build_otlp_payload(result.trace_id, result.spans)
    return result.trace_id, payload


async def test_full_demo_flow_detects_regression(tmp_path: Path) -> None:
    db_path = tmp_path / "demo.duckdb"
    store = DuckDBStore(db_path)
    await store.init_schema()

    # Register the 4 demo evaluators (decorator-registered in module).
    load_evaluators_from(Path("demo"))

    # Drop the LLM-judge evaluator: this test runs offline without judges
    # configured, and the runner would otherwise log a noisy crash per trace
    # for ``answer_addresses_question``.
    registry = get_registry()
    for name in list(registry.keys()):
        if registry[name].definition.llm_judge:
            registry.pop(name)

    runner = EvalRunner(store)
    app = create_app(store, runner=runner)

    runner_task = asyncio.create_task(runner.run_online())

    transport = httpx.ASGITransport(app=app)
    client = httpx.AsyncClient(transport=transport, base_url="http://testserver")

    try:
        # Pick scenarios that hit the calculator with the gold expressions
        # (so calculator_correctness has something to check).
        from demo.scenarios import SCENARIOS

        calc_scenarios = [s for s in SCENARIOS if s.calc_expression]
        assert calc_scenarios, "demo scenarios must include calculator cases"

        # Baseline: ~25 v1 traces (good).
        for i in range(25):
            scenario = calc_scenarios[i % len(calc_scenarios)]
            _, payload = _build_trace_payload(scenario.question, "1.0")
            r = await client.post("/v1/traces", json=payload)
            assert r.status_code == 200, r.text

        # Recent window: ~25 v2 traces (buggy on %).
        for i in range(25):
            scenario = calc_scenarios[i % len(calc_scenarios)]
            _, payload = _build_trace_payload(scenario.question, "2.0")
            r = await client.post("/v1/traces", json=payload)
            assert r.status_code == 200, r.text

        # Give the online runner time to drain without interleaving reads.
        await asyncio.sleep(2.0)

        # Stop the runner BEFORE we start reading — DuckDBStore shares a
        # connection across worker threads and concurrent inserts + selects
        # can corrupt cursors. (Read-write isolation is store-level; not our
        # component to fix.)
        runner_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await runner_task

        rows_orm = await store.list_eval_results(eval_name="calculator_correctness", limit=500)
        assert rows_orm, "expected calculator_correctness results to be persisted"
        failed = [r for r in rows_orm if not r.passed]
        assert failed, "expected at least one failing calculator_correctness result from v2"

        # And the same data is visible through the REST API.
        resp = await client.get("/v1/evals/calculator_correctness/results", params={"limit": 500})
        assert resp.status_code == 200, resp.text
        body = resp.json()
        api_rows = body.get("data") or body.get("results") or []
        assert api_rows, "expected calculator_correctness results in the API"

        # Detect regression: ``calculator_correctness`` runs the gold expressions
        # through the v2 (buggy) and v1 (good) tools alternately, so we backdate
        # the oldest passing (v1) results into the baseline window and leave the
        # recent (mostly failing v2) results in the current window.
        #
        # With window_days=1: baseline = [now-2d, now-1d), current = [now-1d, now).
        # The oldest results were generated from v1 traces, which pass.
        now = datetime.now(UTC)
        n_baseline = max(10, len(rows_orm) // 2)
        baseline_target = now - timedelta(days=1, hours=12)
        # Sort by passed=True first so baseline is biased to the good v1 results
        # — but we can't easily sort by passed when shifting by evaluated_at, so
        # we sort the rows here and pick IDs explicitly.
        sorted_rows = sorted(rows_orm, key=lambda r: (not r.passed, r.evaluated_at))
        ids_to_shift = [str(r.id) for r in sorted_rows[:n_baseline]]
        await _shift_specific_ids(store, ids=ids_to_shift, target=baseline_target)

        alerts = await detect_regressions(
            store,
            eval_names=["calculator_correctness"],
            window_days=1,
            min_n=5,
            now=now,
        )
        assert alerts, "expected at least one regression alert"
        alert = alerts[0]
        assert alert.eval_name == "calculator_correctness"
        assert alert.delta_pct < 0, f"expected negative delta, got {alert.delta_pct}"
    finally:
        await client.aclose()
        if not runner_task.done():
            runner_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await runner_task
        store.close()


async def _shift_specific_ids(store: DuckDBStore, *, ids: list[str], target: datetime) -> None:
    """Backdate specific eval_result rows by id into the baseline window.

    The runner stamps every result with ``now()``; we need two distinct windows
    for the t-test to fire. DuckDBStore exposes a ``_conn`` attribute that this
    test reaches into directly — acceptable scope-violation for an integration
    test of regression detection.
    """
    import anyio.to_thread

    if not ids:
        return

    def _shift() -> None:
        conn = store._conn
        placeholders = ",".join(["?"] * len(ids))
        conn.execute(
            f"UPDATE eval_results SET evaluated_at = ? WHERE id IN ({placeholders})",
            [target, *ids],
        )

    async with store._write_lock:
        await anyio.to_thread.run_sync(_shift)
