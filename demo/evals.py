"""Sample evaluators for the demo agent. ``calculator_correctness`` catches v2 bug."""

from __future__ import annotations

from typing import Any

from agent_eval_harness.engine.decorator import (
    EvalReturn,
    evaluator,
)
from agent_eval_harness.schema import Trace
from demo.scenarios import CALCULATOR_GOLD

COST_THRESHOLD_USD = 0.05


def _tool_spans(trace: Trace) -> list[Any]:
    return [s for s in trace.spans if s.name == "tool.call"]


@evaluator(
    name="tool_call_succeeded",
    version="1.0",
    trigger="on_trace",
    threshold=1.0,
    description="Pass if every tool.call span ended with status_code=OK.",
)
def tool_call_succeeded(trace: Trace) -> EvalReturn:
    spans = _tool_spans(trace)
    if not spans:
        return EvalReturn.skip("no tool calls in trace")
    failed = [s for s in spans if s.status_code != "OK"]
    score = 1.0 - (len(failed) / len(spans))
    return EvalReturn.scored(
        score,
        passed=score >= 1.0,
        reasoning=f"{len(failed)}/{len(spans)} tool calls failed",
    )


@evaluator(
    name="answer_addresses_question",
    version="1.0",
    trigger="on_trace",
    llm_judge=True,
    judge_model="claude-sonnet-4-6",
    description="LLM judge: did the agent's answer address the user question?",
)
def answer_addresses_question(trace: Trace, judge: Any = None) -> EvalReturn:
    root = next((s for s in trace.spans if s.parent_span_id is None), None)
    if root is None:
        return EvalReturn.skip("no root span")
    question = root.attributes.get("user.input")
    answer = root.attributes.get("agent.output")
    if not question or not answer:
        return EvalReturn.skip("missing user.input or agent.output")
    if judge is None:
        return EvalReturn.skip("no judge available")
    prompt = (
        f"User asked: {question}\nAgent answered: {answer}\n"
        "Did the agent address the question? Score 0.0-1.0 with reasoning."
    )
    # The runner is responsible for normalizing whatever the judge returns
    # into an EvalReturn — but if it gives us one back, pass it through.
    result = judge(prompt=prompt)
    if isinstance(result, EvalReturn):
        return result
    if isinstance(result, (int, float)):
        return EvalReturn.scored(float(result), reasoning="judge-scored")
    return EvalReturn.skip("judge returned unexpected type")


@evaluator(
    name="calculator_correctness",
    version="1.0",
    trigger="on_trace",
    threshold=1.0,
    description="When calculator is called with a known expression, verify the result.",
)
def calculator_correctness(trace: Trace) -> EvalReturn:
    """Catches the v2.0 ``%`` bug — known-correct expressions should round-trip."""
    calc_spans = [s for s in _tool_spans(trace) if s.tool_name == "calculator"]
    if not calc_spans:
        return EvalReturn.skip("no calculator tool call in trace")

    correct = 0
    checked = 0
    mismatches: list[str] = []
    for span in calc_spans:
        expr = span.attributes.get("tool.input")
        out = span.attributes.get("tool.output")
        if not isinstance(expr, str) or expr not in CALCULATOR_GOLD:
            continue
        try:
            actual = float(out) if out is not None else float("nan")
        except (TypeError, ValueError):
            mismatches.append(f"{expr!r} -> unparseable output {out!r}")
            checked += 1
            continue
        expected = CALCULATOR_GOLD[expr]
        checked += 1
        if abs(actual - expected) < 1e-9:
            correct += 1
        else:
            mismatches.append(f"{expr!r} expected {expected}, got {actual}")

    if checked == 0:
        return EvalReturn.skip("no calculator inputs matched the gold set")

    score = correct / checked
    reasoning = f"{correct}/{checked} correct" + (
        f"; mismatches: {'; '.join(mismatches)}" if mismatches else ""
    )
    return EvalReturn.scored(score, passed=score >= 1.0, reasoning=reasoning)


@evaluator(
    name="cost_per_run_under_threshold",
    version="1.0",
    trigger="on_trace",
    threshold=1.0,
    description=f"Pass if the total cost_usd across all spans is under ${COST_THRESHOLD_USD}.",
)
def cost_per_run_under_threshold(trace: Trace) -> EvalReturn:
    total = sum((s.cost_usd or 0.0) for s in trace.spans)
    passed = total < COST_THRESHOLD_USD
    return EvalReturn.scored(
        1.0 if passed else 0.0,
        passed=passed,
        reasoning=f"total cost ${total:.6f} (threshold ${COST_THRESHOLD_USD})",
    )
