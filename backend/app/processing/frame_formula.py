"""Formulas for the checksum of a CAN frame, for example `crc8(0x1D, 0, 0, 0x34, 0x12, data)`.

A manufacturer can have its own algorithm. A formula describes it without running any code of
the user: as in processing/formula.py, only the few node types below are accepted, and nothing
is ever given to `eval`. Everything is a whole number, and all frames are calculated at once.
"""

import ast
import operator
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

import numpy as np

from app.processing.crc import crc
from app.processing.formula import MAX_LENGTH, FormulaError

MOST_BYTES = 256  # that one function takes
MOST_READ = 1024  # bytes of the frame in the whole formula, so that no recording takes hours
WIDTHS = (8, 16, 32, 64)


@dataclass
class Bytes:
    columns: list = field(default_factory=list)


@dataclass
class Frames:
    """Frames of one message and length. The bits of the checksum itself are 0."""

    data: np.ndarray  # one row for each frame
    own: frozenset[int]  # the bytes that hold nothing but the checksum
    can_id: int
    signal: Callable[[str], np.ndarray]  # raw values of another signal of the message
    read: int = 0  # how many bytes the formula has used

    def bytes(self, places: Iterable[int]) -> Bytes:
        columns = [self.data[:, i].astype("int64") for i in places]
        self.read += len(columns)
        if self.read > MOST_READ:
            raise FormulaError("The formula uses too many bytes.")
        return Bytes(columns)


Value = np.ndarray | Bytes


def _whole(number: int) -> np.ndarray:
    """As a signed number of 64 bits, so that calculating with it always takes the same time."""
    number &= (1 << 64) - 1
    return np.array(number - (1 << 64) if number >> 63 else number, "int64")


def _flat(values: list[Value]) -> list[np.ndarray]:
    result: list[np.ndarray] = []
    for x in values:
        result += x.columns if isinstance(x, Bytes) else [x]
    if len(result) > MOST_BYTES:
        raise FormulaError(f"A function can have {MOST_BYTES} bytes.")
    return result


def _fold(f: np.ufunc) -> Callable[[list[Value]], np.ndarray]:
    def apply(values: list[Value]) -> np.ndarray:
        result = np.array(0, "int64")
        for x in _flat(values):
            result = f(result, x)
        return result

    return apply


def _nibbles(values: list[Value]) -> Bytes:
    return Bytes([half for x in _flat(values) for half in (x >> 4 & 15, x & 15)])


def _numbers(name: str, values: list[Value]) -> list[np.ndarray]:
    if any(isinstance(x, Bytes) for x in values):
        raise FormulaError(f"{name} needs single numbers. For several bytes use sum, xor or crc8.")
    return values


def _pick(values: list[Value]) -> np.ndarray:
    index, *choices = _numbers("pick", values)
    return np.choose(index % len(choices), choices) if len(choices) <= 32 else _long(index, choices)


def _long(index: np.ndarray, choices: list[np.ndarray]) -> np.ndarray:
    """The same for more values than np.choose can take."""
    index = index % len(choices)
    shape = np.broadcast_shapes(index.shape, *(c.shape for c in choices))
    result = np.zeros(shape, "int64")
    for i, x in enumerate(choices):
        result = np.where(index == i, x, result)
    return result


def _where(values: list[Value]) -> np.ndarray:
    condition, a, b = _numbers("where", values)
    return np.where(condition != 0, a, b)


# name -> (smallest and largest number of values, function)
FUNCTIONS: dict[str, tuple[int, int, Callable[[list[Value]], Value]]] = {
    "sum": (1, MOST_BYTES, _fold(np.add)),
    "xor": (1, MOST_BYTES, _fold(np.bitwise_xor)),
    "nibbles": (1, MOST_BYTES, _nibbles),
    "pick": (2, MOST_BYTES + 1, _pick),
    "where": (3, 3, _where),
}
# The polynomial, the start value and the final XOR come first. "r": the bits are reflected
CRCS = {f"crc{w}{r}": (w, bool(r)) for w in WIDTHS for r in ("", "r")}
PLACES = {"byte": 1, "bytes": 2}
VALUES = ("data", "frame", "id", "length")

BINARY = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.BitAnd: operator.and_,
    ast.BitOr: operator.or_, ast.BitXor: operator.xor, ast.LShift: np.left_shift,
    ast.RShift: np.right_shift,
}  # fmt: skip
UNARY = {ast.Invert: operator.invert, ast.USub: operator.neg, ast.UAdd: operator.pos}
COMPARE = {
    ast.Lt: operator.lt, ast.LtE: operator.le, ast.Gt: operator.gt,
    ast.GtE: operator.ge, ast.Eq: operator.eq, ast.NotEq: operator.ne,
}  # fmt: skip


def _is_number(node: ast.AST) -> bool:
    return isinstance(node, ast.Constant) and type(node.value) is int


