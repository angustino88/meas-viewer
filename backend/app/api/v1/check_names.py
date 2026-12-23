"""Which signals the bus health takes for live counters and checksums, besides the usual names."""

from fastapi import APIRouter

from app.api.deps import CurrentUser, Db
from app.api.schemas import CheckNamesBody
from app.processing.checks import Names
from app.services import bus_health

router = APIRouter(prefix="/check-names", tags=["bus"])


@router.get("")
def get_names(s: Db, user: CurrentUser) -> CheckNamesBody:
    return _body(bus_health.names_of(s, user.id if user else None))


@router.put("")
def save_names(body: CheckNamesBody, s: Db, user: CurrentUser) -> CheckNamesBody:
    """They hold for every recording of this user, also for others who open a shared one."""
    user_id = user.id if user else None
    return _body(bus_health.save_names(s, user_id, body.counters, body.checksums))


def _body(names: Names) -> CheckNamesBody:
    return CheckNamesBody(counters=list(names.counters), checksums=list(names.checksums))
