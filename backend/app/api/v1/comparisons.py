"""Two database files next to each other. What is in one of them: databases.py"""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.deps import CurrentUser, Db, Storage, ready_measurement
from app.api.schemas import (
    BusComparison,
    DatabaseComparison,
    DatabaseFit,
    DatabaseRename,
    DatabaseRenamed,
    DatabasesCompared,
    DatabaseValues,
    LostSignal,
)
from app.api.v1.databases import find_database
from app.decoders import comparison
from app.decoders.arxml import Cluster
from app.domain.models import BusDatabase
from app.services import database_fit, database_usage, database_values, databases
from app.services.errors import ServiceError
from app.services.workspaces import Role

router = APIRouter(prefix="/databases/compare", tags=["databases"])

Compared = Annotated[DatabasesCompared, Depends()]


def _both(
    c: DatabasesCompared, s: Db, user: CurrentUser, storage: Storage, needs: Role = Role.VIEW
) -> tuple[BusDatabase, Cluster, Cluster]:
    """The first file, whose workspace counts, and one bus of each."""
    first = find_database(s, user, c.before, needs)
    second = find_database(s, user, c.after)
    a = databases.cluster_of(first, c.before_cluster, storage)
    b = databases.cluster_of(second, c.after_cluster, storage)
    if a.bus != b.bus:
        raise ServiceError(409, "These are two kinds of buses, which cannot be compared.")
    return first, a, b


@router.get("")
def compare_databases(
    c: Compared, s: Db, user: CurrentUser, storage: Storage
) -> DatabaseComparison:
    _, a, b = _both(c, s, user, storage)
    return DatabaseComparison(
        unread_before=a.unread, unread_after=b.unread, **comparison.compare(a, b)
    )


@router.get("/buses")
def compare_buses(
    before: str, after: str, s: Db, user: CurrentUser, storage: Storage
) -> list[BusComparison]:
    """Every bus of both files, with how much is different."""
    old, new = (databases.clusters_of(find_database(s, user, x), storage) for x in (before, after))
    return [_bus(x) for x in comparison.compare_all(old, new)]


def _bus(x: comparison.BusPair) -> BusComparison:
    differences = x.result["differences"] if x.result else []

    def count(key: str, value: str) -> int:
        return sum(d[key] == value for d in differences)

    return BusComparison(
        bus=(x.before or x.after).bus,
        before=x.before and x.before.name[:255],
        after=x.after and x.after.name[:255],
        messages=len((x.after or x.before).messages),
        same=x.result["same"] if x.result else 0,
        **{k: count("status", k) for k in ("changed", "added", "removed")},
        **{k: count("level", k) for k in comparison.LEVELS},
    )


@router.get("/usage")
def usage(c: Compared, s: Db, user: CurrentUser, storage: Storage) -> list[LostSignal]:
    """Signals that this workspace uses, and that are not found any more with the second file."""
    first, a, b = _both(c, s, user, storage)
    return [LostSignal(**x) for x in database_usage.used(s, first.workspace_id, user.id, a, b)]


@router.post("/usage")
def rename(body: DatabaseRename, s: Db, user: CurrentUser, storage: Storage) -> DatabaseRenamed:
    """Gives them their new names in the displays and checks."""
    first, a, b = _both(body, s, user, storage, Role.EDIT)
    chosen = {(x.message, x.signal) for x in body.signals}
    counts = database_usage.rename(s, first.workspace_id, a, b, chosen)
    s.commit()
    return DatabaseRenamed(**counts)


@router.get("/recording/{measurement_id}")
def fit(
    measurement_id: str,
    c: Compared,
    s: Db,
    user: CurrentUser,
    storage: Storage,
    channel: int | None = None,
) -> DatabaseFit:
    """Which of the files describes this recording better."""
    _, a, b = _both(c, s, user, storage)
    m = ready_measurement(s, measurement_id, user)
    return DatabaseFit(**database_fit.check(s, m, storage, a, b, channel))


@router.get("/recording/{measurement_id}/values")
def values(
    measurement_id: str,
    before_number: int,
    after_number: int,
    c: Compared,
    s: Db,
    user: CurrentUser,
    storage: Storage,
    channel: int | None = None,
) -> DatabaseValues:
    """What both files make of the frames of one message."""
    _, a, b = _both(c, s, user, storage)
    m = ready_measurement(s, measurement_id, user)
    numbers = before_number, after_number
    return DatabaseValues(**database_values.read(s, m, storage, a, b, numbers, channel))
