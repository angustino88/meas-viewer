"""Formulas of computed signals, for example `EngineSpeed * EngineTorque / 9549`.

A formula is parsed into a syntax tree of which only the few node types below are
accepted. Nothing is ever given to `eval`.

Signals keep their own sample times as long as possible. Two signals are only brought
together where an operator needs both: the result has the sample times of the one with
more samples, and the other one is held, as for probes and events. `derivative` and
`integral` therefore always see the samples that were really recorded.
"""

import ast
import operator
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

MAX_LENGTH = 2000
CONSTANTS = {"pi": np.pi, "e": np.e}


class FormulaError(ValueError):
    """The formula is wrong. The message is for the user."""


@dataclass
class Series:
    t: np.ndarray  # int64, ns, sorted
    v: np.ndarray  # float64, NaN where invalid


Value = Series | float


def held(s: Series, t: np.ndarray) -> np.ndarray:
    """The last value at or before each time, NaN outside the samples."""
    if not len(s.t):
        return np.full(len(t), np.nan)
    at = np.searchsorted(s.t, t, side="right") - 1
    return np.where((at < 0) | (t > s.t[-1]), np.nan, s.v[at])


def align(values: list[Value]) -> tuple[np.ndarray | None, list]:
    """All values at common sample times, which are None when there are only numbers."""
    series = [x for x in values if isinstance(x, Series)]
    if not series:
        return None, values
    finest = max(series, key=lambda x: len(x.t))
    others = [x for x in series if x.t is not finest.t and len(x.t)]
    t = finest.t
    if others and len(t):
        # Only where all signals exist: before that, there is nothing to calculate with.
        first = np.searchsorted(t, max(x.t[0] for x in others), side="left")
        last = np.searchsorted(t, min(x.t[-1] for x in others), side="right")
        if first > 0 or last < len(t):
            t = t[first:last]
    result = []
    for x in values:
        if not isinstance(x, Series) or x.t is t:
            result.append(x.v if isinstance(x, Series) else x)
        elif x.t is finest.t:
            result.append(x.v[first:last])
        else:
            result.append(held(x, t))
    return t, result


def _apply(f: Callable, *values: Value) -> Value:
    t, aligned = align(list(values))
    with np.errstate(all="ignore"):
        result = f(*aligned)
    return float(result) if t is None else Series(t, np.asarray(result, "float64"))


def _truth(f: Callable) -> Callable:
    """1 or 0, and invalid where an input is invalid."""

    def apply(*values):
        bad = np.logical_or.reduce(np.broadcast_arrays(*[np.isnan(v) for v in values]))
        return np.where(bad, np.nan, np.asarray(f(*values), "float64"))

    return apply


def _signal(name: str, x: Value) -> Series:
    if not isinstance(x, Series):
        raise FormulaError(f"{name} needs a signal, not a number.")
    return x


def _derivative(x: Value) -> Series:
    x = _signal("derivative", x)
    if len(x.t) < 2:
        return Series(x.t, np.full(len(x.t), np.nan))
    dt = np.diff(x.t) / 1e9
    with np.errstate(all="ignore"):
        slope = np.where(dt > 0, np.diff(x.v) / dt, np.nan)
    return Series(x.t, np.r_[slope[:1], slope])


def _integral(x: Value) -> Series:
    """Trapezoids. Invalid samples add nothing."""
    x = _signal("integral", x)
    if not len(x.t):
        return x
    area = (x.v[1:] + x.v[:-1]) / 2 * (np.diff(x.t) / 1e9)
    return Series(x.t, np.r_[0.0, np.cumsum(np.nan_to_num(area))])


