"""The source code of control units, for people who can edit its workspace, and the
one of the examples for everybody. See services/source_code.py."""

import tempfile
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Query, UploadFile
from fastapi.concurrency import run_in_threadpool

from app.api.deps import CurrentUser, Db, EditWorkspace, OpenWorkspace, Storage, ready_measurement
from app.api.schemas import (
    CodeChange,
    CodeChanges,
    CodeDifferenceLine,
    CodeFile,
    CodeFound,
    CodeFunction,
    CodeHosts,
    CodeIn,
    CodeLinkIn,
    CodeLinkOut,
    CodeName,
    CodeOut,
    CodePlace,
    CodePlaceLine,
    CodeRepository,
    CodeRepositoryIn,
    CodeRepositoryLoad,
    CodeToken,
    CodeWorkspace,
)
from app.core.config import get_settings
from app.core.db import give_back, session_scope
from app.domain.models import CodeVersion, Workspace
from app.services import access_tokens, code_changes, code_links, repositories, source_code
from app.services.errors import ServiceError
from app.services.workspaces import Access

router = APIRouter(prefix="/code", tags=["source code"])


def _out(s: Db, user: CurrentUser, x: CodeVersion, shared: dict | None = None) -> CodeOut:
    """`shared`: with whom its workspace shares its projects"""
    home, can_edit = s.get_one(Workspace, x.workspace_id), Access(s, user).can_edit(x.workspace_id)
    if shared is None:
        shared = source_code.shares(s, x.workspace_id)
    targets = shared.get(x.project, []) if can_edit else []
    fields = ("id", "project", "version", "files", "lines", "functions", "size_bytes", "skipped",
              "created_at")  # fmt: skip
    return CodeOut(**{k: getattr(x, k) for k in fields}, by=x.added_by.display_name,
                   home=CodeWorkspace(id=home.id, name=home.name), can_edit=can_edit,
                   shared_with=[CodeWorkspace(id=w.id, name=w.name) for w in targets])  # fmt: skip


@router.get("")
def list_versions(s: Db, w: OpenWorkspace, user: CurrentUser) -> list[CodeOut]:
    if not source_code.can_read(s, user, w.id):
        raise ServiceError(403, "You can only view this workspace.")
    return _all(s, user, source_code.versions(s, w.id))


@router.get("/elsewhere")
def list_elsewhere(s: Db, w: EditWorkspace, user: CurrentUser) -> list[CodeOut]:
    """In other workspaces, and this user can share it with this one"""
    return _all(s, user, source_code.elsewhere(s, user, w.id))


def _all(s: Db, user: CurrentUser, found: list[CodeVersion]) -> list[CodeOut]:
    shared = {home: source_code.shares(s, home) for home in {x.workspace_id for x in found}}
    return [_out(s, user, x, shared[x.workspace_id]) for x in found]


@router.post("", status_code=201)
def begin(body: CodeIn, s: Db, w: EditWorkspace, user: CurrentUser, storage: Storage) -> CodeOut:
    """An empty version, which gets its files next"""
    x = source_code.add(s, storage, w, user, body.project, body.version)
    s.commit()
    return _out(s, user, x)


@router.post("/{version_id}/files", status_code=204)
def add_files(
    version_id: str, files: list[UploadFile], s: Db, user: CurrentUser, storage: Storage
) -> None:
    """Some of the files with their paths as names, or a ZIP with all of them"""
    x = source_code.find(s, user, version_id, ready=False, change=True)
    if sum(f.size or 0 for f in files) > source_code.MOST_AT_ONCE:
        megabytes = source_code.MOST_AT_ONCE // 1_000_000
        raise ServiceError(413, f"This is too large, {megabytes} MB is the most. Open the folder.")
    if len(files) == 1 and (files[0].filename or "").lower().endswith(".zip"):
        with tempfile.NamedTemporaryFile(dir=storage.local_tmp, suffix=".zip") as tmp:
            while block := files[0].file.read(1024 * 1024):
                tmp.write(block)
            tmp.flush()
            source_code.add_zip(s, storage, x, user, Path(tmp.name))
    else:
        given = ((f.filename or "", f.size or 0, iter([f.file.read()])) for f in files)
        source_code.add_files(s, storage, x, user, given)
    s.commit()


