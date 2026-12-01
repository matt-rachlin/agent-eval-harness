# Concepts

A working vocabulary for everything else in the docs. Most of these terms
come straight from OpenTelemetry; the eval-specific ones are introduced
where they appear.

## Span

A unit of work in your agent: one tool call, one LLM request, one planner
step. Spans are what your agent's OpenTelemetry SDK emits and what the
harness ingests. Each span has start and end nanosecond timestamps, a
parent span id, a status (`OK`, `ERROR`, `UNSET`), and an attribute bag.

The harness lifts a handful of well-known attributes off the bag into
dedicated columns so eval code can use them without dictionary lookups:

| Attribute (OTel)             | Field        |
|------------------------------|--------------|
| `agent.name`                 | `agent_name` |
| `agent.run_id`               | `agent_run_id` |
| `agent.tool_name`            | `tool_name`  |
| `gen_ai.request.model`       | `model`      |
| `gen_ai.cost.usd`            | `cost_usd`   |
| `gen_ai.usage.input_tokens`  | `tokens_input` |
| `gen_ai.usage.output_tokens` | `tokens_output` |

Everything else stays in `span.attributes` as a dict.

## Trace

The full tree of spans sharing one `trace_id`. Typically this is one
end-to-end agent invocation: the root span is the agent step, its
children are tool calls and LLM requests. The harness builds a `Trace`
summary on ingest (root span id, duration, span count, agent name) and
makes the full span list available on `GET /v1/traces/{trace_id}`.

```python
trace = await store.get_trace("abcd...")
print(trace.span_count, trace.duration_ms)
for span in trace.spans:
    print(span.name, span.status_code, span.duration_ms)
```

## Agent run

A higher-level grouping than a trace. One user task may produce several
traces (retry loops, multi-turn conversations, background tools fired off
in parallel). Group them by sharing the same `agent.run_id` attribute on
each span. The harness exposes the grouped view at `GET /v1/runs`.

You only need agent runs when your agent's logical "task" doesn't map
1:1 to a single trace. If it does, ignore agent runs entirely.

## Evaluator

A Python function decorated with `@evaluator` that takes a `Trace` and
returns an `EvalReturn`. Evaluators run automatically on every new trace
that matches their trigger (in v0.1, that's `on_trace`).

```python
from agent_eval_harness import Trace
from agent_eval_harness.engine import EvalReturn, evaluator


@evaluator(
    name="tool_call_succeeded",
    version="1.0",
    trigger="on_trace",
    threshold=1.0,
)
def tool_call_succeeded(trace: Trace) -> EvalReturn:
    tool_spans = [s for s in trace.spans if s.name == "tool.call"]
    if not tool_spans:
        return EvalReturn.skip("no tool calls in trace")
    failed = [s for s in tool_spans if s.status_code != "OK"]
    score = 1.0 - (len(failed) / len(tool_spans))
    return EvalReturn.scored(score, reasoning=f"{len(failed)}/{len(tool_spans)} failed")
```

The four `EvalReturn` constructors are `scored(score, ...)`, `passed_()`,
`failed()`, and `skip(reason)`. Skipped evals are not persisted. Scored
evals are persisted as `EvalResult` rows, with `passed = (score >= threshold)`.

Versions matter. When you tighten an evaluator, bump its `version`
(`"1.0"` → `"1.1"`). The harness keeps both as separate `eval_name +
eval_version` rows so the timeseries reflects when you changed the bar,
not just when the agent's behavior changed.

## Judge

An LLM call used inside an evaluator to score things you can't check
deterministically — "did the agent's answer address the question?",
"is the tool argument well-formed for this user intent?". Mark the
evaluator `llm_judge=True` and the runner injects a `judge` argument:

```python
@evaluator(
    name="answer_addresses_question",
    version="1.0",
    trigger="on_trace",
    llm_judge=True,
    judge_model="claude-sonnet-4-6",
)
def answer_addresses_question(trace: Trace, judge) -> EvalReturn:
    question = trace.spans[0].attributes.get("user.input")
    answer = trace.spans[0].attributes.get("agent.output")
    return judge(prompt=f"Q: {question}\nA: {answer}\nDid A address Q? Score 0-1 with reasoning.")
```

Judges are pluggable — see `engine/judges.py`. v0.1 ships adapters for
Anthropic, OpenAI, and Ollama. You configure which judge to use globally
when you boot the engine; the evaluator only declares "I want a judge".

## Online evals vs offline replay

Online evals run as new traces arrive: the eval engine drains an
async queue fed by the collector, dispatches evaluators in parallel,
and writes results back to the store. Latency from ingest to result is
typically a few milliseconds on a laptop.

Offline replay runs the same evaluators against historical traces. Use
it when you ship a new evaluator and want backfilled scores, or when you
fix a bug in an existing evaluator and want clean numbers across the
window. Trigger it through the CLI:

```bash
aeh replay --eval calculator_correctness --since 7d
```

Online is the default. Offline is the escape hatch.

## EvalResult

The persisted output of one evaluator on one trace. Fields:

| Field         | Meaning |
|---------------|---------|
| `id`          | UUID, auto-assigned. |
| `eval_name`   | The evaluator's name. |
| `eval_version`| Versioned so you can chart score over time despite eval edits. |
| `trace_id`    | The trace the eval ran on. |
| `score`       | 0.0 to 1.0. |
| `passed`      | `score >= threshold`. |
| `reasoning`   | Free-form explanation, often populated by judges. |
| `metadata`    | Eval-specific extra fields (e.g. mismatched expressions). |
| `evaluated_at`| When the eval ran, not when the trace happened. |
| `execution_ms`| Wall time for this one eval. |

Read them at `GET /v1/evals/{name}/results`.

## Regression alert

A statistical claim that one evaluator's score has dropped in the last
seven days vs the prior seven days, with three guards:

1. Welch's t-test `p < 0.05` (the drop is unlikely to be noise).
2. `|delta_pct| > 5%` (the drop is large enough to care about).
3. `n_current >= 30` (you have enough recent data to trust the mean).

Surface them at `GET /v1/regressions`. The dashboard shows them as a
sorted list and overlays the cutoff timestamp on the eval's timeseries
chart so you can see exactly when the score broke.

For the math, see `engine/regression.py`. For the design reasoning,
see [architecture.md](architecture.md#welchs-t-test-for-regression-detection).
