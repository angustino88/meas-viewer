"""Saved displays. The content belongs to the frontend; the server only keeps it."""

from fastapi import APIRouter, HTTPException
from pydantic_core import to_json
from sqlalchemy import func, select, update

from app.api.deps import CurrentUser, Db, EditWorkspace, OpenWorkspace
from app.api.schemas import DisplayIn, DisplayOut, StandardIn
from app.domain.models import Display, utcnow
from app.services import workspaces
from app.services.workspaces import Role

router = APIRouter(prefix="/displays", tags=["displays"])

MOST = 200  # per workspace
MOST_BYTES = 500_000


@router.get("")
def list_displays(s: Db, w: OpenWorkspace) -> list[DisplayOut]:
    rows = s.scalars(
        select(Display).where(Display.workspace_id == w.id).order_by(func.lower(Display.name))
    )
    return [DisplayOut.model_validate(d, from_attributes=True) for d in rows]


@router.put("")
def save_display(body: DisplayIn, s: Db, w: EditWorkspace) -> DisplayOut:
    """Create a display, or replace the one with this name."""
    if len(to_json(body.content)) > MOST_BYTES:
        raise HTTPException(413, "This display is too large to be saved.")
    name = body.name.strip()
    if not name:
        raise HTTPException(400, "Enter a name.")
    here = Display.workspace_id == w.id
    row = s.scalar(select(Display).where(here, Display.name == name))
    if row is None:
        if s.scalar(select(func.count()).select_from(Display).where(here)) >= MOST:
            raise HTTPException(409, f"A workspace can have {MOST} displays. Delete one first.")
        row = Display(workspace_id=w.id, name=name)
        s.add(row)
    row.content, row.updated_at = body.content, utcnow()
    s.commit()
    return DisplayOut.model_validate(row, from_attributes=True)


def _find(s: Db, user: CurrentUser, display_id: str, needs: Role) -> Display:
    row = s.get(Display, display_id)
    if row is None or row.workspace_id is None:
        raise HTTPException(404, "This display does not exist.")
    workspaces.find(s, user, row.workspace_id, needs)
    return row


@router.put("/{display_id}/standard")
def set_standard(display_id: str, body: StandardIn, s: Db, user: CurrentUser) -> DisplayOut:
    """The standard display opens by itself with every recording that is new for a person."""
    row = _find(s, user, display_id, Role.OWNER)
    # `updated_at` says when the content was changed, so it stays.
    s.execute(
        update(Display)
        .where(Display.workspace_id == row.workspace_id)
        .values(standard=False, updated_at=Display.updated_at)
    )
    s.execute(
        update(Display)
        .where(Display.id == row.id)
        .values(standard=body.standard, updated_at=Display.updated_at)
    )
    s.commit()
    s.refresh(row)
    return DisplayOut.model_validate(row, from_attributes=True)


@router.delete("/{display_id}", status_code=204)
def delete_display(display_id: str, s: Db, user: CurrentUser) -> None:
    row = _find(s, user, display_id, Role.EDIT)
    s.delete(row)
    s.commit()
