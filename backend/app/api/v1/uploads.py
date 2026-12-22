import math

from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import func, select

from app.api.deps import CurrentUser, Db, Storage, own_measurement
from app.api.schemas import MeasurementOut, UploadRequest, UploadState
from app.core.config import get_settings
from app.core.db import session_scope
from app.domain.models import Measurement, Status, UploadChunk, User, utcnow
from app.services import jobs
from app.services.cleanup import used_by

router = APIRouter(prefix="/measurements/uploads", tags=["uploads"])

FORMATS = {"mf4", "mdf", "blf", "asc"}


def _total_chunks(m: Measurement) -> int:
    return math.ceil(m.size_bytes / m.chunk_bytes)


def _state(s, m: Measurement) -> UploadState:
    received = s.scalars(
        select(UploadChunk.index)
        .where(UploadChunk.measurement_id == m.id)
        .order_by(UploadChunk.index)
    ).all()
    return UploadState(
        id=m.id, chunk_bytes=m.chunk_bytes, total_chunks=_total_chunks(m), received=received
    )


def _uploading(s, measurement_id: str, user: User | None) -> Measurement:
    m = own_measurement(s, measurement_id, user)
    if m.status != Status.UPLOADING:
        raise HTTPException(409, "This upload is already finished.")
    return m


@router.post("", status_code=201)
def start_upload(body: UploadRequest, s: Db, user: CurrentUser, storage: Storage) -> UploadState:
    settings = get_settings()
    filename = body.filename.replace("\\", "/").rsplit("/", 1)[-1]
    fmt = filename.rsplit(".", 1)[-1].lower()
    if fmt not in FORMATS:
        raise HTTPException(400, "Only MF4, MDF, BLF and ASC files are supported.")
    if body.size_bytes > settings.max_upload_bytes:
        limit = settings.max_upload_bytes / 1e9
        raise HTTPException(413, f"The file is larger than the limit of {limit:g} GB.")

    if user and used_by(s, user) + body.size_bytes > settings.quota_bytes:
        raise HTTPException(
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
    needed = (body.size_bytes + int(pending)) * settings.space_factor
    if needed > free or 100 * (1 - free / total) > settings.disk_block_percent:
        raise HTTPException(
            507, "There is not enough free disk space. Delete files you no longer need first."
        )

    m = Measurement(
        owner_id=user.id if user else None,
        filename=filename,
        format=fmt,
        size_bytes=body.size_bytes,
        chunk_bytes=settings.chunk_bytes,
        status=Status.UPLOADING,
    )
    s.add(m)
    s.flush()
    storage.create_upload(m.id, m.size_bytes)
    s.commit()
    return _state(s, m)


@router.get("/{measurement_id}")
def upload_state(measurement_id: str, s: Db, user: CurrentUser) -> UploadState:
    """Used to continue after a dropped connection."""
    return _state(s, _uploading(s, measurement_id, user))


@router.put("/{measurement_id}/chunks/{index}", status_code=204)
async def put_chunk(measurement_id: str, index: int, request: Request, user: CurrentUser) -> None:
    def expected() -> tuple[int, int]:
        with session_scope() as s:
            m = _uploading(s, measurement_id, user)
            if not 0 <= index < _total_chunks(m):
                raise HTTPException(400, "This chunk is outside the file.")
            offset = index * m.chunk_bytes
            return offset, min(m.chunk_bytes, m.size_bytes - offset)

    offset, length = await run_in_threadpool(expected)
    path = request.app.state.storage.upload_path(measurement_id)
    written = 0
    with await run_in_threadpool(open, path, "r+b") as f:
        f.seek(offset)
        async for piece in request.stream():
            written += len(piece)
            if written > length:
                raise HTTPException(400, "This chunk is larger than expected.")
            await run_in_threadpool(f.write, piece)
    if written != length:
        raise HTTPException(400, "This chunk is incomplete. Send it again.")

    def save() -> None:
        with session_scope() as s:
            s.merge(UploadChunk(measurement_id=measurement_id, index=index))
            s.get_one(Measurement, measurement_id).last_opened_at = utcnow()

    await run_in_threadpool(save)


def _signature_ok(head: bytes, fmt: str) -> bool:
    if fmt in ("mf4", "mdf"):
        return head.startswith((b"MDF ", b"UnFinMF"))
    if fmt == "blf":
        return head.startswith(b"LOGG")
    # ASC is plain text that starts with a date line, sometimes after comments.
    return b"\0" not in head and b"date" in head.lower()


@router.post("/{measurement_id}/complete", status_code=202)
def complete_upload(
    measurement_id: str, s: Db, user: CurrentUser, storage: Storage
) -> MeasurementOut:
    m = _uploading(s, measurement_id, user)
    if len(_state(s, m).received) != _total_chunks(m):
        raise HTTPException(409, "Some parts of the file are missing.")
    with open(storage.upload_path(m.id), "rb") as f:
        head = f.read(4096)
    if not _signature_ok(head, m.format):
        m.status, m.error = Status.FAILED, f"This is not a valid {m.format.upper()} file."
        storage.upload_path(m.id).unlink(missing_ok=True)
        s.commit()
        raise HTTPException(400, m.error)
    storage.finalize_upload(m.id, m.format)
    # Status and job are saved together, so a crash cannot lose the job.
    m.status = Status.QUEUED
    job = jobs.add_job(s, m.id, "ingest")
    s.commit()
    jobs.dispatch(job)
    return MeasurementOut.of(m, user)
