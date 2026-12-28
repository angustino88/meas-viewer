"""The source code of control units, for people who can edit its workspace, and the
one of the examples for everybody. See services/source_code.py."""

import tempfile
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Query, UploadFile

from app.api.deps import CurrentUser, Db, EditWorkspace, OpenWorkspace, Storage
from app.api.schemas import CodeFile, CodeFound, CodeIn, CodeOut, CodePlace, CodePlaceLine
from app.domain.models import CodeVersion
from app.services import source_code
from app.services.errors import ServiceError

router = APIRouter(prefix="/code", tags=["source code"])


def _out(x: CodeVersion) -> CodeOut:
    fields = ("id", "project", "version", "files", "lines", "functions", "size_bytes", "skipped",
              "created_at")  # fmt: skip
    return CodeOut(**{k: getattr(x, k) for k in fields}, by=x.added_by.display_name)


@router.get("")
def list_versions(s: Db, w: OpenWorkspace, user: CurrentUser) -> list[CodeOut]:
    if not source_code.can_read(s, user, w.id):
        raise ServiceError(403, "You can only view this workspace.")
    return [_out(x) for x in source_code.versions(s, w.id)]


@router.post("", status_code=201)
def begin(body: CodeIn, s: Db, w: EditWorkspace, user: CurrentUser, storage: Storage) -> CodeOut:
    """An empty version, which gets its files next"""
    x = source_code.add(s, storage, w, user, body.project, body.version)
    s.commit()
    return _out(x)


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
        with tempfile.NamedTemporaryFile(dir=storage.tmp, suffix=".zip") as tmp:
            while block := files[0].file.read(1024 * 1024):
                tmp.write(block)
            tmp.flush()
            source_code.add_zip(s, storage, x, user, Path(tmp.name))
    else:
        given = ((f.filename or "", f.size or 0, iter([f.file.read()])) for f in files)
        source_code.add_files(s, storage, x, user, given)
    s.commit()


@router.post("/{version_id}/finish")
def finish(version_id: str, s: Db, user: CurrentUser, storage: Storage) -> CodeOut:
    x = source_code.find(s, user, version_id, ready=False, change=True)
    source_code.finish(storage, x)
    s.commit()
    return _out(x)


@router.delete("/{version_id}", status_code=204)
def remove(version_id: str, s: Db, user: CurrentUser, storage: Storage) -> None:
    source_code.remove(s, storage, source_code.find(s, user, version_id, change=True))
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
    name, text = source_code.file_text(storage.code_path(x.id), path)
    return CodeFile(path=name, text=text)
