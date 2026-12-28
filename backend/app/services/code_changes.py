"""What is different between two versions of the source code: functions, constants, and the rest
of the files. A change of only comments or spaces is none."""

import re
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.models import CodeVersion
from app.processing import code_scan
from app.services.errors import ServiceError
from app.services.source_code import _open

MOST_CHANGES = 2000  # that are listed
MOST_NAMES = 60  # of a change
MOST_LINES = 6000  # of one side. Longer files are only said to be different
AROUND = 3  # lines around a change of a file

_COMMENT = re.compile(
    r'"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'|//[^\n]*|/\*.*?(?:\*/|\Z)', re.DOTALL
)
_WORD = re.compile(r"[A-Za-z_]\w*")


@dataclass(frozen=True)
class Row:
    """A line: of both versions, or only the old (-) or the new one (+)"""

    mark: str
    old: int | None
    new: int | None
    text: str


@dataclass
class Change:
    kind: str  # changed, added or removed
    what: str  # function, constant or file: what is in no function
    name: str
    path: str = ""  # of the new version, and the line. Empty: it is gone
    line: int = 0
    old_path: str = ""
    old_line: int = 0
    value: str = ""  # of a constant
    old_value: str = ""
    added: int = 0  # lines
    removed: int = 0
    names: list[str] = field(default_factory=list)  # in the lines that are different


@dataclass
class Changes:
    rows: list[Change]
    more: int = 0  # that are not listed


@dataclass
class _Function:
    name: str
    path: str
    line: int
    text: str
    keys: list[str]

    @property
    def tokens(self) -> str:
        return " ".join(k for k in self.keys if k)


def before(s: Session, x: CodeVersion) -> list[CodeVersion]:
    """The other versions of the project: the one that came right before this one first"""
    others = s.scalars(
        select(CodeVersion).where(
            CodeVersion.workspace_id == x.workspace_id, CodeVersion.project == x.project,
            CodeVersion.ready, CodeVersion.id != x.id,
        )
    ).all()  # fmt: skip
    own = _order(x)
    older = sorted((o for o in others if _order(o) < own), key=_order, reverse=True)
    return [*older, *sorted((o for o in others if o not in older), key=_order)]


def _order(x: CodeVersion) -> tuple:
    """By the numbers of the version: 2.10 is after 2.9. Somebody can import the old one later."""
    return [int(n) for n in re.findall(r"\d+", x.version)], x.created_at


def _keys(text: str) -> list[str]:
    """Of each line what counts: without comments, and with single spaces"""

    def blank(m: re.Match[str]) -> str:
        return m[0] if m[0][0] in "\"'" else " " + "\n" * m[0].count("\n")

    return [" ".join(x.split()) for x in _COMMENT.sub(blank, text).split("\n")]


def _is_code(path: str) -> bool:
    return path.rpartition(".")[2].lower() in code_scan.CODE


def _lines(path: str, text: str) -> list[str]:
    return _keys(text) if _is_code(path) else [" ".join(x.split()) for x in text.split("\n")]


def compare(old: Path, new: Path, text: str = "") -> Changes:
    """`text`: only changes with one of these names in them, or in their function"""
    with _open(old) as a, _open(new) as b:
        pairs, gone, came = _pairs(a, b)
        found: list[Change] = []
        lost, fresh = [], []  # functions, which can have moved to another file
        for (old_id, old_path), (new_id, new_path) in pairs:
            _compare_file(a, b, (old_id, old_path), (new_id, new_path), found, lost, fresh)
        for file, path in gone:
            _whole(a, file, path, found, lost, "removed")
        for file, path in came:
            _whole(b, file, path, found, fresh, "added")
    _moved(found, lost, fresh)
    if wanted := {x.casefold() for x in _WORD.findall(text)}:
        found = [x for x in found if _is_about(x, wanted)]
    found.sort(key=lambda x: (x.path or x.old_path, x.line or x.old_line))
    return Changes(found[:MOST_CHANGES], max(len(found) - MOST_CHANGES, 0))


def _is_about(x: Change, wanted: set[str]) -> bool:
    there = [x.name, x.path or x.old_path, *x.names]
    return any(w in t.casefold() for w in wanted for t in there)


def _pairs(a: sqlite3.Connection, b: sqlite3.Connection):
    """The files that are not the same. One can be in another folder now."""
    old = {p: (i, hash(t)) for i, p, t in a.execute("SELECT id, path, text FROM files")}
    new = {p: (i, hash(t)) for i, p, t in b.execute("SELECT id, path, text FROM files")}
    pairs = [((old[p][0], p), (i, p)) for p, (i, t) in new.items() if p in old and old[p][1] != t]
    gone = {p: old[p][0] for p in old.keys() - new.keys()}
    came = {p: new[p][0] for p in new.keys() - old.keys()}
    by_name: dict[str, list[list[str]]] = defaultdict(lambda: [[], []])
    for side, paths in enumerate((gone, came)):
        for p in paths:
            by_name[p.rpartition("/")[2]][side].append(p)
    for was, now in by_name.values():
        if len(was) == len(now) == 1:
            pairs.append(((gone.pop(was[0]), was[0]), (came.pop(now[0]), now[0])))
    return pairs, [(i, p) for p, i in gone.items()], [(i, p) for p, i in came.items()]


