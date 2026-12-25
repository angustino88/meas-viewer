"""Computed signals: creating, changing and deleting them."""

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.domain.models import ChannelGroup, GroupState, Measurement, Signal
from app.processing.formula import CONSTANTS, FUNCTIONS, Formula, FormulaError
from app.processing.series import remove_group_files
from app.services.errors import ServiceError
from app.storage.local import LocalStorage

MOST = 200  # per recording


def _computed(s: Session, measurement_id: str) -> list[Signal]:
    return list(
        s.scalars(
            select(Signal)
            .join(ChannelGroup)
            .where(ChannelGroup.measurement_id == measurement_id, ChannelGroup.kind == "computed")
            .options(joinedload(Signal.group))
        )
    )


def find(s: Session, measurement_id: str, signal_id: str) -> Signal:
    for x in _computed(s, measurement_id):
        if x.id == signal_id:
            return x
    raise ServiceError(404, "This computed signal does not exist.")


def _dependents(all_: list[Signal], signal_id: str) -> list[Signal]:
    """Computed signals that need this one, directly or through others."""
    found: dict[str, Signal] = {}
    waiting = {signal_id}
    while waiting:
        new = [x for x in all_ if x.id not in found and waiting & set(x.inputs.values())]
        found |= {x.id: x for x in new}
        waiting = {x.id for x in new}
    return list(found.values())


def save(
    s: Session,
    m: Measurement,
    storage: LocalStorage,
    *,
    name: str,
    unit: str,
    formula: str,
    inputs: dict[str, str],
    signal_id: str | None = None,
) -> Signal:
    """Create a computed signal, or change the one with this ID."""
    try:
        parsed = Formula(formula)
    except FormulaError as exc:
        raise ServiceError(400, str(exc)) from exc
    unknown = sorted(parsed.names - inputs.keys())
    if unknown:
        raise ServiceError(400, f"There is no signal {unknown[0]}.")
    if not parsed.names:
        raise ServiceError(400, "The formula needs at least one signal.")
    inputs = {k: v for k, v in inputs.items() if k in parsed.names}
    if reserved := inputs.keys() & (FUNCTIONS.keys() | CONSTANTS.keys()):
        raise ServiceError(400, f"{min(reserved)} cannot be the name of a signal.")

    existing = _computed(s, m.id)
    if any(x.name == name and x.id != signal_id for x in existing):
        raise ServiceError(409, f"There is already a computed signal {name}.")
    ids = set(inputs.values())
    sources = {
        x.id: x
        for x in s.scalars(
            select(Signal)
            .join(ChannelGroup)
            .where(ChannelGroup.measurement_id == m.id, Signal.id.in_(ids))
            .options(joinedload(Signal.group))
        )
    }
    for alias, i in inputs.items():
        if i not in sources:
            raise ServiceError(404, f"The signal for {alias} is not in this recording.")
        if sources[i].kind != "numeric":
            raise ServiceError(400, f"{sources[i].name} has no numbers.")

    if signal_id is None:
        if len(existing) >= MOST:
            raise ServiceError(409, f"A recording can have {MOST} computed signals.")
        group = ChannelGroup(measurement_id=m.id, kind="computed", name=name, source="")
        signal = Signal(source_index=0, name=name)
        group.signals = [signal]
        s.add(group)
    else:
        signal = next((x for x in existing if x.id == signal_id), None)
        if signal is None:
            raise ServiceError(404, "This computed signal does not exist.")
        dependents = _dependents(existing, signal.id)
        if ids & {signal.id, *(x.id for x in dependents)}:
            raise ServiceError(400, "A signal cannot be calculated from itself.")
        changed = [signal, *dependents]
        if any(x.group.state == GroupState.QUEUED for x in changed):
            raise ServiceError(409, "This signal is being calculated. Try again in a moment.")
        for x in changed:
            _forget_result(storage, x)
        group = signal.group
    group.name = signal.name = name
    signal.unit, signal.formula, signal.inputs = unit, formula.strip(), inputs
    signal.discrete = parsed.is_state
    # Only an estimate until it is calculated; zero would mean that there is nothing to do.
    group.sample_count = max(x.group.sample_count for x in sources.values())
    s.flush()
    return signal


def _forget_result(storage: LocalStorage, x: Signal) -> None:
    x.file = x.column = None
    x.group.state, x.group.error = GroupState.PENDING, None
    remove_group_files(storage, x.group.measurement_id, x.group)


def forget_users(s: Session, measurement_id: str, ids: set[str], storage: LocalStorage) -> None:
    """These signals have other values now, so what is calculated from them is calculated again."""
    if not ids:
        return
    all_ = _computed(s, measurement_id)
    users = {x.id: x for i in ids for x in _dependents(all_, i)}
    for x in users.values():
        _forget_result(storage, x)


def remove(s: Session, m: Measurement, signal_id: str, storage: LocalStorage) -> None:
    signal = find(s, m.id, signal_id)
    if users := _dependents(_computed(s, m.id), signal.id):
        raise ServiceError(409, f"{signal.name} is used by {users[0].name}.")
    if signal.group.state == GroupState.QUEUED:
        raise ServiceError(409, "This signal is being calculated. Try again in a moment.")
    group = signal.group
    s.delete(group)
    s.commit()
    remove_group_files(storage, m.id, group)