class FrameFormula:
    def __init__(self, text: str):
        text = " ".join(text.split())
        if not text:
            raise FormulaError("Enter a formula.")
        if len(text) > MAX_LENGTH:
            raise FormulaError(f"A formula can have {MAX_LENGTH} characters.")
        self.text = text
        try:
            self._tree = ast.parse(text, mode="eval").body
            self._check(self._tree)
        except SyntaxError as exc:
            at = f"near character {exc.offset}" if exc.offset else "at its end"
            raise FormulaError(f"The formula is not complete {at}.") from exc
        except (RecursionError, MemoryError, ValueError) as exc:
            if isinstance(exc, FormulaError):
                raise
            raise FormulaError("The formula is too complicated.") from exc

    @property
    def is_simple(self) -> bool:
        """Whether something can be added at the end without parentheses."""
        return isinstance(self._tree, (ast.Call, ast.Name, ast.Constant))

    def _check(self, node: ast.AST) -> None:
        match node:
            case ast.Constant(value=value) if type(value) is int:
                if value >> 64:
                    raise FormulaError("A number can have 64 bits.")
            case ast.Constant():
                raise FormulaError("Only whole numbers are possible, such as 29 or 0x1D.")
            case ast.Name(id=name):
                if name in FUNCTIONS or name in CRCS or name in PLACES:
                    raise FormulaError(f"{name} is a function: write {name}(…).")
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
            case ast.Call(func=ast.Name(id=name), args=args, keywords=[]):
                self._check_call(name, args)
                for x in args:
                    self._check(x)
            case _:
                raise FormulaError("The formula contains something that is not supported.")

    def _check_call(self, name: str, args: list[ast.AST]) -> None:
        if name in CRCS:
            width, _ = CRCS[name]
            if len(args) < 4 or not all(map(_is_number, args[:3])):
                raise FormulaError(
                    f"{name} needs the polynomial, the start value, the final XOR and then the "
                    f"bytes, for example {name}(0x1D, 0xFF, 0xFF, data)."
                )
            if any(x.value >> width for x in args[:3]):
                raise FormulaError(f"The first three numbers of {name} can have {width} bits.")
            for x in args[3:]:
                if _is_number(x) and x.value > 0xFF:
                    n = x.value
                    raise FormulaError(
                        f"0x{n:X} is more than one byte. Write its bytes in the order of the "
                        f"algorithm, for example 0x{n & 0xFF:02X}, 0x{n >> 8 & 0xFF:02X}."
                    )
        elif name in PLACES:
            if len(args) != PLACES[name] or not all(map(_is_number, args)):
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
            result = self._value(self._tree, frames)
        if isinstance(result, Bytes):
            raise FormulaError("The result is several bytes. Use sum, xor or crc8.")
        result = np.broadcast_to(result, len(frames.data)).astype("uint64")
        return result & np.uint64((1 << bits) - 1)

    def _value(self, node: ast.AST, frames: Frames) -> Value:
        def number(x: ast.AST) -> np.ndarray:
            value = self._value(x, frames)
            if isinstance(value, Bytes):
                raise FormulaError("Several bytes need a function: sum, xor or crc8.")
            return value

        length = frames.data.shape[1]
        match node:
            case ast.Constant(value=value):
                return _whole(value)
            case ast.Name(id="data"):
                return frames.bytes(i for i in range(length) if i not in frames.own)
            case ast.Name(id="frame"):
                return frames.bytes(range(length))
            case ast.Name(id="id"):
                return _whole(frames.can_id)
            case ast.Name(id="length"):
                return _whole(length)
            case ast.Name(id=name):
                return frames.signal(name)
            case ast.UnaryOp(op=op, operand=x):
                return UNARY[type(op)](number(x))
            case ast.BinOp(left=a, op=op, right=b):
                return np.asarray(BINARY[type(op)](number(a), number(b)))
            case ast.Compare(left=a, ops=[op], comparators=[b]):
                return np.asarray(COMPARE[type(op)](number(a), number(b))).astype("int64")
            case ast.Call(func=ast.Name(id=name), args=args) if name in PLACES:
                first, last = args[0].value, args[-1].value
                if last < first:
                    raise FormulaError(f"bytes({first}, {last}): the first byte comes first.")
                if last >= length:
                    raise FormulaError(f"There is no byte {last}: the frames have {length} bytes.")
                found = frames.bytes(range(first, last + 1))
                return found.columns[0] if name == "byte" else found
            case ast.Call(func=ast.Name(id=name), args=args) if name in CRCS:
                width, reflected = CRCS[name]
                columns = [x & 0xFF for x in _flat([self._value(x, frames) for x in args[3:]])]
                numbers = [x.value for x in args[:3]]
                return np.asarray(crc(width, *numbers, reflected, columns)).astype("int64")
            case ast.Call(func=ast.Name(id=name), args=args):
                return FUNCTIONS[name][2]([self._value(x, frames) for x in args])
        raise AssertionError(node)  # refused by _check
