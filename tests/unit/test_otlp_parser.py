from __future__ import annotations

import base64

import pytest

from agent_eval_harness.collector.otlp_parser import parse_otlp_json


def _hex(n: int, length: int) -> str:
    return f"{n:0{length}x}"


def _sample_payload() -> dict[str, object]:
    return {
        "resourceSpans": [
            {
                "scopeSpans": [
                    {
                        "spans": [
                            {
                                "traceId": _hex(1, 32),
                                "spanId": _hex(2, 16),
                                "name": "agent.step",
                                "startTimeUnixNano": "1700000000000000000",
                                "endTimeUnixNano": "1700000001000000000",
                                "status": {"code": 1, "message": ""},
                                "attributes": [
                                    {"key": "agent.name", "value": {"stringValue": "demo"}},
                                    {"key": "agent.run_id", "value": {"stringValue": "r-1"}},
                                    {
                                        "key": "gen_ai.request.model",
                                        "value": {"stringValue": "claude-sonnet-4-6"},
                                    },
                                    {
                                        "key": "gen_ai.cost.usd",
                                        "value": {"doubleValue": 0.01},
                                    },
                                    {
                                        "key": "gen_ai.usage.input_tokens",
                                        "value": {"intValue": "150"},
                                    },
                                    {
                                        "key": "gen_ai.usage.output_tokens",
                                        "value": {"intValue": 50},
                                    },
                                ],
                            },
                            {
                                "traceId": _hex(1, 32),
                                "spanId": _hex(3, 16),
                                "parentSpanId": _hex(2, 16),
                                "name": "tool.call",
                                "startTimeUnixNano": 1_700_000_000_500_000_000,
                                "endTimeUnixNano": 1_700_000_001_000_000_000,
                                "status": {"code": 2, "message": "boom"},
                                "attributes": [
                                    {
                                        "key": "agent.tool_name",
                                        "value": {"stringValue": "web_search"},
                                    },
                                ],
                            },
                        ]
                    }
                ]
            }
        ]
    }


def test_parse_basic_payload() -> None:
    spans = parse_otlp_json(_sample_payload())
    assert len(spans) == 2
    root, child = spans
    assert root.trace_id == _hex(1, 32)
    assert root.span_id == _hex(2, 16)
    assert root.name == "agent.step"
    assert root.status_code == "OK"
    assert root.agent_name == "demo"
    assert root.agent_run_id == "r-1"
    assert root.model == "claude-sonnet-4-6"
    assert root.cost_usd == pytest.approx(0.01)
    assert root.tokens_input == 150
    assert root.tokens_output == 50
    assert child.parent_span_id == _hex(2, 16)
    assert child.status_code == "ERROR"
    assert child.status_message == "boom"
    assert child.tool_name == "web_search"


def test_base64_ids_are_decoded() -> None:
    # 16-byte trace id, 8-byte span id encoded base64.
    trace_bytes = bytes(range(16))
    span_bytes = bytes(range(8))
    payload = {
        "resourceSpans": [
            {
                "scopeSpans": [
                    {
                        "spans": [
                            {
                                "traceId": base64.b64encode(trace_bytes).decode(),
                                "spanId": base64.b64encode(span_bytes).decode(),
                                "name": "x",
                                "startTimeUnixNano": 1,
                                "endTimeUnixNano": 2,
                            }
                        ]
                    }
                ]
            }
        ]
    }
    spans = parse_otlp_json(payload)
    assert spans[0].trace_id == trace_bytes.hex()
    assert spans[0].span_id == span_bytes.hex()


def test_missing_resource_spans_raises() -> None:
    with pytest.raises(ValueError, match="resourceSpans"):
        parse_otlp_json({})


def test_non_dict_payload_raises() -> None:
    with pytest.raises(ValueError, match="must be a JSON object"):
        parse_otlp_json([])  # type: ignore[arg-type]


def test_missing_required_span_field_raises() -> None:
    payload = {
        "resourceSpans": [
            {
                "scopeSpans": [
                    {
                        "spans": [
                            {
                                "traceId": _hex(1, 32),
                                "spanId": _hex(2, 16),
                                "name": "x",
                                # missing times
                            }
                        ]
                    }
                ]
            }
        ]
    }
    with pytest.raises(ValueError, match="startTimeUnixNano"):
        parse_otlp_json(payload)


def test_empty_scope_spans_yields_no_spans() -> None:
    payload = {"resourceSpans": [{"scopeSpans": []}]}
    assert parse_otlp_json(payload) == []


def test_attribute_array_and_kvlist_roundtrip() -> None:
    payload = {
        "resourceSpans": [
            {
                "scopeSpans": [
                    {
                        "spans": [
                            {
                                "traceId": _hex(7, 32),
                                "spanId": _hex(8, 16),
                                "name": "x",
                                "startTimeUnixNano": 1,
                                "endTimeUnixNano": 2,
                                "attributes": [
                                    {
                                        "key": "tags",
                                        "value": {
                                            "arrayValue": {
                                                "values": [
                                                    {"stringValue": "a"},
                                                    {"stringValue": "b"},
                                                ]
                                            }
                                        },
                                    },
                                    {
                                        "key": "nested",
                                        "value": {
                                            "kvlistValue": {
                                                "values": [
                                                    {
                                                        "key": "k",
                                                        "value": {"intValue": "9"},
                                                    }
                                                ]
                                            }
                                        },
                                    },
                                    {
                                        "key": "flag",
                                        "value": {"boolValue": True},
                                    },
                                ],
                            }
                        ]
                    }
                ]
            }
        ]
    }
    spans = parse_otlp_json(payload)
    attrs = spans[0].attributes
    assert attrs["tags"] == ["a", "b"]
    assert attrs["nested"] == {"k": 9}
    assert attrs["flag"] is True
