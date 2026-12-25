"""Files with names and units for the diagnostics: storing them, and using them for recordings."""

import hashlib
import json
import logging
from collections.abc import Callable, Sequence
from functools import lru_cache
from pathlib import Path

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.decoders.uds_catalog import (
    Catalog,
    Description,
    InvalidDescription,
    Layer,
    from_json,
    to_json,
)
from app.decoders.uds_cdd import read_cdd
from app.decoders.uds_csv import read_csv
from app.decoders.uds_odx import read_odx
from app.domain import buses
from app.domain.models import (
    FrameIdSummary,
    Measurement,
    NamesAttachment,
    NamesFile,
    new_id,
    utcnow,
)
from app.processing import doip
from app.services.errors import ServiceError
from app.storage.local import LocalStorage

log = logging.getLogger(__name__)

MOST_USED = 20  # files for one recording
READER = 3  # counts up when more is read from the same file, so that the files are read again

READERS = {".pdx": read_odx, ".odx": read_odx, ".odx-d": read_odx, ".cdd": read_cdd}

Used = Sequence[Sequence]  # [number of the file, choices] of each, as JSON can keep it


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
        found = _reader(filename)(content)
    except InvalidDescription as e:
        raise ServiceError(400, str(e)) from e
    row = NamesFile(
        workspace_id=workspace_id,
        filename=filename,
        checksum=checksum,
        dids=_count(found, "dids"),
        dtcs=_count(found, "dtcs", "families"),
        ecus=found.ecus,
        format=found.format,
        layers=[] if found.format == "csv" else [_layer(x) for x in found.layers],
        unread=found.unread,
    )
    s.add(row)
    s.flush()
    storage.names_path(row.id).write_bytes(content)
    if found.format != "csv":
        _keep(found, storage.converted_names_path(row.id))
    return row


def _reader(filename: str) -> Callable[[bytes], Description]:
    return next((x for end, x in READERS.items() if filename.lower().endswith(end)), read_csv)


def _count(found: Description, *kinds: str) -> int:
    return sum(len({n for x in found.layers for n in getattr(x.names, kind)}) for kind in kinds)


def _layer(x: Layer) -> dict:
    return {
        "name": x.name,
        "title": x.title,
        "ids": list(x.ids),
        "base": x.base,
        "dids": len(x.names.dids),
        "dtcs": len(x.names.dtcs) + len(x.names.families),
    }


def _keep(found: Description, path: Path) -> None:
    # Two processes can do this at the same time.
    tmp = path.with_name(f"{path.name}.{new_id()}")
    tmp.write_text(f"{READER}\n{to_json(found)}")
    tmp.replace(path)


def used(s: Session, measurement_id: str) -> list[NamesAttachment]:
    """Those of a recording. The last one wins, when they say different things."""
    return list(
        s.scalars(
            select(NamesAttachment)
            .where(NamesAttachment.measurement_id == measurement_id)
            .order_by(NamesAttachment.created_at, NamesAttachment.file_id)
        )
    )


def numbers(s: Session, measurement_id: str) -> list[list]:
    return [[a.file_id, a.choices] for a in used(s, measurement_id)]


def attach(s: Session, m: Measurement, file: NamesFile) -> None:
    now = used(s, m.id)
    if any(a.file_id == file.id for a in now):
        return
    choices = dict(file.choices)
    # Somebody has changed the file and uploads it again. The old one would keep what is removed.
    for a in now:
        if a.file.filename == file.filename:
            a.file.used_in = None
            choices = a.choices | choices
            s.delete(a)
    if len(now) >= MOST_USED:
        raise ServiceError(409, f"A recording can use {MOST_USED} files with names.")
    known = {x["name"] for x in file.layers} | {""}
    choices = {ecu: name for ecu, name in choices.items() if name in known}
    s.add(NamesAttachment(measurement_id=m.id, file_id=file.id, choices=choices))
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


