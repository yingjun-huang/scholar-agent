"""Bounded Decimal AST safe calculator ported from policy-rag-github."""

from __future__ import annotations

import ast
import re
from decimal import Decimal, DecimalException, localcontext

_NUMBER = re.compile(r"\d+(?:\.\d+)?")
_MAX_VALUE = Decimal("1000000000000")


class CalculationError(ValueError):
    pass


def evaluate_safe_arithmetic(expression: str) -> str:
    """Safely evaluate basic arithmetic (+,-,*,/,min,max,abs,round) using Decimal without eval()."""
    if not isinstance(expression, str) or not 1 <= len(expression.strip()) <= 256:
        raise CalculationError("表达式长度必须在 1 到 256 个字符之间")
    expr = expression.strip()
    try:
        tree = ast.parse(expr, mode="eval")
    except (SyntaxError, RecursionError) as exc:
        raise CalculationError("算术表达式语法错误") from exc

    if sum(1 for _ in ast.walk(tree)) > 64:
        raise CalculationError("表达式过于复杂")

    def checked(val: Decimal) -> Decimal:
        if not val.is_finite() or abs(val) > _MAX_VALUE:
            raise CalculationError("计算结果超出支持数值范围")
        return val

    def visit(node: ast.AST) -> Decimal:
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            literal = ast.get_source_segment(expr, node) or str(node.value)
            if not _NUMBER.fullmatch(literal):
                raise CalculationError("仅支持十进制数字字面量")
            return checked(Decimal(literal))
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            operand = visit(node.operand)
            return checked(operand if isinstance(node.op, ast.UAdd) else -operand)
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)):
            left, right = visit(node.left), visit(node.right)
            if isinstance(node.op, ast.Add):
                return checked(left + right)
            if isinstance(node.op, ast.Sub):
                return checked(left - right)
            if isinstance(node.op, ast.Mult):
                return checked(left * right)
            return checked(left / right)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and not node.keywords:
            fname = node.func.id
            if fname not in {"min", "max", "abs", "round"} or not 1 <= len(node.args) <= 8:
                raise CalculationError(f"不支持函数 {fname}")
            args = [visit(a) for a in node.args]
            if fname == "abs":
                if len(args) != 1:
                    raise CalculationError("abs 仅接受 1 个参数")
                return checked(abs(args[0]))
            if fname == "round":
                ndigits = int(args[1]) if len(args) >= 2 else 2
                return checked(round(args[0], ndigits))
            return checked(min(args) if fname == "min" else max(args))
        raise CalculationError("包含不支持的算术操作")

    try:
        with localcontext() as ctx:
            ctx.prec = 28
            res = visit(tree.body)
            norm = res.normalize()
            return format(norm, "f")
    except DecimalException as exc:
        raise CalculationError("算术计算失败（含除零检查）") from exc
