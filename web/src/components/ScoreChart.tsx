import { useMemo } from "react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { format } from "date-fns";
import type { TimeseriesPoint } from "../types";

interface ScoreChartProps {
  data: TimeseriesPoint[];
  threshold?: number;
}

interface ChartPoint {
  ts: number;
  score: number;
  count: number;
}

export default function ScoreChart({ data, threshold }: ScoreChartProps) {
  const points: ChartPoint[] = useMemo(
    () =>
      data
        .map((p) => ({
          ts: Date.parse(p.bucket_start),
          score: p.mean_score,
          count: p.count,
        }))
        .sort((a, b) => a.ts - b.ts),
    [data],
  );

  if (points.length === 0) {
    return (
      <div className="flex h-64 items-center justify-center text-sm text-zinc-500">
        No data in this window.
      </div>
    );
  }

  return (
    <div className="h-64 w-full">
      <ResponsiveContainer width="100%" height="100%">
        <LineChart
          data={points}
          margin={{ top: 8, right: 16, bottom: 4, left: 0 }}
        >
          <CartesianGrid
            strokeDasharray="3 3"
            stroke="currentColor"
            className="text-zinc-200 dark:text-zinc-800"
          />
          <XAxis
            dataKey="ts"
            type="number"
            domain={["dataMin", "dataMax"]}
            scale="time"
            tickFormatter={(v: number) => format(v, "MMM d HH:mm")}
            stroke="currentColor"
            className="text-zinc-500"
            tick={{ fontSize: 11 }}
          />
          <YAxis
            domain={[0, 1]}
            tickFormatter={(v: number) => v.toFixed(1)}
            stroke="currentColor"
            className="text-zinc-500"
            tick={{ fontSize: 11 }}
            width={36}
          />
          <Tooltip
            contentStyle={{
              backgroundColor: "rgba(24,24,27,0.95)",
              border: "1px solid rgba(82,82,91,0.6)",
              color: "#fafafa",
              fontSize: 12,
            }}
            labelFormatter={(v) => format(Number(v), "MMM d HH:mm")}
            formatter={(value: unknown, name: string) => {
              if (name === "score")
                return [Number(value).toFixed(3), "Mean score"];
              return [String(value), name];
            }}
          />
          {threshold !== undefined && (
            <Line
              type="monotone"
              data={points.map((p) => ({ ts: p.ts, score: threshold }))}
              dataKey="score"
              stroke="#a1a1aa"
              strokeDasharray="4 4"
              dot={false}
              isAnimationActive={false}
              name="threshold"
            />
          )}
          <Line
            type="monotone"
            dataKey="score"
            stroke="#0ea5e9"
            strokeWidth={2}
            dot={false}
            isAnimationActive={false}
            name="score"
          />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}
