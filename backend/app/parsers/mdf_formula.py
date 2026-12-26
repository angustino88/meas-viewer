"""Formulas in MDF files that turn raw values into physical ones, for example `X * 0.5 + 40`.

A formula is a text in a file that anybody can have made. asammdf gives it to numexpr, which uses
`eval`, and shows the raw values as if they were physical ones when that fails. So it is calculated
here instead: only the few node types below are accepted, and nothing is ever given to `eval`.
"""

import ast
import logging
import operator

import numpy as np
from asammdf.blocks import v2_v3_blocks, v4_blocks
from asammdf.blocks import v2_v3_constants as v3
from asammdf.blocks import v4_constants as v4

log = logging.getLogger(__name__)

MAX_LENGTH = 2000
# asammdf writes each x as X, also the one in "exp". So capital letters mean nothing here.
CONSTANTS = {"inf": np.inf, "nan": np.nan, "pi": np.pi}

FUNCTIONS = {
    "abs": np.abs, "sqrt": np.sqrt, "exp": np.exp, "expm1": np.expm1,
    "ln": np.log, "log": np.log, "log10": np.log10, "log1p": np.log1p,
    "sin": np.sin, "cos": np.cos, "tan": np.tan,
    "asin": np.arcsin, "acos": np.arccos, "atan": np.arctan,
    "arcsin": np.arcsin, "arccos": np.arccos, "arctan": np.arctan,
    "sinh": np.sinh, "cosh": np.cosh, "tanh": np.tanh,
    "arcsinh": np.arcsinh, "arccosh": np.arccosh, "arctanh": np.arctanh,
    "floor": np.floor, "ceil": np.ceil,
}  # fmt: skip
OF_TWO = {"pow": np.power, "atan2": np.arctan2, "arctan2": np.arctan2, "fmod": np.fmod}

BINARY = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.Div: np.true_divide, ast.Mod: np.fmod, ast.Pow: np.power,
}  # fmt: skip
BITS = {
    ast.BitAnd: operator.and_, ast.BitOr: operator.or_, ast.BitXor: operator.xor,
    ast.LShift: np.left_shift, ast.RShift: np.right_shift,
}  # fmt: skip
COMPARE = {
    ast.Lt: operator.lt, ast.LtE: operator.le, ast.Gt: operator.gt,
    ast.GtE: operator.ge, ast.Eq: operator.eq, ast.NotEq: operator.ne,
}  # fmt: skip


class NotSupported(ValueError):
    """Something in the formula is not known here."""


def _real(x) -> np.ndarray:
    return np.asarray(x, "float64")


def _whole(x) -> np.ndarray:
    """For operators on bits. Whole numbers stay exact, also those that a float cannot hold."""
    x = np.asarray(x)
    if x.dtype.kind == "f" and not np.all((np.abs(x) < 2.0**63) & (x == np.floor(x))):
        raise NotSupported("bits of a number that is not whole")
    if x.dtype.kind == "u" and x.size and x.max() >= 2**63:
        raise NotSupported("bits of a number above 63 bits")
    return x.astype("int64")


def _value(node: ast.AST, x: np.ndarray):
    match node:
        case ast.Constant(value=int() | float() as number) if not isinstance(number, bool):
            small = isinstance(number, int) and number < 2**63
            return np.int64(number) if small else np.float64(number)
        case ast.Name(id=name) if name.lower() in ("x", "x1"):
            return x
        case ast.Name(id=name) if name.lower() in CONSTANTS:
            return CONSTANTS[name.lower()]
        case ast.UnaryOp(op=ast.USub(), operand=a):
            return -_real(_value(a, x))
        case ast.UnaryOp(op=ast.UAdd(), operand=a):
            return _value(a, x)
        case ast.UnaryOp(op=ast.Invert(), operand=a):
            a = np.asarray(_value(a, x))
            return ~(a if a.dtype.kind == "b" else _whole(a))
        case ast.BinOp(left=a, op=op, right=b) if type(op) in BINARY:
            return BINARY[type(op)](_real(_value(a, x)), _real(_value(b, x)))
        case ast.BinOp(left=a, op=op, right=b) if type(op) in BITS:
            a, b = np.asarray(_value(a, x)), np.asarray(_value(b, x))
            if a.dtype.kind == b.dtype.kind == "b":  # (X > 1) & (X < 5)
                return BITS[type(op)](a, b)
            return BITS[type(op)](_whole(a), _whole(b))
        case ast.Compare(left=a, ops=[op], comparators=[b]) if type(op) in COMPARE:
            return COMPARE[type(op)](_value(a, x), _value(b, x))
        case ast.Call(func=ast.Name(id=name), args=args, keywords=[]):
            name, values = name.lower(), [_value(a, x) for a in args]
            if name == "where" and len(values) == 3:
                return np.where(np.asarray(values[0]) != 0, _real(values[1]), _real(values[2]))
            f = {1: FUNCTIONS, 2: OF_TWO}.get(len(values), {}).get(name)
            if f:
                return f(*map(_real, values))
    raise NotSupported(ast.unparse(node)[:100])


def evaluate(formula: str, x: np.ndarray) -> np.ndarray:
    """A value for each of `x`. NotSupported when the formula cannot be calculated."""
    if len(formula) > MAX_LENGTH:
        raise NotSupported("too long")
    try:
        with np.errstate(all="ignore"):
            result = _value(ast.parse(formula.strip(), mode="eval").body, x)
    except NotSupported:
        raise
    except (SyntaxError, ValueError, TypeError, OverflowError, RecursionError, MemoryError) as exc:
        raise NotSupported(str(exc)[:100]) from exc
    return np.array(np.broadcast_to(result, x.shape))


def _formula(conversion) -> str | None:
    """None for the other kinds of conversions, which have only numbers and texts."""
    if conversion is None:
        return None
    if isinstance(conversion, v2_v3_blocks.ChannelConversion):
        if conversion.conversion_type != v3.CONVERSION_TYPE_FORMULA:
            return None
        # asammdf makes "eX1p(X1)" of "exp(X)", so the text of the file is read again.
        return conversion.formula_field.split(b"\0")[0].decode("latin-1")
    return conversion.formula if conversion.conversion_type == v4.CONVERSION_TYPE_ALG else None


def supported(conversion) -> bool:
    formula = _formula(conversion)
    if formula is None:
        return True
    try:
        evaluate(formula, np.ones(1, "int64"))
    except NotSupported as exc:
        log.info("The formula %r in a file is not supported: %s", formula[:200], exc)
        return False
    return True


def _guard(block: type) -> None:
    """All of asammdf converts with this method, also the time and conversions in conversions."""
    original = block.convert

    def convert(self, values, *args, **kwargs):
        formula = _formula(self)
        if formula is None:
            return original(self, values, *args, **kwargs)
        x = np.asarray(values)
        if x.dtype.kind not in "iufb":  # a structure, which is not shown
            return values
        try:
            result = evaluate(formula, x)
        except NotSupported:  # never the raw values: they would look like physical ones
            result = np.full(x.shape, np.nan)
        return result if x.ndim else result[()]

    block.convert = convert


_guard(v2_v3_blocks.ChannelConversion)
_guard(v4_blocks.ChannelConversion)
