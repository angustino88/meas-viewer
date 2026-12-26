"""The video of a recording. Everyone who can open the recording sees it. It is uploaded as in
uploads.py, and the rules are in app/services/videos.py."""

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from app.api.deps import (
    CurrentUser,
    Db,
    Storage,
    editable_measurement,
    ready_measurement,
    require_ready,
)
from app.api.schemas import ComingVideo, VideoIn, VideoOut, VideoState, VideoTake
from app.domain.models import Measurement
from app.services import jobs, videos
from app.services.workspaces import Access

router = APIRouter(prefix="/measurements/{measurement_id}/video", tags=["video"])


def _state(s: Db, m: Measurement, user: CurrentUser) -> VideoState:
    mine = Access(s, user).can_edit(m.workspace_id)
    coming = videos.coming(s, m)
    waiting = videos.waiting(s, m.workspace_id) if mine and m.workspace_id else []
    return VideoState(
        video=m.video and VideoOut.model_validate(m.video, from_attributes=True),
        coming=coming and ComingVideo.model_validate(coming, from_attributes=True),
        waiting=[ComingVideo.model_validate(v, from_attributes=True) for v in waiting],
    )


@router.get("")
def show(measurement_id: str, s: Db, user: CurrentUser) -> VideoState:
    return _state(s, ready_measurement(s, measurement_id, user), user)


@router.patch("")
def change(measurement_id: str, body: VideoIn, s: Db, user: CurrentUser) -> VideoState:
    m = require_ready(editable_measurement(s, measurement_id, user))
    if m.video is None:
        raise HTTPException(404, "This recording has no video.")
    m.video.start_ns = body.start_ns
    s.commit()
    return _state(s, m, user)


@router.post("", status_code=202)
def take(measurement_id: str, body: VideoTake, s: Db, user: CurrentUser) -> VideoState:
    """Uses a video that waits for a recording with its name."""
    m = require_ready(editable_measurement(s, measurement_id, user))
    job = videos.take(s, m, body.video_id)
    s.commit()
    jobs.dispatch(job)
    return _state(s, m, user)


@router.delete("", status_code=204)
def remove(measurement_id: str, s: Db, user: CurrentUser, storage: Storage) -> None:
    videos.remove(s, editable_measurement(s, measurement_id, user), storage)


@router.get("/{video_id}")
def content(
    measurement_id: str, video_id: str, s: Db, user: CurrentUser, storage: Storage
) -> FileResponse:
    """The browser asks for the parts that it needs. The ID is new for another video."""
    m = ready_measurement(s, measurement_id, user)
    path = storage.video_path(m.id, video_id)
    known = m.video is not None and m.video.id == video_id
    # Playing takes minutes, and must not keep a database connection for so long.
    s.close()
    if not known or not path.is_file():
        raise HTTPException(404, "This video does not exist any more.")
    headers = {"Cache-Control": "private, no-cache", "X-Accel-Buffering": "no"}
    return FileResponse(path, media_type="video/mp4", headers=headers)