def _text(db: sqlite3.Connection, file: int) -> str:
    return db.execute("SELECT text FROM files WHERE id = ?", (file,)).fetchone()[0]


def _functions(db: sqlite3.Connection, file: int, path: str, text: str, keys: list[str]):
    """The functions of a file, and what is left without them, with the numbers of the lines"""
    lines = text.split("\n")
    rows = "SELECT name, start, stop FROM functions WHERE file = ? ORDER BY start"
    found, inside = [], set()
    for name, start, stop in db.execute(rows, (file,)):
        part = slice(start - 1, stop)
        found.append(_Function(name, path, start, "\n".join(lines[part]), keys[part]))
        inside.update(range(start, stop + 1))
    return found, [(n, k) for n, k in enumerate(keys, 1) if k and n not in inside]


def _constants(db: sqlite3.Connection, file: int) -> dict[str, tuple[str, int]]:
    """One can be there several times with #if. Then all its values count."""
    found: dict[str, tuple[str, int]] = {}
    rows = "SELECT name, value, line FROM constants WHERE file = ? ORDER BY line"
    for name, value, line in db.execute(rows, (file,)):
        value = " ".join(value.split())
        if name in found:
            before, line = found[name]
            value = f"{before} or {value}"
        found[name] = value, line
    return found


def _compare_file(a, b, was: tuple[int, str], now: tuple[int, str], found: list[Change],
                  lost: list[_Function], fresh: list[_Function]) -> None:  # fmt: skip
    (old_id, old_path), (new_id, path) = was, now
    old_text, text = _text(a, old_id), _text(b, new_id)
    old_keys, keys = _lines(old_path, old_text), _lines(path, text)
    if [k for k in old_keys if k] == [k for k in keys if k]:
        return
    old_functions, old_rest = _functions(a, old_id, old_path, old_text, old_keys)
    functions, rest = _functions(b, new_id, path, text, keys)
    by_name: dict[str, list[_Function]] = defaultdict(list)
    for x in old_functions:
        by_name[x.name].append(x)
    for x in functions:
        if not (same := by_name.get(x.name)):
            fresh.append(x)
            continue
        # The same name is there again with #if, or with other parameters.
        like = next((o for o in same if o.tokens == x.tokens), same[0])
        same.remove(like)
        _changed(found, like, x)
    lost += [x for some in by_name.values() for x in some]
    old_constants, constants = _constants(a, old_id), _constants(b, new_id)
    known = set()  # lines that are told as constants
    for name in dict.fromkeys([*constants, *old_constants]):
        (value, line), (old_value, old_line) = (
            constants.get(name, ("", 0)), old_constants.get(name, ("", 0)))  # fmt: skip
        if value == old_value:
            continue
        kind = "changed" if line and old_line else "added" if line else "removed"
        known |= {("+", line), ("-", old_line)}
        found.append(Change(
            kind, "constant", name, path if line else "", line, old_path if old_line else "",
            old_line, value, old_value, names=[name, *_names([value, old_value])],
        ))  # fmt: skip
    _rest(found, old_path, old_rest, path, rest, known)


def _rest(found: list[Change], old_path: str, old: list[tuple[int, str]], path: str,
          new: list[tuple[int, str]], known: set[tuple[str, int]]) -> None:  # fmt: skip
    """Types, variables and everything else that is in no function"""
    was, now = Counter(k for _, k in old), Counter(k for _, k in new)
    less = [(n, k) for n, k in old if was[k] > now[k] and ("-", n) not in known]
    more = [(n, k) for n, k in new if now[k] > was[k] and ("+", n) not in known]
    if less or more:
        found.append(Change(
            "changed", "file", path.rpartition("/")[2], path, more[0][0] if more else 1, old_path,
            less[0][0] if less else 1, added=len(more), removed=len(less),
            names=_names(k for _, k in (*more, *less)),
        ))  # fmt: skip


def _names(texts: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(w for t in texts for w in _WORD.findall(t)))[:MOST_NAMES]