def choose(s: Session, m: Measurement, file_id: str, ecu: int, layer: str | None) -> None:
    """Which ECU or variant of the file is this ECU of the recording?"""
    a = s.get(NamesAttachment, (m.id, file_id))
    if a is None:
        raise ServiceError(404, "This recording does not use this file.")
    if layer and not any(x["name"] == layer for x in a.file.layers):
        raise ServiceError(400, "This file does not have this variant.")
    choices = {k: v for k, v in a.choices.items() if k != str(ecu)}
    if layer is not None:
        choices[str(ecu)] = layer
    a.choices = a.file.choices = choices  # later recordings begin with the same
    s.flush()


def _numbers(s: Session, m: Measurement, storage: LocalStorage) -> set[int]:
    """Of all ECUs that can be in the recording, see buses.ecu_number."""
    rows = s.execute(
        select(FrameIdSummary.can_channel, FrameIdSummary.can_id).where(
            FrameIdSummary.measurement_id == m.id
        )
    ).all()
    found = {can_id for channel, can_id in rows if buses.bus_of(channel) == buses.CAN}
    if any(buses.bus_of(ch) == buses.ETHERNET and i >> 16 == buses.TCP for ch, i in rows):
        found |= doip.addresses(storage.frames_path(m.id))
    return found


def _fits(file: NamesFile, ids: set[int]) -> bool:
    if file.format == "csv" and not file.ecus:
        return True
    if file.format == "csv":
        ids = {buses.plain_number(i) for i in ids}
    return bool(ids & {*file.ecus, *(int(x) for x, layer in file.choices.items() if layer)})


def attach_known(s: Session, m: Measurement, storage: LocalStorage) -> bool:
    """Use the files that an earlier recording of the workspace has used, if they fit.

    As with DBC files, nothing happens when the user has already chosen, and when nothing fits, it
    is tried again at the next opening. Returns whether there are new ones.
    """
    if not m.auto_names or not m.frame_count:
        return False
    files = s.scalars(
        select(NamesFile)
        .where(NamesFile.workspace_id == m.workspace_id, NamesFile.used_in.is_not(None))
        .order_by(NamesFile.created_at)
    ).all()
    if not files:
        return False
    ids = _numbers(s, m, storage)
    fitting = [f for f in files if _fits(f, ids)][-MOST_USED:]
    if not fitting:
        return False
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
                    measurement_id=m.id,
                    file_id=f.id,
                    same_as=f.used_in,
                    created_at=utcnow(),
                    choices=f.choices,
                )
            )
        s.flush()
    return bool(claimed.rowcount)


def take_along(s: Session, m: Measurement, storage: LocalStorage) -> None:
    """The recording was moved to another workspace. Its files are copied there."""
    assert m.workspace_id
    for a in used(s, m.id):
        content = storage.names_path(a.file_id).read_bytes()
        copy = save(s, m.workspace_id, a.file.filename, content, storage)
        copy.used_in, copy.choices = m.filename, a.choices
        s.add(
            NamesAttachment(
                measurement_id=m.id,
                file_id=copy.id,
                same_as=a.same_as,
                created_at=a.created_at,
                choices=a.choices,
            )
        )
        s.delete(a)
    s.flush()


def catalog(files: Used, storage: LocalStorage) -> Catalog:
    return Catalog([(_read(file_id, storage), choices) for file_id, choices in files])


def sources(
    catalog: Catalog, files: Used, ecu: Sequence[int], used: Sequence[tuple[str, int]]
) -> list[dict]:
    """The files from which these names are, and which ECU or variant in them."""
    found = {}
    for kind, number in used:
        if (source := catalog.source(ecu, kind, number)) is None:
            continue
        for (file, _), (file_id, _) in zip(catalog.files, files, strict=True):
            if file is source[0]:
                found[file_id] = source[1].title
    return [{"file": k, "layer": v} for k, v in found.items()]


def _read(file_id: str, storage: LocalStorage) -> Description:
    return _read_path(storage.names_path(file_id), storage.converted_names_path(file_id))


@lru_cache(maxsize=8)
def _read_path(path: Path, converted: Path) -> Description:
    """The content of a file never changes: a new version is a new file."""
    if not converted.exists():  # only the CSV files have none
        return read_csv(path.read_bytes())
    version, _, text = converted.read_text().partition("\n")
    if version == str(READER):
        return from_json(text)
    read = read_cdd if json.loads(text).get("format") == "cdd" else read_odx
    found = read(path.read_bytes())
    _keep(found, converted)
    return found
