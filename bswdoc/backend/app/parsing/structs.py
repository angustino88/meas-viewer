"""Names of the fields of a struct, and the numbers of an enum, from the typedefs."""

import re
from collections.abc import Callable
from dataclasses import dataclass

from app.parsing.expression import NotConstant
from app.parsing.initialiser import flat
from app.parsing.source import comments_in, without_comments

_START = re.compile(r"\b(struct|union|enum)\b\s*(?:__attribute__\s*\(\(.*?\)\)\s*)?(\w*)\s*\{")
_AFTER = re.compile(r"\s*(?:__attribute__\s*\(\(.*?\)\)\s*)?([\w\s,*]*);")
_ALIAS = re.compile(r"\btypedef\s+(?:const\s+)?(?:struct\s+|enum\s+|union\s+)?(\w+)\s+(\w+)\s*;")
_FIELD = re.compile(r"(\w+)\s*((?:\[[^\]]*\]\s*)*)(?::\s*\w+)?$")
_POINTER = re.compile(r"\(\s*\*\s*(?:const\s+)?(\w+)\s*(?:\[[^\]]*\])?\s*\)\s*\(")


@dataclass(slots=True)
class Field:
    name: str
    ctype: str
    dims: int
    note: str
    fields: list[Field] | None = None  # of a struct without a name


@dataclass(slots=True)
class Types:
    structs: dict[str, list[Field]]
    aliases: dict[str, str]
    enums: list[tuple[str, str | None, str]]  # name, expression, the name before it

    def fields(self, ctype: str) -> list[Field] | None:
        for _ in range(10):
            if ctype in self.structs:
                return self.structs[ctype]
            if ctype not in self.aliases:
                return None
            ctype = self.aliases[ctype]
        return None


def _close(text: str, start: int) -> int:
    depth = 1
    for match in re.compile(r"/\*.*?\*/|//[^\n]*|[{}]", re.S).finditer(text, start):
        depth += {"{": 1, "}": -1}.get(match[0], 0)
        if not depth:
            return match.start()
    return len(text)


def types_in(text: str) -> Types:
    found = Types({}, {}, [])
    if "struct" not in text and "enum" not in text and "typedef" not in text:
        return found
    pos = 0
    while match := _START.search(text, pos):
        end = _close(text, match.end())
        body = text[match.end() : end]
        after = _AFTER.match(text, end + 1)
        # Without "typedef", what follows is a variable
        begin = max(text.rfind(";", 0, match.start()), text.rfind("}", 0, match.start())) + 1
        typedef = "typedef" in text[begin : match.start()]
        names = [match[2]] if match[2] else []
        if after and typedef:
            names += [n.strip() for n in after[1].split(",") if n.strip() and "*" not in n]
        if match[1] == "enum":
            found.enums += _enumerators(body)
        elif match[1] == "struct":
            fields = _fields(body)
            for name in names:
                found.structs.setdefault(name.split()[-1], fields)
        pos = after.end() if after else end + 1
    for alias in _ALIAS.finditer(without_comments(text)):
        found.aliases.setdefault(alias[2], alias[1])
    return found


def _enumerators(body: str) -> list[tuple[str, str | None, str]]:
    result, before = [], ""
    for part in without_comments(body).split(","):
        name, equals, value = part.partition("=")
        name = name.strip()
        if re.fullmatch(r"\w+", name):
            result.append((name, flat(value) if equals else None, before))
            before = name
    return result


def _fields(body: str) -> list[Field]:
    result: list[Field] = []
    pos = 0
    pieces = re.compile(r"/\*.*?\*/|//[^\n]*|[{;]", re.S)
    start = 0
    inner: list[Field] | None = None
    while match := pieces.search(body, pos):
        pos = match.end()
        if match[0] == "{":
            pos = _close(body, pos)
            inner = _fields(body[match.end() : pos])
            pos += 1
            start = pos
        elif match[0] == ";":
            line_end = body.find("\n", pos)
            rest = body[pos : line_end if line_end >= 0 else len(body)]
            note = " ".join(comments_in(rest)) if not without_comments(rest).strip() else ""
            text = flat(without_comments(body[start : match.start()]))
            result += _named(text, note, inner)
            start, inner = pos, None
    return result


def _named(text: str, note: str, inner: list[Field] | None) -> list[Field]:
    if pointer := _POINTER.search(text):
        return [Field(pointer[1], "function*", 0, note)]
    first, *others = text.split(",") if "(" not in text else [text]
    match = _FIELD.search(first)
    if not match:
        return []
    ctype = re.sub(r"\b(const|volatile|struct|union|enum)\b", "", first[: match.start()])
    ctype = flat(ctype).replace(" *", "*")
    fields = [Field(match[1], ctype, match[2].count("["), note, inner)]
    for other in others:
        if match := _FIELD.search(other.strip()):
            fields.append(Field(match[1], ctype.rstrip("*"), match[2].count("["), note, inner))
    return fields


def numbers(
    enums: list[tuple[str, str | None, str]], evaluate: Callable[[str], object]
) -> dict[str, int]:
    """An enumerator without a value is one more than the one before it."""
    result: dict[str, int] = {}
    unknown: set[str] = set()
    for name, expression, before in enums:
        if expression is None:
            if before in unknown:
                unknown.add(name)
            else:
                result.setdefault(name, result[before] + 1 if before else 0)
            continue
        try:
            value = result[expression] if expression in result else evaluate(expression)
            result.setdefault(name, int(value))  # type: ignore[call-overload]
        except NotConstant, RecursionError, ValueError:
            unknown.add(name)
    return result
