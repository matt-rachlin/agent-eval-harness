// Local development fixtures. Used when VITE_USE_FIXTURES=1.

import type {
  EvalDefinition,
  EvalResult,
  Paginated,
  RegressionAlert,
  TimeseriesPoint,
  Trace,
  TraceListItem,
} from "./types";

const T0 = Date.parse("2026-05-24T15:00:00Z");
const nsAt = (offsetMs: number) => (T0 + offsetMs) * 1_000_000;

export const FIXTURE_TRACE_A: Trace = {
  trace_id: "00000000000000000000000000000001",
  agent_name: "demo-agent",
  agent_run_id: "run-001",
  root_span_id: "aaaaaaaaaaaaaaa1",
  started_at: new Date(T0).toISOString(),
  ended_at: new Date(T0 + 1240).toISOString(),
  duration_ms: 1240,
  span_count: 5,
  spans: [
    {
      span_id: "aaaaaaaaaaaaaaa1",
      trace_id: "00000000000000000000000000000001",
      parent_span_id: null,
      name: "agent.run",
      start_time_unix_nano: nsAt(0),
      end_time_unix_nano: nsAt(1240),
      status_code: "OK",
      status_message: null,
      attributes: { "agent.name": "demo-agent", "user.input": "what is 7%3?" },
      agent_name: "demo-agent",
      agent_run_id: "run-001",
      tool_name: null,
      model: null,
      cost_usd: null,
      tokens_input: null,
      tokens_output: null,
    },
    {
      span_id: "aaaaaaaaaaaaaaa2",
      trace_id: "00000000000000000000000000000001",
      parent_span_id: "aaaaaaaaaaaaaaa1",
      name: "agent.step",
      start_time_unix_nano: nsAt(40),
      end_time_unix_nano: nsAt(640),
      status_code: "OK",
      status_message: null,
      attributes: {
        "gen_ai.request.model": "claude-sonnet-4-6",
        "gen_ai.cost.usd": 0.0042,
      },
      agent_name: "demo-agent",
      agent_run_id: "run-001",
      tool_name: null,
      model: "claude-sonnet-4-6",
      cost_usd: 0.0042,
      tokens_input: 412,
      tokens_output: 88,
    },
    {
      span_id: "aaaaaaaaaaaaaaa3",
      trace_id: "00000000000000000000000000000001",
      parent_span_id: "aaaaaaaaaaaaaaa2",
      name: "tool.call",
      start_time_unix_nano: nsAt(220),
      end_time_unix_nano: nsAt(310),
      status_code: "OK",
      status_message: null,
      attributes: { "agent.tool_name": "calculator", expression: "7%3" },
      agent_name: "demo-agent",
      agent_run_id: "run-001",
      tool_name: "calculator",
      model: null,
      cost_usd: null,
      tokens_input: null,
      tokens_output: null,
    },
    {
      span_id: "aaaaaaaaaaaaaaa4",
      trace_id: "00000000000000000000000000000001",
      parent_span_id: "aaaaaaaaaaaaaaa1",
      name: "agent.step",
      start_time_unix_nano: nsAt(680),
      end_time_unix_nano: nsAt(1180),
      status_code: "OK",
      status_message: null,
      attributes: { "gen_ai.request.model": "claude-sonnet-4-6" },
      agent_name: "demo-agent",
      agent_run_id: "run-001",
      tool_name: null,
      model: "claude-sonnet-4-6",
      cost_usd: 0.0031,
      tokens_input: 220,
      tokens_output: 64,
    },
    {
      span_id: "aaaaaaaaaaaaaaa5",
      trace_id: "00000000000000000000000000000001",
      parent_span_id: "aaaaaaaaaaaaaaa4",
      name: "tool.call",
      start_time_unix_nano: nsAt(820),
      end_time_unix_nano: nsAt(920),
      status_code: "OK",
      status_message: null,
      attributes: {
        "agent.tool_name": "summarize",
        text: "The answer is 2 (incorrect: should be 1)",
      },
      agent_name: "demo-agent",
      agent_run_id: "run-001",
      tool_name: "summarize",
      model: null,
      cost_usd: null,
      tokens_input: null,
      tokens_output: null,
    },
  ],
};

export const FIXTURE_TRACE_B: Trace = {
  trace_id: "00000000000000000000000000000002",
  agent_name: "demo-agent",
  agent_run_id: "run-002",
  root_span_id: "bbbbbbbbbbbbbbb1",
  started_at: new Date(T0 - 3 * 60_000).toISOString(),
  ended_at: new Date(T0 - 3 * 60_000 + 410).toISOString(),
  duration_ms: 410,
  span_count: 3,
  spans: [
    {
      span_id: "bbbbbbbbbbbbbbb1",
      trace_id: "00000000000000000000000000000002",
      parent_span_id: null,
      name: "agent.run",
      start_time_unix_nano: nsAt(-180_000),
      end_time_unix_nano: nsAt(-180_000 + 410),
      status_code: "ERROR",
      status_message: "tool web_search timed out",
      attributes: { "agent.name": "demo-agent" },
      agent_name: "demo-agent",
      agent_run_id: "run-002",
      tool_name: null,
      model: null,
      cost_usd: null,
      tokens_input: null,
      tokens_output: null,
    },
    {
      span_id: "bbbbbbbbbbbbbbb2",
      trace_id: "00000000000000000000000000000002",
      parent_span_id: "bbbbbbbbbbbbbbb1",
      name: "agent.step",
      start_time_unix_nano: nsAt(-180_000 + 30),
      end_time_unix_nano: nsAt(-180_000 + 380),
      status_code: "OK",
      status_message: null,
      attributes: {},
      agent_name: "demo-agent",
      agent_run_id: "run-002",
      tool_name: null,
      model: "claude-sonnet-4-6",
      cost_usd: 0.0021,
      tokens_input: 180,
      tokens_output: 40,
    },
    {
      span_id: "bbbbbbbbbbbbbbb3",
      trace_id: "00000000000000000000000000000002",
      parent_span_id: "bbbbbbbbbbbbbbb2",
      name: "tool.call",
      start_time_unix_nano: nsAt(-180_000 + 150),
      end_time_unix_nano: nsAt(-180_000 + 360),
      status_code: "ERROR",
      status_message: "timeout",
      attributes: { "agent.tool_name": "web_search", query: "weather sf" },
      agent_name: "demo-agent",
      agent_run_id: "run-002",
      tool_name: "web_search",
      model: null,
      cost_usd: null,
      tokens_input: null,
      tokens_output: null,
    },
  ],
};

