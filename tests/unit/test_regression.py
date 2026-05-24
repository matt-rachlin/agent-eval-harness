from __future__ import annotations

import random
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from agent_eval_harness.engine.regression import detect_regressions
from agent_eval_harness.schema import EvalResult
from agent_eval_harness.storage.duckdb_store import DuckDBStore

NOW = datetime(2026, 5, 24, 12, 0, 0, tzinfo=UTC)


async def _insert(store: DuckDBStore, eval_name: str, score: float, evaluated_at: datetime) -> None:
    await store.insert_eval_result(
        EvalResult(
            id=uuid4(),
            eval_name=eval_name,
            eval_version="1.0",
            trace_id="t" * 32,
            score=score,
            passed=score >= 0.5,
            evaluated_at=evaluated_at,
            execution_ms=1.0,
        )
    )


@pytest.fixture
def rng() -> random.Random:
    return random.Random(0)


async def test_no_data_returns_no_alerts(store: DuckDBStore) -> None:
    alerts = await detect_regressions(store, eval_names=["nothing"], now=NOW)
    assert alerts == []


async def test_clear_regression_flagged(store: DuckDBStore, rng: random.Random) -> None:
    # Baseline mean ~0.9, current mean ~0.5 — sharp drop.
    for i in range(60):
        await _insert(
            store, "drop_eval", 0.9 + rng.uniform(-0.05, 0.05), NOW - timedelta(days=10, minutes=i)
        )
    for i in range(60):
        await _insert(
            store, "drop_eval", 0.5 + rng.uniform(-0.05, 0.05), NOW - timedelta(days=3, minutes=i)
        )

    alerts = await detect_regressions(store, eval_names=["drop_eval"], now=NOW)
    assert len(alerts) == 1
    alert = alerts[0]
    assert alert.n_baseline >= 30
    assert alert.n_current >= 30
    assert alert.delta_pct < 0
    assert alert.is_significant is True
    assert alert.p_value < 0.05


async def test_stable_scores_not_significant(store: DuckDBStore, rng: random.Random) -> None:
    for i in range(60):
        await _insert(
            store, "stable", 0.8 + rng.uniform(-0.02, 0.02), NOW - timedelta(days=10, minutes=i)
        )
    for i in range(60):
        await _insert(
            store, "stable", 0.8 + rng.uniform(-0.02, 0.02), NOW - timedelta(days=3, minutes=i)
        )

    alerts = await detect_regressions(store, eval_names=["stable"], now=NOW)
    assert len(alerts) == 1
    assert alerts[0].is_significant is False


async def test_below_min_n_not_flagged(store: DuckDBStore) -> None:
    # Big delta but only 5 samples — must not flag.
    for i in range(5):
        await _insert(store, "tiny", 0.9, NOW - timedelta(days=10, minutes=i))
    for i in range(5):
        await _insert(store, "tiny", 0.1, NOW - timedelta(days=3, minutes=i))

    alerts = await detect_regressions(store, eval_names=["tiny"], now=NOW)
    assert len(alerts) == 1
    assert alerts[0].is_significant is False
    assert alerts[0].n_current == 5


async def test_skip_window_with_no_data(store: DuckDBStore) -> None:
    # Only current-window data — should skip (no baseline).
    for i in range(60):
        await _insert(store, "one_sided", 0.5, NOW - timedelta(days=3, minutes=i))
    alerts = await detect_regressions(store, eval_names=["one_sided"], now=NOW)
    assert alerts == []


async def test_auto_discovers_eval_names(store: DuckDBStore, rng: random.Random) -> None:
    for i in range(40):
        await _insert(store, "auto", 0.7, NOW - timedelta(days=10, minutes=i))
    for i in range(40):
        await _insert(store, "auto", 0.7, NOW - timedelta(days=3, minutes=i))
    alerts = await detect_regressions(store, now=NOW)
    assert [a.eval_name for a in alerts] == ["auto"]
