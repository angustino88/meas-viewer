"""What a user has set, so that it is the same on every PC. The content belongs to the frontend;
the server only keeps it."""

from typing import Literal

import orjson
from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from app.api.deps import CurrentUser, Db, find_measurement
from app.api.schemas import SettingIn, ViewIn, ViewOut
from app.domain.models import RecordingView, UserSetting, utcnow

router = APIRouter(tags=["personal"])

MOST_BYTES = 1_000_000
Key = Literal["signal-styles", "trace-columns", "bus-missing-frames", "search", "ai-where"]


def _check_size(value) -> None:
    if len(orjson.dumps(value)) > MOST_BYTES:
        raise HTTPException(413, "This is too large to be saved.")


@router.get("/settings")
def get_settings(s: Db, user: CurrentUser) -> dict:
    rows = s.scalars(select(UserSetting).where(UserSetting.user_id == user.id))
    return {x.key: x.value for x in rows}


@router.put("/settings/{key}", status_code=204)
def save_setting(key: Key, body: SettingIn, s: Db, user: CurrentUser) -> None:
    _check_size(body.value)
    s.merge(UserSetting(user_id=user.id, key=key, value=body.value, updated_at=utcnow()))
    s.commit()


@router.get("/measurements/{measurement_id}/view")
def get_view(measurement_id: str, s: Db, user: CurrentUser) -> ViewOut:
    """How this user has left the recording. Everyone who can open it has an own one."""
    find_measurement(s, measurement_id, user)
    row = s.get(RecordingView, (user.id, measurement_id))
    return ViewOut(content=row.content if row else None)


@router.put("/measurements/{measurement_id}/view", status_code=204)
def save_view(measurement_id: str, body: ViewIn, s: Db, user: CurrentUser) -> None:
    find_measurement(s, measurement_id, user)
    _check_size(body.content)
    row = RecordingView(
        user_id=user.id,
        measurement_id=measurement_id,
        content=body.content,
        updated_at=utcnow(),
    )
    s.merge(row)
    s.commit()
