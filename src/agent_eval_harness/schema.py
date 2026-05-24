from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator


class Span(BaseModel):
    """OTel span enriched with AEH-specific lifted attributes."""

    span_id: str
    trace_id: str
    parent_span_id: str | None = None
    name: str
    start_time_unix_nano: int
    end_time_unix_nano: int
    status_code: Literal["OK", "ERROR", "UNSET"] = "UNSET"
    status_message: str | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)
    agent_name: str | None = None
    agent_run_id: str | None = None
    tool_name: str | None = None
    model: str | None = None
    cost_usd: float | None = None
    tokens_input: int | None = None
    tokens_output: int | None = None

    @model_validator(mode="after")
    def _lift_attributes(self) -> Span:
        attrs = self.attributes
        # Only lift from attributes if the field wasn't explicitly set
        if self.agent_name is None:
            v = attrs.get("agent.name")
            if isinstance(v, str):
                self.agent_name = v
        if self.agent_run_id is None:
            v = attrs.get("agent.run_id")
            if isinstance(v, str):
                self.agent_run_id = v
        if self.tool_name is None:
            v = attrs.get("agent.tool_name")
            if isinstance(v, str):
                self.tool_name = v
        if self.model is None:
            v = attrs.get("gen_ai.request.model")
            if isinstance(v, str):
                self.model = v
        if self.cost_usd is None:
            v = attrs.get("gen_ai.cost.usd")
            if isinstance(v, (int, float)):
                self.cost_usd = float(v)
        if self.tokens_input is None:
            v = attrs.get("gen_ai.usage.input_tokens")
            if isinstance(v, int):
                self.tokens_input = v
        if self.tokens_output is None:
            v = attrs.get("gen_ai.usage.output_tokens")
            if isinstance(v, int):
                self.tokens_output = v
        return self


class Trace(BaseModel):
    """A collection of spans sharing the same trace_id."""

    trace_id: str
    spans: list[Span]
    root_span_id: str | None = None
    agent_name: str | None = None
    agent_run_id: str | None = None
    started_at: datetime
    ended_at: datetime
    duration_ms: float
    span_count: int


class AgentRun(BaseModel):
    """Higher-level grouping: one user task may span many traces."""

    run_id: str
    agent_name: str
    started_at: datetime
    ended_at: datetime | None = None
    trace_ids: list[str]
    metadata: dict[str, Any] = Field(default_factory=dict)


class EvalResult(BaseModel):
    """Outcome of a single evaluator run against a trace or span."""

    id: UUID
    eval_name: str
    eval_version: str
    trace_id: str
    span_id: str | None = None
    score: float
    passed: bool
    reasoning: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    evaluated_at: datetime
    execution_ms: float


class EvalDefinition(BaseModel):
    """Static description of a registered evaluator."""

    name: str
    version: str
    description: str
    trigger: Literal["on_trace", "on_run", "manual"]
    threshold: float = 0.5
    llm_judge: bool = False
    module_path: str


class RegressionAlert(BaseModel):
    """Detected change in eval score distribution between two windows."""

    eval_name: str
    baseline_window: tuple[datetime, datetime]
    current_window: tuple[datetime, datetime]
    baseline_mean: float
    current_mean: float
    delta_pct: float
    p_value: float
    n_baseline: int
    n_current: int
    is_significant: bool
