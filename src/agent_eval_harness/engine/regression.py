"""Welch's t-test regression detection over eval score windows."""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

from scipy import stats  # type: ignore[import-untyped]

from agent_eval_harness.schema import RegressionAlert

if TYPE_CHECKING:
    from agent_eval_harness.storage.base import TraceStore

logger = logging.getLogger(__name__)


async def detect_regressions(
    store: TraceStore,
    *,
    eval_names: list[str] | None = None,
    window_days: int = 7,
    min_n: int = 30,
    p_threshold: float = 0.05,
    delta_threshold: float = 0.05,
    now: datetime | None = None,
) -> list[RegressionAlert]:
    """Return a regression alert for every eval whose current window degraded.

    Compares ``[now-2*window, now-window]`` (baseline) vs ``[now-window, now]``
    (current) using Welch's t-test. An alert is flagged ``is_significant=True``
    iff all three gates pass: ``n_current >= min_n``, ``p < p_threshold``,
    ``|delta_pct| > delta_threshold``.
    """

    now = now or datetime.now(UTC)
    window = timedelta(days=window_days)
    baseline_start = now - 2 * window
    baseline_end = now - window
    current_start = baseline_end
    current_end = now

    names = eval_names if eval_names is not None else await _discover_eval_names(store, now)
    alerts: list[RegressionAlert] = []
    for name in names:
        baseline = await _fetch_scores(store, name, baseline_start, baseline_end)
        current = await _fetch_scores(store, name, current_start, current_end)
        if not baseline or not current:
            continue
        alert = _compute_alert(
            name=name,
            baseline=baseline,
            current=current,
            baseline_window=(baseline_start, baseline_end),
            current_window=(current_start, current_end),
            min_n=min_n,
            p_threshold=p_threshold,
            delta_threshold=delta_threshold,
        )
        alerts.append(alert)
    return alerts


def _compute_alert(
    *,
    name: str,
    baseline: list[float],
    current: list[float],
    baseline_window: tuple[datetime, datetime],
    current_window: tuple[datetime, datetime],
    min_n: int,
    p_threshold: float,
    delta_threshold: float,
) -> RegressionAlert:
    baseline_mean = sum(baseline) / len(baseline)
    current_mean = sum(current) / len(current)
    if baseline_mean == 0:
        delta_pct = 0.0 if current_mean == 0 else float("inf")
    else:
        delta_pct = (current_mean - baseline_mean) / baseline_mean

    if len(baseline) >= 2 and len(current) >= 2:
        test = stats.ttest_ind(current, baseline, equal_var=False)
        p_value = float(test.pvalue) if test.pvalue == test.pvalue else 1.0  # NaN guard
    else:
        p_value = 1.0

    is_significant = (
        len(current) >= min_n and p_value < p_threshold and abs(delta_pct) > delta_threshold
    )
    return RegressionAlert(
        eval_name=name,
        baseline_window=baseline_window,
        current_window=current_window,
        baseline_mean=baseline_mean,
        current_mean=current_mean,
        delta_pct=delta_pct,
        p_value=p_value,
        n_baseline=len(baseline),
        n_current=len(current),
        is_significant=is_significant,
    )


async def _fetch_scores(
    store: TraceStore,
    eval_name: str,
    since: datetime,
    until: datetime,
) -> list[float]:
    """Page through eval results in [since, until) and return scores."""

    # The TraceStore protocol exposes a ``since`` filter but no ``until`` or
    # offset — we fetch a large window and filter in-process.
    rows = await store.list_eval_results(eval_name=eval_name, since=since, limit=100_000)
    scores: list[float] = []
    for row in rows:
        evaluated = _ensure_utc(row.evaluated_at)
        if evaluated < since or evaluated >= until:
            continue
        scores.append(row.score)
    return scores


def _ensure_utc(dt: datetime) -> datetime:
    """Return ``dt`` in UTC; assume naive timestamps are already UTC (DuckDB)."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


async def _discover_eval_names(store: TraceStore, now: datetime) -> list[str]:
    """Best-effort: fetch a window of results before ``now`` to learn eval names.

    The window is anchored on the caller's ``now``, not the wall clock, so a
    detection run over historical data finds the evaluators that were active then.
    """

    recent = await store.list_eval_results(since=now - timedelta(days=30), limit=1000)
    return sorted({r.eval_name for r in recent})


__all__ = ["detect_regressions"]
