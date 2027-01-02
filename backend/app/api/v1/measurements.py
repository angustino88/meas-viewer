from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy import select, update
from sqlalchemy.orm import joinedload, selectinload

from app.agent import runs, steps
from app.api.deps import (
    CurrentUser,
    Db,
    Listed,
    Storage,
    deleted_measurement,
    editable_measurement,
    find_measurement,
    ready_measurement,
    require_ready,
    with_key,
)
from app.api.schemas import (
    Bulk,
    BulkOut,
    BulkProblem,
    GroupOut,
    MeasurementOut,
    MeasurementPatch,
    WorkingOut,
)
from app.core.config import get_settings
from app.domain.models import (
    Analysis,
    AnalysisState,
    ChannelGroup,
    Job,
    JobState,
    Measurement,
    Status,
    User,
    Workspace,
    utcnow,
)
from app.services import (
    auto_checks,
    cleanup,
    databases,
    folders,
    jobs,
    kept_analyses,
    live,
    names,
    roles,
    trash,
    uds_signals,
    uploads,
    workspaces,
)
from app.services.errors import ServiceError
from app.services.workspaces import Access, Role

router = APIRouter(tags=["measurements"])


@router.get("/measurements")
def list_measurements(s: Db, access: Listed) -> list[MeasurementOut]:
    rows = s.scalars(
        select(Measurement)
        .where(
            Measurement.status.not_in([Status.DELETING, Status.TRASHED]),
            access.visible(),
        )
        .options(
            joinedload(Measurement.workspace).joinedload(Workspace.owner),
            joinedload(Measurement.workspace).joinedload(Workspace.team),
            joinedload(Measurement.uploaded_by),
            joinedload(Measurement.check),
            joinedload(Measurement.video),
            joinedload(Measurement.changed),
        )
        .order_by(Measurement.created_at.desc())
    )
    together = live.names(s)
    waiting = kept_analyses.unconfirmed(s, access.editable())
    working = {
        i: [_working(a) for a in asked] for i, asked in runs.working(s, access.workspaces()).items()
    }
    return [MeasurementOut.of(m, access, together, waiting, working) for m in rows]


def _working(a: Analysis) -> WorkingOut:
    return WorkingOut(
        id=a.id,
        question=a.question,
        by=a.user.display_name,
        step=runs.step_now(a),
        most_steps=steps.most_steps(a),
        paused=runs.paused(a),
        asks=a.state == AnalysisState.ASKING,
    )


@router.get("/measurements/{measurement_id}")
@with_key
def get_measurement(measurement_id: str, s: Db, user: CurrentUser) -> MeasurementOut:
    return MeasurementOut.of(find_measurement(s, measurement_id, user), Access(s, user))


