from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import UUID

import anyio.to_thread
import duckdb

from agent_eval_harness.schema import AgentRun, EvalDefinition, EvalResult, Span, Trace

logger = logging.getLogger(__name__)

_MIGRATION_PATH = Path(__file__).parent / "migrations" / "001_initial.sql"
_STREAM_QUEUE_MAX = 1000


class DuckDBStore:
    """DuckDB-backed implementation of the TraceStore protocol."""

    def __init__(self, db_path: str | Path = ":memory:") -> None:
        self._db_path = str(db_path)
        # check_same_thread=False so anyio worker threads may use it.
        self._conn = duckdb.connect(self._db_path)
        self._write_lock = asyncio.Lock()
        self._stream_queue: asyncio.Queue[Trace] = asyncio.Queue(maxsize=_STREAM_QUEUE_MAX)

    # -- lifecycle --------------------------------------------------------

    async def init_schema(self) -> None:
        """Apply the initial DDL migration. Idempotent."""
        sql = _MIGRATION_PATH.read_text()
        await anyio.to_thread.run_sync(self._conn.execute, sql)

    def close(self) -> None:
        self._conn.close()

    # -- spans ------------------------------------------------------------

    async def insert_spans(self, spans: list[Span]) -> None:
        """Insert spans, replacing any with the same span_id."""
        if not spans:
            return
        rows = [self._span_to_row(s) for s in spans]
        async with self._write_lock:
            await anyio.to_thread.run_sync(self._insert_spans_sync, rows)

    def _insert_spans_sync(self, rows: list[tuple[Any, ...]]) -> None:
        # DuckDB doesn't support multi-row INSERT OR REPLACE in one statement
        # cleanly, so delete-then-insert per batch.
        ids = [r[0] for r in rows]
        placeholders = ",".join(["?"] * len(ids))
        self._conn.execute(f"DELETE FROM spans WHERE span_id IN ({placeholders})", ids)  # noqa: S608
        self._conn.executemany(
            """
            INSERT INTO spans (
                span_id, trace_id, parent_span_id, name,
                start_time_ns, end_time_ns, duration_ms,
                status_code, status_message, attributes,
                agent_name, agent_run_id, tool_name, model,
                cost_usd, tokens_input, tokens_output
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows,
        )

    @staticmethod
    def _span_to_row(s: Span) -> tuple[Any, ...]:
        duration_ms = (s.end_time_unix_nano - s.start_time_unix_nano) / 1_000_000
        return (
            s.span_id,
            s.trace_id,
            s.parent_span_id,
            s.name,
            s.start_time_unix_nano,
            s.end_time_unix_nano,
            duration_ms,
            s.status_code,
            s.status_message,
            json.dumps(s.attributes),
            s.agent_name,
            s.agent_run_id,
            s.tool_name,
            s.model,
            s.cost_usd,
            s.tokens_input,
            s.tokens_output,
        )

    # -- traces -----------------------------------------------------------

    async def upsert_trace(self, trace: Trace) -> None:
        """Insert or replace a trace summary; also enqueues for live consumers."""
        async with self._write_lock:
            await anyio.to_thread.run_sync(self._upsert_trace_sync, trace)
        self._publish(trace)

    def _upsert_trace_sync(self, trace: Trace) -> None:
        self._conn.execute("DELETE FROM traces WHERE trace_id = ?", [trace.trace_id])
        self._conn.execute(
            """
            INSERT INTO traces (
                trace_id, root_span_id, agent_name, agent_run_id,
                started_at, ended_at, duration_ms, span_count
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                trace.trace_id,
                trace.root_span_id,
                trace.agent_name,
                trace.agent_run_id,
                trace.started_at,
                trace.ended_at,
                trace.duration_ms,
                trace.span_count,
            ],
        )

    def _publish(self, trace: Trace) -> None:
        try:
            self._stream_queue.put_nowait(trace)
        except asyncio.QueueFull:
            # Drop oldest then enqueue the new one.
            try:
                _ = self._stream_queue.get_nowait()
                self._stream_queue.task_done()
            except asyncio.QueueEmpty:
                pass
            logger.warning(
                "stream_new_traces queue overflowed (max=%d); dropped oldest", _STREAM_QUEUE_MAX
            )
            try:
                self._stream_queue.put_nowait(trace)
            except asyncio.QueueFull:
                logger.warning(
                    "stream_new_traces still full after drop; discarding trace %s", trace.trace_id
                )

    async def get_trace(self, trace_id: str) -> Trace | None:
        """Fetch a trace summary plus all its spans, or None if unknown."""
        row = await anyio.to_thread.run_sync(self._get_trace_row, trace_id)
        if row is None:
            return None
        spans = await anyio.to_thread.run_sync(self._get_spans_for_trace, trace_id)
        return self._row_to_trace(row, spans)

    def _get_trace_row(self, trace_id: str) -> tuple[Any, ...] | None:
        cur = self._conn.execute(
            """
            SELECT trace_id, root_span_id, agent_name, agent_run_id,
                   started_at, ended_at, duration_ms, span_count
            FROM traces WHERE trace_id = ?
            """,
            [trace_id],
        )
        result: tuple[Any, ...] | None = cur.fetchone()
        return result

    def _get_spans_for_trace(self, trace_id: str) -> list[tuple[Any, ...]]:
        cur = self._conn.execute(
            """
            SELECT span_id, trace_id, parent_span_id, name,
                   start_time_ns, end_time_ns,
                   status_code, status_message, attributes,
                   agent_name, agent_run_id, tool_name, model,
                   cost_usd, tokens_input, tokens_output
            FROM spans WHERE trace_id = ?
            ORDER BY start_time_ns ASC
            """,
            [trace_id],
        )
        return cur.fetchall()

    @staticmethod
    def _row_to_span(row: tuple[Any, ...]) -> Span:
        attrs_raw = row[8]
        attrs = json.loads(attrs_raw) if isinstance(attrs_raw, str) else (attrs_raw or {})
        return Span(
            span_id=row[0],
            trace_id=row[1],
            parent_span_id=row[2],
            name=row[3],
            start_time_unix_nano=row[4],
            end_time_unix_nano=row[5],
            status_code=row[6],
            status_message=row[7],
            attributes=attrs,
            agent_name=row[9],
            agent_run_id=row[10],
            tool_name=row[11],
            model=row[12],
            cost_usd=row[13],
            tokens_input=row[14],
            tokens_output=row[15],
        )

    def _row_to_trace(self, row: tuple[Any, ...], span_rows: list[tuple[Any, ...]]) -> Trace:
        return Trace(
            trace_id=row[0],
            root_span_id=row[1],
            agent_name=row[2],
            agent_run_id=row[3],
            started_at=row[4],
            ended_at=row[5],
            duration_ms=row[6],
            span_count=row[7],
            spans=[self._row_to_span(s) for s in span_rows],
        )

    async def list_traces(
        self,
        agent_name: str | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[Trace]:
        """Paginated trace listing with optional agent_name / time filters."""
        rows = await anyio.to_thread.run_sync(
            self._list_trace_rows, agent_name, since, until, limit, offset
        )
        traces: list[Trace] = []
        for row in rows:
            span_rows = await anyio.to_thread.run_sync(self._get_spans_for_trace, row[0])
            traces.append(self._row_to_trace(row, span_rows))
        return traces

    def _list_trace_rows(
        self,
        agent_name: str | None,
        since: datetime | None,
        until: datetime | None,
        limit: int,
        offset: int,
    ) -> list[tuple[Any, ...]]:
        clauses: list[str] = []
        params: list[Any] = []
        if agent_name is not None:
            clauses.append("agent_name = ?")
            params.append(agent_name)
        if since is not None:
            clauses.append("started_at >= ?")
            params.append(since)
        if until is not None:
            clauses.append("started_at <= ?")
            params.append(until)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.extend([limit, offset])
        sql = f"""
            SELECT trace_id, root_span_id, agent_name, agent_run_id,
                   started_at, ended_at, duration_ms, span_count
            FROM traces
            {where}
            ORDER BY started_at DESC
            LIMIT ? OFFSET ?
        """  # noqa: S608  -- where clause built from a static allowlist above
        return self._conn.execute(sql, params).fetchall()

    # -- streaming --------------------------------------------------------

    async def stream_new_traces(self) -> AsyncIterator[Trace]:
        """Yield traces as upsert_trace publishes them. Runs until cancelled."""
        while True:
            trace = await self._stream_queue.get()
            try:
                yield trace
            finally:
                self._stream_queue.task_done()

    # -- agent runs -------------------------------------------------------

    async def upsert_agent_run(self, run: AgentRun) -> None:
        """Insert or replace an agent_run row."""
        async with self._write_lock:
            await anyio.to_thread.run_sync(self._upsert_agent_run_sync, run)

    def _upsert_agent_run_sync(self, run: AgentRun) -> None:
        self._conn.execute("DELETE FROM agent_runs WHERE run_id = ?", [run.run_id])
        self._conn.execute(
            """
            INSERT INTO agent_runs (run_id, agent_name, started_at, ended_at, trace_ids, metadata)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            [
                run.run_id,
                run.agent_name,
                run.started_at,
                run.ended_at,
                run.trace_ids,
                json.dumps(run.metadata),
            ],
        )

    # -- evals ------------------------------------------------------------

    async def insert_eval_result(self, result: EvalResult) -> None:
        """Insert an eval result row."""
        async with self._write_lock:
            await anyio.to_thread.run_sync(self._insert_eval_result_sync, result)

    def _insert_eval_result_sync(self, result: EvalResult) -> None:
        self._conn.execute(
            """
            INSERT INTO eval_results (
                id, eval_name, eval_version, trace_id, span_id,
                score, passed, reasoning, metadata, evaluated_at, execution_ms
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                str(result.id),
                result.eval_name,
                result.eval_version,
                result.trace_id,
                result.span_id,
                result.score,
                result.passed,
                result.reasoning,
                json.dumps(result.metadata),
                result.evaluated_at,
                result.execution_ms,
            ],
        )

    async def register_eval(self, definition: EvalDefinition) -> None:
        """Insert or replace an evaluator definition."""
        async with self._write_lock:
            await anyio.to_thread.run_sync(self._register_eval_sync, definition)

    def _register_eval_sync(self, d: EvalDefinition) -> None:
        self._conn.execute("DELETE FROM eval_definitions WHERE name = ?", [d.name])
        self._conn.execute(
            """
            INSERT INTO eval_definitions (
                name, version, description, trigger, threshold, llm_judge, module_path
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            [d.name, d.version, d.description, d.trigger, d.threshold, d.llm_judge, d.module_path],
        )

    async def list_eval_results(
        self,
        eval_name: str | None = None,
        trace_id: str | None = None,
        since: datetime | None = None,
        limit: int = 100,
    ) -> list[EvalResult]:
        """Paginated eval result listing with optional filters."""
        rows = await anyio.to_thread.run_sync(
            self._list_eval_result_rows, eval_name, trace_id, since, limit
        )
        return [self._row_to_eval_result(r) for r in rows]

    def _list_eval_result_rows(
        self,
        eval_name: str | None,
        trace_id: str | None,
        since: datetime | None,
        limit: int,
    ) -> list[tuple[Any, ...]]:
        clauses: list[str] = []
        params: list[Any] = []
        if eval_name is not None:
            clauses.append("eval_name = ?")
            params.append(eval_name)
        if trace_id is not None:
            clauses.append("trace_id = ?")
            params.append(trace_id)
        if since is not None:
            clauses.append("evaluated_at >= ?")
            params.append(since)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(limit)
        sql = f"""
            SELECT id, eval_name, eval_version, trace_id, span_id,
                   score, passed, reasoning, metadata, evaluated_at, execution_ms
            FROM eval_results
            {where}
            ORDER BY evaluated_at DESC
            LIMIT ?
        """  # noqa: S608
        return self._conn.execute(sql, params).fetchall()

    @staticmethod
    def _row_to_eval_result(row: tuple[Any, ...]) -> EvalResult:
        raw = row[8]
        meta = json.loads(raw) if isinstance(raw, str) else (raw or {})
        id_val = row[0] if isinstance(row[0], UUID) else UUID(str(row[0]))
        return EvalResult(
            id=id_val,
            eval_name=row[1],
            eval_version=row[2],
            trace_id=row[3],
            span_id=row[4],
            score=row[5],
            passed=row[6],
            reasoning=row[7],
            metadata=meta,
            evaluated_at=row[9],
            execution_ms=row[10],
        )

    async def aggregate_eval_scores(
        self,
        eval_name: str,
        since: datetime,
        bucket_seconds: int = 3600,
    ) -> list[tuple[datetime, float, int]]:
        """Return (bucket_start, mean_score, count) buckets ordered ascending."""
        rows = await anyio.to_thread.run_sync(
            self._aggregate_eval_scores_sync, eval_name, since, bucket_seconds
        )
        return [(r[0], float(r[1]), int(r[2])) for r in rows]

    def _aggregate_eval_scores_sync(
        self, eval_name: str, since: datetime, bucket_seconds: int
    ) -> list[tuple[Any, ...]]:
        # time_bucket gives a TIMESTAMP rounded down to the interval.
        sql = """
            SELECT time_bucket(INTERVAL (? || ' seconds'), evaluated_at) AS bucket,
                   AVG(score) AS mean_score,
                   COUNT(*) AS n
            FROM eval_results
            WHERE eval_name = ? AND evaluated_at >= ?
            GROUP BY bucket
            ORDER BY bucket ASC
        """
        return self._conn.execute(sql, [bucket_seconds, eval_name, since]).fetchall()
