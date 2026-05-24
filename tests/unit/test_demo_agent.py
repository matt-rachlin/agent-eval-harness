"""Unit tests for demo.agent — confirm deterministic trace structure."""

from __future__ import annotations

import sys
from pathlib import Path

# Make the repo-root ``demo/`` package importable.
_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from demo import agent as agent_mod  # noqa: E402
from demo import tools  # noqa: E402
from demo.scenarios import SCENARIOS  # noqa: E402


def test_run_agent_produces_three_spans_for_calculator() -> None:
    result = agent_mod.run_agent("what is 2 + 2")
    names = [s.name for s in result.spans]
    assert names == ["agent.run", "agent.plan", "tool.call"]
    assert result.tool == "calculator"
    assert "4" in result.output


def test_run_agent_root_span_has_user_input_and_output() -> None:
    q = "what is 12 times 11"
    result = agent_mod.run_agent(q)
    root = next(s for s in result.spans if s.parent_span_id is None)
    assert root.name == "agent.run"
    assert root.attributes["user.input"] == q
    assert root.attributes["agent.output"]
    assert root.attributes["agent.name"] == agent_mod.AGENT_NAME


def test_run_agent_tool_span_records_input_and_output() -> None:
    result = agent_mod.run_agent("calculate 144 / 12")
    tool_span = next(s for s in result.spans if s.name == "tool.call")
    assert tool_span.attributes["agent.tool_name"] == "calculator"
    assert tool_span.attributes["tool.input"] == "144 / 12"
    assert tool_span.attributes["tool.output"] == "12.0"
    assert tool_span.status_code == "OK"


def test_fake_llm_picks_search_tool_for_search_keywords() -> None:
    assert agent_mod.FakeLLM.pick_tool("search for cats") == "web_search"
    assert agent_mod.FakeLLM.pick_tool("look up rust") == "web_search"


def test_fake_llm_picks_summarize_tool_for_summarize_keywords() -> None:
    assert agent_mod.FakeLLM.pick_tool("summarize this article") == "summarize"


def test_fake_llm_extracts_calc_expression_with_modulo() -> None:
    expr = agent_mod.FakeLLM.extract_calc_expression("what is 10 % 3 plus 2")
    assert expr == "10 % 3 + 2"
    assert tools.calculator(expr) == 3.0  # v1 default


def test_otlp_payload_has_correct_structure() -> None:
    result = agent_mod.run_agent("what is 2 + 2")
    payload = agent_mod.build_otlp_payload(result.trace_id, result.spans)
    assert "resourceSpans" in payload
    rs = payload["resourceSpans"][0]
    spans = rs["scopeSpans"][0]["spans"]
    assert len(spans) == 3
    for s in spans:
        assert s["traceId"] == result.trace_id
        assert len(s["spanId"]) == 16  # hex
        assert "startTimeUnixNano" in s
        assert "endTimeUnixNano" in s


def test_run_agent_deterministic_for_same_question() -> None:
    """Tool selection and answer text are stable across runs (only IDs/timing change)."""
    r1 = agent_mod.run_agent("compute 17 % 5")
    r2 = agent_mod.run_agent("compute 17 % 5")
    assert r1.tool == r2.tool
    assert r1.output == r2.output


def test_all_scenarios_are_runnable() -> None:
    for scenario in SCENARIOS:
        result = agent_mod.run_agent(scenario.question)
        assert result.spans
        assert any(s.name == "tool.call" for s in result.spans)
        assert result.tool == scenario.tool
