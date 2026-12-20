"""Safe three-valued evaluator for adapter exit-criteria expressions."""

from __future__ import annotations

import ast
import re
from typing import Any, Mapping

from adapters.base import AdapterError


def evaluate_expression(expression: str, values: Mapping[str, Any]) -> bool | None:
    normalized = re.sub(r"&&", " and ", expression)
    normalized = re.sub(r"\|\|", " or ", normalized)
    normalized = re.sub(r"(?<![A-Za-z0-9_])true(?![A-Za-z0-9_])", "True", normalized)
    normalized = re.sub(r"(?<![A-Za-z0-9_])false(?![A-Za-z0-9_])", "False", normalized)
    try:
        tree = ast.parse(normalized, mode="eval")
    except SyntaxError as exc:
        raise AdapterError(f"Invalid exit_criteria expression: {exc}") from exc
    return _eval(tree.body, values)


def evaluate_exit_criteria(
    expression: str, values: Mapping[str, Any]
) -> dict[str, Any]:
    outcome = evaluate_expression(expression, values)
    result = "pass" if outcome is True else "fail" if outcome is False else "unevaluated"
    return {"expression": expression, "result": result}


def _eval(node: ast.AST, values: Mapping[str, Any]) -> Any:
    if isinstance(node, ast.Constant):
        if isinstance(node.value, (bool, int, float)) or node.value is None:
            return node.value
        raise AdapterError("exit_criteria constants must be bool, number, or null")
    if isinstance(node, ast.Name):
        return values.get(node.id)
    if isinstance(node, ast.BoolOp):
        operands = [_eval(value, values) for value in node.values]
        if isinstance(node.op, ast.And):
            if any(value is False for value in operands):
                return False
            return None if any(value is None for value in operands) else all(operands)
        if any(value is True for value in operands):
            return True
        return None if any(value is None for value in operands) else any(operands)
    if isinstance(node, ast.Compare):
        left = _eval(node.left, values)
        if left is None:
            return None
        for operator, comparator in zip(node.ops, node.comparators):
            right = _eval(comparator, values)
            if right is None:
                return None
            try:
                if isinstance(operator, ast.Eq):
                    ok = left == right
                elif isinstance(operator, ast.NotEq):
                    ok = left != right
                elif isinstance(operator, ast.GtE):
                    ok = left >= right
                elif isinstance(operator, ast.Gt):
                    ok = left > right
                elif isinstance(operator, ast.LtE):
                    ok = left <= right
                elif isinstance(operator, ast.Lt):
                    ok = left < right
                else:
                    raise AdapterError("Unsupported comparison operator")
            except TypeError as exc:
                raise AdapterError(f"Type mismatch in exit_criteria: {exc}") from exc
            if not ok:
                return False
            left = right
        return True
    raise AdapterError(f"Unsupported expression node: {type(node).__name__}")
