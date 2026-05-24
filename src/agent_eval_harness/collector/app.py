from __future__ import annotations

import logging
from collections import defaultdict
from datetime import UTC, datetime
from typing import Any

from fastapi import FastAPI, HTTPException, Request, Response

from agent_eval_harness.schema import Span, Trace
from agent_eval_harness.storage.base import TraceStore

from .otlp_parser import parse_otlp_json

logger = logging.getLogger(__name__)


def create_app(store: TraceStore) -> FastAPI:
    """Construct the collector FastAPI app bound to a TraceStore."""
    app = FastAPI(title="agent-eval-harness collector", version="0.1.0")

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz")
    async def readyz() -> dict[str, str]:
        try:
            # A no-op list call is sufficient to confirm the store is reachable.
            await store.list_traces(limit=1)
        except Exception as e:
            logger.exception("readyz storage check failed")
            raise HTTPException(status_code=503, detail=f"storage unreachable: {e}") from e
        return {"status": "ok"}

    @app.post("/v1/traces")
    async def ingest_traces(request: Request) -> Response:
        try:
            payload: Any = await request.json()
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"invalid JSON: {e}") from e

        try:
            spans = parse_otlp_json(payload)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e

        if not spans:
            return Response(status_code=200)

        try:
            await store.insert_spans(spans)
            for trace in _summarize_traces(spans):
                await store.upsert_trace(trace)
        except Exception as e:
            logger.exception("storage error during trace ingest")
            raise HTTPException(status_code=500, detail=f"storage error: {e}") from e

        return Response(status_code=200)

    return app


def _summarize_traces(spans: list[Span]) -> list[Trace]:
    """Group spans by trace_id and produce a Trace summary for each group."""
    by_trace: dict[str, list[Span]] = defaultdict(list)
    for s in spans:
        by_trace[s.trace_id].append(s)

    traces: list[Trace] = []
    for trace_id, group in by_trace.items():
        root = _pick_root(group)
        started_ns = min(s.start_time_unix_nano for s in group)
        ended_ns = max(s.end_time_unix_nano for s in group)
        traces.append(
            Trace(
                trace_id=trace_id,
                spans=group,
                root_span_id=root.span_id if root else None,
                agent_name=(root.agent_name if root else None)
                or next((s.agent_name for s in group if s.agent_name), None),
                agent_run_id=(root.agent_run_id if root else None)
                or next((s.agent_run_id for s in group if s.agent_run_id), None),
                started_at=_ns_to_dt(started_ns),
                ended_at=_ns_to_dt(ended_ns),
                duration_ms=(ended_ns - started_ns) / 1_000_000,
                span_count=len(group),
            )
        )
    return traces


def _pick_root(spans: list[Span]) -> Span | None:
    own_ids = {s.span_id for s in spans}
    for s in spans:
        if s.parent_span_id is None or s.parent_span_id not in own_ids:
            return s
    return spans[0] if spans else None


def _ns_to_dt(ns: int) -> datetime:
    return datetime.fromtimestamp(ns / 1_000_000_000, tz=UTC)
