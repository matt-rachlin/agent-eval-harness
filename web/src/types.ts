// Hand-written TypeScript types mirroring the Pydantic schema in
// src/agent_eval_harness/schema.py. Will be replaced by codegen from
// the C component's OpenAPI spec.

export type SpanStatus = "OK" | "ERROR" | "UNSET";

export interface Span {
  span_id: string;
  trace_id: string;
  parent_span_id: string | null;
  name: string;
  start_time_unix_nano: number;
  end_time_unix_nano: number;
  status_code: SpanStatus;
  status_message: string | null;
  attributes: Record<string, unknown>;
  agent_name: string | null;
  agent_run_id: string | null;
  tool_name: string | null;
  model: string | null;
  cost_usd: number | null;
  tokens_input: number | null;
  tokens_output: number | null;
}

export interface Trace {
  trace_id: string;
  spans: Span[];
  root_span_id: string | null;
  agent_name: string | null;
  agent_run_id: string | null;
  started_at: string;
  ended_at: string;
  duration_ms: number;
  span_count: number;
}

export interface TraceListItem {
  trace_id: string;
  agent_name: string | null;
  agent_run_id: string | null;
  started_at: string;
  ended_at: string;
  duration_ms: number;
  span_count: number;
  has_error: boolean;
  eval_pass_rate: number | null;
  eval_count: number;
}

export interface AgentRun {
  run_id: string;
  agent_name: string;
  started_at: string;
  ended_at: string | null;
  trace_ids: string[];
  metadata: Record<string, unknown>;
}

export interface EvalResult {
  id: string;
  eval_name: string;
  eval_version: string;
  trace_id: string;
  span_id: string | null;
  score: number;
  passed: boolean;
  reasoning: string | null;
  metadata: Record<string, unknown>;
  evaluated_at: string;
  execution_ms: number;
}

export type EvalTrigger = "on_trace" | "on_run" | "manual";

export interface EvalDefinition {
  name: string;
  version: string;
  description: string;
  trigger: EvalTrigger;
  threshold: number;
  llm_judge: boolean;
  module_path: string;
}

export interface RegressionAlert {
  eval_name: string;
  baseline_window: [string, string];
  current_window: [string, string];
  baseline_mean: number;
  current_mean: number;
  delta_pct: number;
  p_value: number;
  n_baseline: number;
  n_current: number;
  is_significant: boolean;
}

export interface TimeseriesPoint {
  bucket_start: string;
  mean_score: number;
  count: number;
}

export interface ListTracesParams {
  agent_name?: string;
  since?: string;
  until?: string;
  limit?: number;
  offset?: number;
}

export interface Paginated<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

export interface ReplayRequest {
  eval_name: string;
  since: string;
  until?: string;
}

export interface ReplayJob {
  job_id: string;
  status: "pending" | "running" | "complete" | "failed";
}
