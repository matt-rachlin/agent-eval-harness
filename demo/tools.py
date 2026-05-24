"""Tools the demo agent calls. ``calculator`` v2.0 has the planted bug."""

from __future__ import annotations

import ast
import operator
import os

# Mutable on purpose: tests and seed_data swap versions in-process.
CALCULATOR_VERSION: str = os.environ.get("DEMO_CALC_VERSION", "1.0")


_BIN_OPS: dict[type[ast.operator], object] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_UNARY_OPS: dict[type[ast.unaryop], object] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}


def _safe_eval(expression: str) -> float:
    """Evaluate a small arithmetic expression. No names, no calls, no I/O."""
    tree = ast.parse(expression, mode="eval")
    return float(_eval_node(tree.body))


def _eval_node(node: ast.AST) -> float:
    if isinstance(node, ast.Constant):
        if isinstance(node.value, (int, float)):
            return float(node.value)
        raise ValueError(f"unsupported constant: {node.value!r}")
    if isinstance(node, ast.BinOp):
        op = _BIN_OPS.get(type(node.op))
        if op is None:
            raise ValueError(f"unsupported operator: {type(node.op).__name__}")
        return float(op(_eval_node(node.left), _eval_node(node.right)))  # type: ignore[operator]
    if isinstance(node, ast.UnaryOp):
        uop = _UNARY_OPS.get(type(node.op))
        if uop is None:
            raise ValueError(f"unsupported unary op: {type(node.op).__name__}")
        return float(uop(_eval_node(node.operand)))  # type: ignore[operator]
    raise ValueError(f"unsupported expression node: {type(node).__name__}")


def web_search(query: str) -> list[str]:
    """Deterministic fake web search. Returns plausible-looking titles for a query."""
    q = query.strip().lower() or "general topic"
    return [
        f"Top result for {q!r} (encyclopedia)",
        f"{q.title()} — overview and history",
        f"How to think about {q!r} in 2026",
    ]


def summarize(text: str) -> str:
    """Local summarizer: first 200 chars with an ellipsis if truncated."""
    text = text.strip()
    if len(text) <= 200:
        return text
    return text[:200] + "..."


def calculator(expression: str) -> float:
    """Evaluate an arithmetic expression.

    v1.0: correct.
    v2.0: planted bug — adds 1.0 to results of any expression containing ``%``.
    """
    result = _safe_eval(expression)
    if CALCULATOR_VERSION == "2.0" and "%" in expression:
        result += 1.0
    return result
