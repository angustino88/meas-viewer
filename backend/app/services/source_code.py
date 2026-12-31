"""The source code of control units: people import it, and the assistant searches and reads it too.

It is only text here. Nothing of it is ever built or run, and the names of its files are never used
as paths on this server. All files of a version are in one small database of its own, together with
the functions and constants in them. A version does not change after it was imported.

Source code is more confidential than recordings, so only who can edit the workspace may see it,
or another workspace that somebody who can edit both has shared the project with.
Others can read the answers of the assistant, but not the code in its steps, see `hidden`. The only
exception is the invented software in the workspace “Examples”, see services/examples.py.
"""

import logging
import math
import re
import sqlite3
from collections import Counter
from collections.abc import Collection, Iterable, Iterator
from contextlib import closing
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path, PurePosixPath

from sqlalchemy import ColumnElement, delete, or_, select, update
from sqlalchemy.orm import Session, joinedload
from sqlalchemy.orm.attributes import flag_modified

from app.core.config import get_settings
from app.domain.models import (
    Analysis,
    CodeLink,
    CodeShare,
    CodeVersion,
    Measurement,
    User,
    Workspace,
    utcnow,
)
from app.parsers.zip_file import UnpackError, ZipReader
from app.processing import code_scan, code_writes, names
from app.processing.passages import words_of
from app.services import ai_tokens, uploads
from app.services.code_files import MOST_TOGETHER, Code, Database, open_code
from app.services.errors import ServiceError
from app.services.workspaces import EXAMPLES, Access, Role
from app.services.workspaces import find as find_workspace
from app.storage.local import LocalStorage

log = logging.getLogger(__name__)

MOST_VERSIONS = 50  # of a workspace
MOST_SHARES = 50  # workspaces, of a project
MOST_FILES = 50_000  # of a version
MOST_TEXT = 500_000_000  # bytes of a version. Reading them takes some 100 s
MOST_FILE = 2_000_000  # bytes. Longer ones are tables that a tool has written
MOST_AT_ONCE = 50_000_000  # bytes of a request
UNFINISHED = timedelta(hours=24)

TEXTS = {*code_scan.CODE, "s", "asm", "py", "m", "txt", "md", "rst", "cmake", "mk", "cfg", "ini",
         "json", "yaml", "yml", "xml", "a2l", "ld", "dbc", "rs", "java", "cs"}  # fmt: skip
_FOLDERS = {".git", ".svn", ".hg", "node_modules", "__pycache__", ".venv", ".idea", ".vs"}
_SECRET = re.compile(
    r"(^|/)(\.env[^/]*|id_rsa[^/]*|id_ed25519[^/]*|\.netrc|\.npmrc|[^/]*(secret|credential|passwor)"
    r"[^/]*\.(txt|json|ya?ml|ini|cfg|xml))$",
    re.IGNORECASE,
)

MOST_PLACES = 20  # of a search
LINES_OF_PLACE = 5
LONGEST_LINE = 200
MOST_WORDS = 10
MOST_HITS = 3000  # of one word
MOST_SIMILAR = 5
MOST_CONSTANTS = 30
MOST_SETTERS = 200  # places that set a name
MOST_CALLED = 30  # functions whose calls are looked for
ENOUGH_CALLS = 20
MOST_CALLS = 5  # of a function, whose conditions are told
CALLS_ABOVE = 2  # and those of the functions that call this one
MOST_CALLERS = 10
MOST_USES = 300  # lines with a name
MOST_DEFINITIONS = 20
ABOVE = 15  # lines of a comment above a function, where its requirement often is
AROUND = 30  # lines around one that is in no function


# ---------------------------------------------------------------- versions


def versions(s: Session, workspace_id: str) -> list[CodeVersion]:
    """Its own ones, and those of projects that other workspaces share with it"""
    return list(
        s.scalars(
            select(CodeVersion)
            .where(
                or_(CodeVersion.workspace_id == workspace_id, _shared_with([workspace_id])),
                CodeVersion.ready,
            )
            .options(joinedload(CodeVersion.added_by))
            .order_by(CodeVersion.created_at.desc(), CodeVersion.id)
        )
    )


def elsewhere(s: Session, user: User, workspace_id: str) -> list[CodeVersion]:
    """What this user could share with a workspace: it is in others that they can edit too."""
    homes = Access(s, user).editable() - {workspace_id}
    return list(
        s.scalars(
            select(CodeVersion)
            .where(
                CodeVersion.workspace_id.in_(homes),
                ~_shared_with([workspace_id]),
                CodeVersion.ready,
            )
            .options(joinedload(CodeVersion.added_by))
            .order_by(CodeVersion.created_at.desc(), CodeVersion.id)
        )
    )


def can_read(s: Session, user: User, workspace_id: str) -> bool:
    """Everybody can read the examples. Only this server can add code to them."""
    access = Access(s, user)
    is_example = workspace_id == EXAMPLES and access.role(workspace_id) is not None
    return is_example or access.can_edit(workspace_id)


def _shared_with(targets: Iterable[str]) -> ColumnElement[bool]:
    """Of versions. Not when the workspace that they belong to is among the deleted ones."""
    return (
        select(CodeShare.id)
        .join(Workspace, CodeShare.workspace_id == Workspace.id)
        .where(
            CodeShare.workspace_id == CodeVersion.workspace_id,
            CodeShare.project == CodeVersion.project,
            CodeShare.target_id.in_(targets),
            Workspace.trashed_at.is_(None),
        )
        .exists()
    )


def is_in(s: Session, x: CodeVersion, targets: Collection[str]) -> bool:
    """Whether one of these workspaces can use it"""
    if x.workspace_id in targets:
        return True
    return bool(
        s.scalar(select(CodeVersion.id).where(CodeVersion.id == x.id, _shared_with(targets)))
    )