def _changed(found: list[Change], old: _Function, new: _Function) -> None:
    if old.tokens == new.tokens:
        return
    rows = _rows(old.keys, new.keys, old.keys, new.keys, 1, 1)
    other = [r for r in rows if r.mark != " " and r.text]
    found.append(Change(
        "changed", "function", new.name, new.path, new.line, old.path, old.line,
        added=sum(r.mark == "+" for r in other), removed=sum(r.mark == "-" for r in other),
        names=_names(r.text for r in other),
    ))  # fmt: skip


def _whole(db: sqlite3.Connection, file: int, path: str, found: list[Change],
           functions: list[_Function], kind: str) -> None:  # fmt: skip
    text = _text(db, file)
    keys = _lines(path, text)
    own, _ = _functions(db, file, path, text, keys)
    functions += own
    count, name = sum(map(bool, keys)), path.rpartition("/")[2]
    where = {"path": path, "line": 1} if kind == "added" else {"old_path": path, "old_line": 1}
    lines = {"added" if kind == "added" else "removed": count}
    found.append(Change(kind, "file", name, **where, **lines))


def _moved(found: list[Change], lost: list[_Function], fresh: list[_Function]) -> None:
    was, now = Counter(x.name for x in lost), Counter(x.name for x in fresh)
    old = {x.name: x for x in lost if was[x.name] == now[x.name] == 1}
    for x in fresh:
        if x.name in old:
            _changed(found, old[x.name], x)
        else:
            found.append(Change("added", "function", x.name, x.path, x.line,
                                added=sum(map(bool, x.keys)), names=_names(x.keys)))  # fmt: skip
    found += [
        Change("removed", "function", x.name, old_path=x.path, old_line=x.line,
               removed=sum(map(bool, x.keys)), names=_names(x.keys))
        for x in lost if x.name not in old
    ]  # fmt: skip


# ---------------------------------------------------------------- the lines of one change


def difference(
    old: Path, new: Path, old_path: str, old_line: int, path: str, line: int, whole: bool = False
) -> list[Row]:
    """The lines of both versions. Of a function, if one begins at this line, or else the parts of
    the file that are different. `whole`: always of the file"""
    a = _side(old, old_path, old_line, whole)
    b = _side(new, path, line, whole)
    if max(len(a[0]), len(b[0])) > MOST_LINES:
        raise ServiceError(400, f"This file has more than {MOST_LINES:,} lines. Open it instead.")
    rows = _rows(a[0], b[0], a[1], b[1], a[2], b[2])
    return rows if a[3] or b[3] else _near(rows)


def _side(code: Path, path: str, line: int, whole: bool) -> tuple[list[str], list[str], int, bool]:
    """Its lines, what counts of them, the number of the first one, and whether it is a function"""
    if not path:
        return [], [], 1, False
    with _open(code) as db:
        file = db.execute("SELECT id, text FROM files WHERE path = ?", (path,)).fetchone()
        if file is None:
            raise ServiceError(404, f"There is no file {path[:200]}.")
        rows = "SELECT start, stop FROM functions WHERE file = ? AND start = ?"
        function = None if whole else db.execute(rows, (file[0], line)).fetchone()
    lines, keys = file[1].split("\n"), _lines(path, file[1])
    if not function:
        return lines, keys, 1, False
    part = slice(function[0] - 1, function[1])
    return lines[part], keys[part], function[0], True


def _rows(old: Sequence[str], new: Sequence[str], old_keys: Sequence[str],
          keys: Sequence[str], old_first: int, first: int) -> list[Row]:  # fmt: skip
    # What is the same at both ends stays there, or a "}" is matched with another one.
    least = min(len(old), len(new))
    top = next((i for i in range(least) if old_keys[i] != keys[i]), least)
    rest = least - top
    end = next((i for i in range(rest) if old_keys[-1 - i] != keys[-1 - i]), rest)
    between = slice(top, len(old) - end), slice(top, len(new) - end)
    codes = SequenceMatcher(None, old_keys[between[0]], keys[between[1]], False).get_opcodes()
    found = [Row(" ", old_first + i, first + i, new[i]) for i in range(top)]
    for what, i1, i2, j1, j2 in codes:
        was, now = range(top + i1, top + i2), range(top + j1, top + j2)
        if what == "equal":
            found += [Row(" ", old_first + i, first + j, new[j])
                      for i, j in zip(was, now, strict=True)]  # fmt: skip
            continue
        found += [Row("-", old_first + i, None, old[i]) for i in was]
        found += [Row("+", None, first + j, new[j]) for j in now]
    n, m = len(old) - end, len(new) - end
    return found + [Row(" ", old_first + n + i, first + m + i, new[m + i]) for i in range(end)]


def _near(rows: list[Row]) -> list[Row]:
    """Only the changes, with some lines around them. A gap is a jump of the numbers."""
    near = {n + d for n, r in enumerate(rows) if r.mark != " " for d in range(-AROUND, AROUND + 1)}
    return [r for n, r in enumerate(rows) if n in near]
