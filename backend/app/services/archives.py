"""Turns an uploaded ZIP into one recording for each measurement file in it.

- A recording appears only when its file is completely unpacked, together with its job.
- The job can be repeated after a crash or an error: files that are already there are skipped.
- A video belongs to the recording next to it, see _recording_of.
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
from app.services import databases, jobs, uploads, videos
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
        films = [e for e in entries if videos.is_video(e.extension)]
        packed = [e for e in entries if e.extension in PACKED]
        total = len(recordings) + len(films) + len(libraries) + len(packed)
        if not total:
            raise UnpackError("There is no MF4, MDF, BLF, ASC, BS or BYTESOUP file in this ZIP.")
        limit = get_settings().max_archive_files
        if total > limit:
            raise UnpackError(f"There are more than {limit} files in this ZIP. Split it.")

        problems = [f"{e.name} (packed again inside of the ZIP)" for e in packed]
        # A film whose recording is there was used already, or is on its way.
        missing = [e for e in recordings if _path(archive, e) not in known]
        new_films = [e for e in films if not _used(archive, e, known)]
        size = sum(e.size for e in missing + new_films)
        _check_room(archive, size, storage)
        progress = _Progress(size, report)
        for entry in libraries:
            try:
                _add_database(reader, entry, archive, storage)
            except (UnpackError, InvalidDatabase) as exc:
                problems.append(f"{entry.name} ({exc})")
        for entry in missing + new_films:  # films last, so that their recordings are there
            report(None)  # stops here when the user has stopped it
            try:
                of = _recording_of(entry, recordings, films, archive) if entry in films else None
                _add_file(reader, entry, archive, storage, progress, of)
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


def _recording_of(
    film: Entry, recordings: list[Entry], films: list[Entry], archive: Measurement
) -> str | None:
    """The recording in the same folder with the same name, or the only one next to the only film.
    None: services/videos.py looks for one with the same name in the workspace."""

    def beside(entries: list[Entry]) -> list[Entry]:
        folder = film.path.rpartition("/")[0]
        return [e for e in entries if e.path.rpartition("/")[0] == folder]

    near = beside(recordings)
    name = videos.base_name(film.name)
    found = [e for e in near if videos.base_name(e.name) == name]
    if not found and len(near) == len(beside(films)) == 1:
        found = near
    if not found:
        return None
    with session_scope() as s:
        return s.scalar(
            select(Measurement.id).where(
                Measurement.archive_id == archive.id,
                Measurement.archive_path == _path(archive, found[0]),
            )
        )


def _used(archive: Measurement, film: Entry, known: set[str]) -> bool:
    """After a crash: it is there, or it was added to a recording of this ZIP already."""
    if _path(archive, film) in known:
        return True
    with session_scope() as s:
        rows = select(Measurement).where(Measurement.archive_id == archive.id)
        return any(m.video and m.video.filename == film.name[-255:] for m in s.scalars(rows))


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


def _add_file(
    reader: ZipReader,
    entry: Entry,
    archive: Measurement,
    storage: LocalStorage,
    progress: _Progress,
    video_of: str | None,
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
            video_of=video_of,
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
        job = jobs.add_job(s, m.id, jobs.first_job(fmt))
    jobs.dispatch(job)


def _check_signature(path: Path, fmt: str) -> None:
    with open(path, "rb") as f:
        if not uploads.signature_ok(f.read(uploads.HEAD), fmt):
            raise UnpackError(f"not a valid {fmt.upper()} file")
