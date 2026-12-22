"""Saved displays. The content belongs to the frontend; the server only keeps it."""

import orjson
from fastapi import APIRouter, HTTPException
from sqlalchemy import func, select

from app.api.deps import CurrentUser, Db
from app.api.schemas import DisplayIn, DisplayOut
from app.domain.models import Display, User, utcnow

router = APIRouter(prefix="/displays", tags=["displays"])

MOST = 200  # per user
MOST_BYTES = 500_000


def _id(user: User | None) -> str | None:
    return user.id if user else None


@router.get("")
def list_displays(s: Db, user: CurrentUser) -> list[DisplayOut]:
    rows = s.scalars(
        select(Display).where(Display.owner_id == _id(user)).order_by(func.lower(Display.name))
    )
    return [DisplayOut.model_validate(d, from_attributes=True) for d in rows]


@router.put("")
def save_display(body: DisplayIn, s: Db, user: CurrentUser) -> DisplayOut:
    """Create a display, or replace the one with this name."""
    if len(orjson.dumps(body.content)) > MOST_BYTES:
        raise HTTPException(413, "This display is too large to be saved.")
    name = body.name.strip()
    if not name:
        raise HTTPException(400, "Enter a name.")
    mine = Display.owner_id == _id(user)
    row = s.scalar(select(Display).where(mine, Display.name == name))
    if row is None:
        if s.scalar(select(func.count()).select_from(Display).where(mine)) >= MOST:
            raise HTTPException(409, f"You can save {MOST} displays. Delete one first.")
        row = Display(owner_id=_id(user), name=name)
        s.add(row)
    row.content, row.updated_at = body.content, utcnow()
    s.commit()
    return DisplayOut.model_validate(row, from_attributes=True)


@router.delete("/{display_id}", status_code=204)
def delete_display(display_id: str, s: Db, user: CurrentUser) -> None:
    row = s.get(Display, display_id)
    if row is None or row.owner_id != _id(user):
        raise HTTPException(404, "This display does not exist.")
    s.delete(row)
    s.commit()
