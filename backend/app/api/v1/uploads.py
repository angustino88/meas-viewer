"""HTTP side of an upload. The rules are in app/services/uploads.py."""

from typing import Annotated

from fastapi import APIRouter, Header, Request, Response
from fastapi.concurrency import run_in_threadpool

from app.api.deps import CurrentUser, Db, Storage, editable_measurement
from app.api.schemas import ChunkOut, Duplicate, MeasurementOut, UploadRequest, UploadState
from app.domain.models import Measurement, Status
from app.services import folders, jobs, uploads, workspaces
from app.services.errors import ServiceError
from app.services.workspaces import Access, Role

router = APIRouter(prefix="/measurements/uploads", tags=["uploads"])

BUFFER = 1024 * 1024  # written and hashed at once; the network delivers far smaller pieces


def _state(s, m: Measurement) -> UploadState:
    return UploadState(
        id=m.id,
        chunk_bytes=m.chunk_bytes,
        total_chunks=uploads.total_chunks(m),
        received=[ChunkOut(index=c.index, sha256=c.digest) for c in uploads.received(s, m)],
    )


@router.post("", status_code=201)
def start_upload(
    body: UploadRequest, response: Response, s: Db, user: CurrentUser, storage: Storage
) -> UploadState | Duplicate:
    """Start an upload, or continue one of the same file from any browser."""
    uploads.check_name(body.filename)
    w = workspaces.find(s, user, body.workspace_id or user.id, Role.EDIT)
    mark, size = body.fingerprint, body.size_bytes
    folder = folders.in_workspace(s, w.id, body.folder_id).id if body.folder_id else None
    if mark and not body.allow_duplicate and (m := uploads.find_duplicate(s, w.id, mark, size)):
        response.status_code = 200
        return Duplicate(measurement=MeasurementOut.of(m, Access(s, user)))
    if mark and (m := uploads.find_interrupted(s, w.id, mark, size)):
        response.status_code = 200
        if folder and m.folder_id != folder:
            m.folder_id = folder
            s.commit()
        return _state(s, m)
    return _state(s, uploads.start(s, w, user, body.filename, size, mark, storage, folder))


@router.get("/{measurement_id}")
def upload_state(measurement_id: str, s: Db, user: CurrentUser) -> UploadState:
    """Used to continue after a dropped connection."""
    m = editable_measurement(s, measurement_id, user)
    if m.status != Status.UPLOADING:
        raise ServiceError(409, "This upload is already finished.")
    return _state(s, m)


@router.put("/{measurement_id}/chunks/{index}", status_code=204)
async def put_chunk(
    measurement_id: str,
    index: int,
    request: Request,
    user: CurrentUser,
    content_digest: Annotated[str | None, Header()] = None,
) -> None:
    storage = request.app.state.storage

    def find(s) -> Measurement:
        return editable_measurement(s, measurement_id, user)

    offset, length = await run_in_threadpool(uploads.begin_chunk, find, index)
    path = storage.upload_path(measurement_id)
    writer = await run_in_threadpool(uploads.ChunkWriter, path, offset, length)
    try:
        buffer = bytearray()
        async for piece in request.stream():
            buffer += piece
            if len(buffer) >= BUFFER:
                await run_in_threadpool(writer.write, bytes(buffer))
                buffer.clear()
        await run_in_threadpool(writer.write, bytes(buffer))
        expected = uploads.parse_digest(content_digest)
        digest = await run_in_threadpool(writer.finish, expected)
    finally:
        await run_in_threadpool(writer.close)
    await run_in_threadpool(uploads.save_chunk, find, index, digest, storage)


@router.post("/{measurement_id}/complete", status_code=202)
def complete_upload(
    measurement_id: str, s: Db, user: CurrentUser, storage: Storage
) -> MeasurementOut:
    m, job = uploads.complete(s, editable_measurement(s, measurement_id, user), storage)
    if job:
        jobs.dispatch(job)
    return MeasurementOut.of(m, Access(s, user))
