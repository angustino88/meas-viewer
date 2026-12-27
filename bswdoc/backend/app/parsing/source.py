"""A source file, cut into text and preprocessor directives."""

import re
from bisect import bisect_right
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path, PurePosixPath

LITERAL = r'"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\''
COMMENT = r"/\*.*?(?:\*/|\Z)|//[^\n]*"
COMMENT_RE = re.compile(rf"(?P<literal>{LITERAL})|(?P<comment>{COMMENT})", re.S)
# Comments and literals are taken as a whole, so a # inside them is not a directive.
_NEXT = re.compile(rf"{LITERAL}|{COMMENT}|(?P<directive>^[ \t]*\#[ \t]*(?P<word>\w*))", re.S | re.M)
# The rest of a directive goes on after a backslash, and inside a comment of several lines.
_REST = re.compile(
    rf"(?:{LITERAL}|/\*.*?(?:\*/|\Z)|//(?:\\[ \t]*\n|[^\n])*|\\[ \t]*\n|[^\n])*", re.S
)
_DEFINE = re.compile(r"\s*([A-Za-z_]\w*)(\(([^)]*)\))?")


def without_comments(text: str) -> str:
    if "/*" not in text and "//" not in text:
        return text
    return COMMENT_RE.sub(lambda m: m[0] if m["literal"] is not None else " ", text)


def comment_text(comment: str) -> str:
    """The text of a comment without its frame: /*** ID: 2 / X ***/ is "ID: 2 / X"."""
    inner = comment[2:-2] if comment.startswith("/*") else comment[2:]
    return " ".join(inner.strip("*/!< \t\r\n").split())


def comments_in(text: str) -> list[str]:
    if "/*" not in text and "//" not in text:
        return []
    return [comment_text(m["comment"]) for m in COMMENT_RE.finditer(text) if m["comment"]]


@dataclass(slots=True)
class Macro:
    name: str
    params: list[str] | None  # None: not like a function
    body: str  # in one line and without comments
    raw: str  # as written, with its comments and lines, for macros that are whole tables
    file: str
    line: int
    comment: str

    @property
    def is_table(self) -> bool:
        return self.params is None and "{" in self.body and ("," in self.body or "=" in self.body)


@dataclass(slots=True)
class Directive:
    word: str
    rest: str  # without comments and line breaks
    start: int  # offsets in the text of the file
    end: int
    line: int
    macro: Macro | None = None


class SourceFile:
    def __init__(self, root: Path, path: str):
        self.root = root
        self.path = path
        self.name = PurePosixPath(path).name

    @cached_property
    def text(self) -> str:
        data = (self.root / self.path).read_bytes()
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("latin-1")
        return text.replace("\r\n", "\n").replace("\r", "\n")

    @cached_property
    def _lines(self) -> list[int]:
        return [m.start() for m in re.finditer("\n", self.text)]

    def line_at(self, offset: int) -> int:
        return bisect_right(self._lines, offset - 1) + 1

    @cached_property
    def directives(self) -> list[Directive]:
        text, found, pos = self.text, [], 0
        while match := _NEXT.search(text, pos):
            if match["directive"] is None:
                pos = match.end()
                continue
            end = _REST.match(text, match.end()).end()
            raw = text[match.end() : end]
            rest = re.sub(r"\\[ \t]*\n", " ", without_comments(raw)).strip()
            directive = Directive(
                match["word"], rest, match.start(), end, self.line_at(match.end())
            )
            if directive.word == "define" and (named := _DEFINE.match(raw)):
                # The parameters touch the name: "X (1)" is a value and "X(a)" is like a function.
                params = named[3]
                body_raw = raw[named.end() :] if params is not None else raw[named.end(1) :]
                body = re.sub(r"\\[ \t]*(\n|$)", " ", without_comments(body_raw))
                directive.macro = Macro(
                    named[1],
                    None if params is None else [p.strip() for p in params.split(",") if p.strip()],
                    " ".join(body.split()),
                    body_raw,
                    self.path,
                    directive.line,
                    " ".join(comments_in(body_raw)) if len(body_raw) < 2000 else "",
                )
            found.append(directive)
            pos = end
        return found

    @cached_property
    def guard(self) -> str | None:
        """The macro that keeps a header from being read twice."""
        first = self.directives[:2]
        if len(first) < 2 or not first[1].macro:
            return None
        name = first[1].macro.name
        if first[0].word == "ifndef" and first[0].rest.split()[:1] == [name]:
            return name
        if first[0].word == "if" and re.fullmatch(
            rf"\(?\s*!\s*defined\s*\(?\s*{name}\s*\)?\s*\)?", first[0].rest
        ):
            return name
        return None

    def forget(self) -> None:
        """Frees the memory of a large file that is not needed again."""
        for name in ("text", "_lines", "directives"):
            self.__dict__.pop(name, None)
