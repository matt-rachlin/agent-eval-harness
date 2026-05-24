"""Built-in tool-call success evaluator (SPEC reference example)."""

from __future__ import annotations

from agent_eval_harness.engine.decorator import EvalReturn, evaluator
from agent_eval_harness.schema import Trace


def tool_call_succeeded(trace: Trace) -> EvalReturn:
    """Pass if every tool.call span ended with status_code=OK."""
    tool_spans = [s for s in trace.spans if s.name == "tool.call"]
    if not tool_spans:
        return EvalReturn.skip("no tool calls")
    failed = [s for s in tool_spans if s.status_code != "OK"]
    score = 1.0 - (len(failed) / len(tool_spans))
    return EvalReturn.scored(
        score,
        reasoning=f"{len(failed)}/{len(tool_spans)} failed",
        n_total=len(tool_spans),
        n_failed=len(failed),
    )


def register() -> None:
    """Idempotently register this evaluator."""
    evaluator(
        name="tool_call_succeeded",
        version="1.0",
        trigger="on_trace",
        threshold=1.0,
        description="Every tool.call span ended with status_code=OK.",
    )(tool_call_succeeded)


__all__ = ["register", "tool_call_succeeded"]
