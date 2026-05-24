"""Shared response models for paginated API endpoints."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from agent_eval_harness.schema import (
    AgentRun,
    EvalDefinition,
    EvalResult,
    RegressionAlert,
    Trace,
)


class ErrorBody(BaseModel):
    """Inner body for ErrorResponse, conforming to the API error contract."""

    code: str
    message: str
    details: dict[str, object] = Field(default_factory=dict)


class ErrorResponse(BaseModel):
    """Uniform error envelope returned by all API routes on failure."""

    error: ErrorBody


class PageTraces(BaseModel):
    """Paginated list of Trace records."""

    data: list[Trace]
    next_offset: int | None = None
    total: int


class PageRuns(BaseModel):
    """Paginated list of AgentRun records."""

    data: list[AgentRun]
    next_offset: int | None = None
    total: int


class PageEvalResults(BaseModel):
    """Paginated list of EvalResult records."""

    data: list[EvalResult]
    next_offset: int | None = None
    total: int


class EvalDefinitionList(BaseModel):
    """Registered evaluator definitions, surfaced to the UI."""

    data: list[EvalDefinition]


class RegressionList(BaseModel):
    """Active regression alerts."""

    data: list[RegressionAlert]


class TimeseriesPoint(BaseModel):
    """One bucket in an eval score timeseries."""

    t: datetime
    mean: float
    n: int


class TimeseriesResponse(BaseModel):
    """List of bucketed score samples for a single eval."""

    data: list[TimeseriesPoint]


class ReplayRequest(BaseModel):
    """Body of POST /v1/replay."""

    eval_names: list[str]
    since: datetime
    until: datetime | None = None


class ReplayJobAck(BaseModel):
    """Response returned when a replay job is accepted."""

    job_id: str


class ReplayJobView(BaseModel):
    """User-facing view of a replay job's state."""

    job_id: str
    state: str
    eval_names: list[str]
    since: datetime | None = None
    until: datetime | None = None
    error: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    n_traces_replayed: int = 0
    n_results_written: int = 0