def can_see(s: Session, user: User, x: CodeVersion) -> bool:
    """Who can edit its workspace, or one that it is shared with"""
    if can_read(s, user, x.workspace_id):
        return True
    access = Access(s, user)
    targets = s.scalars(select(CodeShare.target_id).where(*_same_project(x)))
    return is_in(s, x, [t for t in targets if access.can_edit(t)])


def _same_project(x: CodeVersion) -> tuple[ColumnElement[bool], ...]:
    return CodeShare.workspace_id == x.workspace_id, CodeShare.project == x.project


def shares(s: Session, workspace_id: str) -> dict[str, list[Workspace]]:
    """With which workspaces it shares each of its projects"""
    found: dict[str, list[Workspace]] = {}
    rows = s.execute(
        select(CodeShare.project, Workspace)
        .join(Workspace, CodeShare.target_id == Workspace.id)
        .where(CodeShare.workspace_id == workspace_id, Workspace.trashed_at.is_(None))
        .order_by(Workspace.name, Workspace.id)
    )
    for project, w in rows:
        found.setdefault(project, []).append(w)
    return found


def share(s: Session, user: User, x: CodeVersion, target_id: str) -> None:
    """The project, with all versions. `x` is one that the user can change."""
    if target_id == x.workspace_id:
        raise ServiceError(400, "The source code is in this workspace already.")
    # Whoever can edit both could also import it there again.
    w = find_workspace(s, user, target_id, Role.EDIT)
    there = s.scalars(select(CodeShare.target_id).where(*_same_project(x))).all()
    if w.id in there:
        return
    if len(there) >= MOST_SHARES:
        raise ServiceError(409, f"A project can be shared with {MOST_SHARES} workspaces.")
    s.add(CodeShare(workspace_id=x.workspace_id, project=x.project, target_id=w.id, by_id=user.id))
    s.flush()


def unshare(s: Session, user: User, x: CodeVersion, target_id: str) -> None:
    """People of both workspaces can do this."""
    access = Access(s, user)
    if not (access.can_edit(x.workspace_id) or access.can_edit(target_id)):
        raise ServiceError(403, "You can only view this workspace.")
    s.execute(delete(CodeShare).where(*_same_project(x), CodeShare.target_id == target_id))


def find(
    s: Session, user: User, version_id: str, ready: bool = True, change: bool = False
) -> CodeVersion:
    x = s.get(CodeVersion, version_id)
    # The same answer for "does not exist" and "not yours" gives nothing away.
    if x is None or x.ready != ready or not can_see(s, user, x):
        raise ServiceError(404, "This source code does not exist or was deleted.")
    if change and not Access(s, user).can_edit(x.workspace_id):
        raise ServiceError(403, "This can only be changed by people who can edit the workspace "
                                "where the source code was imported.")  # fmt: skip
    return x


def add(s: Session, storage: LocalStorage, w: Workspace, user: User, project: str, version: str):
    """An empty one, until `finish`. One that was not finished is replaced."""
    project, version = " ".join(project.split()), " ".join(version.split())
    if not project or not version:
        raise ServiceError(400, "Enter a project and a version.")
    here = select(CodeVersion).where(CodeVersion.workspace_id == w.id)
    there = s.scalars(here).all()
    for x in there:
        if (x.project, x.version) != (project, version):
            continue
        if x.ready:
            raise ServiceError(
                409, f"{project} {version} is there already. Enter another version, or delete it."
            )
        _delete(s, storage, x)
    if len(there) >= MOST_VERSIONS:
        raise ServiceError(409, f"A workspace can have {MOST_VERSIONS} versions. Delete one first.")
    x = CodeVersion(workspace_id=w.id, project=project, version=version, added_by_id=user.id)
    s.add(x)
    s.flush()
    with closing(sqlite3.connect(storage.code_path(x.id))) as db:
        db.executescript(
            "CREATE TABLE files (id INTEGER PRIMARY KEY, path TEXT UNIQUE, text TEXT);"
            "CREATE TABLE functions (file INTEGER, name TEXT, start INTEGER, stop INTEGER);"
            "CREATE TABLE constants (file INTEGER, name TEXT, value TEXT, line INTEGER);"
            "CREATE TABLE names (name TEXT PRIMARY KEY, words TEXT);"
        )
    return x


def rename(s: Session, storage: LocalStorage, x: CodeVersion, project: str, version: str) -> None:
    """The version, and its project with all versions. With whom the project is shared, and which
    signals its variables are, belongs to the name of the project, so it gets the new one too."""
    project, version = " ".join(project.split()), " ".join(version.split())
    if not project or not version:
        raise ServiceError(400, "Enter a project and a version.")
    old, home = x.project, x.workspace_id
    there = s.scalars(select(CodeVersion).where(CodeVersion.workspace_id == home)).all()
    if project != old and any(o.project == project and o.ready for o in there):
        raise ServiceError(409, f"There is a project {project} already. Enter another name.")
    ours = [o for o in there if o.project == old]
    if any(o is not x and o.version == version and o.ready for o in ours):
        raise ServiceError(409, f"{project} {version} is there already. Enter another version.")
    names = {version if o is x else o.version for o in ours}
    for o in there:  # imports that were stopped, which nobody sees
        taken = {version} if o.project == old else names if o.project == project else set()
        if o is not x and not o.ready and o.version in taken:
            _delete(s, storage, o)
    if project != old:
        # What is left of a deleted project with the new name
        s.execute(
            delete(CodeShare).where(CodeShare.workspace_id == home, CodeShare.project == project)
        )
        both = CodeLink.workspace_id == home, CodeLink.project.in_([old, project])
        links = s.scalars(select(CodeLink).where(*both)).all()
        known = {(k.name, k.path) for k in links if k.project == old}
        for k in links:
            if k.project == project and (k.name, k.path) in known:
                s.delete(k)
        s.flush()
        for table in (CodeVersion, CodeShare, CodeLink):
            s.execute(update(table).where(table.workspace_id == home, table.project == old)
                      .values(project=project))  # fmt: skip
    x.version = version
    s.flush()


