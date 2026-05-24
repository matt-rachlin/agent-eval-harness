import type {
  EvalDefinition,
  EvalResult,
  ListTracesParams,
  Paginated,
  RegressionAlert,
  ReplayJob,
  ReplayRequest,
  TimeseriesPoint,
  Trace,
  TraceListItem,
} from "./types";
import {
  FIXTURE_AGENT_NAMES,
  FIXTURE_EVAL_DEFS,
  FIXTURE_EVAL_RESULTS_A,
  FIXTURE_REGRESSIONS,
  FIXTURE_TIMESERIES,
  FIXTURE_TRACE_A,
  FIXTURE_TRACE_B,
  FIXTURE_TRACE_LIST,
} from "./_fixtures";

export const API_BASE: string =
  import.meta.env.VITE_API_BASE ?? "http://localhost:8000";

export const USE_FIXTURES: boolean =
  import.meta.env.VITE_USE_FIXTURES === "1" ||
  import.meta.env.VITE_USE_FIXTURES === "true";

class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function request<T>(
  path: string,
  init?: RequestInit & { query?: Record<string, string | number | undefined> },
): Promise<T> {
  const url = new URL(path.startsWith("http") ? path : `${API_BASE}${path}`);
  if (init?.query) {
    for (const [k, v] of Object.entries(init.query)) {
      if (v !== undefined && v !== null && v !== "") {
        url.searchParams.set(k, String(v));
      }
    }
  }
  const res = await fetch(url.toString(), {
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
    ...init,
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = (await res.json()) as { detail?: string; message?: string };
      detail = body.detail ?? body.message ?? detail;
    } catch {
      // ignore
    }
    throw new ApiError(`${res.status} ${detail}`, res.status);
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

// Simulate a tiny network delay for fixtures so loading states render.
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

export async function listTraces(
  params: ListTracesParams = {},
): Promise<Paginated<TraceListItem>> {
  if (USE_FIXTURES) {
    await sleep(120);
    const items = FIXTURE_TRACE_LIST.items.filter((t) => {
      if (params.agent_name && t.agent_name !== params.agent_name) return false;
      if (params.since && Date.parse(t.started_at) < Date.parse(params.since))
        return false;
      return true;
    });
    return {
      items,
      total: items.length,
      limit: params.limit ?? 50,
      offset: params.offset ?? 0,
    };
  }
  return request<Paginated<TraceListItem>>("/v1/traces", {
    query: {
      agent_name: params.agent_name,
      since: params.since,
      until: params.until,
      limit: params.limit ?? 50,
      offset: params.offset ?? 0,
    },
  });
}

export async function listAgentNames(): Promise<string[]> {
  if (USE_FIXTURES) {
    await sleep(40);
    return FIXTURE_AGENT_NAMES;
  }
  // Convention: API returns a small helper endpoint, fall back to deriving
  // from the traces list if it 404s.
  try {
    return await request<string[]>("/v1/traces/agents");
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) {
      const page = await listTraces({ limit: 200 });
      return Array.from(
        new Set(
          page.items
            .map((t) => t.agent_name)
            .filter((n): n is string => Boolean(n)),
        ),
      ).sort();
    }
    throw e;
  }
}

export async function getTrace(trace_id: string): Promise<Trace> {
  if (USE_FIXTURES) {
    await sleep(120);
    if (trace_id === FIXTURE_TRACE_A.trace_id) return FIXTURE_TRACE_A;
    if (trace_id === FIXTURE_TRACE_B.trace_id) return FIXTURE_TRACE_B;
    throw new ApiError("trace not found", 404);
  }
  return request<Trace>(`/v1/traces/${encodeURIComponent(trace_id)}`);
}

export async function getTraceEvals(trace_id: string): Promise<EvalResult[]> {
  if (USE_FIXTURES) {
    await sleep(80);
    if (trace_id === FIXTURE_TRACE_A.trace_id) return FIXTURE_EVAL_RESULTS_A;
    return [];
  }
  return request<EvalResult[]>(
    `/v1/traces/${encodeURIComponent(trace_id)}/evals`,
  );
}

export async function listEvals(): Promise<EvalDefinition[]> {
  if (USE_FIXTURES) {
    await sleep(80);
    return FIXTURE_EVAL_DEFS;
  }
  return request<EvalDefinition[]>("/v1/evals");
}

export async function getEvalResults(
  eval_name: string,
  params: { limit?: number; since?: string } = {},
): Promise<EvalResult[]> {
  if (USE_FIXTURES) {
    await sleep(80);
    return FIXTURE_EVAL_RESULTS_A.filter((r) => r.eval_name === eval_name);
  }
  return request<EvalResult[]>(
    `/v1/evals/${encodeURIComponent(eval_name)}/results`,
    { query: params },
  );
}

export async function getEvalTimeseries(
  eval_name: string,
  params: { since?: string; bucket_seconds?: number } = {},
): Promise<TimeseriesPoint[]> {
  if (USE_FIXTURES) {
    await sleep(100);
    return FIXTURE_TIMESERIES.map((p) => ({ ...p })).filter((p) => {
      if (params.since) return Date.parse(p.bucket_start) >= Date.parse(params.since);
      return true;
    });
  }
  return request<TimeseriesPoint[]>(
    `/v1/evals/${encodeURIComponent(eval_name)}/timeseries`,
    { query: { since: params.since, bucket_seconds: params.bucket_seconds } },
  );
}

export async function listRegressions(): Promise<RegressionAlert[]> {
  if (USE_FIXTURES) {
    await sleep(80);
    return FIXTURE_REGRESSIONS;
  }
  return request<RegressionAlert[]>("/v1/regressions");
}

export async function triggerReplay(body: ReplayRequest): Promise<ReplayJob> {
  if (USE_FIXTURES) {
    await sleep(40);
    return { job_id: "fixture-job-1", status: "pending" };
  }
  return request<ReplayJob>("/v1/replay", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export { ApiError };
