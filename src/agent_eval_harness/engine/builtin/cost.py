"""Built-in cost evaluator: total spend across the trace."""

from __future__ import annotations

import os

from agent_eval_harness.engine.decorator import EvalReturn, evaluator
from agent_eval_harness.schema import Trace

DEFAULT_THRESHOLD_USD = 0.10


def _threshold_usd() -> float:
    raw = os.environ.get("AEH_COST_THRESHOLD_USD")
    if raw is None:
        return DEFAULT_THRESHOLD_USD
    try:
        return float(raw)
    except ValueError:
        return DEFAULT_THRESHOLD_USD


def trace_cost_under_threshold(trace: Trace) -> EvalReturn:
    """Total trace cost stayed under the configured USD budget."""
    total = sum(s.cost_usd for s in trace.spans if s.cost_usd is not None)
    limit = _threshold_usd()
    if total == 0:
        return EvalReturn.skip("no cost-bearing spans")
    if total <= limit:
        return EvalReturn.passed_(reasoning=f"${total:.4f} <= ${limit:.4f}", cost_usd=total)
    return EvalReturn.failed(reasoning=f"${total:.4f} > ${limit:.4f}", cost_usd=total)


def register() -> None:
    """Idempotently register this evaluator."""
    evaluator(
        name="trace_cost_under_threshold",
        version="1.0",
        trigger="on_trace",
        threshold=0.5,
        description="Total trace cost stayed under the configured USD budget.",
    )(trace_cost_under_threshold)


__all__ = ["register", "trace_cost_under_threshold"]
