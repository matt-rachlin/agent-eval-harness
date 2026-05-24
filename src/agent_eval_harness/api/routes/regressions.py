"""Regression detection and offline replay routes."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status

from agent_eval_harness.api.dependencies import (
    ReplayJob,
    get_replay_jobs,
    get_runner,
    get_store,
)
from agent_eval_harness.api.routes.common import (
    RegressionList,
    ReplayJobAck,
    ReplayJobView,
    ReplayRequest,
)
from agent_eval_harness.storage.base import TraceStore

logger = logging.getLogger(__name__)

router = APIRouter(tags=["regressions"])

_StoreDep = Depends(get_store)
_RunnerDep = Depends(get_runner)
_JobsDep = Depends(get_replay_jobs)


def _load_detect() -> Any | None:
    """Import the eval engine's regression detector if installed."""
    try:
        from agent_eval_harness.engine.regression import detect_regressions
    except Exception:
        try:
            from agent_eval_harness.engine import detect_regressions
        except Exception:
            return None
    return detect_regressions


@router.get(
    "/v1/regressions",
    response_model=RegressionList,
    summary="List active regression alerts",
    description=(
        "Calls the eval engine's regression detector against the store and returns the "
        "current alerts. Returns 503 if the eval engine module is not importable."
    ),
)
async def list_regressions(store: TraceStore = _StoreDep) -> RegressionList:
    detect = _load_detect()
    if detect is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="eval engine not available",
        )
    try:
        alerts = await detect(store)
    except TypeError:
        # Engine may expose a sync entry point.
        alerts = detect(store)
    return RegressionList(data=list(alerts))


@router.post(
    "/v1/replay",
    response_model=ReplayJobAck,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Trigger an offline replay",
    description=(
        "Schedules an offline replay job over the given window. Returns a job id "
        "that can be polled at /v1/replay/{job_id} for status."
    ),
)
async def start_replay(
    body: ReplayRequest,
    background_tasks: BackgroundTasks,
    store: TraceStore = _StoreDep,
    runner: Any = _RunnerDep,
    jobs: dict[UUID, ReplayJob] = _JobsDep,
) -> ReplayJobAck:
    if not body.eval_names:
        raise HTTPException(status_code=400, detail="eval_names must not be empty")

    job = ReplayJob(
        job_id=uuid4(),
        state="pending",
        eval_names=list(body.eval_names),
        since=body.since,
        until=body.until,
    )
    jobs[job.job_id] = job

    if runner is None:
        # Surface the failure mode early but still let the caller poll for the
        # final state via the in-memory registry.
        job.state = "failed"
        job.error = "eval engine not available"
        job.completed_at = datetime.now(tz=UTC)
        return ReplayJobAck(job_id=str(job.job_id))

    background_tasks.add_task(_run_replay_job, job, store, runner)
    return ReplayJobAck(job_id=str(job.job_id))


@router.get(
    "/v1/replay/{job_id}",
    response_model=ReplayJobView,
    summary="Get replay job status",
    description="Returns the current state of a replay job from the in-memory job registry.",
)
async def get_replay(
    job_id: UUID,
    jobs: dict[UUID, ReplayJob] = _JobsDep,
) -> ReplayJobView:
    job = jobs.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail=f"job {job_id} not found")
    return ReplayJobView(
        job_id=str(job.job_id),
        state=job.state,
        eval_names=job.eval_names,
        since=job.since,
        until=job.until,
        error=job.error,
        started_at=job.started_at,
        completed_at=job.completed_at,
        n_traces_replayed=job.n_traces_replayed,
        n_results_written=job.n_results_written,
    )


async def _run_replay_job(job: ReplayJob, store: TraceStore, runner: Any) -> None:
    """Background task: execute the runner's replay() and update job state."""
    job.state = "running"
    job.started_at = datetime.now(tz=UTC)
    try:
        result = await runner.replay(
            eval_names=job.eval_names,
            since=job.since,
            until=job.until,
            store=store,
        )
        job.n_traces_replayed = int(getattr(result, "n_traces", 0))
        job.n_results_written = int(getattr(result, "n_results", 0))
        job.state = "completed"
    except Exception as e:
        logger.exception("replay job %s failed", job.job_id)
        job.state = "failed"
        job.error = str(e)
    finally:
        job.completed_at = datetime.now(tz=UTC)
