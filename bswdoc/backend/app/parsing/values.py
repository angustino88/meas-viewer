"""One value of the configuration: as written, as a number, and what it points to.

A cell is a dict with short keys, because there are hundreds of thousands of them:
    r  as written            v  the value, if it is known without a compiler
    t  int, float, bool, null, text, symbol, expression, address, call, list, unknown
    s  the names in it       a  [name, index] of the array or function that it points to
    to [table, row]          is added in links.py
"""

import re
from collections.abc import Callable

from app.parsing.expression import _TYPE_WORDS, Evaluator, NotConstant, integer
from app.parsing.initialiser import Node, flat

Cell = dict
_NAME = re.compile(r"(?<![\w.])[A-Za-z_]\w*")
_CAST = re.compile(r"\(\s*(?:const\s+)?([A-Za-z_]\w*)\s*(\**)\s*(?:const\s*)?\)(?=\s*[\w(&~*])")
_ADDRESS = re.compile(r"(&?)\s*([A-Za-z_]\w*)\s*(?:\[\s*([^\]]+?)\s*\])?$")
_CALL = re.compile(r"([A-Za-z_]\w*)\s*\(.*\)$")
_TERM = re.compile(
    r"\(?\s*(?:\(\s*\w+\s*\)\s*)?\(\s*(?P<value>.+?)\s*&\s*(?P<mask>0[xX][0-9a-fA-F]+|\d+)[uUlL]*"
    r"\s*\)\s*(?:<<\s*(?P<shift>\d+)[uUlL]*\s*)?\)?$"
)
NULLS = {"NULL_PTR", "NULL"}


def unwrapped(text: str) -> str:
    """Without the parentheses around all of it."""
    while text.startswith("(") and text.endswith(")"):
        depth = 0
        for index, char in enumerate(text):
            depth += (char == "(") - (char == ")")
            if depth == 0 and index < len(text) - 1:
                return text
        text = text[1:-1].strip()
    return text


def split_outer(text: str, separator: str) -> list[str]:
    parts, depth, start = [], 0, 0
    for index, char in enumerate(text):
        if char in "([{":
            depth += 1
        elif char in ")]}":
            depth -= 1
        elif char == separator and depth == 0:
            parts.append(text[start:index].strip())
            start = index + 1
    return [*parts, text[start:].strip()]


def packed(text: str) -> list[tuple[int, int, str]] | None:
    """The parts of ((uint32)(a & 0xF) << 0) + ((uint32)(b & 0x3) << 4): position, width, value."""
    if "&" not in text or "<<" not in text:
        return None
    text = unwrapped(text)
    parts = split_outer(text, "+")
    if len(parts) < 2:
        parts = split_outer(text, "|")
    if len(parts) < 2:
        return None
    result = []
    for part in parts:
        match = _TERM.match(part)
        if not match:
            return None
        mask = integer(match["mask"]) or 0
        result.append((int(match["shift"] or 0), mask.bit_length(), match["value"]))
    return result


class Values:
    """Reads the values of one file. The same text is always the same cell."""

    def __init__(self, evaluator: Evaluator, unresolved: Callable[[str, int], None]):
        self.evaluator, self.unresolved = evaluator, unresolved
        self._known: dict[str, Cell] = {}

    def cell(self, node: Node) -> Cell:
        if node.items is not None:
            return self._list(node)
        return self.of(node.text, node.line)

    def of(self, text: str, line: int = 0) -> Cell:
        cell = self._known.get(text)
        if cell is None:
            cell = self._known[text] = self._read(text, line)
        return cell

    def _list(self, node: Node) -> Cell:
        cells = [self.cell(item) for item in node.items or []]
        cell: Cell = {"r": "{" + ", ".join(c["r"] for c in cells) + "}", "t": "list"}
        if all(c["t"] in ("int", "bool", "float", "symbol", "expression") for c in cells):
            cell["v"] = [c.get("v") for c in cells]
        if names := [s for c in cells for s in c.get("s", ())]:
            cell["s"] = names
        return cell

    def _read(self, text: str, line: int) -> Cell:
        if (number := integer(text)) is not None:
            return {"r": text, "v": number, "t": "int"}
        if text.startswith('"'):
            value = "".join(re.findall(r'"((?:\\.|[^"\\])*)"', text))
            return {"r": text, "v": value, "t": "text"}
        macro = self.evaluator.macro
        bare = self._without_casts(text)
        if bare in NULLS:
            return {"r": text, "t": "null"}
        if bare in ("TRUE", "FALSE"):
            return {"r": text, "v": bare == "TRUE", "t": "bool"}
        names = [n for n in _NAME.findall(bare) if n not in _TYPE_WORDS and n not in NULLS]
        single = bool(re.fullmatch(r"[A-Za-z_]\w*", bare))
        try:
            value = self.evaluator.evaluate(text)
            kind = "symbol" if single else "expression" if names or not _is_number(bare) else ""
            kind = kind or ("float" if isinstance(value, float) else "int")
            return {"r": text, "v": value, "t": kind, **({"s": names} if names else {})}
        except (NotConstant, RecursionError) as exc:
            missing = str(exc)
        target = bare
        for _ in range(8):  # a macro for an address, such as "#define NOTIFY (&Function)"
            found = macro(target) if re.fullmatch(r"\w+", target) else None
            if not found or found.params is not None or not found.body:
                break
            target = self._without_casts(found.body)
        if target in NULLS:
            return {"r": text, "t": "null", "s": names}
        address = _ADDRESS.match(target)
        if address:
            cell: Cell = {"r": text, "t": "address", "s": names}
            index = 0
            if address[3]:
                try:
                    index = int(self.evaluator.evaluate(address[3]))
                except NotConstant, RecursionError:
                    index = -1
            cell["a"] = [address[2], index]
            if not address[1] and not address[3]:
                cell["t"] = "unknown"  # an array or a function, else links.py reports it
                cell["at"] = line
            return cell
        if _CALL.match(bare):
            return {"r": text, "t": "call", "s": names}
        if missing:
            self.unresolved(missing, line)
        return {"r": text, "t": "unknown", **({"s": names} if names else {})}

    def _without_casts(self, text: str) -> str:
        text = unwrapped(text)
        while (match := _CAST.match(text)) and (
            match[2] or match[1] in _TYPE_WORDS or not self.evaluator.macro(match[1])
        ):
            text = unwrapped(flat(text[match.end() :]))
        return text


def _is_number(text: str) -> bool:
    return bool(re.fullmatch(r"[-+~]?\s*[\d.][\w.]*(?:[eE][-+]?\d+)?[fFlLuU]*", text))