@router.get("/repository")
def list_hosts() -> CodeHosts:
    """The servers whose repositories can be read"""
    return CodeHosts(hosts=get_settings().github_hosts)


def _plain(tokens: list[CodeToken]) -> list[tuple[str, str]]:
    return [(x.address, x.token.get_secret_value().strip()) for x in tokens]


def _saved(s: Db, user: CurrentUser) -> dict[str, str]:
    """The tokens that this person has saved, for all servers"""
    found = access_tokens.for_git(s, user)
    s.commit()  # when they were used
    return found


@router.post("/repository/folders")
async def list_folders(
    body: CodeRepositoryIn, s: Db, w: EditWorkspace, user: CurrentUser, storage: Storage
) -> CodeRepository:
    """The files of a repository on GitHub or Bitbucket, to choose from"""
    saved = await run_in_threadpool(_saved, s, user)
    await give_back(s)  # the other server can need minutes
    token = body.token.get_secret_value().strip()
    found = await run_in_threadpool(
        repositories.folders,
        body.address,
        body.ref,
        token,
        storage.local_tmp,
        _plain(body.tokens),
        saved,
    )
    return CodeRepository.model_validate(found, from_attributes=True)


@router.post("/{version_id}/repository", status_code=204)
async def add_repository(
    version_id: str, body: CodeRepositoryLoad, s: Db, user: CurrentUser, storage: Storage
) -> None:
    """Some files of a repository, instead of files from the browser"""
    await run_in_threadpool(source_code.find, s, user, version_id, ready=False, change=True)
    saved = await run_in_threadpool(_saved, s, user)
    await give_back(s)
    token = body.token.get_secret_value().strip()

    def load() -> None:
        chosen = body.address, body.commit, body.files, body.top
        with (
            repositories.files(
                *chosen, token, storage.local_tmp, _plain(body.tokens), saved
            ) as some,
            session_scope() as own,
        ):
            # Again: somebody can have lost the right meanwhile.
            x = source_code.find(own, user, version_id, ready=False, change=True)
            source_code.add_files(own, storage, x, user, some)

    await run_in_threadpool(load)


@router.post("/{version_id}/finish")
def finish(version_id: str, s: Db, user: CurrentUser, storage: Storage) -> CodeOut:
    x = source_code.find(s, user, version_id, ready=False, change=True)
    source_code.finish(storage, x)
    s.commit()
    return _out(s, user, x)


@router.put("/{version_id}/name")
def rename(version_id: str, body: CodeIn, s: Db, user: CurrentUser, storage: Storage) -> CodeOut:
    """The name of the version, and that of its project, which is for all of its versions"""
    x = source_code.find(s, user, version_id, change=True)
    source_code.rename(s, storage, x, body.project, body.version)
    s.commit()
    return _out(s, user, x)


@router.delete("/{version_id}", status_code=204)
def remove(version_id: str, s: Db, user: CurrentUser, storage: Storage) -> None:
    source_code.remove(s, storage, source_code.find(s, user, version_id, change=True))
    s.commit()


@router.put("/{version_id}/shares/{workspace_id}", status_code=204)
def share(version_id: str, workspace_id: str, s: Db, user: CurrentUser) -> None:
    """All versions of its project can be used in another workspace too."""
    x = source_code.find(s, user, version_id, change=True)
    source_code.share(s, user, x, workspace_id)
    s.commit()


@router.delete("/{version_id}/shares/{workspace_id}", status_code=204)
def unshare(version_id: str, workspace_id: str, s: Db, user: CurrentUser) -> None:
    source_code.unshare(s, user, source_code.find(s, user, version_id), workspace_id)
    s.commit()


@router.get("/{version_id}/paths")
def list_paths(version_id: str, s: Db, user: CurrentUser, storage: Storage) -> list[str]:
    x = source_code.find(s, user, version_id)
    return source_code.paths(storage.code_path(x.id))


