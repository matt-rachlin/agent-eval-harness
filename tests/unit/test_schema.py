from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from agent_eval_harness.schema import (
    AgentRun,
    EvalDefinition,
    EvalResult,
    RegressionAlert,
    Span,
    Trace,
)


def _make_span(**overrides: object) -> Span:
    base: dict[str, object] = {
        "span_id": "a" * 16,
        "trace_id": "b" * 32,
        "name": "tool.call",
        "start_time_unix_nano": 1_700_000_000_000_000_000,
        "end_time_unix_nano": 1_700_000_001_000_000_000,
    }
    base.update(overrides)
    return Span(**base)  # type: ignore[arg-type]


def test_span_minimal_constructs() -> None:
    s = _make_span()
    assert s.span_id == "a" * 16
    assert s.status_code == "UNSET"
    assert s.attributes == {}
    assert s.agent_name is None


def test_span_lifts_attributes() -> None:
    s = _make_span(
        attributes={
            "agent.name": "research-agent",
            "agent.run_id": "run-42",
            "agent.tool_name": "web_search",
            "gen_ai.request.model": "claude-sonnet-4-6",
            "gen_ai.cost.usd": 0.0123,
            "gen_ai.usage.input_tokens": 200,
            "gen_ai.usage.output_tokens": 80,
        },
    )
    assert s.agent_name == "research-agent"
    assert s.agent_run_id == "run-42"
    assert s.tool_name == "web_search"
    assert s.model == "claude-sonnet-4-6"
    assert s.cost_usd == pytest.approx(0.0123)
    assert s.tokens_input == 200
    assert s.tokens_output == 80


def test_span_explicit_field_wins_over_attributes() -> None:
    s = _make_span(
        agent_name="explicit",
        attributes={"agent.name": "in-attrs"},
    )
    assert s.agent_name == "explicit"


def test_span_serialization_roundtrip() -> None:
    s = _make_span(attributes={"agent.name": "x", "gen_ai.usage.input_tokens": 5})
    dumped = s.model_dump()
    restored = Span.model_validate(dumped)
    assert restored == s
    assert restored.agent_name == "x"
    assert restored.tokens_input == 5


def test_trace_constructs() -> None:
    s = _make_span()
    t = Trace(
        trace_id=s.trace_id,
        spans=[s],
        started_at=datetime(2026, 1, 1, tzinfo=UTC),
        ended_at=datetime(2026, 1, 1, 0, 0, 1, tzinfo=UTC),
        duration_ms=1000.0,
        span_count=1,
    )
    assert t.span_count == 1
    assert t.root_span_id is None


def test_agent_run_constructs() -> None:
    run = AgentRun(
        run_id="run-1",
        agent_name="demo",
        started_at=datetime(2026, 1, 1, tzinfo=UTC),
        trace_ids=["t1", "t2"],
        metadata={"k": "v"},
    )
    assert run.trace_ids == ["t1", "t2"]
    assert run.ended_at is None


def test_eval_result_constructs() -> None:
    r = EvalResult(
        id=uuid4(),
        eval_name="tool_call_succeeded",
        eval_version="1.0",
        trace_id="t1",
        score=1.0,
        passed=True,
        evaluated_at=datetime(2026, 1, 1, tzinfo=UTC),
        execution_ms=12.5,
    )
    assert r.passed is True
    assert r.span_id is None


def test_eval_definition_constructs() -> None:
    d = EvalDefinition(
        name="latency_under_5s",
        version="1.0",
        description="trace duration < 5s",
        trigger="on_trace",
        threshold=1.0,
        module_path="builtin.latency",
    )
    assert d.trigger == "on_trace"
    assert d.llm_judge is False


def test_regression_alert_constructs() -> None:
    a = RegressionAlert(
        eval_name="x",
        baseline_window=(
            datetime(2026, 1, 1, tzinfo=UTC),
            datetime(2026, 1, 8, tzinfo=UTC),
        ),
        current_window=(
            datetime(2026, 1, 8, tzinfo=UTC),
            datetime(2026, 1, 15, tzinfo=UTC),
        ),
        baseline_mean=0.95,
        current_mean=0.80,
        delta_pct=-15.0,
        p_value=0.001,
        n_baseline=100,
        n_current=120,
        is_significant=True,
    )
    assert a.is_significant
