"""Constant expressions of C: for #if, and for the values of the configuration."""

import re
from collections.abc import Callable

from app.parsing.source import Macro

_TOKEN = re.compile(
    r"""\s*(?:
    (?P<number>(?:0[xX][0-9a-fA-F]+|0[bB][01]+|(?:\d+\.\d*|\.\d+|\d+)(?:[eE][+-]?\d+)?)[uUlLfF]*)
    |(?P<name>[A-Za-z_]\w*)
    |(?P<op><<|>>|<=|>=|==|!=|&&|\|\||[-+*/%&|^~!<>()?:,])
    )""",
    re.X,
)
_INTEGER = re.compile(r"(0[xX][0-9a-fA-F]+|0[bB][01]+|\d+)[uUlL]*\Z")
_WIDTHS = {
    "uint8": 8, "uint16": 16, "uint32": 32, "uint64": 64,
    "uint8_least": 32, "uint16_least": 32, "uint32_least": 32,
    "sint8": -8, "sint16": -16, "sint32": -32, "sint64": -64,
}  # fmt: skip
_TYPE_WORDS = {
    "unsigned", "signed", "int", "char", "short", "long", "float", "double", "void", "const",
    "volatile", "boolean", "float32", "float64", "struct", "enum",
} | set(_WIDTHS)  # fmt: skip
_LEVELS = [
    ["||"], ["&&"], ["|"], ["^"], ["&"], ["==", "!="], ["<", ">", "<=", ">="],
    ["<<", ">>"], ["+", "-"], ["*", "/", "%"],
]  # fmt: skip
FIXED = {"TRUE": 1, "FALSE": 0, "STD_ON": 1, "STD_OFF": 0, "true": 1, "false": 0}
_DEEPEST = 60


class NotConstant(Exception):
    """The text is not a number that is known here. The reason is a name, or empty."""


def integer(text: str) -> int | None:
    match = _INTEGER.match(text)
    if not match:
        return None
    digits = match[1]
    if digits[:2] in ("0x", "0X"):
        return int(digits, 16)
    if digits[:2] in ("0b", "0B"):
        return int(digits, 2)
    if len(digits) > 1 and digits[0] == "0":  # octal
        return int(digits, 8) if re.fullmatch("[0-7]+", digits) else None
    return int(digits)


def tokens(text: str) -> list[tuple[str, str]]:
    found, pos, text = [], 0, text.rstrip()
    while pos < len(text):
        match = _TOKEN.match(text, pos)
        if not match:
            raise NotConstant("")
        found.append((match.lastgroup or "", match[match.lastgroup or 0]))
        pos = match.end()
    return found


class Evaluator:
    """`macro` finds a macro, `constant` finds a number of an enum. Both return None if unknown.

    With `unknown`, an unknown name is 0, as in #if, and is reported there.
    """

    def __init__(
        self,
        macro: Callable[[str], Macro | None],
        constant: Callable[[str], int | None] = lambda _name: None,
        unknown: Callable[[str], None] | None = None,
    ):
        self.macro, self.constant, self.unknown = macro, constant, unknown

    def evaluate(self, text: str, hidden: frozenset[str] = frozenset()):
        if (number := integer(text)) is not None:
            return number
        return _Parser(self, tokens(text), hidden, {}).whole()

    def name(self, name: str, hidden: frozenset[str]):
        if name in FIXED:
            return FIXED[name]
        macro = None if name in hidden else self.macro(name)
        if macro is not None and macro.params is None:
            if macro.body:
                if len(hidden) > _DEEPEST:
                    raise NotConstant(name)
                return self.evaluate(macro.body, hidden | {name})
            if self.unknown:  # "#if EMPTY" is an error for a compiler
                return 0
        elif (value := self.constant(name)) is not None:
            return value
        if self.unknown:
            self.unknown(name)
            return 0
        raise NotConstant(name)


