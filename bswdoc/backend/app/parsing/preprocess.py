"""Follows #include and #if as a compiler does, and leaves every macro in the data as it is.

The names of macros are what connects the modules, so expanding them would lose the links.

An upload often misses headers that are not generated. A file that is included through one of them
is then never read, and its switches would look like undefined ones. `Definitions` is the answer to
that: a second look into all headers of the variant, for names that are unknown otherwise.
"""

import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator
from pathlib import PurePosixPath

from app.parsing.expression import Evaluator, NotConstant
from app.parsing.source import Macro, SourceFile

_INCLUDE = re.compile(r'["<]([^">]+)[">]')
_SECTION = re.compile(r"_(START|STOP)_SEC_")
_DEEPEST = 80
# Copies for unit tests and templates are the last choice for a header.
_COPIES = re.compile(r"(^|/)(tests?|unit_?tests?|stubs?|mocks?|templates?|examples?)(/|_|$)", re.I)


def skipped_header(name: str) -> bool:
    """These only open and close memory sections. They have no guard, and nothing to read."""
    return name.lower().endswith("memmap.h")


class Files:
    """All files of one configuration, found by path or by the name in an #include."""

    def __init__(self, files: Iterable[SourceFile]):
        self.by_path = {file.path: file for file in files}
        self._by_name: dict[str, list[SourceFile]] = defaultdict(list)
        for file in self.by_path.values():
            self._by_name[file.name.lower()].append(file)

    def included(self, name: str, near: SourceFile, home: str) -> SourceFile | None:
        """The names of generated files are not always written in the same case."""
        wanted = PurePosixPath(name)
        found = self._by_name.get(wanted.name.lower(), [])
        if len(found) < 2:
            return found[0] if found else None

        def rank(file: SourceFile):
            return (
                not file.path.lower().endswith(str(wanted).lower().lstrip("./")),
                _folder(file) != _folder(near),
                not file.path.startswith(home + "/"),
                bool(_COPIES.search(_folder(file))),
                file.name != wanted.name,
                -_common(file.path, home),
                file.path,
            )

        return min(found, key=rank)


def _folder(file: SourceFile) -> str:
    return str(PurePosixPath(file.path).parent)


def _common(a: str, b: str) -> int:
    count = 0
    for x, y in zip(a.split("/"), b.split("/"), strict=False):
        if x != y:
            break
        count += 1
    return count


class Notes:
    """What was not clear while reading. Counted, because it repeats thousands of times."""

    def __init__(self):
        self.found: dict[tuple[str, str], Counter[str]] = defaultdict(Counter)

    def add(self, code: str, text: str, where: str) -> None:
        self.found[code, text][where] += 1


