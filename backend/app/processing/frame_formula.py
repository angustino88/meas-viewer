"""The language for the checksum algorithms of manufacturers. One line can be enough,

    crc8(0x1D, 0xFF, 0xFF, DataID, DataID >> 8, data)

and other algorithms can be written step by step, much like in C or Python:

    c = 0xFF
    for b in data:
        c ^= b
        for i in range(8):
            c = where(c & 0x80, c << 1 ^ 0x1D, c << 1) & 0xFF
    c ^ 0xFF

No code of a user is ever run. As in processing/formula.py, the text is parsed into a tree, of
which only the few node types below are accepted. Everything is a whole number, and one step is
done for all frames at once. The number of steps is limited, so every algorithm comes to an end.
"""

import ast
import operator
from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np

from app.processing.crc import crc
from app.processing.formula import FormulaError

MAX_LENGTH = 10_000  # characters, enough for a table with 256 values
MOST_VALUES = 1024  # in one list
MOST_STEPS = 20_000
WIDTHS = (8, 16, 32, 64)


@dataclass
class Bytes:
    """Several numbers: the bytes of a frame, or a list."""

    columns: list[np.ndarray] = field(default_factory=list)


Value = np.ndarray | Bytes


@dataclass
class Frames:
    """Frames of one message and length. The bits of the checksum itself are 0."""

    data: np.ndarray  # one row for each frame
    protected: list[int]  # the bytes that the checksum is about
    can_id: int | None  # None: a PDU in a container, which can be in several frames
    find: Callable[[str], Value]  # another signal of the message, or a value from the user

    def __post_init__(self) -> None:
        self.columns = [self.data[:, i].astype("int64") for i in range(self.data.shape[1])]
        self.steps = 0

    def step(self, count: int = 1) -> None:
        self.steps += count
        if self.steps > MOST_STEPS:
            raise FormulaError(f"The algorithm needs more than {MOST_STEPS} steps.")

    def bytes(self, first: int, last: int) -> list[np.ndarray]:
        if last < first:
            raise FormulaError(f"bytes({first}, {last}): the first byte comes first.")
        if first < 0 or last >= len(self.columns):
            wrong = first if first < 0 else last
            raise FormulaError(f"There is no byte {wrong}: the frames have {self.length} bytes.")
        return self.columns[first : last + 1]

    @property
    def length(self) -> int:
        return len(self.columns)


def whole(number: int) -> np.ndarray:
    """As a signed number of 64 bits, so that calculating with it always takes the same time."""
    number &= (1 << 64) - 1
    return np.array(number - (1 << 64) if number >> 63 else number, "int64")


def _flat(values: list[Value]) -> list[np.ndarray]:
    result: list[np.ndarray] = []
    for x in values:
        result += x.columns if isinstance(x, Bytes) else [x]
    if len(result) > MOST_VALUES:
        raise FormulaError(f"A list can have {MOST_VALUES} values.")
    return result


def _number(value: Value) -> np.ndarray:
    if isinstance(value, Bytes):
        raise FormulaError("Several bytes need a function, such as sum, xor or crc8.")
    return value


def _constant(value: Value, what: str) -> int:
    """The same number for all frames."""
    if isinstance(value, Bytes) or value.ndim:
        raise FormulaError(f"{what} must be the same for all frames.")
    return int(value)


def _choose(values: Bytes, index: np.ndarray) -> np.ndarray:
    """One of the values. After the last one, it starts with the first one again."""
    columns = values.columns
    if not columns:
        raise FormulaError("This list has no values.")
    if not index.ndim:
        return columns[int(index) % len(columns)]
    index = index % len(columns)
    if all(not x.ndim for x in columns):
        return np.array([int(x) for x in columns], "int64")[index]
    result = np.zeros(len(index), "int64")
    for i in np.unique(index).tolist():
        result = np.where(index == i, columns[i], result)
    return result


