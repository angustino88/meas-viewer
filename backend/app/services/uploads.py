"""Upload sessions: from the first request to a file that is ready to be processed.

    start ──> chunks, in any order and in parallel ──> complete ──> ingest job
                                                      (ZIP: unpack job, video: video job)

Rules that make an interrupted or repeated upload harmless:

- A chunk is confirmed only when it is on the disk and its SHA-256 is known. The database
  therefore never lists a chunk that a power failure could still take away.
- While a chunk is written again, it does not count as received.
- Every change of state locks the measurement, so `complete` runs once and nothing can be
  written into a file that is already being processed.
- The same request sent twice gives the same answer. The browser may repeat anything whose
  answer was lost.
"""

import base64
import hashlib
import math
import os
import re
from collections.abc import Callable, Iterable
from datetime import datetime
from pathlib import Path

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import session_scope
from app.domain.models import (
    Job,
    Measurement,
    Status,
    UploadChunk,
    User,
    Video,
    Workspace,
    utcnow,
)
from app.parsers import bytesoup, video
from app.query import unpacked
from app.services import cleanup, costs, jobs, videos
from app.services.cleanup import empty_trash, trash_bytes
from app.services.errors import ServiceError
from app.storage.local import LocalStorage

RECORDINGS = {"mf4", "mdf", "blf", "asc"} | bytesoup.FORMATS
# A ZIP becomes recordings, see services/archives.py, and a video a part of one, see videos.py
FORMATS = RECORDINGS | {"zip"} | video.FORMATS
NO_BYTESOUP = "This server cannot read ByteSoup files, because bytesoup_reader is not installed."
NOT_IN_NAMES = '/\\:*?"<>|'  # Windows could not save a download with them
HEAD = 4096  # bytes needed to recognize a format
BREAK = 600  # seconds without a new part of a file: its upload was interrupted
SAMPLE = 1024 * 1024  # of each part that the fingerprint reads

FindUpload = Callable[[Session], Measurement]


# ---------------------------------------------------------------- recognizing files