@router.get("/{version_id}/search")
def search(
    version_id: str,
    text: Annotated[str, Query(max_length=500)],
    s: Db,
    user: CurrentUser,
    storage: Storage,
) -> CodeFound:
    """The search of the assistant"""
    x = source_code.find(s, user, version_id)
    found = source_code.search(storage.code_path(x.id), text)
    places = [
        CodePlace(path=p.path, line=p.line, function=p.function, writes=p.writes,
                  lines=[CodePlaceLine(line=n, text=t) for n, t in p.lines])
        for p in found.places
    ]  # fmt: skip
    return CodeFound(places=places, more=found.more, similar=found.similar)


@router.get("/{version_id}/file")
def read_file(version_id: str, path: str, s: Db, user: CurrentUser, storage: Storage) -> CodeFile:
    x = source_code.find(s, user, version_id)
    name, text, functions = source_code.file_text(storage.code_path(x.id), path)
    return CodeFile(
        path=name,
        text=text,
        functions=[CodeFunction(name=f, line=start, end=end) for f, start, end in functions],
    )


@router.get("/{version_id}/name")
def about_name(
    version_id: str,
    name: Annotated[str, Query(max_length=200)],
    path: str,
    line: Annotated[int, Query(ge=0)],
    s: Db,
    user: CurrentUser,
    storage: Storage,
) -> CodeName:
    """Where a name in this line of a file comes from, and every line that uses it"""
    x = source_code.find(s, user, version_id)
    found = source_code.about_name(storage.code_path(x.id), name, path, line)
    return CodeName.model_validate(found, from_attributes=True)


def _both(s: Db, user: CurrentUser, storage: Storage, old: str, new: str) -> tuple[Path, Path]:
    a, b = source_code.find(s, user, old), source_code.find(s, user, new)
    if (a.workspace_id, a.project) != (b.workspace_id, b.project):
        raise ServiceError(400, "Only versions of the same project can be compared.")
    return storage.code_path(a.id), storage.code_path(b.id)


@router.get("/{version_id}/changes")
def list_changes(
    version_id: str, before: str, s: Db, user: CurrentUser, storage: Storage
) -> CodeChanges:
    """What is different since another version of the same project"""
    found = code_changes.compare(*_both(s, user, storage, before, version_id))
    rows = [CodeChange.model_validate(x, from_attributes=True) for x in found.rows]
    return CodeChanges(changes=rows, more=found.more)


@router.get("/{version_id}/difference")
def read_difference(
    version_id: str, before: str, s: Db, user: CurrentUser, storage: Storage,
    path: str = "", line: int = 0, old_path: str = "", old_line: int = 0, whole: bool = False,
) -> list[CodeDifferenceLine]:  # fmt: skip
    """The lines of a change, with the values that the list has"""
    found = code_changes.difference(
        *_both(s, user, storage, before, version_id), old_path, old_line, path, line, whole
    )
    return [CodeDifferenceLine.model_validate(x, from_attributes=True) for x in found]


@router.get("/{version_id}/links")
def list_links(
    version_id: str, measurement_id: str, s: Db, user: CurrentUser, storage: Storage
) -> list[CodeLinkOut]:
    """Which variables are signals of a recording"""
    x = source_code.find(s, user, version_id)
    m = ready_measurement(s, measurement_id, user)
    found = code_links.of_recording(s, x, storage.code_path(x.id), [m.id])
    return [CodeLinkOut.model_validate(link, from_attributes=True) for link in found]


@router.put("/{version_id}/links", status_code=204)
def add_link(version_id: str, body: CodeLinkIn, s: Db, user: CurrentUser) -> None:
    x = source_code.find(s, user, version_id, change=True)
    code_links.say(s, x, user, body.name, body.path, body.signal_name, body.group)
    s.commit()


@router.delete("/{version_id}/links/{link_id}", status_code=204)
def remove_link(version_id: str, link_id: str, s: Db, user: CurrentUser) -> None:
    code_links.forget(s, source_code.find(s, user, version_id, change=True), link_id)
    s.commit()