def _fold(f: np.ufunc) -> Callable[..., np.ndarray]:
    def apply(*values: Value) -> np.ndarray:
        result = np.array(0, "int64")
        for x in _flat(list(values)):
            result = np.asarray(f(result, x))
        return result

    return apply


def _nibbles(*values: Value) -> Bytes:
    return Bytes([np.asarray(h) for x in _flat(list(values)) for h in (x >> 4 & 15, x & 15)])


def _where(condition: Value, a: Value, b: Value) -> np.ndarray:
    return np.where(_number(condition) != 0, _number(a), _number(b))


def _range(*limits: Value) -> Bytes:
    numbers = [_constant(x, "A range") for x in limits]
    if len(numbers) == 3 and not numbers[2]:
        raise FormulaError("The step of a range cannot be 0.")
    found = range(*numbers)
    if len(found) > MOST_VALUES:
        raise FormulaError(f"A list can have {MOST_VALUES} values.")
    return Bytes([whole(x) for x in found])


def _right(a: np.ndarray, count: np.ndarray) -> np.ndarray:
    """Fills with zeros. Otherwise the highest bit of a CRC with 64 bits would be repeated."""
    return np.right_shift(a.astype("uint64"), count.astype("uint64")).astype("int64")


# name -> (smallest and largest number of values, function)
FUNCTIONS: dict[str, tuple[int, int, Callable[..., Value]]] = {
    "sum": (1, MOST_VALUES, _fold(np.add)),
    "xor": (1, MOST_VALUES, _fold(np.bitwise_xor)),
    "nibbles": (1, MOST_VALUES, _nibbles),
    "reversed": (1, MOST_VALUES, lambda *x: Bytes(_flat(list(x))[::-1])),
    "len": (1, MOST_VALUES, lambda *x: whole(len(_flat(list(x))))),
    "pick": (2, MOST_VALUES, lambda i, *x: _choose(Bytes(_flat(list(x))), _number(i))),
    "where": (3, 3, _where),
    "range": (1, 3, _range),
}
# The polynomial, the start value and the final XOR come first. "r": the bits are reflected
CRCS = {f"crc{w}{r}": (w, bool(r)) for w in WIDTHS for r in ("", "r")}
PLACES = {"byte": 1, "bytes": 2}
VALUES = {"data", "frame", "id", "length"}
RESERVED = {*FUNCTIONS, *CRCS, *PLACES, *VALUES}

BINARY = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.BitAnd: operator.and_,
    ast.BitOr: operator.or_, ast.BitXor: operator.xor, ast.LShift: np.left_shift,
    ast.RShift: _right,
}  # fmt: skip
UNARY = {
    ast.Invert: operator.invert, ast.USub: operator.neg, ast.UAdd: operator.pos,
    ast.Not: lambda x: x == 0,
}  # fmt: skip
COMPARE = {
    ast.Lt: operator.lt, ast.LtE: operator.le, ast.Gt: operator.gt,
    ast.GtE: operator.ge, ast.Eq: operator.eq, ast.NotEq: operator.ne,
}  # fmt: skip


def _is_number(node: ast.AST) -> bool:
    return isinstance(node, ast.Constant) and type(node.value) is int


def tidy(text: str) -> str:
    """Without empty lines and spaces around it. The indentation of the lines has a meaning."""
    lines = [x.rstrip() for x in text.expandtabs(4).splitlines() if x.strip()]
    margin = min((len(x) - len(x.lstrip()) for x in lines), default=0)
    return "\n".join(x[margin:] for x in lines)


