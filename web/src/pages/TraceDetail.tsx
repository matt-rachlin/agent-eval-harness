import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { format } from "date-fns";
import { getTrace, getTraceEvals } from "../api";
import type { EvalResult } from "../types";
import SpanTimeline from "../components/SpanTimeline";

export default function TraceDetail() {
  const { trace_id } = useParams<{ trace_id: string }>();
  const traceQuery = useQuery({
    queryKey: ["trace", trace_id],
    queryFn: () => getTrace(trace_id!),
    enabled: !!trace_id,
  });
  const evalsQuery = useQuery({
    queryKey: ["traceEvals", trace_id],
    queryFn: () => getTraceEvals(trace_id!),
    enabled: !!trace_id,
  });

  if (!trace_id) return <div>Missing trace id.</div>;

  if (traceQuery.isLoading) {
    return <div className="text-sm text-zinc-500">Loading trace…</div>;
  }
  if (traceQuery.isError) {
    return (
      <div
        role="alert"
        className="rounded border border-rose-300 bg-rose-50 px-3 py-2 text-sm text-rose-800 dark:border-rose-800 dark:bg-rose-950/40 dark:text-rose-300"
      >
        Failed to load trace: {(traceQuery.error as Error).message}
      </div>
    );
  }
  const trace = traceQuery.data;
  if (!trace) return null;

  const errorCount = trace.spans.filter((s) => s.status_code === "ERROR").length;

  return (
    <section className="flex flex-col gap-5">
      <div>
        <Link
          to="/traces"
          className="text-xs text-sky-600 hover:underline dark:text-sky-400"
        >
          ← Back to traces
        </Link>
      </div>

      <header className="rounded border border-zinc-200 bg-white p-4 dark:border-zinc-800 dark:bg-zinc-900">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <div>
            <h2 className="text-lg font-semibold">
              {trace.agent_name ?? "trace"}
            </h2>
            <p className="font-mono text-xs text-zinc-500">{trace.trace_id}</p>
          </div>
          {errorCount > 0 && (
            <span className="inline-flex items-center gap-1.5 rounded bg-rose-100 px-2 py-0.5 text-xs font-medium text-rose-700 dark:bg-rose-950/60 dark:text-rose-300">
              <span
                aria-hidden="true"
                className="h-2 w-2 rounded-full bg-rose-500"
              />
              {errorCount} error span{errorCount === 1 ? "" : "s"}
            </span>
          )}
        </div>
        <dl className="mt-3 grid grid-cols-2 gap-x-6 gap-y-2 text-sm sm:grid-cols-4">
          <Field label="Started">
            {format(new Date(trace.started_at), "yyyy-MM-dd HH:mm:ss")}
          </Field>
          <Field label="Duration">{trace.duration_ms.toFixed(0)} ms</Field>
          <Field label="Span count">{trace.span_count}</Field>
          <Field label="Run">
            {trace.agent_run_id ? (
              <span className="font-mono text-xs">{trace.agent_run_id}</span>
            ) : (
              "—"
            )}
          </Field>
        </dl>
      </header>

      <div>
        <h3 className="mb-2 text-sm font-semibold uppercase tracking-wider text-zinc-500">
          Spans
        </h3>
        <SpanTimeline spans={trace.spans} />
      </div>

      <div>
        <h3 className="mb-2 text-sm font-semibold uppercase tracking-wider text-zinc-500">
          Eval results
        </h3>
        {evalsQuery.isLoading ? (
          <div className="text-sm text-zinc-500">Loading evals…</div>
        ) : evalsQuery.isError ? (
          <div
            role="alert"
            className="rounded border border-rose-300 bg-rose-50 px-3 py-2 text-sm text-rose-800 dark:border-rose-800 dark:bg-rose-950/40 dark:text-rose-300"
          >
            Failed to load evals.
          </div>
        ) : (evalsQuery.data ?? []).length === 0 ? (
          <p className="text-sm text-zinc-500">
            No evals have been run on this trace yet.
          </p>
        ) : (
          <ul className="flex flex-col gap-2">
            {(evalsQuery.data ?? []).map((r) => (
              <EvalRow key={r.id} result={r} />
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}

function Field({
  label,
  children,
}: {
  label: string;
  children: React.ReactNode;
}) {
  return (
    <div>
      <dt className="text-xs uppercase tracking-wider text-zinc-500">
        {label}
      </dt>
      <dd className="mt-0.5">{children}</dd>
    </div>
  );
}

function EvalRow({ result }: { result: EvalResult }) {
  const [open, setOpen] = useState(false);
  return (
    <li className="rounded border border-zinc-200 bg-white dark:border-zinc-800 dark:bg-zinc-900">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        className="flex w-full items-center justify-between gap-3 px-3 py-2 text-left text-sm hover:bg-zinc-50 dark:hover:bg-zinc-900/60"
      >
        <div className="flex items-center gap-3">
          <span
            aria-label={result.passed ? "passed" : "failed"}
            className={`inline-flex items-center rounded px-2 py-0.5 text-xs font-medium ${
              result.passed
                ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-950/60 dark:text-emerald-300"
                : "bg-rose-100 text-rose-800 dark:bg-rose-950/60 dark:text-rose-300"
            }`}
          >
            {result.passed ? "PASS" : "FAIL"}
          </span>
          <span className="font-medium">{result.eval_name}</span>
          <span className="text-xs text-zinc-500">v{result.eval_version}</span>
        </div>
        <div className="flex items-center gap-3 text-xs">
          <span className="font-mono">{result.score.toFixed(2)}</span>
          <span className="text-zinc-500">{result.execution_ms.toFixed(1)}ms</span>
          <span aria-hidden="true" className="text-zinc-500">
            {open ? "▾" : "▸"}
          </span>
        </div>
      </button>
      {open && (
        <div className="border-t border-zinc-200 px-3 py-2 text-sm dark:border-zinc-800">
          {result.reasoning ? (
            <p className="whitespace-pre-wrap text-zinc-700 dark:text-zinc-300">
              {result.reasoning}
            </p>
          ) : (
            <p className="text-zinc-500">No reasoning provided.</p>
          )}
        </div>
      )}
    </li>
  );
}
