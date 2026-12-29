"""The video of a recording: one for each, in the same time.

A video is uploaded like a recording, and is a row in `measurements` until its job is done, as a ZIP
is. Then it belongs to its recording, and the row is gone. Which recording this is:

- the one in `video_of`: chosen by the user, or found in the same folder of a ZIP
- otherwise the one with the same name in the workspace. The video waits until it is there.
"""

import os

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import session_scope
from app.domain.models import Job, Measurement, Status, Video, new_id
from app.parsers import video
from app.parsers.video import VideoError
from app.processing.ingest import Report, is_bus_log
from app.services import jobs
from app.services.errors import ServiceError
from app.storage.local import LocalStorage

GONE = (Status.DELETING, Status.TRASHED)
USABLE = (Status.READY, Status.QUEUED, Status.INDEXING)


def is_video(fmt: str) -> bool:
    return fmt in video.FORMATS


def base_name(filename: str) -> str:
    """What a recording and its video have in common: drive_01 for Drive_01.mf4 and drive_01.avi"""
    return filename.rsplit("/", 1)[-1].rsplit(".", 1)[0].casefold()


def find_recording(s: Session, v: Measurement) -> Measurement | None:
    if v.video_of:
        m = s.get(Measurement, v.video_of)
        if m is None or m.status in GONE:
            raise VideoError("The recording of this video was deleted.")
        return m
    rows = s.execute(
        select(Measurement.id, Measurement.filename, Measurement.format).where(
            Measurement.workspace_id == v.workspace_id, Measurement.status.in_(USABLE)
        )
    )
    name = base_name(v.filename)
    ids = [i for i, n, fmt in rows if fmt != "zip" and not is_video(fmt) and base_name(n) == name]
    found = s.scalars(select(Measurement).where(Measurement.id.in_(ids))).all()

    def fits(m: Measurement):
        # Of a bus log and an MF4 file with this name, the log is the one that is opened first
        return m.video is None, m.folder_id == v.folder_id, is_bus_log(m.format), m.created_at

    return max(found, key=fits, default=None)


def add(video_id: str, storage: LocalStorage, report: Report) -> bool:
    """False: there is no recording for it yet."""
    with session_scope() as s:
        v = s.get_one(Measurement, video_id)
        m = find_recording(s, v)
        if m is None:
            return False
        if not v.video_of and m.video and m.video.id != video_id:
            raise VideoError(f"“{m.filename}” already has a video, “{m.video.filename}”.")
        recording, fmt = m.id, v.format
    tmp = storage.tmp / f"{new_id()}.mp4"
    try:
        length = video.convert(storage.original_path(video_id, fmt), fmt, tmp, report)
        with session_scope() as s:
            v, m = s.get_one(Measurement, video_id), s.get(Measurement, recording)
            if m is None or m.status in GONE:
                raise VideoError("The recording of this video was deleted.")
            old = m.video.id if m.video else None
            if m.video:
                s.delete(m.video)
                s.flush()
            s.add(
                Video(
                    measurement_id=recording,
                    id=video_id,
                    filename=v.filename,
                    fingerprint=v.fingerprint,
                    duration_ns=length,
                )
            )
            s.flush()
            target = storage.video_path(recording, video_id)
            target.parent.mkdir(parents=True, exist_ok=True)
            os.replace(tmp, target)
            if old and old != video_id:
                storage.video_path(recording, old).unlink(missing_ok=True)
            m.processed_bytes = storage.processed_bytes(recording)
    finally:
        tmp.unlink(missing_ok=True)
    return True


def wait(s: Session, v: Measurement) -> Job | None:
    """There was no recording for it. Returns a new job when one has come in the meantime."""
    v.progress, v.error = 0.0, None
    if find_recording(s, v):
        v.status = Status.QUEUED
        return jobs.add_job(s, v.id, "video")
    v.status = Status.WAITING
    return None


def waiting(s: Session, workspace_id: str | None) -> list[Measurement]:
    rows = select(Measurement).where(
        Measurement.workspace_id == workspace_id, Measurement.status == Status.WAITING
    )
    return list(s.scalars(rows.order_by(Measurement.filename)))


def give_to(s: Session, m: Measurement) -> list[Job]:
    """The videos that have waited for this recording. The caller dispatches the jobs."""
    if m.workspace_id is None:
        return []
    found = [
        v for v in waiting(s, m.workspace_id) if base_name(v.filename) == base_name(m.filename)
    ]
    for v in found:
        v.status = Status.QUEUED
    return [jobs.add_job(s, v.id, "video") for v in found]


def take(s: Session, m: Measurement, video_id: str) -> Job:
    """The user says that a waiting video belongs to this recording."""
    v = s.get(Measurement, video_id)
    if v is None or v.status != Status.WAITING or v.workspace_id != m.workspace_id:
        raise ServiceError(404, "This video is not waiting for a recording any more.")
    v.video_of, v.status = m.id, Status.QUEUED
    return jobs.add_job(s, v.id, "video")


def coming(s: Session, m: Measurement) -> Measurement | None:
    """The newest one that is on its way to this recording, or could not be used."""
    return s.scalar(
        select(Measurement)
        .where(Measurement.video_of == m.id, Measurement.status.not_in(GONE))
        .order_by(Measurement.created_at.desc())
        .limit(1)
    )


def remove(s: Session, m: Measurement, storage: LocalStorage) -> None:
    if m.video is None:
        return
    path = storage.video_path(m.id, m.video.id)
    s.delete(m.video)
    s.commit()
    path.unlink(missing_ok=True)
    m.processed_bytes = storage.processed_bytes(m.id)
    s.commit()
