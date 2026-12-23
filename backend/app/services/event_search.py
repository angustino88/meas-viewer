"""Finds the time ranges in which conditions on signals of a recording are true."""

import numpy as np
from sqlalchemy.orm import Session

from app.domain.models import Signal
from app.query import events
from app.services import conversion
from app.services.errors import ServiceError
from app.storage.local import LocalStorage

Condition = tuple[Signal, events.Operator, float]
Found = tuple[np.ndarray, np.ndarray, np.ndarray]


def problem_of(x: Signal) -> str | None:
    """Why the numbers of a signal can never be read."""
    state = conversion.state_of(x)
    if state == "failed":
        return f"{x.name} could not be read: {x.group.error}"
    if state == "empty":
        return f"{x.name} has no samples in this recording."
    if state == "unsupported" or x.kind == "text":
        return f"{x.name} has no numbers, so it cannot be searched."
    return None


def search(
    s: Session,
    measurement_id: str,
    storage: LocalStorage,
    conditions: list[Condition],
    match_all: bool,
    least_ns: int,
) -> Found | None:
    """Start and end of every event, and the first time at which it is over.

    None while signals are still read from the file.
    """
    signals = list({x.id: x for x, _, _ in conditions}.values())
    conversion.request(s, signals)
    for x in signals:
        if problem := problem_of(x):
            raise ServiceError(409, problem)
    if any(conversion.state_of(x) == "pending" for x in signals):
        return None

    folder = storage.processed_dir(measurement_id)
    found = [events.Condition(folder / x.file, x.column, op, value) for x, op, value in conditions]
    try:
        return events.spans(found, match_all, least_ns)
    except events.TooManyChanges:
        raise ServiceError(
            400, "A condition changes too often in this recording. Choose another limit."
        ) from None
