"""Deterministic sample agent for the AEH demo.

The agent answers a user question by picking a single tool via keyword match,
calling it, and producing an answer string. It emits OTLP/JSON spans directly
to the collector (no opentelemetry-sdk dependency, by design — keeps the demo
self-contained and reliable).

Spans emitted per run:
  - ``agent.run``  (root)
  - ``agent.plan``
  - ``tool.call``  (one per tool invocation; the demo agent always calls one)
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import sys
import time
from dataclasses import dataclass, field
from typing import Any

import httpx

from demo import scenarios, tools

DEFAULT_COLLECTOR_URL = os.environ.get("DEMO_COLLECTOR_URL", "http://localhost:4318/v1/traces")
AGENT_NAME = "demo-agent"


# --------------------------------------------------------------------------- #
# Fake LLM — deterministic tool selection by keyword
# --------------------------------------------------------------------------- #


class FakeLLM:
    """Deterministic 'LLM' that picks a tool from a question."""

    CALC_HINTS = (
        "calculate",
        "compute",
        "what is",
        "plus",
        "times",
        "minus",
        "%",
        "+",
        "-",
        "*",
        "/",
    )
    SEARCH_HINTS = ("search", "look up", "find", "who is", "where is")
    SUMMARIZE_HINTS = ("summarize", "summary of", "tl;dr")

    @classmethod
    def pick_tool(cls, question: str) -> str:
        q = question.lower()
        if any(h in q for h in cls.SUMMARIZE_HINTS):
            return "summarize"
        if any(h in q for h in cls.SEARCH_HINTS):
            return "web_search"
        if any(h in q for h in cls.CALC_HINTS):
            return "calculator"
        return "web_search"

    @classmethod
    def extract_calc_expression(cls, question: str) -> str:
        """Pull a math expression out of a question like 'what is 10 % 3 plus 2'."""
        replacements = {
            " plus ": " + ",
            " minus ": " - ",
            " times ": " * ",
            " divided by ": " / ",
        }
        s = " " + question.lower() + " "
        for k, v in replacements.items():
            s = s.replace(k, v)
        # Keep digits, ops, parens, dots, percent, whitespace.
        keep = set("0123456789+-*/().% ")
        cleaned = "".join(c for c in s if c in keep).strip()
        # Collapse multiple spaces.
        return " ".join(cleaned.split()) or "0"

    @classmethod
    def reason(cls, question: str, tool: str) -> str:
        return f"User asked: {question!r}. Picking tool {tool!r} based on keyword match."


# --------------------------------------------------------------------------- #
# Trace context
# --------------------------------------------------------------------------- #


def _new_trace_id() -> str:
    return secrets.token_hex(16)


def _new_span_id() -> str:
    return secrets.token_hex(8)


def _now_ns() -> int:
    return time.time_ns()


@dataclass
class SpanRecord:
    name: str
    span_id: str
    parent_span_id: str | None
    start_unix_nano: int
    end_unix_nano: int
    status_code: str  # "OK" | "ERROR" | "UNSET"
    attributes: dict[str, Any] = field(default_factory=dict)


def _attrs_to_otlp(attrs: dict[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for k, v in attrs.items():
        if isinstance(v, bool):
            out.append({"key": k, "value": {"boolValue": v}})
        elif isinstance(v, int):
            out.append({"key": k, "value": {"intValue": str(v)}})
        elif isinstance(v, float):
            out.append({"key": k, "value": {"doubleValue": v}})
        elif isinstance(v, list):
            out.append(
                {
                    "key": k,
                    "value": {
                        "arrayValue": {
                            "values": [{"stringValue": str(item)} for item in v],
                        }
                    },
                }
            )
        else:
            out.append({"key": k, "value": {"stringValue": str(v)}})
    return out


def build_otlp_payload(trace_id: str, spans: list[SpanRecord]) -> dict[str, Any]:
    return {
        "resourceSpans": [
            {
                "resource": {"attributes": _attrs_to_otlp({"service.name": AGENT_NAME})},
                "scopeSpans": [
                    {
                        "scope": {"name": "demo-agent", "version": "0.1.0"},
                        "spans": [
                            {
                                "traceId": trace_id,
                                "spanId": s.span_id,
                                "parentSpanId": s.parent_span_id or "",
                                "name": s.name,
                                "startTimeUnixNano": str(s.start_unix_nano),
                                "endTimeUnixNano": str(s.end_unix_nano),
                                "status": {
                                    "code": {"OK": 1, "ERROR": 2, "UNSET": 0}[s.status_code]
                                },
                                "attributes": _attrs_to_otlp(s.attributes),
                            }
                            for s in spans
                        ],
                    }
                ],
            }
        ]
    }


# --------------------------------------------------------------------------- #
# Agent
# --------------------------------------------------------------------------- #


@dataclass
class AgentResult:
    trace_id: str
    output: str
    tool: str
    spans: list[SpanRecord]


def run_agent(
    question: str,
    *,
    run_id: str | None = None,
    jitter_ns: int = 1_000_000,  # 1ms baseline; real timings come from time.time_ns
) -> AgentResult:
    """Run the agent once. Returns the result; does NOT emit to collector."""
    trace_id = _new_trace_id()
    run_id = run_id or _new_span_id()
    spans: list[SpanRecord] = []

    # 1) Root: agent.run
    root_id = _new_span_id()
    root_start = _now_ns()

    # 2) Plan
    plan_id = _new_span_id()
    plan_start = _now_ns()
    tool_name = FakeLLM.pick_tool(question)
    thought = FakeLLM.reason(question, tool_name)
    plan_end = _now_ns() + jitter_ns
    spans.append(
        SpanRecord(
            name="agent.plan",
            span_id=plan_id,
            parent_span_id=root_id,
            start_unix_nano=plan_start,
            end_unix_nano=plan_end,
            status_code="OK",
            attributes={
                "agent.name": AGENT_NAME,
                "agent.run_id": run_id,
                "agent.thought": thought,
            },
        )
    )

    # 3) Tool call
    tool_span_id = _new_span_id()
    tool_start = _now_ns()
    tool_input: str
    tool_output: str
    status = "OK"
    if tool_name == "calculator":
        tool_input = FakeLLM.extract_calc_expression(question)
        try:
            value = tools.calculator(tool_input)
            tool_output = str(value)
            answer = f"The answer is {value}."
        except Exception as e:
            tool_output = f"error: {e}"
            answer = "I could not compute that."
            status = "ERROR"
    elif tool_name == "web_search":
        tool_input = question
        results = tools.web_search(question)
        tool_output = json.dumps(results)
        answer = f"I found {len(results)} relevant results."
    else:  # summarize
        tool_input = question
        tool_output = tools.summarize(question)
        answer = tool_output
    tool_end = _now_ns() + jitter_ns
    spans.append(
        SpanRecord(
            name="tool.call",
            span_id=tool_span_id,
            parent_span_id=root_id,
            start_unix_nano=tool_start,
            end_unix_nano=tool_end,
            status_code=status,
            attributes={
                "agent.name": AGENT_NAME,
                "agent.run_id": run_id,
                "agent.tool_name": tool_name,
                "tool.input": tool_input,
                "tool.output": tool_output,
                # Tiny synthetic cost so cost evals have data.
                "gen_ai.cost.usd": 0.0001,
            },
        )
    )

    # 4) Root close
    root_end = _now_ns() + jitter_ns
    spans.insert(
        0,
        SpanRecord(
            name="agent.run",
            span_id=root_id,
            parent_span_id=None,
            start_unix_nano=root_start,
            end_unix_nano=root_end,
            status_code="OK",
            attributes={
                "agent.name": AGENT_NAME,
                "agent.run_id": run_id,
                "user.input": question,
                "agent.output": answer,
                "gen_ai.cost.usd": 0.001,
            },
        ),
    )

    return AgentResult(trace_id=trace_id, output=answer, tool=tool_name, spans=spans)


def emit_to_collector(
    result: AgentResult,
    *,
    collector_url: str = DEFAULT_COLLECTOR_URL,
    client: httpx.Client | None = None,
) -> None:
    payload = build_otlp_payload(result.trace_id, result.spans)
    own_client = client is None
    c = client or httpx.Client(timeout=5.0)
    try:
        resp = c.post(collector_url, json=payload)
        resp.raise_for_status()
    finally:
        if own_client:
            c.close()


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m demo.agent",
        description="Run the demo agent against a local AEH collector.",
    )
    parser.add_argument("--question", "-q", default=None, help="User question.")
    parser.add_argument(
        "--collector-url",
        default=DEFAULT_COLLECTOR_URL,
        help="OTLP HTTP endpoint (default: %(default)s).",
    )
    parser.add_argument(
        "--no-emit",
        action="store_true",
        help="Run the agent locally and print the trace; do not POST to collector.",
    )
    parser.add_argument(
        "--all-scenarios",
        action="store_true",
        help="Run every pre-canned scenario once.",
    )
    args = parser.parse_args(argv)

    if args.all_scenarios:
        questions = [s.question for s in scenarios.SCENARIOS]
    elif args.question:
        questions = [args.question]
    else:
        questions = [scenarios.SCENARIOS[0].question]

    for q in questions:
        result = run_agent(q)
        print(f"Q: {q}")
        print(f"A: {result.output}")
        print(f"   tool={result.tool} trace_id={result.trace_id}")
        if not args.no_emit:
            try:
                emit_to_collector(result, collector_url=args.collector_url)
            except httpx.HTTPError as e:
                print(f"   WARN: could not emit to {args.collector_url}: {e}", file=sys.stderr)
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