@router.get("/measurements/{measurement_id}/original")
def download_original(
    measurement_id: str, s: Db, user: CurrentUser, storage: Storage
) -> FileResponse:
    """The file as it was uploaded, also one that could not be read."""
    m = find_measurement(s, measurement_id, user)
    path, name = storage.original_path(m.id, m.format), m.filename
    if not path.is_file():
        raise HTTPException(409, "This file has not arrived completely.")
    return FileResponse(
        path,
        filename=name,
        media_type="application/octet-stream",
        # Without X-Accel-Buffering, nginx writes what it cannot send yet to its own disk.
        headers={"Cache-Control": "private, no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/measurements/{measurement_id}/open")
def open_measurement(
    measurement_id: str, s: Db, user: CurrentUser, storage: Storage
) -> MeasurementOut:
    """Opening a file starts its expiry time again."""
    m, check = ready_measurement(s, measurement_id, user), None
    access = Access(s, user)
    if access.can_edit(m.workspace_id):
        # After the upload there was maybe no DBC that fits, but now there is one.
        before = m.auto_dbc
        databases.attach_known(s, m, storage)
        if names.attach_known(s, m, storage):
            uds_signals.renew(s, m, storage)
        s.refresh(m, ["auto_dbc"])
        if before and not m.auto_dbc:
            check = auto_checks.request(s, m)
    m.last_opened_at = utcnow()
    s.flush()  # always the recording before the workspace, or two requests wait for each other
    if access.takes_part(m.workspace_id):  # somebody who only looks after it does not use it
        m.workspace.last_used_at = utcnow()
    s.commit()
    if check:
        jobs.dispatch(check)
    return MeasurementOut.of(m, access)


@router.patch("/measurements/{measurement_id}")
def patch_measurement(
    measurement_id: str, body: MeasurementPatch, s: Db, user: CurrentUser, storage: Storage
) -> MeasurementOut:
    m = editable_measurement(s, measurement_id, user)
    if body.shared is not None:
        workspaces.find(s, user, m.workspace_id, Role.OWNER)
        if body.shared and not m.shared:
            roles.need(user, roles.Feature.SHARE)
        m.shared = body.shared
    if body.keep is not None:
        _keep(m, body.keep, user)
    check = None
    if body.workspace_id is not None:
        workspaces.move(s, m, user, body.workspace_id, storage)
        check = auto_checks.request(s, m)
    if body.folder_id is not None:
        folders.put(s, m, body.folder_id)
    renamed = [] if body.name is None else uploads.rename(s, m, body.name)
    s.commit()
    for job in [*renamed, *([check] if check else [])]:
        jobs.dispatch(job)
    return MeasurementOut.of(m, Access(s, user))


@router.delete("/measurements/{measurement_id}", status_code=202)
def delete_measurement(measurement_id: str, s: Db, user: CurrentUser) -> None:
    """A recording that is ready can be restored for some days."""
    job = trash.put(s, editable_measurement(s, measurement_id, user), user)
    s.commit()
    if job:
        jobs.dispatch(job)


@router.post("/measurements/bulk")
def change_several(body: Bulk, s: Db, user: CurrentUser, storage: Storage) -> BulkOut:
    """The same change for several recordings. Where it is not possible, the others go on."""
    result = BulkOut(done=[], problems=[])
    for measurement_id in dict.fromkeys(body.ids):
        try:
            job = _change(body, measurement_id, s, user, storage)
            s.commit()
        except (ServiceError, HTTPException) as e:
            s.rollback()
            m = s.get(Measurement, measurement_id)
            # The name only when the user can know it
            name = m.filename if m and _status(e) != 404 else None
            detail = e.message if isinstance(e, ServiceError) else e.detail
            result.problems.append(BulkProblem(id=measurement_id, filename=name, detail=detail))
            continue
        result.done.append(measurement_id)
        if job:
            jobs.dispatch(job)
    return result


def _status(e: ServiceError | HTTPException) -> int:
    return e.status if isinstance(e, ServiceError) else e.status_code


def _change(body: Bulk, measurement_id: str, s: Db, user: CurrentUser, storage: Storage):
    """Returns the job that has to be dispatched, if there is one."""
    if body.action in ("restore", "remove"):
        m = deleted_measurement(s, measurement_id, user)
        if body.action == "remove":
            return cleanup.mark_deleting(s, m)
        trash.restore(s, m, user)
        # It was deleted before its check was done
        return None if m.check else auto_checks.request(s, m)
    m = editable_measurement(s, measurement_id, user)
    match body.action:
        case "delete":
            return trash.put(s, m, user)
        case "move":
            workspaces.move(s, m, user, body.workspace_id or user.id, storage)
            if body.folder_id is not None:
                folders.put(s, m, body.folder_id)
            return auto_checks.request(s, m)
        case "folder":
            folders.put(s, m, body.folder_id)
        case "check":
            return auto_checks.request(s, require_ready(m))
        case "keep" | "release":
            _keep(m, body.action == "keep", user)


def _keep(m: Measurement, keep: bool, user: User) -> None:
    if keep and not m.keep:
        roles.need(user, roles.Feature.KEEP)
    if m.keep and not keep:
        m.last_opened_at = utcnow()  # its time starts again
    m.keep = keep


@router.post("/measurements/{measurement_id}/cancel")
def cancel(measurement_id: str, s: Db, user: CurrentUser) -> MeasurementOut:
    m = editable_measurement(s, measurement_id, user)
    if m.status not in (Status.QUEUED, Status.INDEXING):
        raise HTTPException(409, "No process to cancel.")
    m.status = Status.CANCELED
    s.execute(
        update(Job)
        .where(Job.measurement_id == m.id, Job.state == JobState.QUEUED)
        .values(state=JobState.CANCELED)
    )
    s.commit()
    return MeasurementOut.of(m, Access(s, user))


@router.post("/measurements/{measurement_id}/retry", status_code=202)
def retry(measurement_id: str, s: Db, user: CurrentUser, storage: Storage) -> MeasurementOut:
    m = editable_measurement(s, measurement_id, user)
    if m.status not in (Status.FAILED, Status.CANCELED):
        raise HTTPException(409, "Only failed or canceled files can be processed again.")
    # A changed recording is written again. That of others has to be there.
    written = storage.original_path(m.id, m.format).exists()
    if not written and not m.changed:
        raise HTTPException(409, "The file is not on the server. Upload it again.")
    running = s.scalar(
        select(Job.id).where(Job.measurement_id == m.id, Job.state == JobState.RUNNING)
    )
    if running:
        raise HTTPException(409, "The canceled job is still stopping. Try again in a moment.")
    m.status, m.error, m.progress = Status.QUEUED, None, 0.0
    job = jobs.add_job(s, m.id, jobs.first_job(m.format) if written else "change")
    s.commit()
    jobs.dispatch(job)
    return MeasurementOut.of(m, Access(s, user))


@router.get("/measurements/{measurement_id}/channels")
def channels(measurement_id: str, s: Db, user: CurrentUser) -> list[GroupOut]:
    ready_measurement(s, measurement_id, user)
    groups = s.scalars(
        select(ChannelGroup)
        .where(ChannelGroup.measurement_id == measurement_id)
        .options(selectinload(ChannelGroup.signals))
        .order_by(
            ChannelGroup.kind, ChannelGroup.source_index, ChannelGroup.source, ChannelGroup.name
        )
    )
    return [GroupOut.model_validate(g, from_attributes=True) for g in groups]


@router.get("/storage/usage")
def usage(s: Db, user: CurrentUser, storage: Storage) -> dict:
    settings, team = get_settings(), user.in_team and user.in_team.team
    total, free = storage.disk_usage()
    percent = 100 * (1 - free / total)
    return {
        "total_bytes": total,
        "free_bytes": free,
        "used_percent": round(percent, 1),
        "warning": percent > settings.disk_warn_percent,
        "blocked": percent > settings.disk_block_percent,
        "expire_days": settings.expire_days,
        "trash_days": settings.trash_days,
        "max_upload_bytes": settings.max_upload_bytes,
        "own_bytes": cleanup.used_by(s, user),
        "quota_bytes": cleanup.quota_of(user),
        "team": team
        and {
            "id": team.id,
            "name": team.name,
            "used": cleanup.used_by(s, team),
            "quota": team.quota_bytes,
        },
    }
