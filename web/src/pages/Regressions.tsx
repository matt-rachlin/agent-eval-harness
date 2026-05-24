import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { format } from "date-fns";
import { listRegressions } from "../api";
import type { RegressionAlert } from "../types";

export default function Regressions() {
  const q = useQuery({ queryKey: ["regressions"], queryFn: listRegressions });

  return (
    <section className="flex flex-col gap-4">
      <div>
        <h2 className="text-lg font-semibold">Regressions</h2>
        <p className="text-sm text-zinc-500">
          Active regression alerts: significant score drops between the prior 7
          days and the last 7 days (Welch&apos;s t-test, p &lt; 0.05, |Δ| &gt;
          5%).
        </p>
      </div>

      {q.isLoading ? (
        <div className="grid gap-3 sm:grid-cols-2">
          {Array.from({ length: 2 }).map((_, i) => (
            <div
              key={i}
              className="h-40 animate-pulse rounded border border-zinc-200 bg-zinc-100 dark:border-zinc-800 dark:bg-zinc-900"
            />
          ))}
        </div>
      ) : q.isError ? (
        <div
          role="alert"
          className="rounded border border-rose-300 bg-rose-50 px-3 py-2 text-sm text-rose-800 dark:border-rose-800 dark:bg-rose-950/40 dark:text-rose-300"
        >
          Failed to load regressions: {(q.error as Error).message}
        </div>
      ) : (q.data ?? []).length === 0 ? (
        <div className="rounded border border-zinc-200 bg-white px-6 py-12 text-center dark:border-zinc-800 dark:bg-zinc-900">
          <p className="text-sm font-medium text-zinc-700 dark:text-zinc-300">
            No active regressions.
          </p>
          <p className="mt-1 text-xs text-zinc-500">
            All evals are within their baseline range.
          </p>
        </div>
      ) : (
        <div className="grid gap-3 sm:grid-cols-2">
          {(q.data ?? []).map((r) => (
            <RegressionCard key={r.eval_name} alert={r} />
          ))}
        </div>
      )}
    </section>
  );
}

function RegressionCard({ alert }: { alert: RegressionAlert }) {
  const deltaSign = alert.delta_pct < 0 ? "" : "+";
  const isDrop = alert.delta_pct < 0;
  return (
    <article className="rounded border border-zinc-200 bg-white p-4 dark:border-zinc-800 dark:bg-zinc-900">
      <header className="flex items-start justify-between gap-3">
        <div>
          <Link
            to={`/evals/${encodeURIComponent(alert.eval_name)}`}
            className="text-base font-semibold text-sky-700 hover:underline dark:text-sky-400"
          >
            {alert.eval_name}
          </Link>
          <p className="mt-0.5 text-xs text-zinc-500">
            Baseline {format(new Date(alert.baseline_window[0]), "MMM d")}–
            {format(new Date(alert.baseline_window[1]), "MMM d")} vs current{" "}
            {format(new Date(alert.current_window[0]), "MMM d")}–
            {format(new Date(alert.current_window[1]), "MMM d")}
          </p>
        </div>
        <span
          className={`inline-flex items-center rounded px-2 py-0.5 text-xs font-semibold ${
            isDrop
              ? "bg-rose-100 text-rose-800 dark:bg-rose-950/60 dark:text-rose-300"
              : "bg-emerald-100 text-emerald-800 dark:bg-emerald-950/60 dark:text-emerald-300"
          }`}
        >
          {deltaSign}
          {alert.delta_pct.toFixed(1)}%
        </span>
      </header>
      <dl className="mt-3 grid grid-cols-2 gap-x-6 gap-y-2 text-sm">
        <Stat label="Baseline mean" value={alert.baseline_mean.toFixed(3)} />
        <Stat label="Current mean" value={alert.current_mean.toFixed(3)} />
        <Stat
          label="p-value"
          value={alert.p_value.toExponential(2)}
          mono
        />
        <Stat
          label="n (baseline / current)"
          value={`${alert.n_baseline} / ${alert.n_current}`}
        />
      </dl>
      <div className="mt-3 flex items-center justify-between">
        <span
          className={`text-xs font-medium ${
            alert.is_significant
              ? "text-rose-600 dark:text-rose-400"
              : "text-zinc-500"
          }`}
        >
          {alert.is_significant ? "Significant" : "Not significant"}
        </span>
        <Link
          to={`/traces?agent=${encodeURIComponent(alert.eval_name)}`}
          className="text-xs text-sky-600 hover:underline dark:text-sky-400"
        >
          View affected traces →
        </Link>
      </div>
    </article>
  );
}

function Stat({
  label,
  value,
  mono,
}: {
  label: string;
  value: string;
  mono?: boolean;
}) {
  return (
    <div>
      <dt className="text-xs uppercase tracking-wider text-zinc-500">
        {label}
      </dt>
      <dd className={`mt-0.5 ${mono ? "font-mono text-xs" : ""}`}>{value}</dd>
    </div>
  );
}
