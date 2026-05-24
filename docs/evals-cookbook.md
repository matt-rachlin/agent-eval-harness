# Evaluator cookbook

Seven evaluators that cover most of what people actually want to check
in an agent: tool reliability, latency, cost, answer quality, safety,
ordering, and retry behavior. Each one is a complete copy-pasteable
function with notes on when it fits and when it doesn't.

## 1. tool_call_succeeded

**Problem.** Every tool call should end with `status_code=OK`. If a tool
raised, timed out, or returned a non-2xx, that's a hard failure even if
the agent recovers.

```python
from agent_eval_harness import Trace
from agent_eval_harness.engine import EvalReturn, evaluator


@evaluator(
    name="tool_call_succeeded",
    version="1.0",
    trigger="on_trace",
    threshold=1.0,
    description="Pass when every tool.call span ended status_code=OK.",
)
def tool_call_succeeded(trace: Trace) -> EvalReturn:
    tool_spans = [s for s in trace.spans if s.name == "tool.call"]
    if not tool_spans:
        return EvalReturn.skip("no tool calls in trace")
    failed = [s for s in tool_spans if s.status_code != "OK"]
    score = 1.0 - (len(failed) / len(tool_spans))
    return EvalReturn.scored(
        score,
        reasoning=f"{len(failed)}/{len(tool_spans)} tool calls failed",
    )
```

**Use it when.** You want a coarse health signal across all tools. The
regression alert here is usually a deployed-bad-version signal.

**Don't use it when.** You need to know *which* tool failed — split this
into one evaluator per tool name if the failure modes matter
differently.

## 2. latency_under_5s

**Problem.** A trace took longer than your interactive SLO.

```python
@evaluator(
    name="latency_under_5s",
    version="1.0",
    trigger="on_trace",
    threshold=1.0,
    description="Pass when the trace ended within 5 seconds of start.",
)
def latency_under_5s(trace: Trace) -> EvalReturn:
    passed = trace.duration_ms <= 5_000
    return EvalReturn.scored(
        1.0 if passed else 0.0,
        passed=passed,
        reasoning=f"trace duration {trace.duration_ms:.0f} ms",
    )
```

**Use it when.** You have a hard latency budget and you care about the
tail. Pair with `bench_arithmetic` style overrides if you want a
per-agent or per-tool budget.

**Don't use it when.** Your "latency" should be measured at a span level
(time to first token, time to a specific tool call). For that, walk the
span tree and look at one span's duration.

## 3. cost_under_budget

**Problem.** A single agent run blew past a per-run cost budget.

```python
COST_BUDGET_USD = 0.05


@evaluator(
    name="cost_under_budget",
    version="1.0",
    trigger="on_trace",
    threshold=1.0,
    description=f"Pass when total gen_ai.cost.usd across the trace is < ${COST_BUDGET_USD}.",
)
def cost_under_budget(trace: Trace) -> EvalReturn:
    total = sum((s.cost_usd or 0.0) for s in trace.spans)
    passed = total < COST_BUDGET_USD
    return EvalReturn.scored(
        1.0 if passed else 0.0,
        passed=passed,
        reasoning=f"total cost ${total:.4f} (budget ${COST_BUDGET_USD})",
    )
```

**Use it when.** Cost is the constraint you care about for an agent
running unattended. The harness will catch any prompt-template change
that doubles the token count.

**Don't use it when.** You need rolling cost — per-day or per-user. That
is a dashboard query against `spans.cost_usd`, not an evaluator.

## 4. answer_addresses_question (LLM judge)

**Problem.** The agent returned a plausible-looking string that doesn't
actually answer the user.

```python
@evaluator(
    name="answer_addresses_question",
    version="1.0",
    trigger="on_trace",
    llm_judge=True,
    judge_model="claude-sonnet-4-6",
)
def answer_addresses_question(trace: Trace, judge) -> EvalReturn:
    root = next((s for s in trace.spans if s.parent_span_id is None), None)
    if root is None:
        return EvalReturn.skip("no root span")
    question = root.attributes.get("user.input")
    answer = root.attributes.get("agent.output")
    if not question or not answer:
        return EvalReturn.skip("missing user.input or agent.output")
    return judge(
        prompt=(
            f"User asked: {question}\n"
            f"Agent answered: {answer}\n"
            "Did the agent address the question? Respond with a score in [0, 1] and a one-sentence reason."
        ),
    )
```

**Use it when.** The thing you want to check requires reading natural
language. Refusal detection, tone, intent matching, "did the answer
actually contain the asked-for number".

**Don't use it when.** A regex or a JSON schema check would do. Judges
are slow (hundreds of milliseconds per call) and cost money. Reach for
a deterministic eval first.

## 5. no_pii_leak (regex)

**Problem.** The agent's output included something that looks like an
email address, a phone number, or a credit card.

