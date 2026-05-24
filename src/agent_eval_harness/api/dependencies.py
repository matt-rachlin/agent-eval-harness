"""DI providers and shared types used by API route handlers."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from fastapi import HTTPException, Request, status
from pydantic import BaseModel, Field

from agent_eval_harness.storage.base import TraceStore


class ReplayJob(BaseModel):
    """In-memory record of a replay job triggered via POST /v1/replay."""

    job_id: UUID = Field(default_factory=uuid4)
    state: str = "pending"
    eval_names: list[str] = Field(default_factory=list)
    since: datetime | None = None
    until: datetime | None = None
    error: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    n_traces_replayed: int = 0
    n_results_written: int = 0


def get_store(request: Request) -> TraceStore:
    """Resolve the TraceStore attached to the app at construction time."""
    store: TraceStore | None = getattr(request.app.state, "store", None)
    if store is None:  # pragma: no cover - defensive
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="store not configured",
        )
    return store


def get_runner(request: Request) -> Any:
    """Return the configured EvalRunner or None if unavailable."""
    return getattr(request.app.state, "runner", None)


def get_replay_jobs(request: Request) -> dict[UUID, ReplayJob]:
    """In-memory replay job registry keyed by UUID."""
    jobs: dict[UUID, ReplayJob] = request.app.state.replay_jobs
    return jobs
