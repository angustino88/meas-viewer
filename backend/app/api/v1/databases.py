from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, UploadFile
from sqlalchemy import func, select

from app.api.deps import (
    CurrentUser,
    Db,
    EditWorkspace,
    OpenWorkspace,
    Storage,
    editable_measurement,
    ready_measurement,
    require_ready,
)
from app.api.schemas import (
    AttachmentOut,
    AttachRequest,
    DatabaseContent,
    DatabaseMessage,
    DatabaseOut,
    FittingDatabases,
    ReplaceRequest,
)
from app.core.config import get_settings
from app.decoders import contents
from app.decoders.dbc import InvalidDatabase
from app.domain import buses
from app.domain.models import (
    BusDatabase,
    ChannelGroup,
    DatabaseAttachment,
    FrameIdSummary,
    Measurement,
    User,
)
from app.processing.series import remove_group_files
from app.services import (
    auto_checks,
    database_replacement,
    database_suggestions,
    databases,
    jobs,
    workspaces,
)
from app.services.workspaces import Role

router = APIRouter(tags=["databases"])


def _attachment(a: DatabaseAttachment) -> AttachmentOut:
    bus = next((c for c in a.database.clusters if a.cluster and c["name"] == a.cluster), None)
    return AttachmentOut(
        id=a.id,
        database_id=a.database_id,
        filename=a.database.filename,
        can_channel=a.can_channel,
        j1939=a.j1939,
        matched_messages=a.matched_messages,
        message_count=bus["messages"] if bus else a.database.message_count,
        warnings=a.warnings,
        same_as=a.same_as,
        cluster=a.cluster,
    )


@router.get("/databases")
def list_databases(s: Db, w: OpenWorkspace) -> list[DatabaseOut]:
    rows = s.scalars(
        select(BusDatabase).where(BusDatabase.workspace_id == w.id).order_by(BusDatabase.filename)
    )
    return [DatabaseOut.model_validate(d, from_attributes=True) for d in rows]


