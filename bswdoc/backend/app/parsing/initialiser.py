"""Declarations with a value, and their { ... } lists with all comments.

The comments are half of the configuration: names of messages, events and blocks are only there.
They are kept with the element that they belong to:

    head    after the opening brace, alone in its line:   { /*Ipdu: X*/
    lead    before the element:                           /*0:X*/ {...}      /*TxPduLength*/8u
    trail   behind it, before or after the comma:         { 1u }, /* X */    1500U, /* Mtu */
"""

import re
from collections.abc import Iterator
from dataclasses import dataclass, field

from app.parsing.source import COMMENT, LITERAL, comment_text, without_comments

_MARK = re.compile(rf"(?P<comment>{COMMENT})|(?P<literal>{LITERAL})|(?P<mark>[{{}}(),;\[\]])", re.S)
# Nothing but comments until the end of the line
_REST_IS_COMMENT = re.compile(r"(?:[ \t]|/\*.*?\*/|//[^\n]*)*(?:\n|\Z)", re.S)
_STORAGE = re.compile(
    r"\b(static|extern|const|volatile|register|inline|LOCAL|STATIC|AUTOMATIC)\b"
    r"|__attribute__\s*\(\(.*?\)\)",
    re.S,
)
_NAMED = re.compile(r"^(?P<type>.*?)(?P<name>[A-Za-z_]\w*)\s*(?P<dims>(?:\[[^\]]*\]\s*)*)$", re.S)
_FUNCTIONS = re.compile(
    r"^(?P<type>.*?)\(\s*\*\s*(?:const\s+)?(?P<name>\w+)\s*(?P<dims>(?:\[[^\]]*\]\s*)*)\)\s*\(.*\)$",
    re.S,
)
_ABSTRACT = re.compile(r"^(?:CONST|VAR|P2CONST|P2VAR|CONSTP2CONST|CONSTP2VAR)\s*\(\s*([^,)]+)")
_SPACE = re.compile(r"\s+")


@dataclass(slots=True)
class Node:
    line: int
    text: str = ""  # a value as written, in one line and without comments
    items: list[Node] | None = None  # a { ... } list
    head: list[str] = field(default_factory=list)
    lead: list[str] = field(default_factory=list)
    trail: list[str] = field(default_factory=list)


@dataclass(slots=True)
class Declaration:
    name: str
    ctype: str
    dims: list[str]
    line: int
    value: Node
    above: list[str]  # comments above it, which often name the columns


class _Lines:
    """The line of an offset. Asked in rising order, so it only counts what is new."""

    def __init__(self, text: str, first: int):
        self.text, self.pos, self.line = text, 0, first

    def at(self, offset: int) -> int:
        if offset > self.pos:
            self.line += self.text.count("\n", self.pos, offset)
            self.pos = offset
        return self.line


def flat(text: str) -> str:
    return _SPACE.sub(" ", text).strip()


