"""Upload sessions: from the first request to a file that is ready to be processed.

    start ──> chunks, in any order and in parallel ──> complete ──> ingest job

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
from collections.abc import Callable
from pathlib import Path

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import session_scope
from app.domain.models import Job, Measurement, Status, UploadChunk, User, utcnow
from app.services import jobs
from app.services.cleanup import used_by
from app.services.errors import ServiceError
from app.storage.local import LocalStorage

FORMATS = {"mf4", "mdf", "blf", "asc"}
HEAD = 4096  # bytes needed to recognize a format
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


def _same_file(s: Session, user: User | None, mark: str, size: int, states: list[Status]):
    return s.scalar(
        select(Measurement)
        .where(
            Measurement.fingerprint == mark,
            Measurement.size_bytes == size,
            Measurement.owner_id == (user.id if user else None),
            Measurement.status.in_(states),
        )
        .order_by(Measurement.created_at.desc())
        .limit(1)
    )


def find_duplicate(s: Session, user: User | None, mark: str, size: int) -> Measurement | None:
    """The same file, already uploaded by the same user."""
    return _same_file(s, user, mark, size, [Status.READY, Status.QUEUED, Status.INDEXING])


def find_interrupted(s: Session, user: User | None, mark: str, size: int) -> Measurement | None:
    return _same_file(s, user, mark, size, [Status.UPLOADING])


def start(
    s: Session,
    user: User | None,
    name: str,
    size: int,
    mark: str | None,
    storage: LocalStorage,
) -> Measurement:
    filename, fmt = check_name(name)
    _check_space(s, user, size, storage)
    m = Measurement(
        owner_id=user.id if user else None,
        filename=filename,
        format=fmt,
        size_bytes=size,
        chunk_bytes=get_settings().chunk_bytes,
        fingerprint=mark,
        status=Status.UPLOADING,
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
        raise ServiceError(400, "Only MF4, MDF, BLF and ASC files are supported.")
    return filename, fmt


def _check_space(s: Session, user: User | None, size: int, storage: LocalStorage) -> None:
    settings = get_settings()
    if size > settings.max_upload_bytes:
        limit = settings.max_upload_bytes / 1e9
        raise ServiceError(413, f"The file is larger than the limit of {limit:g} GB.")
    if user and used_by(s, user) + size > settings.quota_bytes:
        raise ServiceError(
            413,
            f"This file would exceed your limit of {settings.quota_bytes / 1e9:g} GB. "
            "Delete files you no longer need first.",
        )
    # Uploads and conversions in progress have not used all of their space yet.
    pending = s.scalar(
        select(func.coalesce(func.sum(Measurement.size_bytes), 0)).where(
            Measurement.status.in_([Status.UPLOADING, Status.QUEUED, Status.INDEXING])
        )
    )
    total, free = storage.disk_usage()
    needed = (size + int(pending)) * settings.space_factor
    if needed > free or 100 * (1 - free / total) > settings.disk_block_percent:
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


def complete(s: Session, m: Measurement, storage: LocalStorage) -> tuple[Measurement, Job | None]:
    """Hand the file over for processing. A repeated request changes nothing."""
    m = _lock(s, m)
    if m.status != Status.UPLOADING:
        return m, None
    if len(received(s, m)) != total_chunks(m):
        raise ServiceError(409, "Some parts of the file are missing.")
    path = storage.finalize_upload(m.id, m.format)
    m.fingerprint = fingerprint(path)
    s.execute(delete(UploadChunk).where(UploadChunk.measurement_id == m.id))
    # Status and job are saved together, so a crash cannot lose the job.
    m.status, m.progress = Status.QUEUED, 0.0
    job = jobs.add_job(s, m.id, "ingest")
    s.commit()
    return m, job
