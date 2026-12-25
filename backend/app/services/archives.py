"""Turns an uploaded ZIP into one recording for each measurement file in it.

- A recording appears only when its file is completely unpacked, together with its job.
- The job can be repeated after a crash or an error: files that are already there are skipped.
- When everything is unpacked, the ZIP is deleted. When something could not be used, it stays
  in the list with the reason; the other files can be used anyway.
"""

import time
from pathlib import Path

from sqlalchemy import select

from app.core.config import get_settings
from app.core.db import session_scope
from app.decoders.dbc import InvalidDatabase
from app.domain.models import Measurement, Status, Workspace, new_id
from app.parsers import bytesoup
from app.parsers.zip_file import Entry, UnpackError, ZipReader
from app.processing.ingest import Report
from app.services import databases, jobs, uploads
from app.storage.local import LocalStorage

PACKED = {"zip", "7z", "rar", "gz", "tar"}
NAMED = 3  # problems in the message, the others are only counted


class _Progress:
    """Reports at most once per second, because every report is a transaction."""

    def __init__(self, total: int, report: Report):
        self._total, self._report = max(total, 1), report
        self._done, self._last = 0, 0.0

    def add(self, size: int) -> None:
        self._done += size
        if time.monotonic() - self._last >= 1:
            self._report(min(self._done / self._total, 1.0))
            self._last = time.monotonic()


def unpack(measurement_id: str, storage: LocalStorage, report: Report) -> None:
    with session_scope() as s:
        archive = s.get_one(Measurement, measurement_id)
        known = set(
            s.scalars(
                select(Measurement.archive_path).where(Measurement.archive_id == measurement_id)
            )
        )
    reader = ZipReader(storage.original_path(measurement_id, "zip"))
    try:
        entries = reader.entries()
        recordings = [e for e in entries if e.extension in uploads.RECORDINGS]
        libraries = [e for e in entries if f".{e.extension}" in databases.EXTENSIONS]
        packed = [e for e in entries if e.extension in PACKED]
        total = len(recordings) + len(libraries) + len(packed)
        if not total:
            raise UnpackError("There is no MF4, MDF, BLF, ASC, BS or BYTESOUP file in this ZIP.")
        limit = get_settings().max_archive_files
        if total > limit:
            raise UnpackError(f"There are more than {limit} files in this ZIP. Split it.")

        problems = [f"{e.name} (packed again inside of the ZIP)" for e in packed]
        missing = [e for e in recordings if _path(archive, e) not in known]
        _check_room(archive, sum(e.size for e in missing), storage)
        progress = _Progress(sum(e.size for e in missing), report)
        for entry in libraries:
            try:
                _add_database(reader, entry, archive, storage)
            except (UnpackError, InvalidDatabase) as exc:
                problems.append(f"{entry.name} ({exc})")
        for entry in missing:
            report(None)  # stops here when the user has stopped it
            try:
                _add_recording(reader, entry, archive, storage, progress)
            except UnpackError as exc:
                problems.append(f"{entry.name} ({exc})")
    finally:
        reader.close()
    if problems:
        text = "; ".join(problems[:NAMED])
        if len(problems) > NAMED:
            text += f"; and {len(problems) - NAMED} more"
        raise UnpackError(f"{len(problems)} of {total} files could not be used: {text}.")


def _path(archive: Measurement, entry: Entry) -> str:
    return f"{archive.filename}/{entry.path}"


def _check_room(archive: Measurement, size: int, storage: LocalStorage) -> None:
    with session_scope() as s:
        w = s.get(Workspace, archive.workspace_id or "")
        if w:  # otherwise it was just deleted, and the job stops at its next report
            uploads.check_room(s, w, w.owner, size, storage, archive)


def _add_database(
    reader: ZipReader, entry: Entry, archive: Measurement, storage: LocalStorage
) -> None:
    if entry.size > get_settings().max_database_bytes:
        raise UnpackError("too large")
    content = b"".join(reader.read(entry))
    with session_scope() as s:
        databases.save_database(s, archive.workspace_id, entry.name[-255:], content, storage)


def _add_recording(
    reader: ZipReader,
    entry: Entry,
    archive: Measurement,
    storage: LocalStorage,
    progress: _Progress,
) -> None:
    if not entry.size:
        raise UnpackError("empty")
    if entry.size > get_settings().max_upload_bytes:
        raise UnpackError(f"larger than {get_settings().max_upload_bytes / 1e9:g} GB")
    fmt, tmp = entry.extension, storage.tmp / new_id()
    if fmt in bytesoup.FORMATS and not bytesoup.available():
        raise UnpackError("bytesoup_reader is not installed on this server")
    try:
        reader.extract(entry, tmp, progress.add)
        _check_signature(tmp, fmt)
        m = Measurement(
            id=new_id(),
            workspace_id=archive.workspace_id,
            folder_id=archive.folder_id,
            filename=entry.name[-255:],
            format=fmt,
            size_bytes=entry.size,
            chunk_bytes=archive.chunk_bytes,
            fingerprint=uploads.fingerprint(tmp),
            status=Status.QUEUED,
            uploaded_by_id=archive.uploaded_by_id,
            archive_id=archive.id,
            archive_path=_path(archive, entry),
            archive_fingerprint=archive.fingerprint,
        )
        storage.save_original(tmp, m.id, fmt)
    finally:
        tmp.unlink(missing_ok=True)
    with session_scope() as s:
        s.add(m)
        s.flush()
        job = jobs.add_job(s, m.id, "ingest")
    jobs.dispatch(job)


def _check_signature(path: Path, fmt: str) -> None:
    with open(path, "rb") as f:
        if not uploads.signature_ok(f.read(uploads.HEAD), fmt):
            raise UnpackError(f"not a valid {fmt.upper()} file")