class _Parser:
    def __init__(self, owner: Evaluator, found, hidden, arguments):
        self.owner, self.tokens, self.hidden = owner, found, hidden
        self.arguments, self.pos = arguments, 0

    def whole(self):
        value = self.choice()
        if self.pos != len(self.tokens):
            raise NotConstant("")
        return value

    def peek(self) -> str:
        return self.tokens[self.pos][1] if self.pos < len(self.tokens) else ""

    def take(self) -> tuple[str, str]:
        if self.pos >= len(self.tokens):
            raise NotConstant("")
        self.pos += 1
        return self.tokens[self.pos - 1]

    def expect(self, text: str) -> None:
        if self.take()[1] != text:
            raise NotConstant("")

    def choice(self):
        value = self.level(0)
        if self.peek() == "?":
            self.take()
            yes = self.choice()
            self.expect(":")
            no = self.choice()
            return yes if value else no
        return value

    def level(self, index: int):
        if index == len(_LEVELS):
            return self.unary()
        value = self.level(index + 1)
        while self.peek() in _LEVELS[index]:
            op = self.take()[1]
            value = _apply(op, value, self.level(index + 1))
        return value

    def unary(self):
        kind, text = self.take()
        if text in ("-", "+", "~", "!"):
            value = self.unary()
            if text == "~":
                if isinstance(value, float):
                    raise NotConstant("")
                return ~value
            return -value if text == "-" else int(not value) if text == "!" else value
        if text == "(":
            if (cast := self.cast()) is not None:
                return _convert(cast, self.unary())
            value = self.choice()
            self.expect(")")
            return value
        if kind == "number":
            return _number(text)
        if kind == "name":
            return self.named(text)
        raise NotConstant("")

    def cast(self) -> str | None:
        """The type in "(uint8)5", if this is one. The "(" is already taken."""
        end, words = self.pos, []
        while end < len(self.tokens) and self.tokens[end][0] == "name":
            words.append(self.tokens[end][1])
            end += 1
        if not words or end + 1 >= len(self.tokens) or self.tokens[end][1] != ")":
            return None
        after = self.tokens[end + 1]
        starts_value = after[0] in ("number", "name") or after[1] in ("(", "~")
        known = words[-1] in _TYPE_WORDS or (starts_value and not self.known(words[-1]))
        if not known:
            return None
        self.pos = end + 1
        return words[-1]

    def known(self, name: str) -> bool:
        return name in self.arguments or name in FIXED or self.owner.macro(name) is not None

    def named(self, name: str):
        if name in self.arguments:
            return self.arguments[name]
        if self.owner.unknown and name == "defined":
            wrapped = self.peek() == "("
            if wrapped:
                self.take()
            found = self.take()[1]
            if wrapped:
                self.expect(")")
            return int(self.owner.macro(found) is not None)
        if self.peek() != "(":
            return self.owner.name(name, self.hidden)
        macro = None if name in self.hidden else self.owner.macro(name)
        if macro is None or macro.params is None:
            if self.owner.unknown:
                self.owner.unknown(name)
            raise NotConstant(name)
        self.take()
        values = []
        while self.peek() != ")":
            values.append(self.choice())
            if self.peek() == ",":
                self.take()
        self.take()
        if len(values) != len(macro.params) or "#" in macro.body or "{" in macro.body:
            raise NotConstant(name)
        inner = dict(zip(macro.params, values, strict=True))
        return _Parser(self.owner, tokens(macro.body), self.hidden | {name}, inner).whole()


def _number(text: str) -> int | float:
    if (value := integer(text)) is not None:
        return value
    try:
        return float(text.rstrip("fFlL"))
    except ValueError:
        raise NotConstant("") from None


def _convert(kind: str, value):
    if kind in ("float", "double", "float32", "float64"):
        return float(value)
    width = _WIDTHS.get(kind)
    if width is None:
        return value
    value = int(value) & ((1 << abs(width)) - 1)
    return value - (1 << -width) if width < 0 and value >> (-width - 1) else value


def _apply(op: str, a, b):
    try:
        match op:
            case "||":
                return int(bool(a) or bool(b))
            case "&&":
                return int(bool(a) and bool(b))
            case "|":
                return a | b
            case "^":
                return a ^ b
            case "&":
                return a & b
            case "==":
                return int(a == b)
            case "!=":
                return int(a != b)
            case "<":
                return int(a < b)
            case ">":
                return int(a > b)
            case "<=":
                return int(a <= b)
            case ">=":
                return int(a >= b)
            case "<<":
                return a << b if 0 <= b < 128 else 0
            case ">>":
                return a >> b
            case "+":
                return a + b
            case "-":
                return a - b
            case "*":
                return a * b
            case "%":
                return a - b * int(a / b)
        if isinstance(a, float) or isinstance(b, float):
            return a / b
        return abs(a) // abs(b) * (1 if (a < 0) == (b < 0) else -1)  # C cuts toward zero
    except ArithmeticError, TypeError, ValueError:
        raise NotConstant("") from None  # fmt: skip
