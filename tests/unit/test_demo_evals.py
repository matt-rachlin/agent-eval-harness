"""Unit tests for demo.evals — confirm calculator_correctness fires on v2 bug."""

from __future__ import annotations

import sys
from datetime import UTC, datetime
from pathlib import Path

# Make the repo-root ``demo/`` package importable.
_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from demo import agent as agent_mod  # noqa: E402
from demo import evals as evals_mod  # noqa: E402
from demo import tools  # noqa: E402

from agent_eval_harness.schema import Span, Trace  # noqa: E402


def _build_trace(agent_result: agent_mod.AgentResult) -> Trace:
    """Convert the agent's SpanRecord list into a Trace via the real schema."""
    spans: list[Span] = []
    for s in agent_result.spans:
        spans.append(
            Span(
                span_id=s.span_id,
                trace_id=agent_result.trace_id,
                parent_span_id=s.parent_span_id,
                name=s.name,
                start_time_unix_nano=s.start_unix_nano,
                end_time_unix_nano=s.end_unix_nano,
                status_code=s.status_code,  # type: ignore[arg-type]
                attributes=s.attributes,
            )
        )
    root = next((s for s in spans if s.parent_span_id is None), None)
    start_ns = min(s.start_time_unix_nano for s in spans)
    end_ns = max(s.end_time_unix_nano for s in spans)
    return Trace(
        trace_id=agent_result.trace_id,
        spans=spans,
        root_span_id=root.span_id if root else None,
        agent_name=agent_mod.AGENT_NAME,
        agent_run_id=root.attributes.get("agent.run_id") if root else None,
        started_at=datetime.fromtimestamp(start_ns / 1e9, tz=UTC),
        ended_at=datetime.fromtimestamp(end_ns / 1e9, tz=UTC),
        duration_ms=(end_ns - start_ns) / 1e6,
        span_count=len(spans),
    )


def _run_under_version(question: str, version: str) -> Trace:
    original = tools.CALCULATOR_VERSION
    tools.CALCULATOR_VERSION = version
    try:
        result = agent_mod.run_agent(question)
    finally:
        tools.CALCULATOR_VERSION = original
    return _build_trace(result)


# --------------------------------------------------------------------------- #
# calculator_correctness — the headline test
# --------------------------------------------------------------------------- #


def test_calculator_correctness_passes_under_v1() -> None:
    trace = _run_under_version("what is 10 % 3 plus 2", "1.0")
    result = evals_mod.calculator_correctness(trace)
    assert result.skipped is False
    assert result.score == 1.0
    assert result.passed is True


def test_calculator_correctness_fails_under_v2_bug() -> None:
    """The headline: v2.0 adds 1 when ``%`` is in the expression. Must be caught."""
    trace = _run_under_version("what is 10 % 3 plus 2", "2.0")
    result = evals_mod.calculator_correctness(trace)
    assert result.skipped is False
    assert result.score == 0.0
    assert result.passed is False
    assert result.reasoning is not None
    assert "expected 3.0" in result.reasoning


def test_calculator_correctness_fails_on_pure_modulo_under_v2() -> None:
    trace = _run_under_version("compute 17 % 5", "2.0")
    result = evals_mod.calculator_correctness(trace)
    assert result.passed is False
    assert result.score == 0.0


def test_calculator_correctness_skips_when_no_calculator_call() -> None:
    trace = _run_under_version("search for cats", "1.0")
    result = evals_mod.calculator_correctness(trace)
    assert result.skipped is True


def test_calculator_correctness_skips_for_unknown_expression() -> None:
    """A novel calculator input that isn't in CALCULATOR_GOLD should skip cleanly."""
    trace = _run_under_version("compute 7 + 7", "1.0")
    result = evals_mod.calculator_correctness(trace)
    # 7+7 isn't in CALCULATOR_GOLD, so no known answer to verify against.
    assert result.skipped is True


# --------------------------------------------------------------------------- #
# tool_call_succeeded
# --------------------------------------------------------------------------- #


def test_tool_call_succeeded_passes_on_clean_run() -> None:
    trace = _run_under_version("what is 2 + 2", "1.0")
    result = evals_mod.tool_call_succeeded(trace)
    assert result.score == 1.0
    assert result.passed is True


def test_tool_call_succeeded_fails_when_tool_errored() -> None:
    trace = _run_under_version("what is 2 + 2", "1.0")
    # Flip the tool.call span to ERROR.
    for s in trace.spans:
        if s.name == "tool.call":
            s.status_code = "ERROR"
    result = evals_mod.tool_call_succeeded(trace)
    assert result.score == 0.0
    assert result.passed is False


# --------------------------------------------------------------------------- #
# cost_per_run_under_threshold
# --------------------------------------------------------------------------- #


def test_cost_eval_passes_for_cheap_run() -> None:
    trace = _run_under_version("what is 2 + 2", "1.0")
    result = evals_mod.cost_per_run_under_threshold(trace)
    assert result.passed is True
    assert result.score == 1.0


# --------------------------------------------------------------------------- #
# answer_addresses_question — judge handling
# --------------------------------------------------------------------------- #


def test_answer_addresses_question_skips_without_judge() -> None:
    trace = _run_under_version("what is 2 + 2", "1.0")
    result = evals_mod.answer_addresses_question(trace, judge=None)
    assert result.skipped is True


def test_answer_addresses_question_uses_judge_score() -> None:
    trace = _run_under_version("what is 2 + 2", "1.0")

    def fake_judge(prompt: str) -> float:
        assert "User asked" in prompt
        return 0.9

    result = evals_mod.answer_addresses_question(trace, judge=fake_judge)
    assert result.skipped is False
    assert result.score == 0.9


# --------------------------------------------------------------------------- #
# Registry confirmation — all four evals are registered with right metadata
# --------------------------------------------------------------------------- #


def test_all_four_evals_register_with_correct_metadata() -> None:
    # Re-import demo.evals to repopulate the global registry, which other
    # test modules may have cleared via their autouse fixtures.
    import importlib

    from agent_eval_harness.engine.decorator import clear_registry, get_registry

    clear_registry()
    importlib.reload(evals_mod)

    reg = get_registry()
    for name in (
        "tool_call_succeeded",
        "answer_addresses_question",
        "calculator_correctness",
        "cost_per_run_under_threshold",
    ):
        assert name in reg, f"{name} not registered"
        entry = reg[name]
        assert entry.definition.trigger == "on_trace"
        assert entry.definition.version == "1.0"
