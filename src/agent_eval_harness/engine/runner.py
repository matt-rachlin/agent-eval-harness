"""EvalRunner: online streaming + offline replay execution."""

from __future__ import annotations

import asyncio
import inspect
import logging
import time
from datetime import UTC, datetime
from typing import TYPE_CHECKING
from uuid import uuid4

from pydantic import BaseModel, Field

from agent_eval_harness.engine.decorator import EvalReturn, RegisteredEvaluator, get_registry
from agent_eval_harness.schema import EvalResult, Trace

if TYPE_CHECKING:
    from agent_eval_harness.engine.judges import Judge
    from agent_eval_harness.storage.base import TraceStore

logger = logging.getLogger(__name__)

DEFAULT_TIMEOUT_S = 30.0
DEFAULT_CONCURRENCY = 64


class EvalExecution(BaseModel):
    """Per-(trace, evaluator) outcome from a runner pass."""

    eval_name: str
    trace_id: str
    status: str  # "ok" | "skipped" | "timeout" | "error"
    result: EvalResult | None = None
    error: str | None = None
    skip_reason: str | None = None


class ReplayReport(BaseModel):
    """Summary of an offline replay invocation."""

    n_traces: int
    n_evals_run: int
    n_results: int
    n_skipped: int
    n_errors: int
    executions: list[EvalExecution] = Field(default_factory=list)


class EvalRunner:
    """Executes registered evaluators against traces (online + offline)."""

    def __init__(
        self,
        store: TraceStore,
        judges: dict[str, Judge] | None = None,
        *,
        timeout_s: float = DEFAULT_TIMEOUT_S,
        concurrency: int = DEFAULT_CONCURRENCY,
    ) -> None:
        self._store = store
        self._judges = judges or {}
        self._timeout_s = timeout_s
        self._semaphore = asyncio.Semaphore(concurrency)

    # -- public --------------------------------------------------------------

    async def run_online(self) -> None:
        """Stream traces from the store and dispatch on_trace evals forever."""
        async for trace in self._store.stream_new_traces():
            await self._dispatch_trace(trace, trigger="on_trace")

    async def replay(
        self,
        *,
        since: datetime,
        until: datetime | None = None,
        eval_names: list[str] | None = None,
        agent_name: str | None = None,
        limit: int = 10_000,
    ) -> ReplayReport:
        """Run named evals (or all on_trace evals) on historical traces."""
        traces = await self._store.list_traces(
            agent_name=agent_name,
            since=since,
            until=until,
            limit=limit,
        )
        executions: list[EvalExecution] = []
        for trace in traces:
            executions.extend(
                await self._dispatch_trace(trace, trigger=None, only=eval_names),
            )
        return ReplayReport(
            n_traces=len(traces),
            n_evals_run=len(executions),
            n_results=sum(1 for e in executions if e.status == "ok"),
            n_skipped=sum(1 for e in executions if e.status == "skipped"),
            n_errors=sum(1 for e in executions if e.status in {"error", "timeout"}),
            executions=executions,
        )

    # -- dispatch ------------------------------------------------------------

    async def _dispatch_trace(
        self,
        trace: Trace,
        *,
        trigger: str | None,
        only: list[str] | None = None,
    ) -> list[EvalExecution]:
        registry = get_registry()
        selected: list[RegisteredEvaluator] = []
        for entry in registry.values():
            if only is not None and entry.definition.name not in only:
                continue
            if trigger is not None and entry.definition.trigger != trigger:
                continue
            if only is None and trigger is None and entry.definition.trigger != "on_trace":
                continue
            selected.append(entry)
        if not selected:
            return []
        results = await asyncio.gather(
            *(self._run_one(entry, trace) for entry in selected),
            return_exceptions=False,
        )
        return list(results)

    async def _run_one(self, entry: RegisteredEvaluator, trace: Trace) -> EvalExecution:
        async with self._semaphore:
            start = time.perf_counter()
            try:
                ret = await asyncio.wait_for(
                    self._invoke(entry, trace),
                    timeout=self._timeout_s,
                )
            except TimeoutError:
                logger.warning(
                    "evaluator %s timed out on trace %s", entry.definition.name, trace.trace_id
                )
                return EvalExecution(
                    eval_name=entry.definition.name,
                    trace_id=trace.trace_id,
                    status="timeout",
                    error=f"timed out after {self._timeout_s}s",
                )
            except Exception as exc:
                logger.exception(
                    "evaluator %s crashed on trace %s", entry.definition.name, trace.trace_id
                )
                return EvalExecution(
                    eval_name=entry.definition.name,
                    trace_id=trace.trace_id,
                    status="error",
                    error=f"{type(exc).__name__}: {exc}",
                )

            execution_ms = (time.perf_counter() - start) * 1000

        if ret.skipped:
            return EvalExecution(
                eval_name=entry.definition.name,
                trace_id=trace.trace_id,
                status="skipped",
                skip_reason=ret.skip_reason,
            )

        if ret.score is None:
            return EvalExecution(
                eval_name=entry.definition.name,
                trace_id=trace.trace_id,
                status="error",
                error="EvalReturn.score is None but not skipped",
            )

        score = ret.score
        passed = ret.passed if ret.passed is not None else score >= entry.definition.threshold
        result = EvalResult(
            id=uuid4(),
            eval_name=entry.definition.name,
            eval_version=entry.definition.version,
            trace_id=trace.trace_id,
            span_id=None,
            score=score,
            passed=passed,
            reasoning=ret.reasoning,
            metadata=ret.metadata,
            evaluated_at=datetime.now(UTC),
            execution_ms=execution_ms,
        )
        try:
            await self._store.insert_eval_result(result)
        except Exception as exc:
            logger.exception("failed to persist eval result for %s", entry.definition.name)
            return EvalExecution(
                eval_name=entry.definition.name,
                trace_id=trace.trace_id,
                status="error",
                error=f"persist failed: {type(exc).__name__}: {exc}",
            )

        return EvalExecution(
            eval_name=entry.definition.name,
            trace_id=trace.trace_id,
            status="ok",
            result=result,
        )

    async def _invoke(self, entry: RegisteredEvaluator, trace: Trace) -> EvalReturn:
        args: list[object] = [trace]
        if entry.wants_judge:
            judge = self._resolve_judge(entry)
            args.append(judge)
        ret = entry.func(*args)
        if inspect.isawaitable(ret):
            ret = await ret
        if not isinstance(ret, EvalReturn):
            raise TypeError(f"evaluator returned {type(ret).__name__}, expected EvalReturn")
        return ret

    def _resolve_judge(self, entry: RegisteredEvaluator) -> Judge:
        if not self._judges:
            raise RuntimeError(
                f"evaluator {entry.definition.name!r} requires a judge but no judges configured"
            )
        # Prefer the judge whose model matches the definition's module path metadata
        # fallback: first registered judge.
        return next(iter(self._judges.values()))


__all__ = ["EvalExecution", "EvalRunner", "ReplayReport"]
