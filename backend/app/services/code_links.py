"""Which signal of a recording is which variable of the source code.

What people have said counts first. Then what the code says itself: Com_ReceiveSignal and
Com_SendSignal have the name of the signal and the variable in one line, and the ports of the RTE
hand the value on. Last, a variable that was recorded with its own name, as XCP does it.
"""

import re
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, replace
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, joinedload

from app.domain.models import ChannelGroup, CodeLink, CodeVersion, Signal, User
from app.processing import code_scan
from app.services.code_files import Database
from app.services.errors import ServiceError
from app.services.source_code import _Files, _open

MOST = 5000  # that people have said, of a project
MOST_AT_ONCE = 500  # names in one query
PEOPLE, CODE, NAME = "people", "code", "name"

_COM = re.compile(
    r"\bCom_(?P<how>Send|Receive)Signal\w*\s*\(\s*(?P<id>\w+)\s*,\s*&?\s*(?P<to>[\w.>\[\]-]+)\s*\)"
)
_RTE = re.compile(
    r"\bRte_(?P<how>I?Read|I?Write|Receive|Send)_(?P<port>\w+)\s*\(\s*&?\s*(?P<to>[\w.>\[\]-]+)\s*\)"
)
_BEFORE = re.compile(r"^(?:\w*?ComSignal_|Com_)")
_PDU = re.compile(r"_o(?=[A-Z0-9])")  # generated: FCW_Status_oBrakeAssist_oCAN1
_SIDE = re.compile(r"^(?:RP|PP|R|P)_")  # the port of the reader and the one of the writer


@dataclass(frozen=True)
class Link:
    """`path` and `function`: where the variable has this meaning, or nothing: everywhere"""

    name: str
    path: str
    function: str
    signal: str | None  # its ID. None: not in this recording
    signal_name: str
    group: str
    how: str
    place: str = ""  # that says it, of the code
    id: str | None = None  # of what people have said
    by: str = ""

    @property
    def scope(self) -> tuple[str, str, str]:
        return self.name, self.path, self.function


def say(
    s: Session, x: CodeVersion, user: User, name: str, path: str, signal: str, group: str
) -> CodeLink:
    """For all versions of the project. What was said before about this variable is replaced."""
    name, signal = name.strip(), signal.strip()
    if not re.fullmatch(r"[A-Za-z_]\w*", name) or not signal:
        raise ServiceError(400, "A link needs the name of a variable and a signal.")
    same = (CodeLink.workspace_id == x.workspace_id, CodeLink.project == x.project)
    s.execute(delete(CodeLink).where(*same, CodeLink.name == name, CodeLink.path == path))
    if len(s.scalars(select(CodeLink.id).where(*same).limit(MOST)).all()) == MOST:
        raise ServiceError(400, f"A project can have {MOST:,} links. Delete some first.")
    link = CodeLink(
        workspace_id=x.workspace_id, project=x.project, name=name, path=path,
        signal_name=signal, group_name=group, by=user,
    )  # fmt: skip
    s.add(link)
    s.flush()
    return link


def forget(s: Session, x: CodeVersion, link_id: str) -> None:
    link = s.get(CodeLink, link_id)
    if link is None or (link.workspace_id, link.project) != (x.workspace_id, x.project):
        raise ServiceError(404, "This link was deleted.")
    s.delete(link)


def of_recording(s: Session, x: CodeVersion, code: Path, ids: list[str]) -> list[Link]:
    """`ids`: the recording, and those that are in the same window"""
    signals = list(
        s.scalars(
            select(Signal)
            .join(ChannelGroup)
            .where(ChannelGroup.measurement_id.in_(ids))
            .options(joinedload(Signal.group))
        )
    )
    said = _said(s, x, signals)
    with _open(code) as db:
        found = [*_only_one(_from_code(db, signals)), *_only_one(_same_name(db, signals))]
    links = {link.scope: link for link in reversed([*said, *found])}  # the first one counts
    return sorted(links.values(), key=lambda link: link.scope)


def of(links: Iterable[Link], name: str, path: str, function: str) -> Link | None:
    """The one that counts for a name at a place"""
    fitting = [x for x in links if x.name == name and _is_in(path, x.path)
               and x.function in ("", function)]  # fmt: skip
    # What people say about the file is above what the code says about a function.
    return max(fitting, key=lambda x: (x.how == PEOPLE, bool(x.function), x.path == path),
               default=None)  # fmt: skip


def _is_in(path: str, where: str) -> bool:
    return where in ("", path) or (where.endswith("/") and path.startswith(where))


def within(folder: str, links: list[Link]) -> list[Link]:
    """Those of a version that is in this folder, see code_files.py. They only count there: two
    control units can have the same name for something else."""
    return [
        replace(x, path=f"{folder}/{x.path}", place=x.place and f"{folder}/{x.place}")
        for x in links
    ]


def _said(s: Session, x: CodeVersion, signals: list[Signal]) -> list[Link]:
    rows = s.scalars(
        select(CodeLink)
        .where(CodeLink.workspace_id == x.workspace_id, CodeLink.project == x.project)
        .options(joinedload(CodeLink.by))
    )
    by_name = defaultdict(list)
    for y in signals:
        by_name[y.name].append(y)
    found = []
    for r in rows:
        same = by_name.get(r.signal_name, [])
        there = next((y for y in same if y.group.name == r.group_name), None)
        if there is None and len(same) == 1:
            there = same[0]
        found.append(Link(r.name, r.path, "", there and there.id, r.signal_name, r.group_name,
                          PEOPLE, id=r.id, by=r.by.display_name))  # fmt: skip
    return found