def _mean(x: Value, seconds: Value) -> Series:
    """Mean of the samples in a window around each sample, so that nothing is delayed."""
    x = _signal("mean", x)
    if isinstance(seconds, Series) or not 0 < seconds < 1e9:
        raise FormulaError("mean needs a window in seconds, for example mean(Speed, 0.5).")
    half = int(seconds * 1e9 / 2)
    low = np.searchsorted(x.t, x.t - half, side="left")
    high = np.searchsorted(x.t, x.t + half, side="right")
    good = np.isfinite(x.v)
    # Relative to one value, which keeps the sum small and therefore exact.
    base = x.v[good][0] if good.any() else 0.0
    total = np.r_[0.0, np.cumsum(np.where(good, x.v - base, 0.0))]
    count = np.r_[0, np.cumsum(good)]
    with np.errstate(all="ignore"):
        result = base + (total[high] - total[low]) / (count[high] - count[low])
    return Series(x.t, result)


def _delta(x: Value) -> Series:
    x = _signal("delta", x)
    return Series(x.t, np.r_[np.nan, np.diff(x.v)][: len(x.t)])


def _cycle_time(x: Value) -> Series:
    x = _signal("cycle_time", x)
    return Series(x.t, np.r_[np.nan, np.diff(x.t) / 1e9][: len(x.t)])


def _starts(x: Series) -> tuple[np.ndarray, np.ndarray]:
    """Where a condition is true, and the samples at which it becomes true."""
    true = np.isfinite(x.v) & (x.v != 0)
    return true, true & ~np.r_[False, true[:-1]][: len(true)]


def _true_for(x: Value) -> Series:
    """Seconds since the condition became true, 0 while it is not."""
    x = _signal("true_for", x)
    if not len(x.t):
        return x
    true, starts = _starts(x)
    since = np.maximum.accumulate(np.where(starts, np.arange(len(x.t)), 0))
    lasted = np.where(true, (x.t - x.t[since]) / 1e9, 0.0)
    return Series(x.t, np.where(np.isnan(x.v), np.nan, lasted))


def _count_true(x: Value) -> Series:
    """How many times the condition has become true so far."""
    x = _signal("count_true", x)
    return Series(x.t, np.cumsum(_starts(x)[1]).astype("float64"))


def _where(condition, a, b):
    return np.where(np.isnan(condition), np.nan, np.where(np.asarray(condition) != 0, a, b))


def _plain(f: Callable) -> Callable:
    return lambda *values: _apply(f, *values)


# name -> (smallest and largest number of arguments, function)
FUNCTIONS: dict[str, tuple[int, int, Callable]] = {
    **{
        name: (1, 1, _plain(f))
        for name, f in {
            "abs": np.abs, "sqrt": np.sqrt, "exp": np.exp, "log": np.log, "log10": np.log10,
            "sin": np.sin, "cos": np.cos, "tan": np.tan, "asin": np.arcsin, "acos": np.arccos,
            "atan": np.arctan, "floor": np.floor, "ceil": np.ceil, "round": np.round,
            "sign": np.sign,
        }.items()
    },
    "atan2": (2, 2, _plain(np.arctan2)),
    "min": (2, 20, _plain(lambda *v: np.minimum.reduce(np.broadcast_arrays(*v)))),
    "max": (2, 20, _plain(lambda *v: np.maximum.reduce(np.broadcast_arrays(*v)))),
    "where": (3, 3, _plain(_where)),
    "derivative": (1, 1, _derivative),
    "integral": (1, 1, _integral),
    "delta": (1, 1, _delta),
    "mean": (2, 2, _mean),
    "cycle_time": (1, 1, _cycle_time),
    "true_for": (1, 1, _true_for),
    "count_true": (1, 1, _count_true),
}  # fmt: skip

BINARY = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.Div: np.true_divide, ast.Mod: np.mod, ast.Pow: np.power,
}  # fmt: skip
COMPARE = {
    ast.Lt: operator.lt, ast.LtE: operator.le, ast.Gt: operator.gt,
    ast.GtE: operator.ge, ast.Eq: operator.eq, ast.NotEq: operator.ne,
}  # fmt: skip


