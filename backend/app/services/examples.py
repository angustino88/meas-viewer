"""The workspace “Examples”: sample recordings with their videos, and the software of a control unit
that fits to them, for everyone.

They come with Meadas, in docs/example. Everyone who signs in can view them, and nobody can change
or delete them, not even an administrator: `workspaces.Access` gives nobody more than the right to
view. They do not expire, and count for nobody, because they belong to a user who is not a person.

`fill` runs at every start and once an hour. It adds what is missing and replaces what a new
version of Meadas has changed. Otherwise it does nothing, so the recordings keep their IDs, and
links to them go on working.
"""

import hashlib
import logging
import re
from datetime import timedelta
from pathlib import Path

from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import session_scope
from app.domain.models import (
    BusDatabase,
    CodeVersion,
    DatabaseAttachment,
    DatabaseChoice,
    Job,
    Measurement,
    NamesAttachment,
    NamesFile,
    Status,
    User,
    Video,
    Workspace,
    new_id,
    utcnow,
)
from app.parsers import video
from app.processing.ingest import is_bus_log
from app.services import cleanup, databases, jobs, names, source_code, uploads, videos
from app.services.errors import ServiceError
from app.services.workspaces import EXAMPLES
from app.storage.local import LocalStorage, get_storage

log = logging.getLogger(__name__)

NAME = "Examples"
# In the project, and at the same address seen from here in the image, see infra/backend.Dockerfile
FOLDER = Path(__file__).parents[3] / "docs" / "example"
DBC_CHANNEL = 1  # on which every sample recording has the messages of the DBC file
NAMES = (".csv", ".cdd", ".pdx")
SOFTWARE = "software"  # the folder with one folder for each project, and for older versions
SOFTWARE_VERSION = "2.4.1"  # of those without a version in their name, as in "brakes-2.3"


def fill() -> None:
    """Never stops anything else: Meadas also works without the examples."""
    if not get_settings().examples:
        return
    try:
        if not FOLDER.is_dir():
            log.warning("There are no examples in %s", FOLDER)
            return
        with session_scope() as s:
            waiting, gone = _fill(s, get_storage())
    except IntegrityError:
        log.info("Another process is adding the examples")
        return
    except Exception:
        log.exception("The examples could not be added")
        return
    for job in waiting:
        jobs.dispatch(job)
    for path in gone:
        path.unlink(missing_ok=True)
    try:  # on its own, because the recordings are more important
        with session_scope() as s:
            _workspace(s)
            _software(s, get_storage())
    except ServiceError as e:
        log.warning("The source code of the examples could not be added: %s", e.message)
    except Exception:
        log.exception("The source code of the examples could not be added")


def _software(s: Session, storage: LocalStorage) -> None:
    folders = (x for x in (FOLDER / SOFTWARE).glob("*") if x.is_dir())
    missing = {_software_of(x): x for x in sorted(folders)}
    there = []
    for x in s.scalars(select(CodeVersion).where(CodeVersion.workspace_id == EXAMPLES)).all():
        folder = missing.get((x.project, x.version))
        if folder and source_code.is_like(storage, x, folder):
            del missing[x.project, x.version]
            there.append(x)
        else:
            source_code.remove(s, storage, x)
    w, user = s.get_one(Workspace, EXAMPLES), s.get_one(User, EXAMPLES)
    there += [source_code.add_folder(s, storage, w, user, folder, project, version)
              for (project, version), folder in missing.items()]  # fmt: skip
    # The newest one is first in the list, also when an older one was added later.
    there.sort(key=lambda x: (x.version == SOFTWARE_VERSION, x.version))
    if missing:
        now = utcnow()
        for n, x in enumerate(reversed(there)):
            x.created_at = now - timedelta(seconds=n)


def _software_of(folder: Path) -> tuple[str, str]:
    """Its project and its version"""
    name, version = re.fullmatch(r"(.+?)(?:-(\d[\d.]*))?", folder.name).groups()
    return name.replace("-", " ").capitalize(), version or SOFTWARE_VERSION


def _fill(s: Session, storage: LocalStorage) -> tuple[list[Job], list[Path]]:
    """Returns the jobs to dispatch and the files to delete after the commit."""
    _workspace(s)
    files = sorted(x for x in FOLDER.iterdir() if x.is_file())
    described = [x for x in files if x.suffix in (*databases.EXTENSIONS, *NAMES)]
    waiting, gone = _descriptions(s, described, storage)
    recordings = {}
    for path in files:
        if path.suffix[1:] in uploads.RECORDINGS:
            recordings[path.name], new = _recording(s, path, storage)
            waiting += new
    for m in _all(s):  # not in this version any more
        if m not in recordings.values() and not videos.is_video(m.format):
            waiting.append(cleanup.mark_deleting(s, m))
    # An MF4 file can have the name of a bus log. The log is the main one of both.
    logs = {videos.base_name(x): m for x, m in recordings.items() if is_bus_log(m.format)}
    for path in files:
        if path.suffix[1:] in video.FORMATS and (m := logs.get(videos.base_name(path.name))):
            waiting += _video(s, path, m, storage)
    return waiting, gone


