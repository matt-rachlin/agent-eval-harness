"""Evaluator routes: registry, results, and timeseries."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query

from agent_eval_harness.api.dependencies import get_store
from agent_eval_harness.api.routes.common import (
    EvalDefinitionList,
    PageEvalResults,
    TimeseriesPoint,
    TimeseriesResponse,
)
from agent_eval_harness.schema import EvalDefinition
from agent_eval_harness.storage.base import TraceStore

router = APIRouter(tags=["evals"])

_StoreDep = Depends(get_store)
_SinceQ = Query(default=None)
_SinceRequiredQ = Query(...)
_UntilQ = Query(default=None)
_LimitQ = Query(default=100, ge=1, le=1000)
_BucketQ = Query(default=3600, ge=1, le=86400 * 30)


def _registry_to_definitions() -> list[EvalDefinition] | None:
    """Best-effort load of definitions from the eval engine, if available."""
    try:
        from agent_eval_harness.engine import get_registry
    except Exception:
        return None
    try:
        reg: Any = get_registry()
        # Engine exposes a dict[str, RegisteredEvaluator] with a `.definition`
        # field on each entry. Fall back to .definitions() for forward-compat.
        if isinstance(reg, dict):
            return [entry.definition for entry in reg.values()]
        if hasattr(reg, "definitions"):
            return list(reg.definitions())
    except Exception:
        return None
    return None


@router.get(
    "/v1/evals",
    response_model=EvalDefinitionList,
    summary="List registered evaluators",
    description=(
        "Returns evaluator definitions. Prefers the live in-process registry "
        "from the eval engine; falls back to definitions persisted in the store."
    ),
)
async def list_evals(store: TraceStore = _StoreDep) -> EvalDefinitionList:
    definitions = _registry_to_definitions()
    if definitions is None:
        # Storage fallback. The protocol does not require list_eval_definitions
        # so we duck-type it and return an empty list if absent.
        listing: Any = getattr(store, "list_eval_definitions", None)
        if listing is None:
            return EvalDefinitionList(data=[])
        result = await listing()
        definitions = list(result)
    return EvalDefinitionList(data=definitions)


@router.get(
    "/v1/evals/{eval_name}/results",
    response_model=PageEvalResults,
    summary="List eval results",
    description="Paginated eval results for a given evaluator, optionally bounded by time.",
)
async def list_eval_results(
    eval_name: str,
    since: datetime | None = _SinceQ,
    until: datetime | None = _UntilQ,
    limit: int = _LimitQ,
    store: TraceStore = _StoreDep,
) -> PageEvalResults:
    del until  # reserved for future use once storage supports it
    results = await store.list_eval_results(eval_name=eval_name, since=since, limit=limit)
    next_offset = limit if len(results) == limit else None
    return PageEvalResults(data=results, next_offset=next_offset, total=len(results))


@router.get(
    "/v1/evals/{eval_name}/timeseries",
    response_model=TimeseriesResponse,
    summary="Eval score timeseries",
    description=(
        "Mean score per bucket since the supplied timestamp. Default bucket is 3600 seconds. "
        "Designed to back the dashboard chart for a single evaluator."
    ),
)
async def eval_timeseries(
    eval_name: str,
    since: datetime = _SinceRequiredQ,
    bucket_seconds: int = _BucketQ,
    store: TraceStore = _StoreDep,
) -> TimeseriesResponse:
    if bucket_seconds <= 0:
        raise HTTPException(status_code=400, detail="bucket_seconds must be positive")
    rows = await store.aggregate_eval_scores(
        eval_name=eval_name, since=since, bucket_seconds=bucket_seconds
    )
    return TimeseriesResponse(data=[TimeseriesPoint(t=ts, mean=mean, n=n) for ts, mean, n in rows])
