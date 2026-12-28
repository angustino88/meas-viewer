"""Finds the functions and constants of C and C++ files, without building anything.

A real parser needs all headers and the settings of the build, or it fails at macros: AUTOSAR code
has FUNC(void, CODE) before a name, and an #if can open the same bracket in each of its branches.
So this only hides what is no code, takes the first branch of each #if, and matches brackets. What
it hides is replaced by blanks, so each place stays where it was.
"""

import re
from bisect import bisect_right
from collections.abc import Iterator
from dataclasses import dataclass

CODE = ("c", "h", "cc", "cpp", "cxx", "hh", "hpp", "hxx", "inl", "inc")
LONGEST_VALUE = 80  # letters of a constant

_NO_CODE = re.compile(
    r"//(?:\\\r?\n|[^\n])*|/\*.*?(?:\*/|\Z)"
    r"|\"(?:\\.|[^\"\\\n])*\"|(?<![0-9a-fA-F])'(?:\\.|[^'\\\n])*'",
    re.DOTALL,
)
_COMMENT = re.compile(r"//[^\n]*|/\*.*?(?:\*/|\Z)", re.DOTALL)
_VISIBLE = re.compile(r"[^\n]")
_AUTOSAR = re.compile(r"\bFUNC(?:_P2VAR|_P2CONST|_P2FUNC)?\s*\([^()]*\)")
_TOKEN = re.compile(r"[{}();=]|[A-Za-z_~][\w:~]*")
NO_FUNCTION = frozenset("if for while switch return sizeof do else catch".split())
_DEFINE = re.compile(r"^[ \t]*#[ \t]*define[ \t]+([A-Za-z_]\w*)[ \t]+(\S[^\n]*)$", re.MULTILINE)
_CONST = re.compile(r"\bconst\b[^;=(){}]*?\b([A-Za-z_]\w*)\s*=\s*([^;{}]+);")
_ENUM = re.compile(r"\benum\b[^;{}()]*\{([^{}]*)\}")
_NUMBER = re.compile(r"\(*\s*([-+]?(?:0[xX][0-9a-fA-F]+|\d+))[uUlL]*\s*\)*")


@dataclass(frozen=True)
class Function:
    name: str
    start: int  # lines, from 1
    end: int


@dataclass(frozen=True)
class Constant:
    name: str
    value: str  # as it is written, or the number of a state
    line: int


class Lines:
    """The number of the line at a place in a text"""

    def __init__(self, text: str):
        self._ends = [m.start() for m in re.finditer("\n", text)]

    def __len__(self) -> int:
        return len(self._ends) + 1

    def at(self, place: int) -> int:
        return bisect_right(self._ends, place - 1) + 1


def _blank(m: re.Match[str]) -> str:
    return _VISIBLE.sub(" ", m[0])


def without_comments(text: str) -> str:
    """Also without texts in quotes. Each place stays where it was."""
    return _NO_CODE.sub(_blank, text)


def code_only(text: str) -> str:
    """Without comments, texts, and the lines of the preprocessor with their other branches"""
    lines, others, goes_on = [], [], False
    for line in without_comments(text).split("\n"):
        start = line.lstrip()
        if goes_on or start.startswith("#"):
            if not goes_on:
                word = start[1:].lstrip()
                if word.startswith("if"):
                    others.append(False)
                elif word.startswith("el") and others:
                    others[-1] = True
                elif word.startswith("endif") and others:
                    others.pop()
            goes_on = line.rstrip().endswith("\\")
            lines.append(" " * len(line))
        else:
            lines.append(" " * len(line) if any(others) else line)
    return _AUTOSAR.sub(_blank, "\n".join(lines))


def functions(text: str) -> list[Function]:
    found: list[Function] = []
    code, lines = code_only(text), Lines(text)
    depth = round_ = 0
    last: tuple[str, int] | None = None  # the name before a bracket
    named: tuple[str, int] | None = None  # that can become a function
    inside: tuple[str, int, int] | None = None  # the function, and the depth around it
    is_value = False  # after a "=", there is no function
    for m in _TOKEN.finditer(code):
        match m[0]:
            case "(":
                if not (round_ or inside or named or is_value) and last:
                    named = None if last[0] in NO_FUNCTION else last
                round_ += 1
            case ")":
                round_ = max(round_ - 1, 0)
            case "{":
                if inside is None and named and not round_:
                    inside = (*named, depth)
                depth += 1
            case "}":
                depth = max(depth - 1, 0)
                if inside and depth == inside[2]:
                    name, start, _ = inside
                    found.append(Function(name, lines.at(start), lines.at(m.start())))
                    inside = None
                if inside is None:
                    named, is_value, round_ = None, False, 0
            case ";":
                if not round_ and inside is None:
                    named, is_value = None, False
            case "=":
                is_value = is_value or not (round_ or inside)
            case name:
                last = name, m.start()
    return found


_KEPT = r"(?:VAR|CONST|P2VAR|P2CONST|CONSTP2VAR|CONSTP2CONST)\s*\([^()]*\)"  # of AUTOSAR
_NO_TYPE = r"(?:return|else|goto|case|extern|typedef|new|delete|throw|not|and|or)\b"


def declares(name: str) -> re.Pattern[str]:
    """Where a variable, a parameter, a member or a type gets its name. `type` has the group of the
    last one."""
    word = re.escape(name)
    return re.compile(
        rf"(?:(?<![#\w])(?!{_NO_TYPE})[A-Za-z_]\w*(?:\s*<[^<>;]*>)?(?:\s*[*&]+\s*|\s+)(?:const\s+)?"
        rf"|\b{_KEPT}\s*)(?P<variable>{word})\s*(?:\[[^\]]*\]\s*)*(?=[=;,)]|:\s*\d)"
        rf"|\}}\s*(?P<type>{word})\s*;"
        rf"|\b(?:struct|enum|union|class)\s+(?P<tag>{word})\s*(?=[{{:])"
        rf"|^[ \t]*#[ \t]*define[ \t]+(?P<macro>{word})\b",
        re.MULTILINE,
    )


def constants(text: str) -> Iterator[Constant]:
    """#define with a value, const variables, and the states of an enum with their numbers"""
    lines = Lines(text)
    # A comment can stay: only the first line of a value counts, and it is removed there.
    for m in _DEFINE.finditer(text):
        value = _COMMENT.sub("", m[2]).strip()
        if value and value != "\\" and len(value) <= LONGEST_VALUE:
            yield Constant(m[1], value, lines.at(m.start(1)))
    code = _COMMENT.sub(_blank, text)
    for m in _CONST.finditer(code):
        if len(value := " ".join(m[2].split())) <= LONGEST_VALUE:
            yield Constant(m[1], value, lines.at(m.start(1)))
    for m in _ENUM.finditer(code):
        number: int | None = 0
        for x in re.finditer(r"([A-Za-z_]\w*)\s*(?:=([^,]*))?(?:,|$)", m[1].rstrip() + ","):
            if x[2] is not None:
                given = _NUMBER.fullmatch(x[2].strip())
                number = _int(given[1]) if given else None
            value = str(number) if number is not None else " ".join((x[2] or "").split())
            if value and len(value) <= LONGEST_VALUE:
                yield Constant(x[1], value, lines.at(m.start(1) + x.start(1)))
            number = number + 1 if number is not None else None


def _int(text: str) -> int:
    digits = text.lstrip("+-").lower()
    base = 16 if digits.startswith("0x") else 8 if digits.startswith("0") and digits != "0" else 10
    try:
        value = int(digits, base)
    except ValueError:  # 08 is no number in C
        value = int(digits)
    return -value if text.startswith("-") else value
