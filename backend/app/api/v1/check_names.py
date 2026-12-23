"""Which signals the bus health takes for live counters and checksums, besides the usual names."""

from fastapi import APIRouter

from app.api.deps import CurrentUser, Db
from app.api.schemas import Algorithm, AlgorithmUse, CheckNamesBody, CheckNamesOut, KnownAlgorithm
from app.processing.algorithms import KNOWN, Use
from app.processing.checks import Names
from app.services import bus_health

router = APIRouter(prefix="/check-names", tags=["bus"])


@router.get("")
def get_names(s: Db, user: CurrentUser) -> CheckNamesOut:
    return _out(bus_health.names_of(s, user.id if user else None))


@router.put("")
def save_names(body: CheckNamesBody, s: Db, user: CurrentUser) -> CheckNamesOut:
    """They hold for every recording of this user, also for others who open a shared one."""
    names = Names(
        tuple(body.counters),
        tuple(body.checksums),
        tuple((x.name, x.formula) for x in body.algorithms),
        tuple(Use(**{**x.model_dump(), "values": tuple(x.values.items())}) for x in body.uses),
    )
    return _out(bus_health.save_names(s, user.id if user else None, names))


def _out(names: Names) -> CheckNamesOut:
    return CheckNamesOut(
        counters=list(names.counters),
        checksums=list(names.checksums),
        algorithms=[Algorithm(name=name, formula=formula) for name, formula in names.algorithms],
        uses=[AlgorithmUse(**{**vars(x), "values": dict(x.values)}) for x in names.uses],
        known=[KnownAlgorithm(**vars(k)) for k in KNOWN],
    )