@router.post("/databases", status_code=201)
def upload_database(file: UploadFile, s: Db, w: EditWorkspace, storage: Storage) -> DatabaseOut:
    name = (file.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    if not name.lower().endswith(databases.EXTENSIONS):
        raise HTTPException(400, "Only DBC, ARXML, KCD and SYM files are supported.")
    limit = get_settings().max_database_bytes
    content = file.file.read(limit + 1)
    if len(content) > limit:
        raise HTTPException(413, "This file is too large.")
    try:
        row = databases.save_database(s, w.id, name[:255], content, storage)
    except InvalidDatabase as exc:
        raise HTTPException(400, str(exc)) from exc
    s.commit()
    return DatabaseOut.model_validate(row, from_attributes=True)


def find_database(s: Db, user: User, database_id: str, needs: Role = Role.VIEW) -> BusDatabase:
    row = s.get(BusDatabase, database_id)
    if row is None or row.workspace_id is None:
        raise HTTPException(404, "This file does not exist.")
    workspaces.find(s, user, row.workspace_id, needs)
    return row


@router.get("/databases/{database_id}/messages")
def list_messages(
    database_id: str, s: Db, user: CurrentUser, storage: Storage, cluster: str = ""
) -> DatabaseContent:
    found = databases.cluster_of(find_database(s, user, database_id), cluster, storage)
    rows = [contents.row(i, e) for i, e in enumerate(contents.entries(found))]
    return DatabaseContent(unread=found.unread, messages=sorted(rows, key=contents.order))


@router.get("/databases/{database_id}/messages/{number}")
def show_message(
    database_id: str,
    number: int,
    s: Db,
    user: CurrentUser,
    storage: Storage,
    cluster: str = "",
) -> DatabaseMessage:
    found = contents.entries(
        databases.cluster_of(find_database(s, user, database_id), cluster, storage)
    )
    if not 0 <= number < len(found):
        raise HTTPException(404, "This message does not exist.")
    return DatabaseMessage(**contents.details(number, found[number]))


@router.delete("/databases/{database_id}", status_code=204)
def delete_database(database_id: str, s: Db, user: CurrentUser, storage: Storage) -> None:
    row = find_database(s, user, database_id, Role.EDIT)
    used = s.scalar(select(func.count()).where(DatabaseAttachment.database_id == database_id))
    if used:
        raise HTTPException(409, f"This file is attached to {used} recording(s).")
    s.delete(row)
    s.commit()
    storage.database_path(database_id).unlink(missing_ok=True)
    storage.database_index_path(database_id).unlink(missing_ok=True)


@router.get("/measurements/{measurement_id}/can-channels")
def can_channels(measurement_id: str, s: Db, user: CurrentUser) -> list[dict]:
    ready_measurement(s, measurement_id, user)
    rows = s.execute(
        select(
            FrameIdSummary.can_channel,
            func.count(),
            func.sum(FrameIdSummary.frame_count),
        )
        .where(FrameIdSummary.measurement_id == measurement_id)
        .group_by(FrameIdSummary.can_channel)
        .order_by(FrameIdSummary.can_channel)
    )
    return [
        {"channel": c, "name": buses.channel_name(c), "identifiers": n, "frames": int(f)}
        for c, n, f in rows
    ]


@router.get("/measurements/{measurement_id}/databases")
def list_attachments(measurement_id: str, s: Db, user: CurrentUser) -> list[AttachmentOut]:
    ready_measurement(s, measurement_id, user)
    rows = s.scalars(
        select(DatabaseAttachment)
        .where(DatabaseAttachment.measurement_id == measurement_id)
        .order_by(DatabaseAttachment.can_channel, DatabaseAttachment.created_at)
    )
    return [_attachment(a) for a in rows]


@router.get("/measurements/{measurement_id}/databases/fitting")
def fitting_databases(
    measurement_id: str,
    s: Db,
    user: CurrentUser,
    storage: Storage,
    file: Annotated[list[str], Query(max_length=100)] = [],  # noqa: B006
) -> FittingDatabases:
    """Which files of the library fit which channel, only for those who may attach them. With
    `file`, only these files."""
    m = require_ready(editable_measurement(s, measurement_id, user))
    return FittingDatabases(**database_suggestions.suggest(s, m, storage, file))


def _chosen(
    s: Db, m: Measurement, database_id: str, channel: int, wanted: str | None, storage: Storage
) -> tuple[BusDatabase, str]:
    """A file of the library and its bus, that is not on this channel yet."""
    database = s.get(BusDatabase, database_id)
    if database is None or database.workspace_id != m.workspace_id:
        raise HTTPException(404, "This file does not exist.")
    cluster = databases.choose_cluster(s, m, database, channel, wanted, storage)
    exists = s.scalar(
        select(DatabaseAttachment.id).where(
            DatabaseAttachment.measurement_id == m.id,
            DatabaseAttachment.database_id == database.id,
            DatabaseAttachment.can_channel == channel,
            DatabaseAttachment.cluster == cluster,
        )
    )
    if exists:
        raise HTTPException(409, "This file is already attached to this channel.")
    return database, cluster


@router.post("/measurements/{measurement_id}/databases", status_code=201)
def attach_database(
    measurement_id: str, body: AttachRequest, s: Db, user: CurrentUser, storage: Storage
) -> AttachmentOut:
    m = require_ready(editable_measurement(s, measurement_id, user))
    if not m.frame_count:
        raise HTTPException(409, "This recording has no frames, so it does not need a DBC file.")
    database, cluster = _chosen(s, m, body.database_id, body.can_channel, body.cluster, storage)
    use_j1939 = database.has_j1939 if body.j1939 is None else body.j1939
    a = databases.attach(s, m, database, body.can_channel, use_j1939, storage, cluster=cluster)
    databases.remember(s, m)
    check = auto_checks.request(s, m)
    s.commit()
    if check:
        jobs.dispatch(check)
    return _attachment(a)


@router.put("/measurements/{measurement_id}/databases/{attachment_id}")
def replace_database(
    measurement_id: str,
    attachment_id: str,
    body: ReplaceRequest,
    s: Db,
    user: CurrentUser,
    storage: Storage,
) -> AttachmentOut:
    """Another version of the file. Signals with the same names stay the same signals."""
    m = require_ready(editable_measurement(s, measurement_id, user))
    a = s.get(DatabaseAttachment, attachment_id)
    if a is None or a.measurement_id != measurement_id:
        raise HTTPException(404, "This file is not attached.")
    wanted = body.cluster or None
    database, cluster = _chosen(s, m, body.database_id, a.can_channel, wanted, storage)
    files = database_replacement.replace(s, m, a, database, cluster, storage)
    databases.remember(s, m)
    check = auto_checks.request(s, m)
    s.commit()
    for file in files:
        file.unlink(missing_ok=True)
    if check:
        jobs.dispatch(check)
    return _attachment(a)


@router.delete("/measurements/{measurement_id}/databases/{attachment_id}", status_code=204)
def detach_database(
    measurement_id: str, attachment_id: str, s: Db, user: CurrentUser, storage: Storage
) -> None:
    m = editable_measurement(s, measurement_id, user)
    a = s.get(DatabaseAttachment, attachment_id)
    if a is None or a.measurement_id != measurement_id:
        raise HTTPException(404, "This file is not attached.")
    groups = s.scalars(select(ChannelGroup).where(ChannelGroup.attachment_id == a.id)).all()
    databases.forget(s, m, a)
    s.delete(a)  # groups and signals follow by foreign key
    s.flush()
    databases.remember(s, m)
    check = auto_checks.request(s, m)
    s.commit()
    for group in groups:
        remove_group_files(storage, measurement_id, group)
    if check:
        jobs.dispatch(check)