def why_not(path: str, size: int) -> str:
    """Why a file is left out, or nothing"""
    p = PurePosixPath(path)
    if _FOLDERS & set(p.parts[:-1]):
        return "in folders of tools, such as .git"
    if _SECRET.search(path):
        return "could have passwords or keys in them"
    if p.suffix.lower().lstrip(".") not in TEXTS and p.name.lower() != "makefile":
        return "no source files"
    return f"larger than {MOST_FILE // 1_000_000} MB" if size > MOST_FILE else ""


def _clean(path: str) -> str:
    parts = [x for x in path.replace("\\", "/").split("/") if x not in ("", ".", "..")]
    return "".join(x for x in "/".join(parts) if x.isprintable())[-400:]


def text_of(content: bytes) -> str | None:
    if b"\0" in content[:8000]:
        return None
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = content.decode("cp1252", "replace")  # usual in older projects
    return text.replace("\r\n", "\n").replace("\r", "\n").replace("\0", "")


def add_files(
    s: Session,
    storage: LocalStorage,
    x: CodeVersion,
    user: User,
    files: Iterable[tuple[str, int, Iterable[bytes]]],
) -> None:
    """Each with its path, its size, and its content in blocks, which is only read if it is used"""
    skipped, functions, lines = Counter(x.skipped), 0, 0
    with closing(sqlite3.connect(storage.code_path(x.id))) as db, db:
        for path, size, blocks in files:
            path = _clean(path)
            if why := why_not(path, size):
                skipped[why] += 1
                continue
            text = text_of(b"".join(blocks))
            if text is None:
                skipped["no text"] += 1
                continue
            added = db.execute(
                "INSERT OR IGNORE INTO files (path, text) VALUES (?, ?)", (path, text)
            )
            if not added.rowcount:  # sent again after a lost connection
                continue
            x.files += 1
            x.size_bytes += len(text.encode())
            if x.files > MOST_FILES:
                raise ServiceError(413, f"A version can have {MOST_FILES:,} files.")
            if x.size_bytes > MOST_TEXT:
                raise ServiceError(413, f"A version can have {MOST_TEXT // 1_000_000} MB of source "
                                        "files. Leave out what you do not need.")  # fmt: skip
            lines += text.count("\n") + 1
            if path.rpartition(".")[2].lower() not in code_scan.CODE:
                continue
            found = code_scan.functions(text)
            functions += len(found)
            i = added.lastrowid
            rows = [(i, f.name, f.start, f.end) for f in found]
            db.executemany("INSERT INTO functions VALUES (?, ?, ?, ?)", rows)
            values = [(i, c.name, c.value, c.line) for c in code_scan.constants(text)]
            db.executemany("INSERT INTO constants VALUES (?, ?, ?, ?)", values)
        # Raising before this leaves the file as it was, and the session is rolled back.
        w = s.get_one(Workspace, x.workspace_id)
        uploads.check_room(s, w, user, 0, storage)
    x.skipped, x.lines, x.functions = dict(skipped), x.lines + lines, x.functions + functions


def add_zip(s: Session, storage: LocalStorage, x: CodeVersion, user: User, path: Path) -> None:
    try:
        reader = ZipReader(path)
    except UnpackError as e:
        raise ServiceError(400, str(e)) from e
    try:
        add_files(s, storage, x, user, ((e.path, e.size, reader.read(e)) for e in reader.entries()))
    except UnpackError as e:
        raise ServiceError(400, f"This ZIP file cannot be used: {e}.") from e
    finally:
        reader.close()


_NAME = re.compile(r"\b[A-Za-z_]\w{3,79}\b")


def finish(storage: LocalStorage, x: CodeVersion) -> None:
    if not x.files:
        raise ServiceError(400, "There are no source files in it.")
    with closing(sqlite3.connect(storage.code_path(x.id))) as db, db:
        first = {p.partition("/")[0] if "/" in p else "" for (p,) in
                 db.execute("SELECT path FROM files")}  # fmt: skip
        if len(first) == 1 and (folder := first.pop()):  # that was chosen, or that of git archive
            db.execute("UPDATE files SET path = substr(path, ?)", (len(folder) + 2,))
        db.execute("CREATE INDEX by_name ON functions (name)")
        db.execute("CREATE INDEX by_file ON functions (file, start)")
        db.execute("CREATE INDEX constant ON constants (name)")
        db.execute("CREATE INDEX constant_by_file ON constants (file)")
        seen: set[str] = set()
        for path, text in db.execute("SELECT path, text FROM files"):
            if path.rpartition(".")[2].lower() in code_scan.CODE:
                seen.update(_NAME.findall(text))
        rows = ((n, f" {' '.join(sorted(names.words(n)))} ") for n in seen)
        db.executemany("INSERT INTO names VALUES (?, ?)", (r for r in rows if r[1].count(" ") > 2))
    x.ready = True


def add_folder(
    s: Session, storage: LocalStorage, w: Workspace, user: User, folder: Path,
    project: str, version: str,
) -> CodeVersion:  # fmt: skip
    """One that comes with Meadas"""
    x = add(s, storage, w, user, project, version)
    # With the name of the folder, which `finish` takes away again
    files = ((f"{folder.name}/{path}", len(data), [data]) for path, data in _files_of(folder))
    add_files(s, storage, x, user, files)
    finish(storage, x)
    return x


def _files_of(folder: Path) -> list[tuple[str, bytes]]:
    found = ((f.relative_to(folder).as_posix(), f) for f in sorted(folder.rglob("*")))
    return [(path, f.read_bytes()) for path, f in found if f.is_file()]


def is_like(storage: LocalStorage, x: CodeVersion, folder: Path) -> bool:
    """Whether it still has the same files as this folder"""
    path = storage.code_path(x.id)
    if not path.exists():
        return False
    wanted = {p: text_of(data) for p, data in _files_of(folder) if not why_not(p, len(data))}
    with _open(path) as db:
        return dict(db.execute("SELECT path, text FROM files")) == wanted


