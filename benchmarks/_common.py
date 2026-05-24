"""Shared helpers for the benchmark scripts."""

from __future__ import annotations

import os
import secrets
import time
from typing import Any

# Use a single process-wide nanosecond clock so synthetic spans are monotonic
# and don't collide across batches.
_START_NS = time.time_ns()
_COUNTER = 0


def next_ns() -> int:
    """Monotonically increasing nanosecond timestamp."""
    global _COUNTER  # noqa: PLW0603 -- intentional module-level counter
    _COUNTER += 1
    return _START_NS + _COUNTER * 1_000


def random_hex(n_chars: int) -> str:
    return secrets.token_hex(n_chars // 2)


def make_otlp_payload(
    *,
    n_spans_per_req: int,
    agent_name: str = "bench-agent",
    attribute_padding_bytes: int = 0,
) -> dict[str, Any]:
    """Build a single OTLP ExportTraceServiceRequest JSON payload."""
    trace_id = random_hex(32)
    spans = []
    root_id = random_hex(16)
    for i in range(n_spans_per_req):
        span_id = root_id if i == 0 else random_hex(16)
        parent = None if i == 0 else root_id
        start = next_ns()
        end = start + 1_000_000  # 1 ms
        attrs: list[dict[str, Any]] = [
            {"key": "agent.name", "value": {"stringValue": agent_name}},
            {"key": "agent.run_id", "value": {"stringValue": "bench-run-1"}},
        ]
        if attribute_padding_bytes > 0:
            attrs.append(
                {
                    "key": "bench.padding",
                    "value": {"stringValue": "x" * attribute_padding_bytes},
                }
            )
        spans.append(
            {
                "traceId": trace_id,
                "spanId": span_id,
                "parentSpanId": parent,
                "name": "tool.call" if i > 0 else "agent.run",
                "startTimeUnixNano": str(start),
                "endTimeUnixNano": str(end),
                "status": {"code": 1},
                "attributes": attrs,
            }
        )
    return {
        "resourceSpans": [
            {
                "resource": {"attributes": []},
                "scopeSpans": [
                    {
                        "scope": {"name": "benchmark"},
                        "spans": spans,
                    }
                ],
            }
        ]
    }


def percentile(values: list[float], q: float) -> float:
    """Linear-interpolated percentile. q in [0, 100]."""
    if not values:
        return 0.0
    s = sorted(values)
    k = (len(s) - 1) * (q / 100.0)
    f = int(k)
    c = min(f + 1, len(s) - 1)
    if f == c:
        return s[f]
    return s[f] + (s[c] - s[f]) * (k - f)


def hardware_label() -> str:
    """Best-effort short string describing the bench host."""
    cpu = "unknown cpu"
    try:
        with open("/proc/cpuinfo") as f:
            for line in f:
                if line.startswith("model name"):
                    cpu = line.split(":", 1)[1].strip()
                    break
    except OSError:
        pass
    mem = ""
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemTotal:"):
                    kb = int(line.split()[1])
                    mem = f", {kb // 1024 // 1024} GB RAM"
                    break
    except OSError:
        pass
    host = os.uname().nodename
    return f"{cpu}{mem} ({host})"