class FrameFormula:
    def __init__(self, text: str):
        self.text = text = tidy(text)
        if not text:
            raise FormulaError("Enter how the checksum is calculated.")
        if len(text) > MAX_LENGTH:
            raise FormulaError(f"An algorithm can have {MAX_LENGTH} characters.")
        self._set: set[str] = set()  # names that the algorithm gives to values itself
        self._used: dict[str, None] = {}  # in their order
        try:
            *self._steps, last = ast.parse(text).body
            if not isinstance(last, (ast.Expr, ast.Return)) or last.value is None:
                raise FormulaError("The last line must be the result, for example: c ^ 0xFF")
            self._last, self._result = last, last.value
            for step in self._steps:
                self._check_step(step)
            self._check(self._result)
        except SyntaxError as exc:
            if "never closed" in exc.msg:
                raise FormulaError("The formula is not complete: a bracket is not closed.") from exc
            lines = text.split("\n")
            line = min(exc.lineno or 1, len(lines))
            if not exc.offset or (line == len(lines) and exc.offset > len(lines[-1])):
                raise FormulaError("The formula is not complete at its end.") from exc
            place = f"line {line}, character {exc.offset}"
            raise FormulaError(f"This cannot be read: {place}.") from exc
        except (RecursionError, MemoryError, ValueError) as exc:
            if isinstance(exc, FormulaError):
                raise
            raise FormulaError("The formula is too complicated.") from exc

    @property
    def names(self) -> list[str]:
        """What has to come from outside: signals of the message and values of the user."""
        return [x for x in self._used if x not in self._set]

    def plus(self, sign: str, number: str) -> str:
        """The same with something added to the result."""
        last = ast.get_source_segment(self.text, self._last)
        before = self.text[: self.text.rindex(last)]
        if isinstance(self._last, ast.Return):
            before, last = f"{before}return ", last.removeprefix("return").strip()
        if not isinstance(self._result, (ast.Call, ast.Name, ast.Constant)):
            last = f"({last})"
        return f"{before}{last} {sign} {number}"

    def _check_step(self, node: ast.stmt) -> None:
        match node:
            case ast.Assign(targets=[ast.Name(id=name)], value=value):
                self._check(value)
                self._name(name)
            case ast.AugAssign(target=ast.Name(id=name), op=op, value=value) if type(op) in BINARY:
                self._check(value)
                self._name(name)
            case ast.For(target=ast.Name(id=name), iter=values, body=body, orelse=[]):
                self._name(name)
                self._check(values)
                for x in body:
                    self._check_step(x)
            case ast.If(test=test, body=body, orelse=other):
                self._check(test)
                for x in (*body, *other):
                    self._check_step(x)
            case ast.Expr() | ast.Return():
                raise FormulaError(f"Line {node.lineno}: only the last line can be the result.")
            case _:
                raise FormulaError(
                    f"Line {node.lineno} is not supported. Use “name = …”, for and if."
                )

    def _name(self, name: str) -> None:
        if name in RESERVED:
            raise FormulaError(f"{name} has a meaning already. Choose another name.")
        self._set.add(name)

    def _check(self, node: ast.AST) -> None:
        match node:
            case ast.Constant(value=value) if type(value) is int:
                if value >> 64:
                    raise FormulaError("A number can have 64 bits.")
            case ast.Constant():
                raise FormulaError("Only whole numbers are possible, such as 29 or 0x1D.")
            case ast.Name(id=name):
                if name in RESERVED - VALUES:
                    raise FormulaError(f"{name} is a function: write {name}(…).")
                if name not in VALUES:
                    self._used[name] = None
            case ast.UnaryOp(op=op, operand=x) if type(op) in UNARY:
                self._check(x)
            case ast.BinOp(op=ast.Div()):
                raise FormulaError("Write // to divide whole numbers.")
            case ast.BinOp(left=a, op=op, right=b) if type(op) in BINARY:
                self._check(a)
                self._check(b)
            case ast.Compare(left=a, ops=[op], comparators=[b]) if type(op) in COMPARE:
                self._check(a)
                self._check(b)
            case ast.BoolOp(values=values) | ast.List(elts=values) | ast.Tuple(elts=values):
                for x in values:
                    self._check(x)
            case ast.IfExp(test=test, body=a, orelse=b):
                for x in (test, a, b):
                    self._check(x)
            case ast.Subscript(value=ast.Name(id="data")):
                raise FormulaError(
                    "Write frame[1] for byte 1. In data, the checksum is left out, "
                    "so its numbers would be others."
                )
            case ast.Subscript(value=values, slice=ast.Slice(lower=low, upper=high, step=None)):
                for x in (values, low, high):
                    if x:
                        self._check(x)
            case ast.Subscript(value=values, slice=index) if not isinstance(index, ast.Slice):
                self._check(values)
                self._check(index)
            case ast.Call(func=ast.Name(id=name), args=args, keywords=[]):
                self._check_call(name, args)
                for x in args:
                    self._check(x)
            case _:
                raise FormulaError("The formula contains something that is not supported.")

    def _check_call(self, name: str, args: list[ast.expr]) -> None:
        if name in CRCS:
            width, _ = CRCS[name]
            if len(args) < 4 or any(isinstance(x, ast.Name) and x.id in VALUES for x in args[:3]):
                raise FormulaError(
                    f"{name} needs the polynomial, the start value, the final XOR and then the "
                    f"bytes, for example {name}(0x1D, 0xFF, 0xFF, data)."
                )
            if any(_is_number(x) and x.value >> width for x in args[:3]):
                raise FormulaError(f"The first three numbers of {name} can have {width} bits.")
            for x in args[3:]:
                if _is_number(x) and x.value > 0xFF:
                    n = x.value
                    raise FormulaError(
                        f"0x{n:X} is more than one byte. Write its bytes in the order of the "
                        f"algorithm, for example 0x{n & 0xFF:02X}, 0x{n >> 8 & 0xFF:02X}."
                    )
        elif name in PLACES:
            if len(args) != PLACES[name]:
                raise FormulaError("Write byte(3) for one byte, or bytes(1, 7) for byte 1 to 7.")
        elif name in FUNCTIONS:
            low, high, _ = FUNCTIONS[name]
            if not low <= len(args) <= high:
                raise FormulaError(f"{name} needs {low} value{'s' if low > 1 else ''}.")
        else:
            raise FormulaError(f"There is no function {name}.")

    def evaluate(self, frames: Frames, bits: int) -> np.ndarray:
        """The lowest `bits` of the result for every frame, as unsigned numbers."""
        with np.errstate(all="ignore"):
            known: dict[str, Value] = {}
            self._run(self._steps, known, frames)
            result = self._value(self._result, known, frames)
        if isinstance(result, Bytes):
            raise FormulaError("The result is several bytes. Use sum, xor or crc8.")
        result = np.broadcast_to(result, len(frames.data)).astype("uint64")
        return result & np.uint64((1 << bits) - 1)

    def _run(self, steps: list[ast.stmt], known: dict[str, Value], frames: Frames) -> None:
        for node in steps:
            frames.step()
            match node:
                case ast.Assign(targets=[ast.Name(id=name)], value=value):
                    known[name] = self._value(value, known, frames)
                case ast.AugAssign(target=ast.Name(id=name), op=op, value=value):
                    before = self._value(ast.Name(id=name), known, frames)
                    now = self._value(value, known, frames)
                    known[name] = np.asarray(BINARY[type(op)](_number(before), _number(now)))
                case ast.For(target=ast.Name(id=name), iter=values, body=body):
                    found = self._value(values, known, frames)
                    if not isinstance(found, Bytes):
                        raise FormulaError("for needs several values, such as data or range(8).")
                    for x in found.columns:
                        known[name] = x
                        self._run(body, known, frames)
                case ast.If(test=test, body=body, orelse=other):
                    self._branch(test, body, other, known, frames)

    def _branch(self, test, body, other, known: dict[str, Value], frames: Frames) -> None:
        condition = _number(self._value(test, known, frames))
        if not condition.ndim:
            self._run(body if condition else other, known, frames)
            return
        # Both ways are calculated, and every frame takes the values of its own.
        yes, no = dict(known), dict(known)
        self._run(body, yes, frames)
        self._run(other, no, frames)
        for name in yes | no:
            a, b = yes.get(name, no.get(name)), no.get(name, yes.get(name))
            if a is b:
                known[name] = a
            elif isinstance(a, Bytes) or isinstance(b, Bytes):
                raise FormulaError(f"{name} cannot be another list in an if.")
            else:
                known[name] = np.where(condition != 0, a, b)

    def _value(self, node: ast.AST, known: dict[str, Value], frames: Frames) -> Value:
        def value(x: ast.AST) -> Value:
            return self._value(x, known, frames)

        def number(x: ast.AST) -> np.ndarray:
            return _number(value(x))

        frames.step()
        match node:
            case ast.Constant(value=x):
                return whole(x)
            case ast.Name(id="data"):
                return Bytes([frames.columns[i] for i in frames.protected])
            case ast.Name(id="frame"):
                return Bytes(frames.columns)
            case ast.Name(id="id"):
                if frames.can_id is None:
                    raise FormulaError("A PDU in a container has no ID that “id” could give.")
                return whole(frames.can_id)
            case ast.Name(id="length"):
                return whole(frames.length)
            case ast.Name(id=name):
                if name in known:
                    return known[name]
                if name in self._set:
                    raise FormulaError(f"{name} is used before it has a value.")
                return frames.find(name)
            case ast.UnaryOp(op=op, operand=x):
                return np.asarray(UNARY[type(op)](number(x))).astype("int64")
            case ast.BinOp(left=a, op=op, right=b):
                return np.asarray(BINARY[type(op)](number(a), number(b)))
            case ast.Compare(left=a, ops=[op], comparators=[b]):
                return np.asarray(COMPARE[type(op)](number(a), number(b))).astype("int64")
            case ast.BoolOp(op=op, values=values):
                join = np.logical_and if isinstance(op, ast.And) else np.logical_or
                result = number(values[0]) != 0
                for x in values[1:]:
                    result = join(result, number(x) != 0)
                return np.asarray(result).astype("int64")
            case ast.IfExp(test=test, body=a, orelse=b):
                return _where(value(test), value(a), value(b))
            case ast.List(elts=values) | ast.Tuple(elts=values):
                return Bytes(_flat([value(x) for x in values]))
            case ast.Subscript(value=values, slice=index):
                found = value(values)
                if not isinstance(found, Bytes):
                    raise FormulaError("[ ] needs several numbers, such as frame or a list.")
                if isinstance(index, ast.Slice):
                    low, high = (
                        x and _constant(value(x), "The part of a list")
                        for x in (index.lower, index.upper)
                    )
                    return Bytes(found.columns[low:high])
                at = number(index)
                if not at.ndim and not 0 <= int(at) < len(found.columns):
                    most = len(found.columns) - 1
                    raise FormulaError(f"[{int(at)}] is not in the list, which ends at {most}.")
                return _choose(found, at)
            case ast.Call(func=ast.Name(id=name), args=args) if name in PLACES:
                places = [_constant(value(x), "The number of a byte") for x in args]
                found = frames.bytes(places[0], places[-1])
                return found[0] if name == "byte" else Bytes(found)
            case ast.Call(func=ast.Name(id=name), args=args) if name in CRCS:
                width, reflected = CRCS[name]
                mask = (1 << width) - 1
                what = "The polynomial, the start value and the final XOR"
                numbers = [_constant(value(x), what) & mask for x in args[:3]]
                columns = [np.asarray(x & 0xFF) for x in _flat([value(x) for x in args[3:]])]
                frames.step(len(columns))
                return np.asarray(crc(width, *numbers, reflected, columns)).astype("int64")
            case ast.Call(func=ast.Name(id=name), args=args):
                values = [value(x) for x in args]
                frames.step(sum(len(x.columns) for x in values if isinstance(x, Bytes)))
                return FUNCTIONS[name][2](*values)
        raise AssertionError(node)  # refused by _check
