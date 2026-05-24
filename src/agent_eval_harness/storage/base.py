from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import datetime
from typing import Protocol, runtime_checkable

from agent_eval_harness.schema import AgentRun, EvalDefinition, EvalResult, Span, Trace


@runtime_checkable
class TraceStore(Protocol):
    """Storage abstraction for spans, traces, runs, and eval results."""

    async def init_schema(self) -> None: ...

    async def insert_spans(self, spans: list[Span]) -> None: ...

    async def upsert_trace(self, trace: Trace) -> None: ...

    async def upsert_agent_run(self, run: AgentRun) -> None: ...

    async def get_trace(self, trace_id: str) -> Trace | None: ...

    async def list_traces(
        self,
        agent_name: str | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[Trace]: ...

    def stream_new_traces(self) -> AsyncIterator[Trace]:
        """Async stream of new traces as they're ingested. Drives online evals."""
        ...

    async def insert_eval_result(self, result: EvalResult) -> None: ...

    async def register_eval(self, definition: EvalDefinition) -> None: ...

    async def list_eval_results(
        self,
        eval_name: str | None = None,
        trace_id: str | None = None,
        since: datetime | None = None,
        limit: int = 100,
    ) -> list[EvalResult]: ...

    async def aggregate_eval_scores(
        self,
        eval_name: str,
        since: datetime,
        bucket_seconds: int = 3600,
    ) -> list[tuple[datetime, float, int]]:
        """Returns (bucket_start, mean_score, count) timeseries."""
        ...