const fixtureListItem = (
  t: Trace,
  evalPass: number | null,
  evalCount: number,
): TraceListItem => ({
  trace_id: t.trace_id,
  agent_name: t.agent_name,
  agent_run_id: t.agent_run_id,
  started_at: t.started_at,
  ended_at: t.ended_at,
  duration_ms: t.duration_ms,
  span_count: t.span_count,
  has_error: t.spans.some((s) => s.status_code === "ERROR"),
  eval_pass_rate: evalPass,
  eval_count: evalCount,
});

export const FIXTURE_TRACE_LIST: Paginated<TraceListItem> = {
  items: [
    fixtureListItem(FIXTURE_TRACE_A, 0.5, 2),
    fixtureListItem(FIXTURE_TRACE_B, 0, 1),
  ],
  total: 2,
  limit: 50,
  offset: 0,
};

export const FIXTURE_EVAL_RESULTS_A: EvalResult[] = [
  {
    id: "11111111-1111-1111-1111-111111111111",
    eval_name: "calculator_correctness",
    eval_version: "1.0",
    trace_id: FIXTURE_TRACE_A.trace_id,
    span_id: "aaaaaaaaaaaaaaa3",
    score: 0.0,
    passed: false,
    reasoning:
      "Expected 7 % 3 = 1 based on Python semantics; tool returned 2. Off-by-one error.",
    metadata: {},
    evaluated_at: new Date(T0 + 2000).toISOString(),
    execution_ms: 12.4,
  },
  {
    id: "22222222-2222-2222-2222-222222222222",
    eval_name: "tool_call_succeeded",
    eval_version: "1.0",
    trace_id: FIXTURE_TRACE_A.trace_id,
    span_id: null,
    score: 1.0,
    passed: true,
    reasoning: "0/2 tool calls failed",
    metadata: {},
    evaluated_at: new Date(T0 + 2100).toISOString(),
    execution_ms: 0.6,
  },
];

export const FIXTURE_EVAL_DEFS: EvalDefinition[] = [
  {
    name: "calculator_correctness",
    version: "1.0",
    description:
      "Pass if the calculator tool returns the mathematically correct result.",
    trigger: "on_trace",
    threshold: 1.0,
    llm_judge: false,
    module_path: "demo.evals.calculator_correctness",
  },
  {
    name: "tool_call_succeeded",
    version: "1.0",
    description: "Pass if every tool.call span ended with status_code=OK.",
    trigger: "on_trace",
    threshold: 1.0,
    llm_judge: false,
    module_path: "demo.evals.tool_call_succeeded",
  },
  {
    name: "answer_addresses_question",
    version: "1.0",
    description:
      "LLM-as-judge: did the agent's final answer address the user's question?",
    trigger: "on_trace",
    threshold: 0.7,
    llm_judge: true,
    module_path: "demo.evals.answer_addresses_question",
  },
];

export const FIXTURE_TIMESERIES: TimeseriesPoint[] = Array.from(
  { length: 24 * 7 },
  (_, i) => {
    const bucket = T0 - (24 * 7 - i) * 3_600_000;
    // Plant the bug halfway: score drops from ~0.95 to ~0.55.
    const dropAt = 24 * 4;
    const mean =
      i < dropAt
        ? 0.92 + (Math.sin(i / 3) * 0.04 + Math.random() * 0.04)
        : 0.55 + (Math.sin(i / 3) * 0.05 + Math.random() * 0.06);
    return {
      bucket_start: new Date(bucket).toISOString(),
      mean_score: Math.max(0, Math.min(1, mean)),
      count: 4 + Math.floor(Math.random() * 8),
    };
  },
);

export const FIXTURE_REGRESSIONS: RegressionAlert[] = [
  {
    eval_name: "calculator_correctness",
    baseline_window: [
      new Date(T0 - 14 * 86_400_000).toISOString(),
      new Date(T0 - 7 * 86_400_000).toISOString(),
    ],
    current_window: [
      new Date(T0 - 7 * 86_400_000).toISOString(),
      new Date(T0).toISOString(),
    ],
    baseline_mean: 0.93,
    current_mean: 0.57,
    delta_pct: -38.7,
    p_value: 0.0008,
    n_baseline: 142,
    n_current: 161,
    is_significant: true,
  },
];

export const FIXTURE_AGENT_NAMES = ["demo-agent", "research-agent"];
