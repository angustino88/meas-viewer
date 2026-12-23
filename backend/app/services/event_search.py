"""Finds the time ranges in which conditions on signals of a recording are true."""

import numpy as np
from sqlalchemy.orm import Session

from app.domain.models import Signal
from app.query import events
from app.services import conversion
from app.services.errors import ServiceError
from app.storage.local import LocalStorage

Condition = tuple[Signal, events.Operator, float]


def search(
    s: Session,
    measurement_id: str,
    storage: LocalStorage,
    conditions: list[Condition],
    match_all: bool,
    least_ns: int,
) -> tuple[np.ndarray, np.ndarray] | None:
    """Starts and ends, or None while signals are still read from the file."""
    signals = {x.id: x for x, _, _ in conditions}
    conversion.request(s, list(signals.values()))
    states = [conversion.state_of(x) for x in signals.values()]
    for x, state in zip(signals.values(), states, strict=True):
        if state == "failed":
            raise ServiceError(409, f"{x.name} could not be read: {x.group.error}")
        if state == "empty":
            raise ServiceError(409, f"{x.name} has no samples in this recording.")
        if state == "unsupported" or x.kind == "text":
            raise ServiceError(409, f"{x.name} has no numbers, so it cannot be searched.")
    if "pending" in states:
        return None

    folder = storage.processed_dir(measurement_id)
    found = [events.Condition(folder / x.file, x.column, op, value) for x, op, value in conditions]
    try:
        return events.search(found, match_all, least_ns)
    except events.TooManyChanges:
        raise ServiceError(
            400, "A condition changes too often in this recording. Choose another limit."
        ) from None
