from __future__ import annotations

import base64
from typing import Any, Literal

from agent_eval_harness.schema import Span

# OTLP status codes:
#   0 = UNSET, 1 = OK, 2 = ERROR
_STATUS_CODE_MAP: dict[int | str, Literal["OK", "ERROR", "UNSET"]] = {
    0: "UNSET",
    1: "OK",
    2: "ERROR",
    "STATUS_CODE_UNSET": "UNSET",
    "STATUS_CODE_OK": "OK",
    "STATUS_CODE_ERROR": "ERROR",
}


def parse_otlp_json(payload: dict[str, Any]) -> list[Span]:
    """Parse an OTLP ExportTraceServiceRequest JSON document into Span objects.

    Raises ValueError on malformed input.
    """
    if not isinstance(payload, dict):
        raise ValueError("OTLP payload must be a JSON object")

    if "resourceSpans" in payload:
        resource_spans = payload["resourceSpans"]
    elif "resource_spans" in payload:
        resource_spans = payload["resource_spans"]
    else:
        raise ValueError("missing 'resourceSpans' key")
    if not isinstance(resource_spans, list):
        raise ValueError("'resourceSpans' must be a list")

    spans: list[Span] = []
    for rs in resource_spans:
        if not isinstance(rs, dict):
            raise ValueError("each resourceSpans entry must be an object")
        scope_spans = rs.get("scopeSpans") or rs.get("scope_spans") or []
        if not isinstance(scope_spans, list):
            raise ValueError("'scopeSpans' must be a list")
        for ss in scope_spans:
            if not isinstance(ss, dict):
                raise ValueError("each scopeSpans entry must be an object")
            raw_spans = ss.get("spans") or []
            if not isinstance(raw_spans, list):
                raise ValueError("'spans' must be a list")
            for raw in raw_spans:
                spans.append(_parse_span(raw))
    return spans


def _parse_span(raw: Any) -> Span:
    if not isinstance(raw, dict):
        raise ValueError("each span must be an object")
    try:
        span_id_hex = _id_to_hex(raw.get("spanId") or raw.get("span_id"), expected_len=16)
        trace_id_hex = _id_to_hex(raw.get("traceId") or raw.get("trace_id"), expected_len=32)
    except ValueError as e:
        raise ValueError(f"invalid span/trace id: {e}") from e

    parent_raw = raw.get("parentSpanId") or raw.get("parent_span_id")
    parent_hex = _id_to_hex(parent_raw, expected_len=16) if parent_raw else None

    name = raw.get("name")
    if not isinstance(name, str) or not name:
        raise ValueError("span 'name' must be a non-empty string")

    start = _coerce_nano(raw.get("startTimeUnixNano") or raw.get("start_time_unix_nano"))
    end = _coerce_nano(raw.get("endTimeUnixNano") or raw.get("end_time_unix_nano"))
    if start is None or end is None:
        raise ValueError("span requires startTimeUnixNano and endTimeUnixNano")

    status = raw.get("status") or {}
    status_code: Literal["OK", "ERROR", "UNSET"] = "UNSET"
    status_message: str | None = None
    if isinstance(status, dict):
        code = status.get("code")
        mapped = _STATUS_CODE_MAP.get(code) if code is not None else None
        if mapped is not None:
            status_code = mapped
        msg = status.get("message")
        if isinstance(msg, str) and msg:
            status_message = msg

    attributes = _kv_list_to_dict(raw.get("attributes") or [])

    return Span(
        span_id=span_id_hex,
        trace_id=trace_id_hex,
        parent_span_id=parent_hex,
        name=name,
        start_time_unix_nano=start,
        end_time_unix_nano=end,
        status_code=status_code,
        status_message=status_message,
        attributes=attributes,
    )


def _coerce_nano(v: Any) -> int | None:
    if v is None:
        return None
    if isinstance(v, bool):
        raise ValueError("nano timestamp must not be a bool")
    if isinstance(v, int):
        return v
    if isinstance(v, str):
        try:
            return int(v)
        except ValueError as e:
            raise ValueError(f"cannot parse nano timestamp {v!r}") from e
    raise ValueError(f"unsupported nano timestamp type {type(v).__name__}")


def _id_to_hex(v: Any, *, expected_len: int) -> str:
    """Normalize an OTLP id to lowercase hex. Accepts hex string or base64."""
    if v is None:
        raise ValueError("id is None")
    if isinstance(v, bytes):
        return v.hex().rjust(expected_len, "0")[-expected_len:]
    if not isinstance(v, str):
        raise ValueError(f"id must be string or bytes, got {type(v).__name__}")
    s = v.strip()
    # First try interpreting as hex.
    if len(s) == expected_len and all(c in "0123456789abcdefABCDEF" for c in s):
        return s.lower()
    # Fall back to base64 (proto JSON default).
    try:
        decoded = base64.b64decode(s, validate=True)
    except Exception as e:
        raise ValueError(f"id {s!r} is neither {expected_len}-char hex nor base64") from e
    return decoded.hex().rjust(expected_len, "0")[-expected_len:]


def _kv_list_to_dict(kv_list: Any) -> dict[str, Any]:
    """Convert OTLP attribute list ([{key, value: {stringValue|intValue|...}}]) to a dict."""
    if not isinstance(kv_list, list):
        raise ValueError("attributes must be a list")
    out: dict[str, Any] = {}
    for kv in kv_list:
        if not isinstance(kv, dict):
            continue
        key = kv.get("key")
        if not isinstance(key, str):
            continue
        out[key] = _any_value_to_python(kv.get("value"))
    return out


def _any_value_to_python(value: Any) -> Any:
    if value is None:
        return None
    if not isinstance(value, dict):
        return value
    if "stringValue" in value:
        return value["stringValue"]
    if "string_value" in value:
        return value["string_value"]
    if "intValue" in value:
        v = value["intValue"]
        return int(v) if isinstance(v, str) else v
    if "int_value" in value:
        v = value["int_value"]
        return int(v) if isinstance(v, str) else v
    if "doubleValue" in value:
        return float(value["doubleValue"])
    if "double_value" in value:
        return float(value["double_value"])
    if "boolValue" in value:
        return bool(value["boolValue"])
    if "bool_value" in value:
        return bool(value["bool_value"])
    if "arrayValue" in value or "array_value" in value:
        arr = value.get("arrayValue") or value.get("array_value") or {}
        return [_any_value_to_python(v) for v in arr.get("values") or []]
    if "kvlistValue" in value or "kvlist_value" in value:
        kvl = value.get("kvlistValue") or value.get("kvlist_value") or {}
        return _kv_list_to_dict(kvl.get("values") or [])
    if "bytesValue" in value:
        return value["bytesValue"]
    return None
