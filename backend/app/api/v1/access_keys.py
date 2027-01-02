"""The keys of a workspace for programs. The rules are in app/services/access_keys.py."""

from fastapi import APIRouter
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, Db
from app.api.schemas import KeyIn, KeyOut, NewKey
from app.domain.models import AccessKey, User
from app.services import access_keys, workspaces
from app.services.workspaces import Role

router = APIRouter(prefix="/workspaces/{workspace_id}/keys", tags=["access keys"])


def _out(s: Session, user: User, x: AccessKey) -> dict:
    return {
        "id": x.id, "name": x.name, "ending": x.ending, "by": x.user.display_name,
        "mine": x.user_id == user.id, "created_at": x.created_at, "expires_at": x.expires_at,
        "used_at": x.used_at, "works": access_keys.works(s, x),
    }  # fmt: skip


@router.get("")
def list_keys(workspace_id: str, s: Db, user: CurrentUser) -> list[KeyOut]:
    w = workspaces.find(s, user, workspace_id, Role.EDIT)
    return [KeyOut(**_out(s, user, x)) for x in access_keys.of_workspace(s, user, w)]


@router.post("", status_code=201)
def create_key(workspace_id: str, body: KeyIn, s: Db, user: CurrentUser) -> NewKey:
    w = workspaces.find(s, user, workspace_id, Role.EDIT)
    x, key = access_keys.create(s, user, w, body.name, body.days)
    s.commit()
    return NewKey(**_out(s, user, x), key=key)


@router.delete("/{key_id}", status_code=204)
def delete_key(workspace_id: str, key_id: str, s: Db, user: CurrentUser) -> None:
    access_keys.remove(s, user, workspaces.find(s, user, workspace_id, Role.EDIT), key_id)
    s.commit()
