"""HTTP side of an upload. The rules are in app/services/uploads.py."""

from typing import Annotated

from fastapi import APIRouter, Header, Request, Response
from fastapi.concurrency import run_in_threadpool

from app.api.deps import (
    CurrentUser,
    Db,
    Storage,
    editable_measurement,
    require_ready,
    with_key,
)
from app.api.schemas import ChunkOut, Duplicate, MeasurementOut, UploadRequest, UploadState
from app.core.db import give_back
from app.domain.models import Measurement, Status
from app.services import folders, jobs, uploads, videos, workspaces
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
@with_key
def start_upload(
    body: UploadRequest, response: Response, s: Db, user: CurrentUser, storage: Storage
) -> UploadState | Duplicate:
    """Start an upload, or continue one of the same file from any browser."""
    _, fmt = uploads.check_name(body.filename)
    space, folder_id = body.workspace_id, body.folder_id
    if body.video_of:
        if not videos.is_video(fmt):
            raise ServiceError(400, "This file is not a video.")
        m = require_ready(editable_measurement(s, body.video_of, user))
        space, folder_id = m.workspace_id, m.folder_id
    w = workspaces.find(s, user, space or user.only_in or user.id, Role.EDIT)
    mark, size = body.fingerprint, body.size_bytes
    folder = folders.in_workspace(s, w.id, folder_id).id if folder_id else None
    if mark and not body.allow_duplicate and (m := uploads.find_duplicate(s, w.id, mark, size)):
        response.status_code = 200
        return Duplicate(measurement=MeasurementOut.of(m, Access(s, user)))
    if mark and (m := uploads.find_interrupted(s, w.id, mark, size)):
        response.status_code = 200
        if folder:
            m.folder_id = folder
        if body.video_of:
            m.video_of = body.video_of
        s.commit()
        return _state(s, m)
    m = uploads.start(s, w, user, body.filename, size, mark, storage, folder, body.video_of)
    return _state(s, m)


@router.get("/{measurement_id}")
@with_key
def upload_state(measurement_id: str, s: Db, user: CurrentUser) -> UploadState:
    """Used to continue after a dropped connection."""
    m = editable_measurement(s, measurement_id, user)
    if m.status != Status.UPLOADING:
        raise ServiceError(409, "This upload is already finished.")
    return _state(s, m)


@router.put("/{measurement_id}/chunks/{index}", status_code=204)
@with_key
async def put_chunk(
    measurement_id: str,
    index: int,
    request: Request,
    s: Db,
    user: CurrentUser,
    content_digest: Annotated[str | None, Header()] = None,
) -> None:
    storage = request.app.state.storage
    await give_back(s)  # a slow line takes minutes for a chunk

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
@with_key
def complete_upload(
    measurement_id: str, s: Db, user: CurrentUser, storage: Storage
) -> MeasurementOut:
    m, job = uploads.complete(s, editable_measurement(s, measurement_id, user), storage)
    if job:
        jobs.dispatch(job)
    return MeasurementOut.of(m, Access(s, user))
