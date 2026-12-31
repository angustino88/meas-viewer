"""Which part of the vehicle an entry of the knowledge is about, such as the brakes or the battery.

Several teams can use one workspace, and words such as “sensor”, “fault” or “voltage” are in the
entries of all of them. So each entry has a domain. Nobody has to choose it: the AI says it when it
writes an entry, or sorts the others, see services/sorting.py.

A domain only changes the order of what the assistant finds. Nothing is hidden, because a cause is
often in another part of the vehicle: a low battery voltage can make a radar report a fault. What
must not be mixed, such as the limits of two vehicles, is separated by tags.
"""

from collections.abc import Iterable, Sequence

from sqlalchemy import case, update
from sqlalchemy.orm import Session

from app.domain.models import Extraction, Knowledge, Workspace
from app.services.errors import ServiceError

GENERAL = "General"  # for all of them, or not clear. It is always there
USUAL = (
    "ADAS",
    "Chassis and brakes",
    "Powertrain",
    "Battery and charging",
    "Body and comfort",
    "Infotainment",
    "Network and diagnostics",
)
MOST = 20
LONGEST = 40
# To the AI: how it says which domain something belongs to
TOLD = """the one of the listed domains in which the problem is noticed, exactly as it is \
written there, because there somebody looks for it the next time. The cause can be somewhere \
else. Names of signals and trouble codes help: P is for the powertrain, C for the chassis, B for \
the body, and U for the network. Empty if it is not clear, or if no domains are listed."""


def of(w: Workspace) -> list[str]:
    return [*(USUAL if w.domains is None else w.domains), GENERAL]


def listed(s: Session, workspace_id: str | None) -> list[str]:
    """Those of a workspace. None: nobody may see its knowledge"""
    return of(s.get_one(Workspace, workspace_id)) if workspace_id else []


def known(name: str | None, there: Iterable[str]) -> str | None:
    """As it is in the list. None: it is not, for example because it was renamed meanwhile."""
    wanted = " ".join((name or "").split()).casefold()
    return next((x for x in there if x.casefold() == wanted), None)


def pick(name: str | None, there: Iterable[str]) -> str:
    """What the AI has said. If it is not sure, the entry is for all of them."""
    return known(name, there) or GENERAL


def told(there: Sequence[str]) -> str:
    """For the AI. Without a list there is nothing to choose."""
    return f"Domains of the knowledge: {'; '.join(there)}." if len(there) > 1 else ""


def change(s: Session, w: Workspace, given: Iterable[tuple[str, str | None]]) -> list[str]:
    """Another list for this workspace: each name, and what it was called until now. Entries of one
    that is gone have none then, and can be sorted again."""
    before = [x for x in of(w) if x != GENERAL]
    names: dict[str, str] = {}
    renamed: dict[str, str] = {}
    for name, was in given:
        text = " ".join(name.split())
        if not text:
            raise ServiceError(400, "Enter a name for each domain.")
        if len(text) > LONGEST:
            raise ServiceError(400, f"The name of a domain can have {LONGEST} characters.")
        if text.casefold() in names or text.casefold() == GENERAL.casefold():
            raise ServiceError(400, f"“{text}” is there twice.")
        names[text.casefold()] = text
        if old := known(was, before):
            renamed[old] = text
    if len(names) > MOST:
        raise ServiceError(400, f"At most {MOST} domains are possible.")
    changed = [x for x in before if renamed.get(x) != x]
    if changed:
        # All at once, because two can have changed their names with each other.
        new = case({x: renamed.get(x) for x in changed}, value=Knowledge.domain)
        s.execute(
            update(Knowledge)
            .where(Knowledge.workspace_id == w.id, Knowledge.domain.in_(changed))
            .values(domain=new, updated_at=Knowledge.updated_at)
            .execution_options(synchronize_session=False)
        )
        # The graph has the names too.
        s.execute(update(Extraction).where(Extraction.workspace_id == w.id).values(stale=True))
    w.domains = list(names.values())
    return of(w)
