"""Files with names and units for the diagnostics of ECUs."""

from fastapi import APIRouter, HTTPException, UploadFile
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
from app.api.schemas import NamesChoice, NamesFileOut, UsedNamesOut
from app.decoders import uds_csv, uds_process
from app.domain.models import NamesAttachment, NamesFile, User
from app.services import names, uds_signals, workspaces
from app.services.workspaces import Role

router = APIRouter(tags=["names"])


@router.get("/names")
def list_files(s: Db, w: OpenWorkspace) -> list[NamesFileOut]:
    rows = s.scalars(
        select(NamesFile)
        .where(NamesFile.workspace_id == w.id)
        .order_by(func.lower(NamesFile.filename), NamesFile.created_at)
    )
    return [NamesFileOut.model_validate(x, from_attributes=True) for x in rows]


@router.post("/names", status_code=201)
def upload(file: UploadFile, s: Db, w: EditWorkspace, storage: Storage) -> NamesFileOut:
    name = (file.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    if name.lower().endswith(tuple(names.READERS)):
        most = uds_process.MOST_BYTES
    elif name.lower().endswith(".csv"):
        most = uds_csv.MOST_BYTES
    else:
        raise HTTPException(400, "Only CSV, PDX, ODX-D and CDD files are supported.")
    row = names.save(s, w.id, name[-255:], file.file.read(most + 1), storage)
    s.commit()
    return NamesFileOut.model_validate(row, from_attributes=True)


def _find(s: Db, user: User, file_id: str, needs: Role = Role.VIEW) -> NamesFile:
    row = s.get(NamesFile, file_id)
    if row is None:
        raise HTTPException(404, "This file does not exist.")
    workspaces.find(s, user, row.workspace_id, needs)
    return row


@router.delete("/names/{file_id}", status_code=204)
def delete(file_id: str, s: Db, user: CurrentUser, storage: Storage) -> None:
    row = _find(s, user, file_id, Role.EDIT)
    count = s.scalar(select(func.count()).where(NamesAttachment.file_id == file_id))
    if count:
        raise HTTPException(409, f"{count} recording(s) use this file.")
    s.delete(row)
    s.commit()
    storage.names_path(file_id).unlink(missing_ok=True)
    storage.converted_names_path(file_id).unlink(missing_ok=True)


@router.get("/measurements/{measurement_id}/names")
def list_used(measurement_id: str, s: Db, user: CurrentUser) -> list[UsedNamesOut]:
    ready_measurement(s, measurement_id, user)
    return [
        UsedNamesOut(
            id=a.file_id,
            filename=a.file.filename,
            format=a.file.format,
            layers=a.file.layers,
            choices=a.choices,
            same_as=a.same_as,
        )
        for a in names.used(s, measurement_id)
    ]


@router.put("/measurements/{measurement_id}/names/{file_id}", status_code=204)
def use(measurement_id: str, file_id: str, s: Db, user: CurrentUser, storage: Storage) -> None:
    m = require_ready(editable_measurement(s, measurement_id, user))
    file = s.get(NamesFile, file_id)
    if file is None or file.workspace_id != m.workspace_id:
        raise HTTPException(404, "This file does not exist.")
    names.attach(s, m, file)
    uds_signals.renew(s, m, storage)


@router.put("/measurements/{measurement_id}/names/{file_id}/choice", status_code=204)
def choose(
    measurement_id: str,
    file_id: str,
    choice: NamesChoice,
    s: Db,
    user: CurrentUser,
    storage: Storage,
) -> None:
    """Which ECU or variant in the file is this ECU of the recording?"""
    m = require_ready(editable_measurement(s, measurement_id, user))
    names.choose(s, m, file_id, choice.ecu, choice.layer)
    uds_signals.renew(s, m, storage)


@router.delete("/measurements/{measurement_id}/names/{file_id}", status_code=204)
def do_not_use(
    measurement_id: str, file_id: str, s: Db, user: CurrentUser, storage: Storage
) -> None:
    m = editable_measurement(s, measurement_id, user)
    names.detach(s, m, file_id)
    uds_signals.renew(s, m, storage)
