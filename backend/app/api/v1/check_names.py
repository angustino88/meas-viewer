"""Which signals the bus health takes for live counters and checksums, besides the usual names."""

from fastapi import APIRouter

from app.api.deps import CurrentUser, Db
from app.api.schemas import CheckNamesBody, ChecksumFormula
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
    formulas = None
    if body.formulas is not None:
        formulas = [(x.message, x.signal, x.formula) for x in body.formulas]
    return _body(bus_health.save_names(s, user_id, body.counters, body.checksums, formulas))


def _body(names: Names) -> CheckNamesBody:
    return CheckNamesBody(
        counters=list(names.counters),
        checksums=list(names.checksums),
        formulas=[
            ChecksumFormula(message=message, signal=signal, formula=formula)
            for message, signal, formula in names.formulas
        ],
    )
