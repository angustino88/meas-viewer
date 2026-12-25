"""HTTP side of the folders. The rules are in app/services/folders.py."""

from fastapi import APIRouter

from app.api.deps import CurrentUser, Db, EditWorkspace, OpenWorkspace
from app.api.schemas import FolderIn, FolderOut, FolderPatch
from app.domain.models import Folder, User
from app.services import folders, workspaces
from app.services.errors import ServiceError
from app.services.workspaces import Access, Role

router = APIRouter(prefix="/folders", tags=["folders"])


def _out(x: Folder) -> FolderOut:
    return FolderOut(id=x.id, name=x.name, color=x.color, tags=x.tags)


def _editable(s: Db, folder_id: str, user: User) -> Folder:
    x = s.get(Folder, folder_id)
    if x is None or Access(s, user).role(x.workspace_id) is None:
        raise ServiceError(404, "This folder does not exist any more.")
    workspaces.find(s, user, x.workspace_id, Role.EDIT)
    return x


@router.get("")
def list_folders(s: Db, w: OpenWorkspace) -> list[FolderOut]:
    return [_out(x) for x in folders.of(s, w)]


@router.post("", status_code=201)
def create_folder(body: FolderIn, s: Db, w: EditWorkspace) -> FolderOut:
    x = folders.create(s, w, body.name, body.color, body.tags)
    s.commit()
    return _out(x)


@router.patch("/{folder_id}")
def change_folder(folder_id: str, body: FolderPatch, s: Db, user: CurrentUser) -> FolderOut:
    x = _editable(s, folder_id, user)
    folders.change(s, x, body.name, body.color, body.tags)
    s.commit()
    return _out(x)


@router.delete("/{folder_id}", status_code=204)
def delete_folder(folder_id: str, s: Db, user: CurrentUser) -> None:
    """The recordings in it stay in the workspace."""
    folders.remove(s, _editable(s, folder_id, user))
    s.commit()
