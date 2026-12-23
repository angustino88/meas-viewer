"""Which signals the bus health takes for live counters and checksums, besides the usual names."""

from fastapi import APIRouter

from app.api.deps import Db, EditWorkspace, OpenWorkspace
from app.api.schemas import Algorithm, AlgorithmUse, CheckNamesBody, CheckNamesOut, KnownAlgorithm
from app.processing.algorithms import KNOWN, Use
from app.processing.checks import Names
from app.services import auto_checks, bus_health

router = APIRouter(prefix="/check-names", tags=["bus"])


@router.get("")
def get_names(s: Db, w: OpenWorkspace) -> CheckNamesOut:
    return _out(bus_health.names_of(s, w.id))


@router.put("")
def save_names(body: CheckNamesBody, s: Db, w: EditWorkspace) -> CheckNamesOut:
    """They hold for every recording in the workspace, for everyone who can open it."""
    names = Names(
        tuple(body.counters),
        tuple(body.checksums),
        tuple((x.name, x.formula) for x in body.algorithms),
        tuple(Use(**{**x.model_dump(), "values": tuple(x.values.items())}) for x in body.uses),
    )
    saved = bus_health.save_names(s, w.id, names)
    auto_checks.mark_stale(s, w.id)
    s.commit()
    return _out(saved)


def _out(names: Names) -> CheckNamesOut:
    return CheckNamesOut(
        counters=list(names.counters),
        checksums=list(names.checksums),
        algorithms=[Algorithm(name=name, formula=formula) for name, formula in names.algorithms],
        uses=[AlgorithmUse(**{**vars(x), "values": dict(x.values)}) for x in names.uses],
        known=[KnownAlgorithm(**vars(k)) for k in KNOWN],
    )
