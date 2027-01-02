"""What people have confirmed about signals, for everybody in the workspace."""

from fastapi import APIRouter, HTTPException

from app.api.deps import CurrentUser, Db, EditWorkspace, OpenWorkspace
from app.api.schemas import LearnedImport, LearnedOut
from app.services import learned

router = APIRouter(prefix="/learned", tags=["learned"])


@router.get("")
def list_learned(s: Db, w: OpenWorkspace, user: CurrentUser) -> list[LearnedOut]:
    return [LearnedOut.model_validate(x) for x in learned.entries(s, w.id, user_id=user.id)]


@router.post("", status_code=204)
def import_learned(body: LearnedImport, s: Db, w: EditWorkspace, user: CurrentUser) -> None:
    """From a file. The user who imports it says that it is right."""
    learned.import_all(s, w.id, user.id, body.signals)
    s.commit()


@router.delete("/{key}", status_code=204)
def forget(key: str, s: Db, w: EditWorkspace, user: CurrentUser, mine: bool = False) -> None:
    """For everybody, or only what the user has said."""
    if not learned.forget(s, w.id, key, user.id if mine else None):
        raise HTTPException(404, "This has already been deleted.")
    s.commit()
