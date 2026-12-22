from typing import Annotated

from fastapi import Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.db import get_session
from app.domain.models import Measurement, Status
from app.storage.local import LocalStorage, get_storage

Db = Annotated[Session, Depends(get_session)]
Storage = Annotated[LocalStorage, Depends(get_storage)]


def find_measurement(s: Session, measurement_id: str) -> Measurement:
    m = s.get(Measurement, measurement_id)
    if m is None or m.status == Status.DELETING:
        raise HTTPException(404, "This measurement does not exist or was deleted.")
    return m


def ready_measurement(s: Session, measurement_id: str) -> Measurement:
    m = find_measurement(s, measurement_id)
    if m.status != Status.READY:
        raise HTTPException(409, "This measurement is not ready yet.")
    return m
