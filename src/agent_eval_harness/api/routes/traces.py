"""Trace-oriented routes: ingest, list, fetch, and per-trace evals."""

from __future__ import annotations

import logging
from collections import defaultdict
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status

from agent_eval_harness.api.dependencies import get_store
from agent_eval_harness.api.routes.common import PageEvalResults, PageTraces
from agent_eval_harness.collector.otlp_parser import parse_otlp_json
from agent_eval_harness.schema import EvalResult, Span, Trace
from agent_eval_harness.storage.base import TraceStore

logger = logging.getLogger(__name__)

router = APIRouter(tags=["traces"])

_StoreDep = Depends(get_store)
_AgentNameQ = Query(default=None)
_SinceQ = Query(default=None)
_UntilQ = Query(default=None)
_LimitQ = Query(default=100, ge=1, le=1000)
_OffsetQ = Query(default=0, ge=0)


@router.post(
    "/v1/traces",
    status_code=status.HTTP_200_OK,
    summary="Ingest OTLP traces",
    description=(
        "OTLP/HTTP receiver. Accepts an ExportTraceServiceRequest payload as JSON "
        "and persists the contained spans plus derived trace summaries."
    ),
)
async def ingest_traces(request: Request, store: TraceStore = _StoreDep) -> Response:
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


@router.get(
    "/v1/traces",
    response_model=PageTraces,
    summary="List traces",
    description="Paginated list of traces with optional agent_name and time filters.",
)
async def list_traces(
    agent_name: str | None = _AgentNameQ,
    since: datetime | None = _SinceQ,
    until: datetime | None = _UntilQ,
    limit: int = _LimitQ,
    offset: int = _OffsetQ,
    store: TraceStore = _StoreDep,
) -> PageTraces:
    traces = await store.list_traces(
        agent_name=agent_name, since=since, until=until, limit=limit, offset=offset
    )
    next_offset = offset + len(traces) if len(traces) == limit else None
    return PageTraces(data=traces, next_offset=next_offset, total=len(traces))


@router.get(
    "/v1/traces/{trace_id}",
    response_model=Trace,
    summary="Get trace by id",
    description="Returns a single trace and all of its spans, or 404 if not found.",
)
async def get_trace(trace_id: str, store: TraceStore = _StoreDep) -> Trace:
    trace = await store.get_trace(trace_id)
    if trace is None:
        raise HTTPException(status_code=404, detail=f"trace {trace_id} not found")
    return trace


@router.get(
    "/v1/traces/{trace_id}/evals",
    response_model=PageEvalResults,
    summary="List eval results for a trace",
    description="Returns all evaluator results recorded against this trace.",
)
async def get_trace_evals(
    trace_id: str,
    limit: int = _LimitQ,
    store: TraceStore = _StoreDep,
) -> PageEvalResults:
    trace = await store.get_trace(trace_id)
    if trace is None:
        raise HTTPException(status_code=404, detail=f"trace {trace_id} not found")
    results: list[EvalResult] = await store.list_eval_results(trace_id=trace_id, limit=limit)
    return PageEvalResults(data=results, next_offset=None, total=len(results))


def _summarize_traces(spans: list[Span]) -> list[Trace]:
    """Group spans by trace_id and produce a Trace summary per group."""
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
