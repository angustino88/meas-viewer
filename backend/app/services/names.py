"""Files with names and units for the diagnostics: storing them, and using them for recordings."""

import hashlib
import logging
from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.decoders.uds_catalog import Catalog, Description, InvalidDescription, read_csv
from app.domain.models import FrameIdSummary, Measurement, NamesAttachment, NamesFile, utcnow
from app.services.errors import ServiceError
from app.storage.local import LocalStorage

log = logging.getLogger(__name__)

MOST_USED = 20  # files for one recording


def save(
    s: Session, workspace_id: str, filename: str, content: bytes, storage: LocalStorage
) -> NamesFile:
    checksum = hashlib.sha256(content).hexdigest()
    existing = s.scalar(
        select(NamesFile).where(
            NamesFile.checksum == checksum, NamesFile.workspace_id == workspace_id
        )
    )
    if existing:
        return existing
    try:
        found = read_csv(content)
    except InvalidDescription as e:
        raise ServiceError(400, str(e)) from e
    row = NamesFile(
        workspace_id=workspace_id,
        filename=filename,
        checksum=checksum,
        dids=len({did for _, did in found.dids}),
        dtcs=len({n for _, n in found.dtcs}) + len({n for _, n in found.families}),
        ecus=found.ecus,
    )
    s.add(row)
    s.flush()
    storage.names_path(row.id).write_bytes(content)
    return row


def used(s: Session, measurement_id: str) -> list[NamesAttachment]:
    """Those of a recording. The last one wins, when they say different things."""
    return list(
        s.scalars(
            select(NamesAttachment)
            .where(NamesAttachment.measurement_id == measurement_id)
            .order_by(NamesAttachment.created_at, NamesAttachment.file_id)
        )
    )


def numbers(s: Session, measurement_id: str) -> list[str]:
    return [a.file_id for a in used(s, measurement_id)]


def attach(s: Session, m: Measurement, file: NamesFile) -> None:
    now = used(s, m.id)
    if any(a.file_id == file.id for a in now):
        return
    # Somebody has changed the file and uploads it again. The old one would keep what is removed.
    for a in now:
        if a.file.filename == file.filename:
            a.file.used_in = None
            s.delete(a)
    if len(now) >= MOST_USED:
        raise ServiceError(409, f"A recording can use {MOST_USED} files with names.")
    s.add(NamesAttachment(measurement_id=m.id, file_id=file.id))
    file.used_in = m.filename
    m.auto_names = False
    s.flush()


def detach(s: Session, m: Measurement, file_id: str) -> None:
    a = s.get(NamesAttachment, (m.id, file_id))
    if a is None:
        raise ServiceError(404, "This recording does not use this file.")
    a.file.used_in = None  # so no other recording gets it by itself either
    m.auto_names = False
    s.delete(a)
    s.flush()


def attach_known(s: Session, m: Measurement) -> None:
    """Use the files that an earlier recording of the workspace has used, if they fit.

    As with DBC files, nothing happens when the user has already chosen, and when nothing fits, it
    is tried again at the next opening.
    """
    if not m.auto_names or not m.frame_count:
        return
    files = s.scalars(
        select(NamesFile)
        .where(NamesFile.workspace_id == m.workspace_id, NamesFile.used_in.is_not(None))
        .order_by(NamesFile.created_at)
    ).all()
    if not files:
        return
    ids = set(s.scalars(select(FrameIdSummary.can_id).where(FrameIdSummary.measurement_id == m.id)))
    fitting = [f for f in files if not f.ecus or ids.intersection(f.ecus)][-MOST_USED:]
    if not fitting:
        return
    # Two requests can come here at the same time. Only one of them may go on.
    claimed = s.execute(
        update(Measurement)
        .where(Measurement.id == m.id, Measurement.auto_names)
        .values(auto_names=False)
    )
    if claimed.rowcount:
        for f in fitting:
            s.add(
                NamesAttachment(
                    measurement_id=m.id, file_id=f.id, same_as=f.used_in, created_at=utcnow()
                )
            )
        s.flush()


def take_along(s: Session, m: Measurement, storage: LocalStorage) -> None:
    """The recording was moved to another workspace. Its files are copied there."""
    assert m.workspace_id
    for a in used(s, m.id):
        content = storage.names_path(a.file_id).read_bytes()
        copy = save(s, m.workspace_id, a.file.filename, content, storage)
        copy.used_in = m.filename
        s.add(
            NamesAttachment(
                measurement_id=m.id, file_id=copy.id, same_as=a.same_as, created_at=a.created_at
            )
        )
        s.delete(a)
    s.flush()


def catalog(file_ids: Sequence[str], storage: LocalStorage) -> Catalog:
    return Catalog([_read(storage.names_path(x)) for x in file_ids])


@lru_cache(maxsize=8)
def _read(path: Path) -> Description:
    """The content of a file never changes: a new version is a new file."""
    return read_csv(path.read_bytes())
