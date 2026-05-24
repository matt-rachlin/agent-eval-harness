import { useMemo, useState } from "react";
import type { Span } from "../types";

interface SpanTimelineProps {
  spans: Span[];
}

interface Row {
  span: Span;
  depth: number;
  startMs: number;
  durationMs: number;
}

function buildRows(spans: Span[]): { rows: Row[]; totalMs: number } {
  if (spans.length === 0) return { rows: [], totalMs: 1 };
  const minNs = Math.min(...spans.map((s) => s.start_time_unix_nano));
  const maxNs = Math.max(...spans.map((s) => s.end_time_unix_nano));
  const totalMs = Math.max(1, (maxNs - minNs) / 1_000_000);
  const byParent = new Map<string | null, Span[]>();
  for (const s of spans) {
    const arr = byParent.get(s.parent_span_id) ?? [];
    arr.push(s);
    byParent.set(s.parent_span_id, arr);
  }
  for (const arr of byParent.values()) {
    arr.sort((a, b) => a.start_time_unix_nano - b.start_time_unix_nano);
  }
  const rows: Row[] = [];
  const visit = (parent: string | null, depth: number) => {
    const children = byParent.get(parent) ?? [];
    for (const span of children) {
      rows.push({
        span,
        depth,
        startMs: (span.start_time_unix_nano - minNs) / 1_000_000,
        durationMs:
          (span.end_time_unix_nano - span.start_time_unix_nano) / 1_000_000,
      });
      visit(span.span_id, depth + 1);
    }
  };
  visit(null, 0);
  // If some spans have a parent that isn't in the trace, render them as roots too.
  if (rows.length < spans.length) {
    const seen = new Set(rows.map((r) => r.span.span_id));
    for (const span of spans) {
      if (seen.has(span.span_id)) continue;
      rows.push({
        span,
        depth: 0,
        startMs: (span.start_time_unix_nano - minNs) / 1_000_000,
        durationMs:
          (span.end_time_unix_nano - span.start_time_unix_nano) / 1_000_000,
      });
    }
  }
  return { rows, totalMs };
}

function statusBg(status: Span["status_code"]): string {
  switch (status) {
    case "OK":
      return "bg-emerald-500/80";
    case "ERROR":
      return "bg-rose-500/85";
    default:
      return "bg-zinc-400/80 dark:bg-zinc-500/80";
  }
}

export default function SpanTimeline({ spans }: SpanTimelineProps) {
  const { rows, totalMs } = useMemo(() => buildRows(spans), [spans]);
  const [selected, setSelected] = useState<string | null>(null);
  const selectedSpan = useMemo(
    () => spans.find((s) => s.span_id === selected) ?? null,
    [spans, selected],
  );

  if (rows.length === 0) {
    return <p className="text-sm text-zinc-500">No spans in this trace.</p>;
  }

  return (
    <div className="flex flex-col gap-4 lg:flex-row">
      <div
        role="list"
        aria-label="Span waterfall"
        className="flex-1 overflow-x-auto rounded border border-zinc-200 bg-white dark:border-zinc-800 dark:bg-zinc-900"
      >
        <div className="min-w-[640px]">
          <div className="grid grid-cols-[18rem_1fr] border-b border-zinc-200 bg-zinc-100 px-3 py-2 text-xs font-medium uppercase tracking-wider text-zinc-500 dark:border-zinc-800 dark:bg-zinc-900/60">
            <div>Span</div>
            <div className="text-right">{totalMs.toFixed(1)} ms total</div>
          </div>
          <ul className="divide-y divide-zinc-100 dark:divide-zinc-800">
            {rows.map((row) => {
              const isActive = selected === row.span.span_id;
              const leftPct = (row.startMs / totalMs) * 100;
              const widthPct = Math.max(0.4, (row.durationMs / totalMs) * 100);
              return (
                <li key={row.span.span_id} role="listitem">
                  <button
                    type="button"
                    onClick={() => setSelected(row.span.span_id)}
                    aria-pressed={isActive}
                    aria-label={`Span ${row.span.name}, ${row.durationMs.toFixed(1)}ms`}
                    className={`grid w-full grid-cols-[18rem_1fr] items-center gap-2 px-3 py-2 text-left text-xs hover:bg-zinc-50 dark:hover:bg-zinc-900/60 ${
                      isActive ? "bg-zinc-100 dark:bg-zinc-800/60" : ""
                    }`}
                  >
                    <div
                      className="flex min-w-0 items-center gap-2"
                      style={{ paddingLeft: `${row.depth * 14}px` }}
                    >
                      <span
                        aria-hidden="true"
                        className={`h-2 w-2 shrink-0 rounded-full ${statusBg(row.span.status_code)}`}
                      />
                      <span className="truncate font-medium text-zinc-800 dark:text-zinc-100">
                        {row.span.name}
                      </span>
                      {row.span.tool_name && (
                        <span className="truncate text-zinc-500">
                          {row.span.tool_name}
                        </span>
                      )}
                    </div>
                    <div className="relative h-5">
                      <div
                        className={`absolute top-0 h-5 rounded ${statusBg(row.span.status_code)}`}
                        style={{ left: `${leftPct}%`, width: `${widthPct}%` }}
                        title={`${row.durationMs.toFixed(2)} ms`}
                      />
                      <span className="absolute right-1 top-0.5 text-[10px] text-zinc-500">
                        {row.durationMs.toFixed(1)} ms
                      </span>
                    </div>
                  </button>
                </li>
              );
            })}
          </ul>
        </div>
      </div>
      <aside
        aria-label="Span details"
        className="w-full shrink-0 rounded border border-zinc-200 bg-white p-3 dark:border-zinc-800 dark:bg-zinc-900 lg:w-96"
      >
        {selectedSpan ? (
          <div className="flex flex-col gap-2">
            <div>
              <div className="text-xs uppercase tracking-wider text-zinc-500">
                Span
              </div>
              <div className="font-medium">{selectedSpan.name}</div>
              <div className="font-mono text-[11px] text-zinc-500">
                {selectedSpan.span_id}
              </div>
            </div>
            <dl className="grid grid-cols-2 gap-x-3 gap-y-1 text-xs">
              <dt className="text-zinc-500">Status</dt>
              <dd>{selectedSpan.status_code}</dd>
              {selectedSpan.status_message && (
                <>
                  <dt className="text-zinc-500">Message</dt>
                  <dd className="break-words">{selectedSpan.status_message}</dd>
                </>
              )}
              {selectedSpan.tool_name && (
                <>
                  <dt className="text-zinc-500">Tool</dt>
                  <dd>{selectedSpan.tool_name}</dd>
                </>
              )}
              {selectedSpan.model && (
                <>
                  <dt className="text-zinc-500">Model</dt>
                  <dd>{selectedSpan.model}</dd>
                </>
              )}
              {selectedSpan.cost_usd !== null && (
                <>
                  <dt className="text-zinc-500">Cost</dt>
                  <dd>${selectedSpan.cost_usd.toFixed(4)}</dd>
                </>
              )}
            </dl>
            <div>
              <div className="mt-2 text-xs uppercase tracking-wider text-zinc-500">
                Attributes
              </div>
              <pre className="mt-1 max-h-72 overflow-auto rounded bg-zinc-100 p-2 text-[11px] dark:bg-zinc-950">
                {JSON.stringify(selectedSpan.attributes, null, 2)}
              </pre>
            </div>
          </div>
        ) : (
          <p className="text-sm text-zinc-500">Select a span to see attributes.</p>
        )}
      </aside>
    </div>
  );
}