class Unit:
    """One C file with all that it includes, or all headers together."""

    def __init__(self, files: Files, home: str, notes: Notes, definitions: Definitions | None):
        self.files, self.home, self.notes, self.definitions = files, home, notes, definitions
        self.macros: dict[str, Macro] = {}
        self.active: dict[str, str] = {}  # the text of each file that is left, line for line
        self.stack: list[SourceFile] = []
        self.evaluator = Evaluator(self.find, unknown=self._unknown)

    def find(self, name: str) -> Macro | None:
        macro = self.macros.get(name)
        if macro is None and self.definitions:
            macro = self.definitions.find(name, self.stack)
        return macro

    def _unknown(self, name: str) -> None:
        if self.stack:
            self.notes.add("UNDEFINED_IN_IF", name, self.stack[-1].path)

    def read(self, file: SourceFile) -> None:
        if file in self.stack or len(self.stack) > _DEEPEST:
            return
        self.stack.append(file)
        try:
            self._read(file)
        finally:
            self.stack.pop()

    def _read(self, file: SourceFile) -> None:
        text = file.text
        kept: list[str] = []
        pos = 0
        # For each open #if: whether this branch is read, whether one was, and whether all around is
        branches: list[list[bool]] = []
        reading = True

        def keep(until: int) -> None:
            part = text[pos:until]
            kept.append(part if reading else "\n" * part.count("\n"))

        for directive in file.directives:
            keep(directive.start)
            kept.append("\n" * text.count("\n", directive.start, directive.end))
            pos = directive.end
            word = directive.word
            if word in ("if", "ifdef", "ifndef"):
                holds = reading and self._holds(word, directive.rest, file, directive.line)
                branches.append([holds, holds, reading])
                reading = holds
            elif word in ("elif", "else", "endif"):
                if not branches:
                    self.notes.add("UNBALANCED_IF", f"#{word} without #if", file.path)
                    continue
                branch = branches[-1]
                if word == "endif":
                    reading = branch[2]
                    branches.pop()
                    continue
                branch[0] = (
                    branch[2]
                    and not branch[1]
                    and (word == "else" or self._holds("if", directive.rest, file, directive.line))
                )
                branch[1] = branch[1] or branch[0]
                reading = branch[0]
            elif not reading:
                continue
            elif word == "define" and directive.macro:
                if not _SECTION.search(directive.macro.name):
                    self.macros[directive.macro.name] = directive.macro
            elif word == "undef":
                self.macros.pop(directive.rest.split(" ")[0], None)
            elif word == "include":
                self._include(directive.rest, file)
            elif word == "error":
                self.notes.add("ERROR_DIRECTIVE", directive.rest[:200], file.path)
        keep(len(text))
        if branches:
            self.notes.add("UNBALANCED_IF", "#if without #endif", file.path)
        active = "".join(kept)
        # A header without a guard, or one that is read again with other switches, adds to the first
        before = self.active.get(file.path)
        if before is None or before.isspace() or not before:
            self.active[file.path] = active
        elif active.strip():
            self.active[file.path] = _merge(before, active)

    def _holds(self, word: str, rest: str, file: SourceFile, line: int) -> bool:
        if word != "if":
            name = rest.split(" ")[0]
            return (self.find(name) is not None) == (word == "ifdef")
        try:
            return bool(self.evaluator.evaluate(rest))
        except NotConstant, RecursionError:
            self.notes.add("UNREADABLE_IF", rest[:200], f"{file.path}:{line}")
            return False

    def _include(self, rest: str, file: SourceFile) -> None:
        match = _INCLUDE.match(rest)
        if not match or skipped_header(match[1]):
            return
        found = self.files.included(match[1], file, self.home)
        if found:
            self.read(found)
        else:
            self.notes.add("MISSING_HEADER", PurePosixPath(match[1]).name, file.path)


def _merge(first: str, second: str) -> str:
    """Both have the same number of lines. A line that is only in one of them is kept."""
    pairs = zip(first.split("\n"), second.split("\n"), strict=True)
    return "\n".join(a if a.strip() else b for a, b in pairs)


class Definitions:
    """All macros of the headers of a variant, for names that a file does not get by itself."""

    def __init__(self, files: Files, headers: list[SourceFile], home: str, notes: Notes):
        self.guards = {file.guard for file in files.by_path.values() if file.guard}
        self._defined_in: dict[str, list[SourceFile]] = defaultdict(list)
        for file in headers:
            for name in {d.macro.name for d in file.directives if d.macro}:
                self._defined_in[name].append(file)
        self.unit = Unit(files, home, notes, None)
        self._done: set[str] = set()
        # While the headers are read one after the other, a switch can be asked for before the
        # header with it had its turn. Then this header is read first.
        self.unit.find = self._find_or_read  # type: ignore[method-assign]
        self.unit.evaluator.macro = self._find_or_read
        for file in headers:
            self._read(file)

    def _read(self, file: SourceFile) -> None:
        if file.path not in self._done:
            self._done.add(file.path)
            self.unit.read(file)

    def _find_or_read(self, name: str) -> Macro | None:
        macro = self.unit.macros.get(name)
        if macro is not None or name in self.guards:
            return macro
        for file in self._defined_in.get(name, ()):
            if file not in self.unit.stack and file.path not in self.unit.active:
                self._read(file)
                if found := self.unit.macros.get(name):
                    return found
        return None

    def find(self, name: str, reading: list[SourceFile]) -> Macro | None:
        """Not for a guard, and not for what an open file defines itself further down."""
        if name in self.guards:
            return None
        macro = self.unit.macros.get(name)
        if macro is None or any(file.path == macro.file for file in reading):
            return None
        return macro

    def macros(self) -> Iterator[Macro]:
        return iter(self.unit.macros.values())