def _delete(s: Session, storage: LocalStorage, x: CodeVersion) -> None:
    s.delete(x)
    s.flush()
    storage.code_path(x.id).unlink(missing_ok=True)


def remove(s: Session, storage: LocalStorage, x: CodeVersion) -> None:
    """With what the assistant has read in it. The answers stay, with the places."""
    forget_in_answers(s, x)
    _delete(s, storage, x)
    # Else somebody who imports another project with this name later would share it unknowingly.
    same = CodeVersion.workspace_id == x.workspace_id, CodeVersion.project == x.project
    if s.scalar(select(CodeVersion.id).where(*same).limit(1)) is None:
        s.execute(delete(CodeShare).where(*_same_project(x)))


def forget_in_answers(s: Session, x: CodeVersion) -> None:
    """Also in those of other workspaces that it is shared with"""
    of_project = select(CodeVersion.id).where(CodeVersion.workspace_id == x.workspace_id)
    code = Analysis.context["code"]
    others = [code["others"].as_string().contains(i) for i in s.scalars(of_project)]
    used = or_(code["id"].as_string().in_(of_project), *others)
    for a in s.scalars(select(Analysis).where(used)):
        if x.id in [y["id"] for y in chosen(a.context)]:
            a.steps = without_code(a.steps, DELETED)
            if a.result:
                a.result = without_logic(a.result)
                flag_modified(a, "result")
        elif any(_has_compared(e, x) for e in a.steps):
            # Its lines are only in the text. The places are of the version that is still there.
            gone = {"text": DELETED, "compared": None}
            a.steps = [e | gone if _has_compared(e, x) else e for e in a.steps]


def _has_compared(step: dict, x: CodeVersion) -> bool:
    return (step.get("compared") or {}).get("id") == x.id


def forget_unfinished(s: Session) -> None:
    """Their files are deleted with those that belong to nothing."""
    old = CodeVersion.created_at < utcnow() - UNFINISHED
    s.execute(delete(CodeVersion).where(~CodeVersion.ready, old))


# ---------------------------------------------------------------- who may see it

DELETED = "The source code was deleted."
NOT_SHARED = "The source code is not shared with this workspace any more."
NOT_YOURS = "Only people who can edit the workspace can see source code."
STEPS = ("find_in_code", "read_code", "check_logic", "where_set", "who_set", "check_rule",
         "compare_code")  # fmt: skip


def without_code(steps: list[dict], why: str) -> list[dict]:
    """For who may not see it, for the archive, and after it was deleted. The places stay."""
    return [
        without_logic(x) | {"text": why, "compared": None}
        if x.get("places") or x.get("logic") or x["action"] in STEPS
        else x
        for x in steps
    ]


def without_logic(x: dict) -> dict:
    """Of a step or a result: the lines and values are from the code, the formulas are not."""

    def blank(rows: Iterable[dict]) -> list[dict]:
        return [row | {"code": ""} for row in rows]

    left = {"logic": blank(x.get("logic", ()))}
    if of := x.get("setters"):
        places = [p | {"checks": blank(p["checks"]), "sets": ""} for p in blank(of["places"])]
        left["setters"] = of | {"places": places}
    if of := x.get("rule"):
        left["rule"] = of | {"checks": blank(of["checks"])}
    return x | left


def chosen(context: dict) -> list[dict]:
    """The versions of a question: ID, project, version, and the folder if there are several"""
    code = context.get("code")
    return [code, *code.get("others", ())] if code else []


def hidden(s: Session, user: User, a: Analysis) -> str:
    """Why this user does not see the code that an analysis has read, or nothing. With several
    versions, all have to be visible: a result can have lines of each."""
    versions = [s.get(CodeVersion, x["id"]) for x in chosen(a.context)]
    if None in versions:
        return DELETED
    if all(can_see(s, user, x) for x in versions):
        return ""
    m = s.get(Measurement, a.measurement_id)
    return NOT_SHARED if m and Access(s, user).can_edit(m.workspace_id) else NOT_YOURS


def for_ai(s: Session, user: User, version_id: str) -> CodeVersion:
    """Checked again with each step, because parts of it are sent to the AI."""
    check_for_ai(user)
    return find(s, user, version_id)


def check_for_ai(user: User) -> None:
    allowed = get_settings().ai_source_code
    if allowed == "off":
        raise ServiceError(
            403, "On this server, the assistant may not read source code. Ask an administrator."
        )
    if allowed == "server" and ai_tokens.in_use(user.cookie):
        raise ServiceError(
            403,
            "Source code is only sent with the token of the server. Choose it under your name, "
            "AI, or ask without source code.",
        )


def still_there(s: Session, user: User, context: dict) -> list[str]:
    """Which versions of a question the next one of the same conversation can use"""
    versions = [s.get(CodeVersion, x["id"]) for x in chosen(context)]
    return [x.id for x in versions if x is not None and can_see(s, user, x)]


def for_question(s: Session, user: User, ids: list[str], workspace_id: str | None) -> dict | None:
    """What a question keeps of the versions that somebody has chosen for it"""
    ids = list(dict.fromkeys(ids))
    if len(ids) > MOST_TOGETHER:
        raise ServiceError(400, f"A question can use {MOST_TOGETHER} projects. Choose fewer.")
    versions = [for_ai(s, user, i) for i in ids]
    if not all(is_in(s, x, [workspace_id]) for x in versions):
        raise ServiceError(400, "This source code belongs to another workspace.")
    if len({(x.workspace_id, x.project) for x in versions}) < len(versions):
        raise ServiceError(400, "Choose one version of each project. The assistant can compare it "
                                "with the others.")  # fmt: skip
    rows = [{"id": x.id, "project": x.project, "version": x.version} for x in versions]
    if len(rows) > 1:
        taken: set[str] = set()
        for row in rows:
            # Without spaces, so that it can be a part of a place such as Brake/src/Abs.c:120
            name = re.sub(r"[^\w.-]+", "_", row["project"]).strip("_.") or "Code"
            free = [name, *(f"{name}_{n}" for n in range(2, MOST_TOGETHER + 1))]
            row["folder"] = next(x for x in free if x.casefold() not in taken)
            taken.add(row["folder"].casefold())
        rows[0]["others"] = rows[1:]
    return rows[0] if rows else None


