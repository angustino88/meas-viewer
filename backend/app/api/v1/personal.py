"""What a user has set, so that it is the same on every PC. The content belongs to the frontend;
the server only keeps it."""

from typing import Literal

from fastapi import APIRouter
from sqlalchemy import select

from app.api.deps import CurrentUser, Db, check_size, find_measurement
from app.api.schemas import SettingIn, ViewIn, ViewOut
from app.domain.models import RecordingView, UserSetting, utcnow

router = APIRouter(tags=["personal"])

Key = Literal[
    "signal-styles", "trace-columns", "bus-missing-frames", "search", "ai-where", "grid",
    "assistant-asks", "assistant-tags", "assistant-code", "table-columns", "column-widths",
    "code-repositories", "code-beside",
]  # fmt: skip


@router.get("/settings")
def get_settings(s: Db, user: CurrentUser) -> dict:
    rows = s.scalars(select(UserSetting).where(UserSetting.user_id == user.id))
    return {x.key: x.value for x in rows}


@router.put("/settings/{key}", status_code=204)
def save_setting(key: Key, body: SettingIn, s: Db, user: CurrentUser) -> None:
    check_size(body.value)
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
    check_size(body.content)
    row = RecordingView(
        user_id=user.id,
        measurement_id=measurement_id,
        content=body.content,
        updated_at=utcnow(),
    )
    s.merge(row)
    s.commit()