def _only_one(links: Iterable[Link]) -> list[Link]:
    """Not those that could be several signals, such as Distance of two structures"""
    found: dict[tuple, Link | None] = {}
    for x in links:
        before = found.get(x.scope, x)
        found[x.scope] = before if before and before.signal == x.signal else None
    return [x for x in found.values() if x]


def _link(name: str, y: Signal, how: str, **more: str) -> Link:
    scope = {"path": "", "function": ""} | more
    return Link(name=name, signal=y.id, signal_name=y.name, group=y.group.name, how=how, **scope)


def _same_name(db: Database, signals: list[Signal]) -> Iterable[Link]:
    """XCP records variables with their names, some with the file or the structure before it."""
    by_name = defaultdict(list)
    for y in signals:
        if y.group.kind != "uds":
            by_name[re.sub(r"(\[\w*\])+$", "", y.name).split(".")[-1]].append(y)
    wanted = [n for n, some in by_name.items() if len(some) == 1]
    for i in range(0, len(wanted), MOST_AT_ONCE):
        some = wanted[i : i + MOST_AT_ONCE]
        query = f"SELECT name FROM names WHERE name IN ({','.join('?' * len(some))})"
        for (name,) in db.execute(query, some):
            yield _link(name, by_name[name][0], NAME)


def _named(text: str, by_name: dict[str, list[Signal]]) -> Signal | None:
    """The signal that an ID such as ComConf_ComSignal_FCW_Status_oBrakeAssist means"""
    whole = _BEFORE.sub("", text).casefold()
    if rows := by_name.get(whole):
        return rows[0] if len(rows) == 1 else None
    name, *others = _PDU.split(_BEFORE.sub("", text))
    rows = by_name.get(name.casefold(), [])
    if len(rows) > 1:
        rows = [y for y in rows if any(o.casefold().startswith(y.group.name.casefold())
                                       for o in others)]  # fmt: skip
    return rows[0] if len(rows) == 1 else None


def _from_code(db: Database, signals: list[Signal]) -> Iterable[Link]:
    by_name = defaultdict(list)
    for y in signals:
        by_name[y.name.casefold()].append(y)
    files = _Files(db)
    ports: dict[str, tuple[Signal, str]] = {}  # what a port has, and the place that says it
    calls = []
    texts = "SELECT id, path, text FROM files WHERE instr(text, ?) > 0"
    for file, path, text in db.execute(texts, ("Com_",)):
        bare = code_scan.without_comments(text)
        lines = code_scan.Lines(text)
        ends = []  # of the values that a local variable had before
        for m in sorted([*_COM.finditer(bare), *_RTE.finditer(bare)], key=lambda m: m.start()):
            line = lines.at(m.start())
            inside = files.function(file, line)
            function = inside[0] if inside else ""
            if m.re is _RTE:
                ends.append((function, m["to"], m["how"], _SIDE.sub("", m["port"])))
                continue
            if not (y := _named(m["id"], by_name)):
                continue
            place, name = f"{path}:{line}", re.split(r"\.|->", m["to"])[-1].split("[")[0]
            if name != m["to"]:  # a member has this meaning everywhere
                yield _link(name, y, CODE, place=place)
                continue
            if m["how"] == "Receive":
                calls.append((path, function, name, y, place))
                yield _link(name, y, CODE, path=path, function=function, place=place)
                continue
            # The same variable is often used for one signal after the other.
            read = next(
                (
                    p
                    for f, to, how, p in reversed(ends)
                    if (f, to) == (function, name) and how.endswith(("Read", "Receive"))
                ),
                "",
            )
            if read:
                ports.setdefault(read, (y, place))
            else:
                yield _link(name, y, CODE, path=path, function=function, place=place)
        for path_, function, name, y, place in calls:
            if path_ == path:
                for f, to, how, port in ends:
                    if (f, to) == (function, name) and how.endswith(("Write", "Send")):
                        ports.setdefault(port, (y, place))
    if not ports:
        return
    for file, path, text in db.execute(texts, ("Rte_",)):
        bare = code_scan.without_comments(text)
        lines = code_scan.Lines(text)
        mixed: dict[tuple[str, str], set[str]] = defaultdict(set)
        found = []
        for m in _RTE.finditer(bare):
            inside = files.function(file, lines.at(m.start()))
            function, port = inside[0] if inside else "", _SIDE.sub("", m["port"])
            mixed[function, m["to"]].add(port)
            if port in ports and re.fullmatch(r"\w+", m["to"]):
                found.append((function, m["to"], *ports[port]))
        for function, name, y, place in found:
            if len(mixed[function, name]) > 1:
                continue
            own = _is_own(text, files, file, function, name)
            yield replace(_link(name, y, CODE, path=path, place=place),
                          function=function if own else "")  # fmt: skip


def _is_own(text: str, files: _Files, file: int, function: str, name: str) -> bool:
    """Whether a function has this variable itself"""
    declares, lines = code_scan.declares(name), code_scan.Lines(text)
    return any(
        (f := files.function(file, lines.at(m.start(m.lastgroup)))) and f[0] == function
        for m in declares.finditer(code_scan.without_comments(text))
    )