def _workspace(s: Session) -> None:
    if s.get(Workspace, EXAMPLES) is None:
        # Nobody can sign in as this user, and lists of people do not have it.
        about = {"tenant_id": "", "object_id": "examples", "username": "examples"}
        s.add(User(id=EXAMPLES, display_name="Meadas", active=False, **about))
        s.flush()
        s.add(Workspace(id=EXAMPLES, tenant_id="", owner_id=EXAMPLES, name=NAME))
        s.flush()
    # Another process waits here until this one is done. An UPDATE as in uploads.py
    s.execute(update(Workspace).where(Workspace.id == EXAMPLES).values(name=NAME))


def _all(s: Session) -> list[Measurement]:
    rows = select(Measurement).where(
        Measurement.workspace_id == EXAMPLES, Measurement.status != Status.DELETING
    )
    return list(s.scalars(rows))


def _descriptions(
    s: Session, files: list[Path], storage: LocalStorage
) -> tuple[list[Job], list[Path]]:
    """The DBC file and those with names. When one has changed, everything is made anew, because the
    signals of the recordings come from them."""
    wanted = {hashlib.sha256(x.read_bytes()).hexdigest() for x in files}
    there = {
        x
        for table in (BusDatabase, NamesFile)
        for x in s.scalars(select(table.checksum).where(table.workspace_id == EXAMPLES))
    }
    if wanted == there:
        return [], []
    waiting = [cleanup.mark_deleting(s, m) for m in _all(s)]
    ours = select(Measurement.id).where(Measurement.workspace_id == EXAMPLES)
    for used in (DatabaseAttachment, NamesAttachment):
        s.execute(delete(used).where(used.measurement_id.in_(ours)))
    gone = [
        path(x)
        for table, path in (
            (BusDatabase, storage.database_path),
            (BusDatabase, storage.database_index_path),
            (NamesFile, storage.names_path),
            (NamesFile, storage.converted_names_path),
        )
        for x in s.scalars(select(table.id).where(table.workspace_id == EXAMPLES))
    ]
    for table in (DatabaseChoice, BusDatabase, NamesFile):
        s.execute(delete(table).where(table.workspace_id == EXAMPLES))
    for path in files:
        if path.suffix in NAMES:
            names.save(s, EXAMPLES, path.name, path.read_bytes(), storage)
            continue
        # Each recording gets it by itself, as if somebody had used it in this workspace before.
        file = databases.save_database(s, EXAMPLES, path.name, path.read_bytes(), storage)
        s.add(
            DatabaseChoice(
                workspace_id=EXAMPLES,
                recording_id=EXAMPLES,
                recording=NAME,
                database_id=file.id,
                can_channel=DBC_CHANNEL,
                j1939=file.has_j1939,
                matched_messages=file.message_count,
            )
        )
    s.flush()
    return waiting, gone


def _recording(s: Session, path: Path, storage: LocalStorage) -> tuple[Measurement, list[Job]]:
    mark, waiting, right = uploads.fingerprint(path), [], None
    for m in _all(s):
        if m.filename != path.name:
            continue
        if right is None and m.fingerprint == mark and m.status != Status.FAILED:
            right = m
        else:
            waiting.append(cleanup.mark_deleting(s, m))
    if right is None:
        right, job = _add(s, path, mark, storage)
        waiting.append(job)
    return right, waiting


def attach_names(s: Session, m: Measurement) -> None:
    """After a recording was read. The file names say what belongs together:
    `diagnostics_names.csv` to `diagnostics.blf`, but `diagnostics_ethernet_names.csv` to
    `diagnostics_ethernet.blf`."""
    stems = [Path(x.filename).stem for x in _all(s) if not videos.is_video(x.format)]
    files = select(NamesFile).where(NamesFile.workspace_id == EXAMPLES)
    for file in s.scalars(files.order_by(NamesFile.filename)).all():
        fitting = [x for x in stems if file.filename.startswith(f"{x}_")]
        if Path(m.filename).stem == max(fitting, key=len, default=None):
            names.attach(s, m, file)
            file.used_in = None  # else the others get it by themselves
    m.auto_names = False


def _video(s: Session, path: Path, m: Measurement, storage: LocalStorage) -> list[Job]:
    mark, waiting, coming = uploads.fingerprint(path), [], False
    for v in _all(s):
        if v.video_of != m.id:
            continue
        if v.fingerprint == mark and v.status != Status.FAILED:
            coming = True
        else:
            waiting.append(cleanup.mark_deleting(s, v))
    if coming or s.scalar(select(Video.fingerprint).where(Video.measurement_id == m.id)) == mark:
        return waiting
    return [*waiting, _add(s, path, mark, storage, video_of=m.id)[1]]


def _add(
    s: Session, path: Path, mark: str, storage: LocalStorage, video_of: str | None = None
) -> tuple[Measurement, Job]:
    m = Measurement(
        id=new_id(),
        workspace_id=EXAMPLES,
        filename=path.name,
        format=path.suffix[1:],
        size_bytes=path.stat().st_size,
        chunk_bytes=get_settings().chunk_bytes,
        fingerprint=mark,
        video_of=video_of,
        status=Status.QUEUED,
        keep=True,
        uploaded_by_id=EXAMPLES,
    )
    s.add(m)
    s.flush()
    tmp = storage.tmp / new_id()
    tmp.write_bytes(path.read_bytes())
    storage.save_original(tmp, m.id, m.format)
    return m, jobs.add_job(s, m.id, jobs.first_job(m.format))