class _Reader:
    def __init__(self, text: str, first_line: int):
        self.text, self.pos, self.lines = text, 0, _Lines(text, first_line)

    def next(self) -> re.Match | None:
        match = _MARK.search(self.text, self.pos)
        if match:
            self.pos = match.end()
        return match

    def skip_braces(self) -> None:
        depth = 1
        while depth and (match := self.next()):
            depth += {"{": 1, "}": -1}.get(match["mark"] or "", 0)

    def ends_line(self, offset: int) -> bool:
        return _REST_IS_COMMENT.match(self.text, offset) is not None

    def starts_line(self, offset: int) -> bool:
        return not self.text[self.text.rfind("\n", 0, offset) + 1 : offset].strip()

    def list(self, line: int) -> Node:
        """After the opening brace."""
        text, lines = self.text, self.lines
        result = Node(line, items=[])
        items = result.items
        current: Node | None = None  # an element that is itself a list, or a value with a comment
        lead: list[str] = []
        parts: list[str] = []
        start = self.pos
        first = 0  # line of the value
        parens = 0
        # Where a comment belongs to the element before it: its comma is in the same line
        behind: Node | None = result

        def finish() -> None:
            nonlocal current, lead, parts
            value = flat("".join(parts))
            if current is None and value:
                current = Node(first, value)
            if current is not None:
                if current.items is None:
                    current.text = value
                current.lead = lead
                items.append(current)
                lead = []
            parts = []

        while match := self.next():
            piece = text[start : match.start()]
            begun = current is not None or parts or not piece.isspace() and piece
            if piece and not piece.isspace():
                if not parts and current is None:
                    first = lines.at(match.start() - len(piece.lstrip()))
                parts.append(piece)
            if behind is not None and "\n" in piece:
                behind = None
            start = self.pos
            if match["comment"]:
                note = comment_text(match["comment"])
                parts.append(" ") if parts else None
                if begun:
                    if current is None:
                        current = Node(first)
                    current.trail.append(note)
                elif behind is not None and self.ends_line(self.pos):
                    (behind.head if behind is result else behind.trail).append(note)
                else:
                    lead.append(note)
                if match["comment"].startswith("//") or "\n" in match["comment"]:
                    behind = None
                continue
            behind = None
            mark = match["mark"]
            if mark is None:  # a string
                if not parts and current is None:
                    first = lines.at(match.start())
                parts.append(match["literal"])
            elif mark in "([":
                if not parts and current is None:
                    first = lines.at(match.start())
                parens += 1
                parts.append(mark)
            elif mark in ")]":
                parens -= 1
                parts.append(mark)
            elif mark == "{":
                current = self.list(lines.at(match.start()))
                start = self.pos
                parts = []
            elif parens > 0:
                parts.append(mark)
            elif mark == ",":
                finish()
                # "," alone at the start of a line: what follows it belongs to the next element
                if items and not self.starts_line(match.start()):
                    behind = items[-1]
                current = None
            else:  # "}", or a ";" that should not be here
                finish()
                return result
        finish()
        return result


def initialiser(text: str, first_line: int = 1) -> Node:
    """The { ... } in the body of a macro."""
    reader = _Reader(re.sub(r"\\([ \t]*(?:\n|\Z))", r" \1", text), first_line)
    while (match := reader.next()) and match["mark"] != "{":
        pass
    return reader.list(first_line)


def declarations(text: str, first_line: int = 1) -> Iterator[Declaration]:
    """All that have a value, at the outer level. Functions and types are skipped."""
    text = text if "\\" not in text else re.sub(r"\\([ \t]*(?:\n|\Z))", r" \1", text)
    reader = _Reader(text, first_line)
    start = 0  # of the declaration that is being read
    comments: list[str] = []
    parens = 0
    while match := reader.next():
        if match["comment"]:
            if not without_comments(text[start : match.start()]).strip():
                comments.append(comment_text(match["comment"]))
            continue
        mark = match["mark"]
        if mark is None:
            continue
        if mark in "([":
            parens += 1
        elif mark in ")]":
            parens = max(0, parens - 1)
        elif mark == "{" and parens == 0:
            before = without_comments(text[start : match.start()]).rstrip()
            named = _declared(before[:-1]) if before.endswith("=") else None
            line = reader.lines.at(match.start())
            if named:
                yield Declaration(*named, line, reader.list(line), comments)
            else:  # a function or a type
                reader.skip_braces()
            if named or not re.search(r"\b(typedef|struct|union|enum)\b", before):
                start, comments = reader.pos, []
        elif mark == ";" and parens == 0:
            before = without_comments(text[start : match.start()])
            left, equals, right = before.partition("=")
            named = _declared(left) if equals and "typedef" not in left else None
            if named:
                line = reader.lines.at(match.start())
                yield Declaration(*named, line, Node(line, flat(right)), comments)
            start, comments = reader.pos, []


def _declared(text: str) -> tuple[str, str, list[str]] | None:
    """Name, type and dimensions of what stands before the "="."""
    text = _STORAGE.sub(" ", text).strip()
    match = _FUNCTIONS.match(text) or _NAMED.match(text)
    if not match or not match["type"].strip():
        return None
    kind = flat(match["type"])
    if abstract := _ABSTRACT.match(kind):
        kind = abstract[1].strip()
    dims = [flat(x) for x in re.findall(r"\[([^\]]*)\]", match["dims"])]
    return match["name"], kind.replace(" *", "*"), dims