# ---------------------------------------------------------------- the search


@dataclass
class Place:
    path: str
    line: int
    function: str = ""
    writes: bool = False
    lines: list[tuple[int, str]] = field(default_factory=list)
    written: set[int] = field(default_factory=set)  # the lines where something is written
    more: int = 0  # lines that are not listed


@dataclass
class Found:
    places: list[Place]
    more: int = 0  # that are not listed
    similar: dict[str, list[str]] = field(default_factory=dict)  # names instead of a wanted one


@dataclass
class Passage:
    path: str
    start: int
    end: int
    function: str
    lines: list[str]
    goes_on: bool = False
    constants: list[tuple[str, str, str]] = field(default_factory=list)  # name, value and place
    callers: list[tuple[str, str]] = field(default_factory=list)  # function and place
    others: list[str] = field(default_factory=list)  # places with the same function


def _open(code: Code) -> closing[Database]:
    paths = [code] if isinstance(code, Path) else [path for _, path in code.parts]
    if not all(path.exists() for path in paths):
        raise ServiceError(404, DELETED)
    return open_code(code)


def _wanted(text: str) -> list[str]:
    found = (x.strip(".,;:()[]{}\"'`“”?!&=<>") for x in text.split())
    usual = (x for x in found if x.strip("*") and (len(x) > 1) and (words_of(x) or "*" in x))
    return list(dict.fromkeys(usual))[:MOST_WORDS]


def _pattern(word: str) -> re.Pattern[str]:
    """A number is also found when it is written in another way: 0x501 and 1281U."""
    if number := re.fullmatch(r"0[xX]([0-9a-fA-F]{1,8})|([1-9]\d{0,9})", word):
        n = int(number[1], 16) if number[1] else int(number[2])
        return re.compile(rf"(?<![\w.])(?:0[xX]0*{n:x}|{n})[uUlL]*(?![\w.])", re.IGNORECASE)
    parts = [re.escape(x) for x in word.split("*")]
    return re.compile(r"\w*".join(parts), re.IGNORECASE)


class _Files:
    """The functions of each file, read when they are needed"""

    def __init__(self, db: Database):
        self._db, self._known = db, dict[int, list[tuple[str, int, int]]]()

    def function(self, file: int, line: int) -> tuple[str, int, int] | None:
        if file not in self._known:
            rows = self._db.in_file("name, start, stop", "functions", file, "ORDER BY start")
            self._known[file] = rows.fetchall()
        return next((f for f in self._known[file] if f[1] <= line <= f[2]), None)

    def all(self, file: int) -> list[tuple[str, int, int]]:
        self.function(file, 0)
        return self._known[file]

    def constants(self, file: int, name: str) -> list[int]:
        rows = self._db.in_file("line", "constants", file, "AND name = ?", name)
        return [line for (line,) in rows]

    def has(self, file: int, name: str) -> bool:
        """Whether a function or a constant with this name is in this file"""
        return bool(self.constants(file, name)) or any(
            f.rpartition("::")[2] == name for f, *_ in self.all(file)
        )


def search(path: Code, text: str, most: int = MOST_PLACES) -> Found:
    """The functions, or lines outside of them, that fit best to these names or words. A name is
    also found inside of longer ones, because generated code has some around it."""
    if not (wanted := _wanted(text)):
        raise ServiceError(400, "Enter a name or a word to look for.")
    with _open(path) as db:
        found = _search(db, wanted, most)
        if found.places:
            return found
        similar = {w: some for w in wanted if (some := _similar(db, w))}
        if not similar:
            return found
        found = _search(db, [n for some in similar.values() for n in some][:MOST_WORDS], most)
        found.similar = similar
        return found


def _similar(db: Database, word: str) -> list[str]:
    """Names with the same words: "Aeb_State_en" for "AEB_Status" """
    words = names.words(word.replace("*", ""))
    if len(words) < 2:
        return []
    fitting = " AND ".join(["instr(words, ?) > 0"] * len(words))
    query = f"SELECT DISTINCT name FROM names WHERE {fitting}"
    rows = db.execute(f"{query} ORDER BY length(name), name LIMIT ?",
                      (*(f" {w} " for w in words), MOST_SIMILAR))  # fmt: skip
    return [name for (name,) in rows]


def _search(db: Database, wanted: list[str], most: int) -> Found:
    patterns = [_pattern(w) for w in wanted]
    files = _Files(db)
    count = [0] * len(wanted)
    # For each function, or line outside of one: the best hit of each word, and the lines
    points: dict[tuple[int, int], dict[int, float]] = {}
    places: dict[tuple[int, int], Place] = {}
    for file, path, text in db.execute("SELECT id, path, text FROM files"):
        lines = None
        for n, pattern in enumerate(patterns):
            for m in pattern.finditer(text):
                if count[n] >= MOST_HITS:
                    break
                count[n] += 1
                lines = lines or code_scan.Lines(text)
                line = lines.at(m.start())
                begin = text.rfind("\n", 0, m.start()) + 1
                whole = text[begin : (text.find("\n", m.end()) + 1 or len(text) + 1) - 1]
                at = m.start() - begin
                score, writes = _worth(whole, at, m.end() - begin, path)
                inside = files.function(file, line)
                if writes and not inside:  # only the first value, which decides little
                    score, writes = score / 2, False
                if inside and inside[1] == line and inside[0] in whole[at : m.end() - begin + 1]:
                    score += 3  # the function itself
                key = file, inside[1] if inside else line
                best = points.setdefault(key, {})
                best[n] = max(best.get(n, 0), score)
                place = places.setdefault(key, Place(path, line, inside[0] if inside else ""))
                place.writes |= writes
                if writes:
                    place.written.add(line)
                if (line, whole) not in place.lines:
                    place.lines.append((line, whole))
    rare = [1 / (1 + math.log1p(c)) for c in count]
    order = sorted(
        points,
        key=lambda k: (
            -sum(rare[n] * p for n, p in points[k].items()),
            -len(places[k].written),
            places[k].path,
            k[1],
        ),
    )
    chosen = [places[k] for k in order[:most]]
    for x in chosen:
        # Where it is written says more than where it is read, so these lines are never left out
        # for the others.
        lines = sorted(x.lines, key=lambda y: (y[0] not in x.written, y[0]))[:LINES_OF_PLACE]
        x.more = len(x.lines) - len(lines)
        x.lines = [(n, t.strip()[:LONGEST_LINE]) for n, t in sorted(lines)]
        x.line = x.lines[0][0]
    return Found(chosen, len(order) - len(chosen))


