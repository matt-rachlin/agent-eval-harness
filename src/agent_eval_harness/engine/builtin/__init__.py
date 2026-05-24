"""Built-in evaluators. Call :func:`register_all` to add them to the registry."""

from __future__ import annotations

from agent_eval_harness.engine.builtin import cost, latency, tool_call


def register_all() -> None:
    """Register every built-in evaluator. Idempotent."""
    latency.register()
    cost.register()
    tool_call.register()


__all__ = ["cost", "latency", "register_all", "tool_call"]
