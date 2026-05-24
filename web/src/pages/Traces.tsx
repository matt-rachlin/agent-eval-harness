import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { format, formatDistanceToNowStrict, subDays, subHours } from "date-fns";
import { listAgentNames, listTraces } from "../api";
import type { TraceListItem } from "../types";
import DataTable, { type Column } from "../components/DataTable";
import Pagination from "../components/Pagination";

type TimeRange = "1h" | "6h" | "24h" | "7d" | "all";

const RANGES: { value: TimeRange; label: string }[] = [
  { value: "1h", label: "Last 1h" },
  { value: "6h", label: "Last 6h" },
  { value: "24h", label: "Last 24h" },
  { value: "7d", label: "Last 7d" },
  { value: "all", label: "All time" },
];

function sinceISO(range: TimeRange): string | undefined {
  const now = new Date();
  switch (range) {
    case "1h":
      return subHours(now, 1).toISOString();
    case "6h":
      return subHours(now, 6).toISOString();
    case "24h":
      return subHours(now, 24).toISOString();
    case "7d":
      return subDays(now, 7).toISOString();
    default:
      return undefined;
  }
}

const PAGE_SIZE = 50;

export default function Traces() {
  const [agentName, setAgentName] = useState<string>("");
  const [range, setRange] = useState<TimeRange>("24h");
  const [offset, setOffset] = useState(0);

  const since = useMemo(() => sinceISO(range), [range]);

  const agentsQuery = useQuery({
    queryKey: ["agentNames"],
    queryFn: listAgentNames,
  });

  const tracesQuery = useQuery({
    queryKey: ["traces", { agentName, since, offset }],
    queryFn: () =>
      listTraces({
        agent_name: agentName || undefined,
        since,
        limit: PAGE_SIZE,
        offset,
      }),
  });

  const columns: Column<TraceListItem>[] = [
    {
      key: "started_at",
      header: "Time",
      sortValue: (r) => Date.parse(r.started_at),
      render: (r) => (
        <div className="flex flex-col">
          <span title={r.started_at}>
            {format(new Date(r.started_at), "MMM d HH:mm:ss")}
          </span>
          <span className="text-[11px] text-zinc-500">
            {formatDistanceToNowStrict(new Date(r.started_at), {
              addSuffix: true,
            })}
          </span>
        </div>
      ),
    },
    {
      key: "agent_name",
      header: "Agent",
      sortValue: (r) => r.agent_name ?? "",
      render: (r) => r.agent_name ?? "—",
    },
    {
      key: "trace_id",
      header: "Trace",
      render: (r) => (
        <Link
          to={`/traces/${r.trace_id}`}
          className="font-mono text-xs text-sky-600 hover:underline dark:text-sky-400"
        >
          {r.trace_id.slice(0, 16)}…
        </Link>
      ),
    },
    {
      key: "duration_ms",
      header: "Duration",
      align: "right",
      sortValue: (r) => r.duration_ms,
      render: (r) => `${r.duration_ms.toFixed(0)} ms`,
    },
    {
      key: "span_count",
      header: "Spans",
      align: "right",
      sortValue: (r) => r.span_count,
      render: (r) => r.span_count,
    },
    {
      key: "status",
      header: "Status",
      render: (r) =>
        r.has_error ? (
          <span className="inline-flex items-center gap-1.5 text-rose-600 dark:text-rose-400">
            <span
              aria-hidden="true"
              className="h-2 w-2 rounded-full bg-rose-500"
            />
            error
          </span>
        ) : (
          <span className="inline-flex items-center gap-1.5 text-emerald-600 dark:text-emerald-400">
            <span
              aria-hidden="true"
              className="h-2 w-2 rounded-full bg-emerald-500"
            />
            ok
          </span>
        ),
    },
    {
      key: "evals",
      header: "Eval pass",
      align: "right",
      sortValue: (r) => r.eval_pass_rate ?? -1,
      render: (r) =>
        r.eval_count === 0 || r.eval_pass_rate === null ? (
          <span className="text-zinc-500">—</span>
        ) : (
          <span>
            {(r.eval_pass_rate * 100).toFixed(0)}%
            <span className="ml-1 text-[11px] text-zinc-500">
              ({r.eval_count})
            </span>
          </span>
        ),
    },
  ];

  const onFilterChange = () => setOffset(0);

  return (
    <section aria-labelledby="traces-heading" className="flex flex-col gap-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 id="traces-heading" className="text-lg font-semibold">
            Traces
          </h2>
          <p className="text-sm text-zinc-500">
            Ingested OTLP traces with online eval results.
          </p>
        </div>
        <div className="flex flex-wrap items-end gap-2">
          <label className="flex flex-col text-xs text-zinc-500">
            Agent
            <select
              value={agentName}
              onChange={(e) => {
                setAgentName(e.target.value);
                onFilterChange();
              }}
              className="mt-1 rounded border border-zinc-300 bg-white px-2 py-1 text-sm dark:border-zinc-700 dark:bg-zinc-900"
            >
              <option value="">All agents</option>
              {(agentsQuery.data ?? []).map((n) => (
                <option key={n} value={n}>
                  {n}
                </option>
              ))}
            </select>
          </label>
          <label className="flex flex-col text-xs text-zinc-500">
            Time range
            <select
              value={range}
              onChange={(e) => {
                setRange(e.target.value as TimeRange);
                onFilterChange();
              }}
              className="mt-1 rounded border border-zinc-300 bg-white px-2 py-1 text-sm dark:border-zinc-700 dark:bg-zinc-900"
            >
              {RANGES.map((r) => (
                <option key={r.value} value={r.value}>
                  {r.label}
                </option>
              ))}
            </select>
          </label>
        </div>
      </div>

      {tracesQuery.isError && (
        <div
          role="alert"
          className="rounded border border-rose-300 bg-rose-50 px-3 py-2 text-sm text-rose-800 dark:border-rose-800 dark:bg-rose-950/40 dark:text-rose-300"
        >
          Failed to load traces: {(tracesQuery.error as Error).message}
        </div>
      )}

      <DataTable
        columns={columns}
        rows={tracesQuery.data?.items ?? []}
        rowKey={(r) => r.trace_id}
        isLoading={tracesQuery.isLoading}
        emptyMessage={
          <div className="flex flex-col items-center gap-1">
            <span>No traces yet.</span>
            <span className="text-xs text-zinc-500">
              Point your agent's OTel HTTP exporter at this collector to start
              ingesting.
            </span>
          </div>
        }
      />

      <Pagination
        offset={offset}
        limit={PAGE_SIZE}
        total={tracesQuery.data?.total ?? 0}
        onChange={setOffset}
      />
    </section>
  );
}