def _worth(line: str, start: int, end: int, path: str) -> tuple[float, bool]:
    """How much a hit in a line says, and whether something is written there"""
    before, after = line[:start], line[end:]
    whole = not (re.search(r"\w$", before) or re.match(r"\w", after))
    comment = "//" in before or "/*" in before or before.lstrip().startswith("*")
    rest = re.sub(r"^\w*(\[[^\]]*\]|\.\w+)*\s*", "", after)
    writes = not comment and bool(
        re.match(r"(=(?!=)|[-+*/|&^]=|<<=|>>=|\+\+|--)", rest)
        or re.search(r"(Rte_(I?Write|Send)|Com_SendSignal|Dem_SetEventStatus|ReportErrorStatus)\w*"
                     r"[^;]*$", before + line[start:end])
    )  # fmt: skip
    score = 1.0 + whole + 1.5 * writes - 0.7 * comment
    header = path.rpartition(".")[2].lower() not in ("c", "cc", "cpp", "cxx")
    return score * (0.6 if header else 1), writes


# ---------------------------------------------------------------- where something is set


@dataclass
class Setter:
    """`fits`: whether it can give the wanted value. A calculated one can be anything."""

    number: int  # from 1, always the same for this name
    path: str
    write: code_writes.Write
    code: str
    fits: bool = True


@dataclass
class Setters:
    name: str
    rows: list[Setter]
    first: list[Setter]  # what it is from the start
    calls: list[tuple[str, code_writes.Call]]  # of the functions, with their files
    constants: list[tuple[str, str, str]]
    more: int = 0  # places that were not looked at
    similar: list[str] = field(default_factory=list)


def setters(path: Code, text: str, value: str = "", calls: bool = True) -> Setters:
    """Every place that sets a name, such as "Fcw_State_en", or only those in one file: "State in
    Fcw/Fcw.c". `value`: a constant of the code or a number."""
    asked = re.fullmatch(r"\s*[`\"'“]*([A-Za-z_]\w*)[`\"'”]*(?:\s+in\s+(\S+))?\s*", text)
    if not asked:
        raise ServiceError(
            400, f"“{text[:100]}” is not one name, such as Fcw_State_en or State in Fcw/Fcw.c."
        )
    name, within = asked[1], asked[2]
    found = Setters(name, [], [], [], [])
    nearest = 0  # the file whose constants count first
    with _open(path) as db:
        only = _file(db, within)[0] if within else None
        rows = db.execute(
            "SELECT id, path, text FROM files WHERE instr(text, ?) > 0 AND (? IS NULL OR id = ?) "
            "ORDER BY path", (name, only, only),
        )  # fmt: skip
        for file, where, whole in rows:
            if where.rpartition(".")[2].lower() not in code_scan.CODE:
                continue
            code = code_writes.Code(whole)
            lines = None
            for w in code.writes(name):
                lines = lines or whole.split("\n")
                x = Setter(0, where, w, lines[w.line - 1].strip()[:LONGEST_LINE])
                if w.how == "first":
                    found.first.append(x)
                elif len(found.rows) == MOST_SETTERS:
                    found.more += 1
                else:
                    x.number = len(found.rows) + 1
                    found.rows.append(x)
                    nearest = nearest or file
        if not found.rows:
            found.similar = _similar(db, name)
        elif value.strip():
            _compare_values(db, found.rows, value)
        if not calls:
            return found
        functions = [_short(x.write.function) for x in found.rows if x.fits and x.write.function]
        for _ in range(CALLS_ABOVE):
            known = {c.name for _, c in found.calls}
            above = _calls(db, [f for f in dict.fromkeys(functions) if f not in known])
            found.calls += above
            functions = [_short(c.function) for _, c in above]
        guards = [g.text for x in found.rows if x.fits for g in x.write.guards]
        guards += [g.text for _, c in found.calls for g in c.guards]
        shown = set(re.findall(r"[A-Za-z_]\w*", " ".join(guards)))
        found.constants = list(_constants(db, shown, nearest))[:MOST_CONSTANTS]
    return found


def _short(name: str) -> str:
    return name.rpartition("::")[2].lstrip("~")


def _calls(db: Database, names: list[str]) -> list[tuple[str, code_writes.Call]]:
    """At most some for each function, those with conditions first"""
    left = set(names[:MOST_CALLED])
    found: dict[str, list[tuple[str, code_writes.Call]]] = {}
    for path, text in db.execute("SELECT path, text FROM files ORDER BY path"):
        here = [f for f in left if f in text]
        if not here or path.rpartition(".")[2].lower() not in code_scan.CODE:
            continue
        pattern = re.compile(rf"\b({'|'.join(map(re.escape, here))})\s*\(")
        if not pattern.search(text):
            continue
        for c in code_writes.Code(text).calls(pattern):
            some = found.setdefault(c.name, [])
            some.append((path, c))
            if len(some) >= ENOUGH_CALLS:  # a name that is everywhere says little
                left.discard(c.name)
    return [x for name in sorted(found)
            for x in sorted(found[name], key=lambda y: not y[1].guards)[:MOST_CALLS]]  # fmt: skip


