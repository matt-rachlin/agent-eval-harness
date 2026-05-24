"""Hypothesis property tests for the OTLP JSON parser.

We generate random-but-valid OTLP ExportTraceServiceRequest payloads, feed them
through ``parse_otlp_json``, and assert structural invariants are preserved.
"""

from __future__ import annotations

from typing import Any

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from agent_eval_harness.collector.otlp_parser import parse_otlp_json
from agent_eval_harness.schema import Span

# --------------------------------------------------------------------------- #
# Strategies
# --------------------------------------------------------------------------- #

_HEX = "0123456789abcdef"

# Attribute keys: ascii, no nulls, modest length.
_attr_keys = st.text(
    alphabet=st.characters(min_codepoint=33, max_codepoint=126, blacklist_characters="\x00"),
    min_size=1,
    max_size=24,
)

# Attribute scalar values: cover all OTLP scalar branches.
_string_val = st.text(max_size=32).map(lambda s: {"stringValue": s})
_int_val = st.integers(min_value=-(2**31), max_value=2**31 - 1).map(lambda n: {"intValue": str(n)})
_double_val = st.floats(min_value=-1e6, max_value=1e6, allow_nan=False, allow_infinity=False).map(
    lambda f: {"doubleValue": f}
)
_bool_val = st.booleans().map(lambda b: {"boolValue": b})

_scalar_val = st.one_of(_string_val, _int_val, _double_val, _bool_val)


def _kv(key: str, value: dict[str, Any]) -> dict[str, Any]:
    return {"key": key, "value": value}


_attributes = st.lists(
    st.builds(_kv, _attr_keys, _scalar_val),
    max_size=8,
    unique_by=lambda kv: kv["key"],
)


def _hex_id(n: int) -> st.SearchStrategy[str]:
    return st.text(alphabet=_HEX, min_size=n, max_size=n)


_status = st.one_of(
    st.just({"code": 0}),
    st.just({"code": 1}),
    st.builds(lambda msg: {"code": 2, "message": msg}, st.text(max_size=24)),
)


@st.composite
def _otlp_payload(draw: st.DrawFn) -> dict[str, Any]:
    """Build a small OTLP request where every (trace_id, span_id) pair is unique.

    Uniqueness matters: the parser's structural output is keyed by span_id,
    and the roundtrip invariants below match generator-side spans to parsed
    spans by ``(trace_id, span_id)``.
    """
    n_spans = draw(st.integers(min_value=1, max_value=6))
    n_resource = draw(st.integers(min_value=1, max_value=2))
    n_scopes = draw(st.integers(min_value=1, max_value=2))

    # Generate enough unique span IDs and trace IDs.
    span_ids = draw(st.lists(_hex_id(16), min_size=n_spans, max_size=n_spans, unique=True))
    trace_ids = draw(
        st.lists(
            _hex_id(32),
            min_size=1,
            max_size=max(1, n_spans),
            unique=True,
        )
    )

    spans: list[dict[str, Any]] = []
    for i in range(n_spans):
        start = draw(st.integers(min_value=0, max_value=2**62))
        duration = draw(st.integers(min_value=1, max_value=10**12))
        spans.append(
            {
                "traceId": trace_ids[i % len(trace_ids)],
                "spanId": span_ids[i],
                "parentSpanId": draw(st.one_of(st.just(""), _hex_id(16))),
                "name": draw(st.text(min_size=1, max_size=24).filter(lambda s: s.strip() != "")),
                "startTimeUnixNano": str(start),
                "endTimeUnixNano": str(start + duration),
                "status": draw(_status),
                "attributes": draw(_attributes),
            }
        )

    # Distribute spans across resource/scope buckets — order doesn't matter
    # to the parser, only the flat sequence does.
    resource_spans: list[dict[str, Any]] = []
    bucket_count = n_resource * n_scopes
    buckets: list[list[dict[str, Any]]] = [[] for _ in range(bucket_count)]
    for i, sp in enumerate(spans):
        buckets[i % bucket_count].append(sp)

    b = 0
    for _ in range(n_resource):
        scope_spans: list[dict[str, Any]] = []
        for _ in range(n_scopes):
            scope_spans.append(
                {
                    "scope": {"name": "test", "version": "0.0.1"},
                    "spans": buckets[b],
                }
            )
            b += 1
        resource_spans.append(
            {
                "resource": {
                    "attributes": [{"key": "service.name", "value": {"stringValue": "test"}}]
                },
                "scopeSpans": scope_spans,
            }
        )
    return {"resourceSpans": resource_spans}


# --------------------------------------------------------------------------- #
# Tests
# --------------------------------------------------------------------------- #


@settings(
    max_examples=75,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
)
@given(_otlp_payload())
def test_parse_otlp_returns_only_spans(payload: dict[str, Any]) -> None:
    spans = parse_otlp_json(payload)
    assert isinstance(spans, list)
    assert all(isinstance(s, Span) for s in spans)
    # Span count equals the sum across all scope groups.
    expected = sum(
        len(ss.get("spans") or [])
        for rs in payload["resourceSpans"]
        for ss in rs.get("scopeSpans") or []
    )
    assert len(spans) == expected


@settings(
    max_examples=75,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
)
@given(_otlp_payload())
def test_ids_normalize_to_lowercase_hex(payload: dict[str, Any]) -> None:
    for span in parse_otlp_json(payload):
        assert len(span.trace_id) == 32
        assert len(span.span_id) == 16
        assert span.trace_id == span.trace_id.lower()
        assert span.span_id == span.span_id.lower()
        assert all(c in _HEX for c in span.trace_id)
        assert all(c in _HEX for c in span.span_id)
        if span.parent_span_id is not None:
            assert len(span.parent_span_id) == 16
            assert all(c in _HEX for c in span.parent_span_id)


@settings(
    max_examples=75,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
)
@given(_otlp_payload())
def test_attributes_keys_preserved(payload: dict[str, Any]) -> None:
    # Build the expected (trace_id, span_id) -> set(keys) map from the payload.
    expected: dict[tuple[str, str], set[str]] = {}
    for rs in payload["resourceSpans"]:
        for ss in rs.get("scopeSpans") or []:
            for raw in ss.get("spans") or []:
                key = (raw["traceId"].lower(), raw["spanId"].lower())
                expected[key] = {kv["key"] for kv in raw.get("attributes") or []}

    for span in parse_otlp_json(payload):
        keys_in = expected[(span.trace_id, span.span_id)]
        assert set(span.attributes.keys()) == keys_in


@settings(
    max_examples=75,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
)
@given(_otlp_payload())
def test_status_code_preserved(payload: dict[str, Any]) -> None:
    code_map = {0: "UNSET", 1: "OK", 2: "ERROR"}
    expected: dict[tuple[str, str], str] = {}
    for rs in payload["resourceSpans"]:
        for ss in rs.get("scopeSpans") or []:
            for raw in ss.get("spans") or []:
                key = (raw["traceId"].lower(), raw["spanId"].lower())
                code = raw.get("status", {}).get("code", 0)
                expected[key] = code_map[code]

    for span in parse_otlp_json(payload):
        assert span.status_code == expected[(span.trace_id, span.span_id)]


@settings(
    max_examples=75,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
)
@given(_otlp_payload())
def test_timestamps_monotonic(payload: dict[str, Any]) -> None:
    for span in parse_otlp_json(payload):
        assert span.end_time_unix_nano >= span.start_time_unix_nano
