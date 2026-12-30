"""Folders in a workspace. Each has a color and tags, which everybody there sees.

A folder holds recordings, and no other folders: a workspace, a folder and tags are enough to find
one again. Who can edit the workspace can change them. Deleting a folder deletes no recording.
"""

from collections.abc import Iterable
from typing import get_args

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.domain.models import Folder, Measurement, Workspace
from app.services.errors import ServiceError
from app.services.workspaces import FolderColor

MOST = 500  # in a workspace
MOST_TAGS = 10
LONGEST_TAG = 30
COLORS = get_args(FolderColor)
SAME, ALL_TAGS, FAR = 0, 1, MOST_TAGS + 1  # places in `alike`


def of(s: Session, w: Workspace) -> list[Folder]:
    rows = s.scalars(select(Folder).where(Folder.workspace_id == w.id))
    return sorted(rows, key=lambda x: (x.name.casefold(), x.id))


def clean_tags(tags: Iterable[str]) -> list[str]:
    """In the order in which they were entered, each once."""
    found: dict[str, str] = {}
    for tag in tags:
        if text := " ".join(tag.split()):
            if len(text) > LONGEST_TAG:
                raise ServiceError(400, f"A tag can have {LONGEST_TAG} characters.")
            found.setdefault(text.casefold(), text)
    if len(found) > MOST_TAGS:
        raise ServiceError(400, f"At most {MOST_TAGS} tags are possible.")
    return list(found.values())


def _clean_name(s: Session, workspace_id: str, name: str, other_than: str = "") -> str:
    name = " ".join(name.split())
    if not name:
        raise ServiceError(400, "Enter a name.")
    others = select(Folder.name).where(Folder.workspace_id == workspace_id, Folder.id != other_than)
    if name.casefold() in {x.casefold() for x in s.scalars(others)}:
        raise ServiceError(409, f"There is already a folder “{name}”.")
    return name


def create(s: Session, w: Workspace, name: str, color: FolderColor, tags: list[str]) -> Folder:
    count = select(func.count()).select_from(Folder).where(Folder.workspace_id == w.id)
    if s.scalar(count) >= MOST:
        raise ServiceError(409, f"A workspace can have {MOST} folders. Delete one first.")
    folder = Folder(
        workspace_id=w.id, name=_clean_name(s, w.id, name), color=color, tags=clean_tags(tags)
    )
    s.add(folder)
    s.flush()
    return folder


def change(
    s: Session, x: Folder, name: str | None, color: FolderColor | None, tags: list[str] | None
) -> None:
    if name is not None:
        x.name = _clean_name(s, x.workspace_id, name, other_than=x.id)
    if color is not None:
        x.color = color
    if tags is not None:
        x.tags = clean_tags(tags)


def remove(s: Session, x: Folder) -> None:
    """Its recordings stay in the workspace, also those that are among the deleted ones."""
    s.execute(update(Measurement).where(Measurement.folder_id == x.id).values(folder_id=None))
    s.delete(x)


def in_workspace(s: Session, workspace_id: str | None, folder_id: str) -> Folder:
    x = s.get(Folder, folder_id)
    if x is None or x.workspace_id != workspace_id:
        raise ServiceError(404, "This folder does not exist any more.")
    return x


def alike(s: Session, m: Measurement) -> dict[str, int]:
    """The folders whose recordings are most like this one, such as those of the same vehicle, each
    with its place: SAME is its own folder, ALL_TAGS one that has all tags of it, and one more for
    each tag that is missing. Those without any of them are not there. A recording outside of all
    folders has none: nobody has said what it belongs to."""
    own = s.get(Folder, m.folder_id) if m.folder_id else None
    if own is None:
        return {}
    wanted = {x.casefold() for x in own.tags}
    found = {own.id: SAME}
    others = select(Folder).where(Folder.workspace_id == own.workspace_id, Folder.id != own.id)
    for x in s.scalars(others):
        if same := len(wanted & {y.casefold() for y in x.tags}):
            found[x.id] = ALL_TAGS + len(wanted) - same
    return found


def put(s: Session, m: Measurement, folder_id: str | None) -> None:
    """Into a folder of its workspace, or out of all of them."""
    m.folder_id = in_workspace(s, m.workspace_id, folder_id).id if folder_id else None
