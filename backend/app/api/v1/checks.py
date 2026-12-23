"""What is checked in every new recording of a workspace. See app/services/auto_checks.py."""

from fastapi import APIRouter
from sqlalchemy import func, select

from app.api.deps import CurrentUser, Db, EditWorkspace, OpenWorkspace
from app.api.schemas import BusRule, CheckOut, ChecksOut, SearchCheck
from app.domain.models import Check, CheckResult, Measurement, Status, Workspace
from app.services import auto_checks, jobs, workspaces
from app.services.errors import ServiceError
from app.services.workspaces import Role

router = APIRouter(prefix="/checks", tags=["checks"])


def _out(s: Db, w: Workspace) -> ChecksOut:
    ready = (
        select(func.count())
        .select_from(Measurement)
        .where(Measurement.workspace_id == w.id, Measurement.status == Status.READY)
    )
    up_to_date = ready.join(CheckResult).where(CheckResult.stale.is_(False))
    count = s.scalar(ready)
    return ChecksOut(
        bus=BusRule(**auto_checks.bus_rule(w)),
        searches=[
            CheckOut(id=x.id, name=x.name, must_happen=x.must_happen, **x.content)
            for x in auto_checks.searches(s, w.id)
        ],
        recordings=count,
        outdated=count - s.scalar(up_to_date),
    )


@router.get("")
def get_checks(s: Db, w: OpenWorkspace) -> ChecksOut:
    return _out(s, w)


@router.put("/bus")
def set_bus_rule(body: BusRule, s: Db, w: EditWorkspace) -> ChecksOut:
    auto_checks.set_bus_rule(s, w, body.on, list(body.kinds), body.limit)
    s.commit()
    return _out(s, w)


@router.put("")
def save_search(body: SearchCheck, s: Db, w: EditWorkspace) -> ChecksOut:
    """Create a search, or replace the one with this name."""
    content = body.model_dump(exclude={"name", "must_happen"})
    auto_checks.save_search(s, w, body.name, body.must_happen, content)
    s.commit()
    return _out(s, w)


@router.post("/run", status_code=202)
def run_all(s: Db, w: EditWorkspace) -> ChecksOut:
    """Check every recording of the workspace again."""
    rows = select(Measurement).where(
        Measurement.workspace_id == w.id, Measurement.status == Status.READY
    )
    new = [
        auto_checks.request(s, m) for m in s.scalars(rows.order_by(Measurement.created_at.desc()))
    ]
    s.commit()
    for job in filter(None, new):
        jobs.dispatch(job)
    return _out(s, w)


@router.delete("/{check_id}", status_code=204)
def delete_search(check_id: str, s: Db, user: CurrentUser) -> None:
    row = s.get(Check, check_id)
    if row is None:
        raise ServiceError(404, "This search does not exist.")
    workspaces.find(s, user, row.workspace_id, Role.EDIT)
    s.delete(row)
    auto_checks.mark_stale(s, row.workspace_id)
    s.commit()