class Formula:
    def __init__(self, text: str):
        text = " ".join(text.split())
        if not text:
            raise FormulaError("Enter a formula.")
        if len(text) > MAX_LENGTH:
            raise FormulaError(f"A formula can have {MAX_LENGTH} characters.")
        try:
            self._tree = ast.parse(text, mode="eval").body
            self.names: set[str] = set()
            self._check(self._tree)
        except SyntaxError as exc:
            raise FormulaError(f"The formula is not complete near character {exc.offset}.") from exc
        except (RecursionError, MemoryError, ValueError) as exc:
            if isinstance(exc, FormulaError):
                raise
            raise FormulaError("The formula is too complicated.") from exc

    @property
    def is_state(self) -> bool:
        """Comparisons give 0 or 1, which are drawn as steps."""
        root = self._tree
        return isinstance(root, (ast.Compare, ast.BoolOp)) or (
            isinstance(root, ast.UnaryOp) and isinstance(root.op, ast.Not)
        )

    def _check(self, node: ast.AST) -> None:
        match node:
            case ast.Constant(value=bool() | complex()):
                raise FormulaError("Use 1 and 0 for true and false.")
            case ast.Constant(value=int() | float()):
                return
            case ast.Constant():
                raise FormulaError("A formula has no texts. Use the number of a state.")
            case ast.Name(id=name):
                if name in FUNCTIONS:
                    raise FormulaError(f"{name} is a function: write {name}(…).")
                if name not in CONSTANTS:
                    self.names.add(name)
            case ast.UnaryOp(op=ast.USub() | ast.UAdd() | ast.Not(), operand=x):
                self._check(x)
            case ast.BinOp(op=ast.BitXor()):
                raise FormulaError("Write powers with **, for example x ** 2.")
            case ast.BinOp(left=a, op=op, right=b) if type(op) in BINARY:
                self._check(a)
                self._check(b)
            case ast.BoolOp(values=values):
                for x in values:
                    self._check(x)
            case ast.Compare(left=a, ops=ops, comparators=rest) if all(
                type(op) in COMPARE for op in ops
            ):
                for x in (a, *rest):
                    self._check(x)
            case ast.Call(func=ast.Name(id=name), args=args, keywords=[]):
                if name not in FUNCTIONS:
                    raise FormulaError(f"There is no function {name}.")
                low, high, _ = FUNCTIONS[name]
                if not low <= len(args) <= high:
                    raise FormulaError(f"{name} needs {low} value{'s' if low > 1 else ''}.")
                for x in args:
                    self._check(x)
            case _:
                raise FormulaError("The formula contains something that is not supported.")

    def evaluate(self, inputs: dict[str, Series]) -> Series:
        result = self._value(self._tree, inputs)
        if not isinstance(result, Series):
            raise FormulaError("The formula needs at least one signal.")
        return result

    def _value(self, node: ast.AST, inputs: dict[str, Series]) -> Value:
        def value(x: ast.AST) -> Value:
            return self._value(x, inputs)

        match node:
            case ast.Constant(value=number):
                return float(number)
            case ast.Name(id=name):
                return inputs[name] if name in inputs else CONSTANTS[name]
            case ast.UnaryOp(op=ast.Not(), operand=x):
                return _apply(_truth(lambda v: v == 0), value(x))
            case ast.UnaryOp(op=op, operand=x):
                return _apply(np.negative if isinstance(op, ast.USub) else np.positive, value(x))
            case ast.BinOp(left=a, op=op, right=b):
                return _apply(BINARY[type(op)], value(a), value(b))
            case ast.BoolOp(op=op, values=values):
                combine = np.logical_and if isinstance(op, ast.And) else np.logical_or
                test = _truth(lambda *v: combine.reduce(np.broadcast_arrays(*v)))
                return _apply(test, *map(value, values))
            case ast.Compare(left=a, ops=ops, comparators=rest):
                sides = [value(x) for x in (a, *rest)]

                def chain(*v):  # 1 < x < 5 means both
                    parts = [COMPARE[type(op)](v[i], v[i + 1]) for i, op in enumerate(ops)]
                    return np.logical_and.reduce(np.broadcast_arrays(*parts))

                return _apply(_truth(chain), *sides)
            case ast.Call(func=ast.Name(id=name), args=args):
                return FUNCTIONS[name][2](*map(value, args))
        raise AssertionError(node)  # refused by _check
