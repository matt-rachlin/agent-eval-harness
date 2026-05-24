import { useMemo } from "react";
import { Link, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { format, subDays } from "date-fns";
import {
  getEvalResults,
  getEvalTimeseries,
  listEvals,
} from "../api";
import type { EvalDefinition, EvalResult } from "../types";
import DataTable, { type Column } from "../components/DataTable";
import ScoreChart from "../components/ScoreChart";

export default function Evals() {
  const { eval_name } = useParams<{ eval_name?: string }>();
  const listQuery = useQuery({ queryKey: ["evals"], queryFn: listEvals });

  if (eval_name) {
    return (
      <EvalDetail
        evalName={eval_name}
        definition={
          listQuery.data?.find((d) => d.name === eval_name) ?? null
        }
      />
    );
  }

  return <EvalsList evals={listQuery.data ?? []} isLoading={listQuery.isLoading} />;
}

function EvalsList({
  evals,
  isLoading,
}: {
  evals: EvalDefinition[];
  isLoading: boolean;
}) {
  const columns: Column<EvalDefinition>[] = [
    {
      key: "name",
      header: "Name",
      sortValue: (r) => r.name,
      render: (r) => (
        <Link
          to={`/evals/${encodeURIComponent(r.name)}`}
          className="font-medium text-sky-600 hover:underline dark:text-sky-400"
        >
          {r.name}
        </Link>
      ),
    },
    {
      key: "version",
      header: "Version",
      sortValue: (r) => r.version,
      render: (r) => <span className="font-mono text-xs">{r.version}</span>,
    },
    {
      key: "trigger",
      header: "Trigger",
      sortValue: (r) => r.trigger,
      render: (r) => r.trigger,
    },
    {
      key: "threshold",
      header: "Threshold",
      align: "right",
      sortValue: (r) => r.threshold,
      render: (r) => r.threshold.toFixed(2),
    },
    {
      key: "judge",
      header: "Judge",
      render: (r) => (r.llm_judge ? "LLM" : "deterministic"),
    },
    {
      key: "description",
      header: "Description",
      render: (r) => (
        <span className="text-zinc-600 dark:text-zinc-400">{r.description}</span>
      ),
    },
  ];

  return (
    <section className="flex flex-col gap-4">
      <div>
        <h2 className="text-lg font-semibold">Evals</h2>
        <p className="text-sm text-zinc-500">
          Registered evaluators. Click an eval to see its score history and
          recent results.
        </p>
      </div>
      <DataTable
        columns={columns}
        rows={evals}
        rowKey={(r) => r.name}
        isLoading={isLoading}
        emptyMessage="No evaluators registered. Add @evaluator-decorated functions in your evals module."
      />
    </section>
  );
}

function EvalDetail({
  evalName,
  definition,
}: {
  evalName: string;
  definition: EvalDefinition | null;
}) {
  const since = useMemo(() => subDays(new Date(), 7).toISOString(), []);

  const tsQuery = useQuery({
    queryKey: ["evalTimeseries", evalName, since],
    queryFn: () =>
      getEvalTimeseries(evalName, { since, bucket_seconds: 3600 }),
  });
  const resultsQuery = useQuery({
    queryKey: ["evalResults", evalName],
    queryFn: () => getEvalResults(evalName, { limit: 50 }),
  });

  const resultColumns: Column<EvalResult>[] = [
    {
      key: "evaluated_at",
      header: "When",
      sortValue: (r) => Date.parse(r.evaluated_at),
      render: (r) => format(new Date(r.evaluated_at), "MMM d HH:mm:ss"),
    },
    {
      key: "trace_id",
      header: "Trace",
      render: (r) => (
        <Link
          to={`/traces/${r.trace_id}`}
          className="font-mono text-xs text-sky-600 hover:underline dark:text-sky-400"
        >
          {r.trace_id.slice(0, 12)}…
        </Link>
      ),
    },
    {
      key: "score",
      header: "Score",
      align: "right",
      sortValue: (r) => r.score,
      render: (r) => <span className="font-mono">{r.score.toFixed(3)}</span>,
    },
    {
      key: "passed",
      header: "Result",
      render: (r) => (
        <span
          className={`inline-flex items-center rounded px-2 py-0.5 text-xs font-medium ${
            r.passed
              ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-950/60 dark:text-emerald-300"
              : "bg-rose-100 text-rose-800 dark:bg-rose-950/60 dark:text-rose-300"
          }`}
        >
          {r.passed ? "PASS" : "FAIL"}
        </span>
      ),
    },
    {
      key: "reasoning",
      header: "Reasoning",
      render: (r) => (
        <span className="line-clamp-2 max-w-md text-zinc-600 dark:text-zinc-400">
          {r.reasoning ?? "—"}
        </span>
      ),
    },
  ];

  return (
    <section className="flex flex-col gap-5">
      <div>
        <Link
          to="/evals"
          className="text-xs text-sky-600 hover:underline dark:text-sky-400"
        >
          ← All evals
        </Link>
        <h2 className="mt-1 text-lg font-semibold">{evalName}</h2>
        {definition && (
          <p className="text-sm text-zinc-500">
            v{definition.version} · trigger={definition.trigger} · threshold=
            {definition.threshold.toFixed(2)} ·{" "}
            {definition.llm_judge ? "LLM judge" : "deterministic"}
          </p>
        )}
        {definition?.description && (
          <p className="mt-1 max-w-3xl text-sm text-zinc-600 dark:text-zinc-400">
            {definition.description}
          </p>
        )}
      </div>

      <div className="rounded border border-zinc-200 bg-white p-3 dark:border-zinc-800 dark:bg-zinc-900">
        <div className="mb-2 flex items-baseline justify-between">
          <h3 className="text-sm font-semibold uppercase tracking-wider text-zinc-500">
            Score (last 7d, hourly)
          </h3>
          {tsQuery.data && (
            <span className="text-xs text-zinc-500">
              {tsQuery.data.length} buckets
            </span>
          )}
        </div>
        {tsQuery.isLoading ? (
          <div className="h-64 animate-pulse rounded bg-zinc-100 dark:bg-zinc-800" />
        ) : tsQuery.isError ? (
          <div
            role="alert"
            className="text-sm text-rose-600 dark:text-rose-400"
          >
            Failed to load timeseries.
          </div>
        ) : (
          <ScoreChart
            data={tsQuery.data ?? []}
            threshold={definition?.threshold}
          />
        )}
      </div>

      <div>
        <h3 className="mb-2 text-sm font-semibold uppercase tracking-wider text-zinc-500">
          Recent results
        </h3>
        <DataTable
          columns={resultColumns}
          rows={resultsQuery.data ?? []}
          rowKey={(r) => r.id}
          isLoading={resultsQuery.isLoading}
          emptyMessage="No results yet for this eval."
        />
      </div>
    </section>
  );
}
