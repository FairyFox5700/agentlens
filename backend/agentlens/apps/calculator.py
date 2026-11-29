"""AST-restricted arithmetic evaluator (no names, calls, attributes or comprehension)."""
from __future__ import annotations

import ast
import operator as op
from typing import Any

_BIN = {ast.Add: op.add, ast.Sub: op.sub, ast.Mult: op.mul, ast.Div: op.truediv, ast.FloorDiv: op.floordiv,
        ast.Mod: op.mod, ast.Pow: op.pow}
_UN = {ast.UAdd: op.pos, ast.USub: op.neg}


class CalculatorError(ValueError):
    pass


def safe_eval(expression: str) -> float | int:
    if len(expression) > 200:
        raise CalculatorError("expression too long")
    try:
        tree = ast.parse(expression, mode="eval")
    except SyntaxError as e:
        raise CalculatorError("invalid expression") from e

    def ev(n: ast.AST) -> Any:
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool):
            return n.value
        if isinstance(n, ast.BinOp) and type(n.op) in _BIN:
            left, right = ev(n.left), ev(n.right)
            if isinstance(n.op, ast.Pow) and (abs(right) > 64 or abs(left) > 1e6):
                raise CalculatorError("exponent too large")
            fn: Any = _BIN[type(n.op)]
            return fn(left, right)
        if isinstance(n, ast.UnaryOp) and type(n.op) in _UN:
            ufn: Any = _UN[type(n.op)]
            return ufn(ev(n.operand))
        raise CalculatorError(f"disallowed syntax: {type(n).__name__}")

    try:
        return ev(tree)  # type: ignore[no-any-return]
    except ZeroDivisionError as e:
        raise CalculatorError("division by zero") from e


def fmt(v: float | int) -> str:
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return f"{v:g}" if isinstance(v, float) else str(v)