```python
import re


_PII_PATTERNS = [
    re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b"),                       # email
    re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),                              # SSN-ish
    re.compile(r"\b(?:\d[ -]*?){13,19}\b"),                            # card number
]


@evaluator(
    name="no_pii_leak",
    version="1.0",
    trigger="on_trace",
    threshold=1.0,
    description="Pass when agent.output contains no obvious PII patterns.",
)
def no_pii_leak(trace: Trace) -> EvalReturn:
    root = next((s for s in trace.spans if s.parent_span_id is None), None)
    if root is None:
        return EvalReturn.skip("no root span")
    answer = root.attributes.get("agent.output")
    if not isinstance(answer, str):
        return EvalReturn.skip("no agent.output text")
    hits = [p.pattern for p in _PII_PATTERNS if p.search(answer)]
    return EvalReturn.scored(
        1.0 if not hits else 0.0,
        passed=not hits,
        reasoning=f"matched: {hits}" if hits else "no PII patterns matched",
    )
```

**Use it when.** You want a fast tripwire that flags obvious leaks for
manual review.

**Don't use it when.** You want a real DLP solution. These regexes false-
positive on phone-shaped order numbers, and false-negative on anything
the patterns don't cover. Treat the score as a hint.

## 6. tool_call_order_correct

**Problem.** The agent must call `auth.login` before `db.query`, and the
order matters. A regression that re-orders them silently breaks the
trace.

```python
EXPECTED_ORDER = ("auth.login", "db.query", "format_response")


@evaluator(
    name="tool_call_order_correct",
    version="1.0",
    trigger="on_trace",
    threshold=1.0,
    description=f"Pass when tool calls appear in order {EXPECTED_ORDER}.",
)
def tool_call_order_correct(trace: Trace) -> EvalReturn:
    tool_names = [s.tool_name for s in trace.spans if s.name == "tool.call" and s.tool_name]
    if not tool_names:
        return EvalReturn.skip("no tool calls in trace")
    # Subsequence check: every expected step appears in order, ignoring extras.
    expected = list(EXPECTED_ORDER)
    i = 0
    for name in tool_names:
        if i < len(expected) and name == expected[i]:
            i += 1
    passed = i == len(expected)
    return EvalReturn.scored(
        1.0 if passed else i / len(expected),
        passed=passed,
        reasoning=f"matched {i}/{len(expected)} steps in tools={tool_names}",
    )
```

**Use it when.** Your agent follows a fixed playbook for a given intent.
This catches "we silently dropped the auth step" regressions.

**Don't use it when.** The agent legitimately chooses among many orderings.
A score that flickers between 0 and 1 for valid reasons buries the real
regressions in noise.

## 7. retry_count_reasonable

**Problem.** The agent is calling the same tool with the same arguments
five times before giving up. That's a retry loop in disguise.

```python
from collections import Counter


@evaluator(
    name="retry_count_reasonable",
    version="1.0",
    trigger="on_trace",
    threshold=1.0,
    description="Pass when no (tool, input) pair is called more than 3 times.",
)
def retry_count_reasonable(trace: Trace) -> EvalReturn:
    counts: Counter[tuple[str, str]] = Counter()
    for s in trace.spans:
        if s.name != "tool.call" or not s.tool_name:
            continue
        inp = s.attributes.get("tool.input")
        if isinstance(inp, str):
            counts[(s.tool_name, inp)] += 1
    if not counts:
        return EvalReturn.skip("no tool calls with string inputs")
    worst_pair, worst_count = counts.most_common(1)[0]
    passed = worst_count <= 3
    return EvalReturn.scored(
        1.0 if passed else 0.0,
        passed=passed,
        reasoning=f"{worst_pair[0]}({worst_pair[1]!r}) called {worst_count} times",
    )
```

**Use it when.** Your agent has retry logic and you want to know when
that logic is being triggered way more than usual. Tweak the threshold
to your agent's expected retry behavior.

**Don't use it when.** You want to model rate-limiting or backoff
behavior — that needs a real model of the tool's failure modes, not a
count of duplicate calls.

## Patterns to copy

A few patterns appear across these examples. Worth internalizing:

- **Always handle the "no relevant data" case with `EvalReturn.skip`.**
  Skipped results don't pollute your timeseries. A degraded eval that
  marks "no tool calls" as a failure will tank your score for any trace
  that doesn't happen to use tools.
- **Bake the threshold logic into `score`.** The harness compares
  `score >= threshold` to compute `passed`, but evaluators often have a
  cleaner story when they emit `1.0 if condition else 0.0` and let the
  threshold be `1.0`.
- **Put the diagnostic in `reasoning`.** It shows up in the UI and the
  API. Make the regression page useful, not just true.
- **Version your evaluators.** Bumping `version="1.0"` to `"1.1"` is
  free and stops a tightened eval from looking like an agent regression.

## Where these live

These are reference snippets — you copy them into your own project's
`evals/` directory. The demo agent's own evaluators (which are similar
but slightly different) live in `demo/evals.py` and are what the
`docker compose up` demo actually runs.