_CONSTANT = re.compile(r"[-+]?[\w.:]+")
_LITERAL = re.compile(r"([-+]?(?:0[xX][0-9a-fA-F]+|\d+\.?\d*(?:[eE][-+]?\d+)?|\.\d+))[uUlLfF]*")
_NAMED = {"true": 1.0, "false": 0.0, "TRUE": 1.0, "FALSE": 0.0}


def _number(text: str) -> float | None:
    if text in _NAMED:
        return _NAMED[text]
    if not (m := _LITERAL.fullmatch(text)):
        return None
    return float(int(m[1], 16)) if "x" in m[1].lower() else float(m[1])


def _numbers(db: Database, text: str, deep: int = 3) -> set[float] | None:
    """What a constant can be, by the build. None: it is no constant."""
    text = code_writes.plain(text)
    if not _CONSTANT.fullmatch(text):
        return None
    if (number := _number(text)) is not None:
        return {number}
    rows = db.execute("SELECT value FROM constants WHERE name = ?", (_short(text),)).fetchall()
    if not rows:
        return None
    if not deep:
        return set()
    return {n for v in {v for (v,) in rows} for n in _numbers(db, v, deep - 1) or ()}


def _compare_values(db: Database, rows: list[Setter], value: str) -> None:
    wanted = code_writes.plain(value)
    numbers = _numbers(db, wanted)
    if numbers is None:
        raise ServiceError(
            400, f"The code has no constant “{value.strip()[:100]}”. Give `value` as it is in the "
                 "code, such as ASSIST_ACTIVE, or as a number.",
        )  # fmt: skip
    for x in rows:
        if x.write.how == "set" and _short(code_writes.plain(x.write.value)) != _short(wanted):
            own = _numbers(db, x.write.value)
            # A constant whose number is not known can still be the same one under another name.
            x.fits = not (own and numbers) or bool(own & numbers)


# ---------------------------------------------------------------- reading


def _file(db: Database, name: str) -> tuple[int, str, str]:
    name = _clean(name)
    if row := db.execute("SELECT id, path FROM files WHERE path = ?", (name,)).fetchone():
        return *row, db.in_file("text", "files", row[0]).fetchone()[0]
    # Without the folders, if there is only one with this name
    end = "/" + name.casefold()
    rows = db.execute("SELECT id, path FROM files WHERE lower(path) LIKE ?", (f"%{name.lower()}",))
    fitting = [x for x in rows if f"/{x[1]}".casefold().endswith(end)]
    if len(fitting) != 1:
        some = f" Which one: {', '.join(p for _, p in fitting[:5])}?" if fitting else ""
        raise ServiceError(404, f"There is no file “{name}”.{some}")
    return *fitting[0], db.in_file("text", "files", fitting[0][0]).fetchone()[0]


def read(path: Code, what: str, letters: int) -> Passage:
    """A function by its name, or the one around a place such as "Aeb/Aeb.c:120", with at most this
    many letters"""
    what = what.strip().strip("`\"'()“” ")
    with _open(path) as db:
        others: list[str] = []
        if at := re.fullmatch(r"(.+?):(\d+)(?:\s*-\s*\d+)?", what):
            file, name, text = _file(db, at[1])
            line = max(int(at[2]), 1)
            function = _Files(db).function(file, line)
        else:
            rows = db.execute(
                "SELECT file, name, start, stop FROM functions WHERE name = ? OR name LIKE ? "
                "ORDER BY name = ? DESC, stop - start DESC",
                (what, f"%::{what}", what),
            ).fetchall()
            if not rows:
                raise ServiceError(
                    404, f"There is no function “{what[:100]}”. Search the code, or name a place, "
                         "such as Brake/Abs.c:120.",
                )  # fmt: skip
            file, *function = rows[0]
            line = function[1]
            others = [f"{db.path_of(f)}:{start}" for f, _, start, _ in rows[1:6]]
            _, name, text = _file(db, db.path_of(file))
        every = text.split("\n")
        if line > len(every):
            raise ServiceError(404, f"{name} has only {len(every)} lines.")
        first, last = _around(every, line, function, letters)
        x = Passage(name, first, last, function[0] if function else "", every[first - 1 : last])
        x.goes_on = bool(function) and last < function[2]
        x.others = others
        shown = set(re.findall(r"[A-Za-z_]\w*", "\n".join(x.lines)))
        x.constants = list(_constants(db, shown, file))[:MOST_CONSTANTS]
        if function:
            x.callers = _callers(db, function[0].rpartition("::")[2])
        return x


def _around(lines: list[str], line: int, function, letters: int) -> tuple[int, int]:
    def length(first: int, last: int) -> int:
        return sum(len(x) + 7 for x in lines[first - 1 : last])  # with the number of the line

    if function:
        first, last = function[1], function[2]
        # The type can be in the line above, and the comment above that.
        for up in range(first - 1, max(first - 1 - ABOVE, 0), -1):
            text = lines[up - 1].strip()
            if not text or text.endswith(("}", ";")) or text.startswith("#"):
                break
            first = up
        if length(first, last) > letters and line > function[1]:
            first = line
    else:
        first, last = max(line - AROUND, 1), min(line + 2 * AROUND, len(lines))
        while first < line and length(first, line) > letters // 2:
            first += 1
    while last > first and length(first, last) > letters:
        last -= 1
    return first, last


def _constants(db: Database, shown: set[str], file: int) -> Iterator[tuple[str, str, str]]:
    wanted, seen = sorted(shown), set()
    for i in range(0, len(wanted), 500):
        some = wanted[i : i + 500]
        # The one of the same file counts before those of others.
        found = db.execute(
            "SELECT name, value, file, line FROM constants "
            f"WHERE name IN ({','.join('?' * len(some))})", some,
        ).fetchall()  # fmt: skip
        paths = {f: db.path_of(f) for f in {f for _, _, f, _ in found}}
        rows = sorted((f != file, paths[f], name, line, value) for name, value, f, line in found)
        for _, path, name, line, value in rows:
            if (name, value) not in seen:  # two values: it depends on the build
                seen.add((name, value))
                yield name, value, f"{path}:{line}"


