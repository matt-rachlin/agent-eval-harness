"""Pre-canned questions for the demo agent.

Each scenario names the tool(s) the agent should pick (deterministically, by
keyword match in :mod:`demo.agent`) and the expected calculator input/output
when ``calculator`` is involved. ``expected_result`` is the v1.0 (correct)
answer — the v2.0 bug adds 1.0 when the expression contains ``%``.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Scenario:
    question: str
    tool: str  # "calculator" | "web_search" | "summarize"
    calc_expression: str | None = None
    expected_result: float | None = None


SCENARIOS: tuple[Scenario, ...] = (
    Scenario("what is 10 % 3 plus 2", "calculator", "10 % 3 + 2", 3.0),
    Scenario("compute 17 % 5", "calculator", "17 % 5", 2.0),
    Scenario("what is 100 % 7", "calculator", "100 % 7", 2.0),
    Scenario("calculate 2 + 2", "calculator", "2 + 2", 4.0),
    Scenario("what is 12 times 11", "calculator", "12 * 11", 132.0),
    Scenario("compute 144 / 12", "calculator", "144 / 12", 12.0),
    Scenario("calculate 2 ** 10", "calculator", "2 ** 10", 1024.0),
    Scenario("search for the capital of France", "web_search"),
    Scenario("look up python decorators", "web_search"),
    Scenario("find papers on transformer scaling laws", "web_search"),
    Scenario("summarize the following: " + "lorem ipsum " * 40, "summarize"),
    Scenario("summarize this short text: hello world", "summarize"),
)


CALCULATOR_GOLD: dict[str, float] = {
    s.calc_expression: s.expected_result
    for s in SCENARIOS
    if s.calc_expression is not None and s.expected_result is not None
}
