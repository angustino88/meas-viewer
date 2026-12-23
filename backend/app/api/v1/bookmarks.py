"""Bookmarks. Everyone who can open a recording sees them, who can edit it changes them."""

from fastapi import APIRouter, HTTPException
from sqlalchemy import func, select

from app.api.deps import CurrentUser, Db, editable_measurement, ready_measurement, require_ready
from app.api.schemas import BookmarkIn, BookmarkOut
from app.domain.models import Bookmark

router = APIRouter(prefix="/measurements/{measurement_id}/bookmarks", tags=["bookmarks"])

MOST = 1000  # per recording


def _out(b: Bookmark) -> BookmarkOut:
    return BookmarkOut.model_validate(b, from_attributes=True)


def _checked(body: BookmarkIn) -> dict:
    text = body.text.strip()
    if not text:
        raise HTTPException(400, "Enter a text.")
    if body.end_ns < body.start_ns:
        raise HTTPException(400, "The end of the time range is before its start.")
    return {"start_ns": body.start_ns, "end_ns": body.end_ns, "text": text}


def _find(s: Db, measurement_id: str, bookmark_id: str) -> Bookmark:
    b = s.get(Bookmark, bookmark_id)
    if b is None or b.measurement_id != measurement_id:
        raise HTTPException(404, "This bookmark does not exist.")
    return b


@router.get("")
def list_bookmarks(measurement_id: str, s: Db, user: CurrentUser) -> list[BookmarkOut]:
    ready_measurement(s, measurement_id, user)
    rows = s.scalars(
        select(Bookmark)
        .where(Bookmark.measurement_id == measurement_id)
        .order_by(Bookmark.start_ns, Bookmark.end_ns, Bookmark.id)
    )
    return [_out(b) for b in rows]


@router.post("", status_code=201)
def add_bookmark(measurement_id: str, body: BookmarkIn, s: Db, user: CurrentUser) -> BookmarkOut:
    require_ready(editable_measurement(s, measurement_id, user))
    count = select(func.count()).where(Bookmark.measurement_id == measurement_id)
    if s.scalar(count) >= MOST:
        raise HTTPException(409, f"A recording can have {MOST:,} bookmarks. Delete one first.")
    b = Bookmark(measurement_id=measurement_id, **_checked(body))
    s.add(b)
    s.commit()
    return _out(b)


@router.put("/{bookmark_id}")
def change_bookmark(
    measurement_id: str, bookmark_id: str, body: BookmarkIn, s: Db, user: CurrentUser
) -> BookmarkOut:
    editable_measurement(s, measurement_id, user)
    b = _find(s, measurement_id, bookmark_id)
    for key, value in _checked(body).items():
        setattr(b, key, value)
    s.commit()
    return _out(b)


@router.delete("/{bookmark_id}", status_code=204)
def delete_bookmark(measurement_id: str, bookmark_id: str, s: Db, user: CurrentUser) -> None:
    editable_measurement(s, measurement_id, user)
    s.delete(_find(s, measurement_id, bookmark_id))
    s.commit()