def fingerprint(path: Path) -> str:
    """Recognizes a file by its size and three samples of 1 MiB: start, middle and end.

    The browser calculates the same before an upload, which takes no time even for 10 GB.
    Two recordings with the same fingerprint are the same in practice, but this is not
    proven. It is therefore only used to ask the user and to find an interrupted upload,
    whose chunks are compared by their own SHA-256.
    """
    size = path.stat().st_size
    result = hashlib.sha256(str(size).encode())
    with open(path, "rb") as f:
        if size <= 3 * SAMPLE:
            result.update(f.read())
        else:
            for offset in (0, (size - SAMPLE) // 2, size - SAMPLE):
                f.seek(offset)
                result.update(f.read(SAMPLE))
    return result.hexdigest()


def signature_ok(head: bytes, fmt: str) -> bool:
    if fmt in ("mf4", "mdf"):
        return head.startswith((b"MDF ", b"UnFinMF"))
    if fmt == "blf":
        return head.startswith(b"LOGG")
    if fmt == "zip":
        return head.startswith(b"PK\3\4")
    if fmt in video.FORMATS:
        return video.signature_ok(head, fmt)
    if fmt in bytesoup.FORMATS:
        return True  # not documented for us, so only bytesoup_reader can tell, when it is processed
    # ASC is plain text that starts with a date line, sometimes after comments.
    return b"\0" not in head and b"date" in head.lower()


def parse_digest(header: str | None) -> str | None:
    """SHA-256 in hex from a Content-Digest header (RFC 9530). Other algorithms are ignored."""
    match = re.search(r"(?:^|,)\s*sha-256=:([A-Za-z0-9+/]{43}=):", header or "")
    return base64.b64decode(match[1]).hex() if match else None


# ---------------------------------------------------------------- sessions


def total_chunks(m: Measurement) -> int:
    return math.ceil(m.size_bytes / m.chunk_bytes)


def received(s: Session, m: Measurement) -> list[UploadChunk]:
    return list(
        s.scalars(
            select(UploadChunk)
            .where(UploadChunk.measurement_id == m.id)
            .order_by(UploadChunk.index)
        )
    )


def _same_file(s: Session, workspace: str, mark: str, size: int, states: list[Status]):
    return s.scalar(
        select(Measurement)
        .where(
            Measurement.fingerprint == mark,
            Measurement.size_bytes == size,
            Measurement.workspace_id == workspace,
            Measurement.status.in_(states),
        )
        .order_by(Measurement.created_at.desc())
        .limit(1)
    )


def find_duplicate(s: Session, workspace: str, mark: str, size: int) -> Measurement | None:
    """The same file, already in the same workspace. For a ZIP, a recording from it, and for a
    video the one that it belongs to."""
    states = [Status.READY, Status.QUEUED, Status.INDEXING, Status.WAITING]
    if found := _same_file(s, workspace, mark, size, states):
        return found
    with_video = Measurement.video.has(Video.fingerprint == mark)
    return s.scalar(
        select(Measurement)
        .where(
            or_(Measurement.archive_fingerprint == mark, with_video),
            Measurement.workspace_id == workspace,
            Measurement.status.in_(states),
        )
        .order_by(Measurement.created_at)
        .limit(1)
    )


def find_interrupted(s: Session, workspace: str, mark: str, size: int) -> Measurement | None:
    return _same_file(s, workspace, mark, size, [Status.UPLOADING])


def start(
    s: Session,
    w: Workspace,
    user: User,
    name: str,
    size: int,
    mark: str | None,
    storage: LocalStorage,
    folder_id: str | None = None,
    video_of: str | None = None,
) -> Measurement:
    filename, fmt = check_name(name)
    limit = get_settings().max_upload_bytes
    if size > limit:
        raise ServiceError(413, f"The file is larger than the limit of {limit / 1e9:g} GB.")
    check_room(s, w, user, size, storage)
    # Files that are dropped together arrive at the same moment, and each of them would fit alone.
    # So they are counted one after the other. An UPDATE for the same reason as in _lock.
    holder = type(w.holder)
    s.execute(update(holder).where(holder.id == w.holder.id).values(id=holder.id))
    check_quota(s, w, size, user)
    m = Measurement(
        workspace_id=w.id,
        folder_id=folder_id,
        filename=filename,
        format=fmt,
        size_bytes=size,
        chunk_bytes=get_settings().chunk_bytes,
        fingerprint=mark,
        video_of=video_of,
        status=Status.UPLOADING,
        uploaded_by_id=user.id,
    )
    s.add(m)
    s.flush()
    storage.create_upload(m.id, size)
    s.commit()
    return m


def check_name(name: str) -> tuple[str, str]:
    filename = name.replace("\\", "/").rsplit("/", 1)[-1]
    fmt = filename.rsplit(".", 1)[-1].lower()
    if fmt not in FORMATS:
        raise ServiceError(
            400, "Only MF4, MDF, BLF, ASC, BS, BYTESOUP and ZIP files and videos are supported."
        )
    if fmt in bytesoup.FORMATS and not bytesoup.available():
        raise ServiceError(400, NO_BYTESOUP)
    return filename, fmt


def rename(s: Session, m: Measurement, name: str) -> list[Job]:
    """The extension stays, because it says what is in the file. The caller dispatches the jobs of
    videos that have waited for a recording with this name."""
    if m.status != Status.READY:
        raise ServiceError(409, "This recording can be renamed when it is ready.")
    m.filename = name_with(name, m.filename.rsplit(".", 1)[-1])
    s.flush()
    return [] if m.video else videos.give_to(s, m)


def name_with(name: str, extension: str) -> str:
    """The name of a file that the user has typed, with or without its extension"""
    end = f".{extension}"
    name = " ".join(name.split())
    if name.casefold().endswith(end.casefold()):
        name = name[: -len(end)].rstrip()
    if not name:
        raise ServiceError(400, "Enter a name.")
    if set(name) & set(NOT_IN_NAMES) or not name.isprintable():
        raise ServiceError(400, f"A name cannot have these characters: {' '.join(NOT_IN_NAMES)}")
    if len(name + end) > 255:
        raise ServiceError(400, "This name is too long.")
    return name + end


def check_quota(s: Session, w: Workspace, size: int, user: User, what: str = "This file") -> None:
    """Files count for the team or the person of the workspace, and not for `user`, who has added
    them."""
    holder, quota = w.holder, cleanup.quota_of(w.holder)
    after = cleanup.used_by(s, holder) + size
    paid = costs.most_bytes(s, w.team) if w.team else None
    if paid is not None and after > max(paid, 0) and after <= quota:
        raise ServiceError(
            413,
            f"{what} would exceed the storage that {w.team.name} can pay for this month. A manager "
            "can raise the monthly limit in the team settings.",
        )
    if after <= quota:
        return
    whose, of, more = "the limit", f" for {w.owner_name}", ""
    if user.id == w.owner_id:
        whose, of = "your limit", " for My workspace"
        more = " A team has more room." if user.in_team is None else ""
    raise ServiceError(
        413,
        f"{what} would exceed {whose} of {quota / 1e9:g} GB{of}. "
        f"Delete files you no longer need first.{more}",
    )


def check_room(
    s: Session,
    w: Workspace,
    user: User,
    size: int,
    storage: LocalStorage,
    archive: Measurement | None = None,
) -> None:
    """With `archive`, `size` is that of its unpacked files. They replace the ZIP."""
    settings = get_settings()
    if archive:
        what = f"Unpacked, this ZIP has {size / 1e9:.3g} GB and"
        check_quota(s, w, size - archive.size_bytes, user, what)
    else:
        check_quota(s, w, size, user)
    # Uploads and conversions in progress have not used all of their space yet.
    pending = s.scalar(
        select(func.coalesce(func.sum(Measurement.size_bytes), 0)).where(
            Measurement.status.in_([Status.UPLOADING, Status.QUEUED, Status.INDEXING]),
            Measurement.id != (archive.id if archive else ""),
        )
    )
    total, free = storage.disk_usage()
    needed = (size + int(pending)) * settings.space_factor

    def enough(free: int) -> bool:
        return needed <= free and 100 * (1 - free / total) <= settings.disk_block_percent

    if enough(free):
        return
    if storage.is_one_disk() and unpacked.clear(storage):
        total, free = storage.disk_usage()
        if enough(free):
            return
    if (trash := trash_bytes(s)) and enough(free + trash):
        empty_trash()
        raise ServiceError(
            507,
            "There is not enough free disk space. Deleted recordings are now being "
            "permanently removed to free space. Try again in a minute.",
        )
    raise ServiceError(
        507, "There is not enough free disk space. Delete files you no longer need first."
    )


def _lock(s: Session, m: Measurement) -> Measurement:
    """Wait for other requests about this upload, then see its latest state.

    An UPDATE instead of SELECT FOR UPDATE, which SQLite silently ignores.
    """
    found = s.execute(
        update(Measurement).where(Measurement.id == m.id).values(last_opened_at=utcnow())
    )
    if found.rowcount:
        s.refresh(m)
    if not found.rowcount or m.status == Status.DELETING:
        raise ServiceError(404, "This upload was stopped.")
    return m


def _still_uploading(m: Measurement) -> Measurement:
    if m.status != Status.UPLOADING:
        raise ServiceError(409, "This upload is already finished.")
    return m


# ---------------------------------------------------------------- chunks


def begin_chunk(find: FindUpload, index: int) -> tuple[int, int]:
    """Offset and length of a chunk. It counts as missing until it is saved."""
    with session_scope() as s:
        m = _still_uploading(_lock(s, find(s)))
        if not 0 <= index < total_chunks(m):
            raise ServiceError(400, "This chunk is outside the file.")
        s.execute(
            delete(UploadChunk).where(
                UploadChunk.measurement_id == m.id, UploadChunk.index == index
            )
        )
        offset = index * m.chunk_bytes
        return offset, min(m.chunk_bytes, m.size_bytes - offset)


class ChunkWriter:
    """Writes one chunk into the file and calculates its SHA-256 on the way."""

    def __init__(self, path: Path, offset: int, length: int):
        try:
            self._file = open(path, "r+b")  # noqa: SIM115 - closed by close()
        except FileNotFoundError:
            raise ServiceError(404, "This upload was stopped.") from None
        self._file.seek(offset)
        self._hash = hashlib.sha256()
        self._left = length

    def write(self, data: bytes) -> None:
        self._left -= len(data)
        if self._left < 0:
            raise ServiceError(400, "This chunk is larger than expected.")
        self._file.write(data)
        self._hash.update(data)

    def finish(self, expected: str | None) -> str:
        """Returns the digest when everything is safely on the disk."""
        if self._left:
            raise ServiceError(400, "This chunk is incomplete. Send it again.")
        digest = self._hash.hexdigest()
        if expected and digest != expected:
            raise ServiceError(422, "This chunk was damaged on the way. Send it again.")
        self._file.flush()
        os.fsync(self._file.fileno())
        return digest

    def close(self) -> None:
        self._file.close()


def save_chunk(find: FindUpload, index: int, digest: str, storage: LocalStorage) -> None:
    with session_scope() as s:
        m = _still_uploading(_lock(s, find(s)))
        if index == 0:
            _check_format(s, m, storage)
        s.merge(UploadChunk(measurement_id=m.id, index=index, digest=digest))
        s.flush()
        count = s.scalar(
            select(func.count()).select_from(UploadChunk).where(UploadChunk.measurement_id == m.id)
        )
        m.progress = count / total_chunks(m)


def _check_format(s: Session, m: Measurement, storage: LocalStorage) -> None:
    """The first chunk is enough to refuse a wrong file, before gigabytes have been sent."""
    path = storage.upload_path(m.id)
    with open(path, "rb") as f:
        head = f.read(min(HEAD, m.chunk_bytes))
    if signature_ok(head, m.format):
        return
    message = f"This is not a valid {m.format.upper()} file."
    s.delete(m)  # nothing of it can be used
    s.commit()
    path.unlink(missing_ok=True)
    raise ServiceError(400, message)


def _seconds(start: datetime, received: Iterable[datetime]) -> float:
    """Without the breaks, because an upload can go on days later."""
    times = sorted([start, *received])
    steps = ((b - a).total_seconds() for a, b in zip(times, times[1:], strict=False))
    return sum(x for x in steps if x <= BREAK)


def complete(s: Session, m: Measurement, storage: LocalStorage) -> tuple[Measurement, Job | None]:
    """Hand the file over for processing. A repeated request changes nothing."""
    m = _lock(s, m)
    if m.status != Status.UPLOADING:
        return m, None
    if len(received(s, m)) != total_chunks(m):
        raise ServiceError(409, "Some parts of the file are missing.")
    path = storage.finalize_upload(m.id, m.format)
    m.fingerprint = fingerprint(path)
    took = _seconds(m.created_at, (c.received_at for c in received(s, m)))
    s.execute(delete(UploadChunk).where(UploadChunk.measurement_id == m.id))
    # Status and job are saved together, so a crash cannot lose the job.
    m.status, m.progress = Status.QUEUED, 0.0
    job = jobs.add_job(s, m.id, jobs.first_job(m.format), upload_seconds=round(took, 3))
    s.commit()
    return m, job
