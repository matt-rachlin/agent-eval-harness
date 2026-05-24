"""Agent run routes.

Note: the TraceStore protocol exposes ``upsert_agent_run`` but does not yet
expose a list/get method, so this module derives an AgentRun view by grouping
traces by ``agent_run_id``. This keeps Component C self-contained while still
serving the SPEC-required routes; once storage grows native list/get helpers
the implementation can switch to a direct lookup.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query

from agent_eval_harness.api.dependencies import get_store
from agent_eval_harness.api.routes.common import PageRuns
from agent_eval_harness.schema import AgentRun, Trace
from agent_eval_harness.storage.base import TraceStore

router = APIRouter(tags=["runs"])

_StoreDep = Depends(get_store)
_AgentNameQ = Query(default=None)
_SinceQ = Query(default=None)
_UntilQ = Query(default=None)
_LimitQ = Query(default=100, ge=1, le=1000)
_OffsetQ = Query(default=0, ge=0)


def _group_traces_into_runs(traces: list[Trace]) -> list[AgentRun]:
    """Group traces by agent_run_id and synthesize AgentRun summaries."""
    by_run: dict[str, list[Trace]] = defaultdict(list)
    for t in traces:
        if t.agent_run_id is None:
            continue
        by_run[t.agent_run_id].append(t)

    runs: list[AgentRun] = []
    for run_id, group in by_run.items():
        agent_name = next((t.agent_name for t in group if t.agent_name), "unknown")
        started_at = min(t.started_at for t in group)
        ended_at: datetime | None = max(t.ended_at for t in group)
        runs.append(
            AgentRun(
                run_id=run_id,
                agent_name=agent_name,
                started_at=started_at,
                ended_at=ended_at,
                trace_ids=[t.trace_id for t in group],
            )
        )
    # Most recent first to match list_traces ordering.
    runs.sort(key=lambda r: r.started_at, reverse=True)
    return runs


@router.get(
    "/v1/runs",
    response_model=PageRuns,
    summary="List agent runs",
    description="Paginated list of agent runs, optionally filtered by agent_name and time window.",
)
async def list_runs(
    agent_name: str | None = _AgentNameQ,
    since: datetime | None = _SinceQ,
    until: datetime | None = _UntilQ,
    limit: int = _LimitQ,
    offset: int = _OffsetQ,
    store: TraceStore = _StoreDep,
) -> PageRuns:
    # Pull enough traces to assemble runs; cap at 1000 to bound work in v1.
    traces = await store.list_traces(
        agent_name=agent_name, since=since, until=until, limit=1000, offset=0
    )
    runs = _group_traces_into_runs(traces)
    page = runs[offset : offset + limit]
    next_offset = offset + len(page) if offset + len(page) < len(runs) else None
    return PageRuns(data=page, next_offset=next_offset, total=len(runs))


@router.get(
    "/v1/runs/{run_id}",
    response_model=AgentRun,
    summary="Get agent run by id",
    description="Returns a single agent run with its associated trace ids, or 404 if unknown.",
)
async def get_run(run_id: str, store: TraceStore = _StoreDep) -> AgentRun:
    traces = await store.list_traces(limit=1000)
    runs = _group_traces_into_runs(traces)
    for r in runs:
        if r.run_id == run_id:
            return r
    raise HTTPException(status_code=404, detail=f"run {run_id} not found")