def _callers(db: Database, name: str) -> list[tuple[str, str]]:
    call = re.compile(rf"\b{re.escape(name)}\s*\(")
    files, found = _Files(db), []
    for file, path, text in db.execute(
        "SELECT id, path, text FROM files WHERE instr(text, ?) > 0", (name,)
    ):
        lines = code_scan.Lines(text)
        for m in call.finditer(text):
            line = lines.at(m.start())
            inside = files.function(file, line)
            if inside and inside[0].rpartition("::")[2] != name:
                if not any(f == inside[0] for f, _ in found):
                    found.append((inside[0], f"{path}:{line}"))
                if len(found) == MOST_CALLERS:
                    return found
    return found


@dataclass
class Use:
    path: str
    line: int
    text: str
    function: str = ""
    writes: bool = False
    kind: str = ""  # of a definition: function, constant, variable or type


@dataclass
class Name:
    definitions: list[Use]
    uses: list[Use]
    more: bool = False  # there are uses that are not listed
    within: str = ""  # the function or the file, outside of which it is something else


def about_name(path: Path, name: str, at: str, line: int) -> Name:
    """What a name in the code is, as an editor tells it: where it comes from, and who uses it.
    `at` and `line`: where somebody has clicked it, because each function can have its own `i`."""
    if not re.fullmatch(r"[A-Za-z_]\w*", name):
        raise ServiceError(400, "This is no name in the code.")
    with _open(path) as db:
        file, at, text = _file(db, at)
        files, declares = _Files(db), code_scan.declares(name)
        here = _uses(files, file, at, text, name, declares)
        inside = files.function(file, line)
        rows = text.split("\n")
        member = 0 < line <= len(rows) and _is_member(rows[line - 1], name)
        if inside and not member:
            own = [x for x in here if inside[1] <= x.line <= inside[2]]
            if any(x.kind == "variable" for x in own):
                own = [x for x in own if not _is_member(rows[x.line - 1], name)]
                return _named(own, inside[0])
        # A variable of another function is something else.
        here = [x for x in here if not _own(here, x)]
        if any(x.kind and not x.function and x.text.startswith("static") for x in here):
            return _named(here, at)
        found = _named(here)
        query = "SELECT id, path, text FROM files WHERE instr(text, ?) > 0 AND id != ?"
        for other, where, text in db.execute(f"{query} ORDER BY path", (name, file)):
            full = len(found.uses) >= MOST_USES
            if full and not declares.search(text) and not files.has(other, name):
                found.more = True
                continue
            some = _uses(files, other, where, text, name, declares)
            more = _named([x for x in some if not _own(some, x)])
            found.definitions += more.definitions
            found.uses += more.uses
            found.more |= more.more
        found.more |= len(found.uses) > MOST_USES
        found.uses = found.uses[:MOST_USES]
        found.definitions = found.definitions[:MOST_DEFINITIONS]
        return found


def _is_member(line: str, name: str) -> bool:
    """In this line, it is only used as a part of something else, as in x.name"""
    before = [m.start() for m in re.finditer(rf"\b{name}\b", line)]
    return bool(before) and all(re.search(r"(\.|->)\s*$", line[:i]) for i in before)


def _own(rows: list[Use], x: Use) -> bool:
    """Its function has a variable with this name itself."""
    return bool(x.function) and any(
        y.kind == "variable" and y.function == x.function for y in rows
    )  # fmt: skip


def _named(rows: list[Use], within: str = "") -> Name:
    uses = [x for x in rows if not x.kind]
    return Name([x for x in rows if x.kind], uses[:MOST_USES], len(uses) > MOST_USES, within)


def _uses(
    files: _Files, file: int, path: str, text: str, name: str, declares: re.Pattern[str]
) -> list[Use]:
    """Each line of a file that has a name, without comments and texts in quotes"""
    is_code = path.rpartition(".")[2].lower() in code_scan.CODE
    bare = code_scan.without_comments(text) if is_code else text
    kinds: dict[int, str] = {}
    lines, rows = code_scan.Lines(text), text.split("\n")
    for m in declares.finditer(bare) if is_code else ():
        kind = {"tag": "type", "macro": "constant"}.get(m.lastgroup or "", m.lastgroup or "")
        kinds[lines.at(m.start(m.lastgroup or 0))] = kind
    found: dict[int, Use] = {}
    for m in re.finditer(rf"\b{name}\b", bare):
        line = lines.at(m.start())
        whole = rows[line - 1]
        x = files.function(file, line)
        if x and x[1] == line and x[0].rpartition("::")[2] == name:
            kinds[line] = "function"
        _, writes = _worth(whole, start := m.start() - bare.rfind("\n", 0, m.start()) - 1,
                           start + len(name), path)  # fmt: skip
        use = found.setdefault(line, Use(path, line, whole.strip()[:LONGEST_LINE],
                                         x[0] if x else ""))  # fmt: skip
        use.writes |= writes and is_code
    # The states of an enum have no type before them.
    kinds |= {
        n: "constant"
        for n in files.constants(file, name)
        if n in found and (n not in kinds or not found[n].function)
    }
    for line, kind in kinds.items():
        if line in found and not found[line].text.startswith("extern"):
            found[line].kind = kind
    return list(found.values())


def line_of(path: Code, name: str, line: int) -> str:
    with _open(path) as db:
        lines = _file(db, name)[2].split("\n")
    return lines[line - 1].strip()[:300] if 0 < line <= len(lines) else ""


def paths(path: Path) -> list[str]:
    with _open(path) as db:
        return [p for (p,) in db.execute("SELECT path FROM files ORDER BY path")]


def file_text(path: Path, name: str) -> tuple[str, str, list[tuple[str, int, int]]]:
    """Its path, its text and its functions"""
    with _open(path) as db:
        file, *found = _file(db, name)
        return *found, _Files(db).all(file)
