"""Built-in latency evaluator."""

from __future__ import annotations

import os

from agent_eval_harness.engine.decorator import EvalReturn, evaluator
from agent_eval_harness.schema import Trace

DEFAULT_THRESHOLD_MS = 5000.0


def _threshold_ms() -> float:
    raw = os.environ.get("AEH_LATENCY_THRESHOLD_MS")
    if raw is None:
        return DEFAULT_THRESHOLD_MS
    try:
        return float(raw)
    except ValueError:
        return DEFAULT_THRESHOLD_MS


def trace_latency_under_5s(trace: Trace) -> EvalReturn:
    """Trace finished within the latency budget."""
    limit = _threshold_ms()
    if trace.duration_ms <= limit:
        return EvalReturn.passed_(reasoning=f"{trace.duration_ms:.0f}ms <= {limit:.0f}ms")
    return EvalReturn.failed(reasoning=f"{trace.duration_ms:.0f}ms > {limit:.0f}ms")


def register() -> None:
    """Idempotently register this evaluator."""
    evaluator(
        name="trace_latency_under_5s",
        version="1.0",
        trigger="on_trace",
        threshold=0.5,
        description="Trace finished within the latency budget.",
    )(trace_latency_under_5s)


__all__ = ["register", "trace_latency_under_5s"]
