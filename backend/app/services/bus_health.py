"""Bus health of a CAN log: the job that computes it, and its saved result.

There are two files, because counters, checksums and invalid values depend on the attached
DBC files and the rest does not. The numbers in their names count up when the content
changes, so that old results are not used.
"""

import hashlib
import json
from pathlib import Path

import pyarrow.parquet as pq
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import session_scope
from app.domain.models import DatabaseAttachment, new_id
from app.processing import bus, checks
from app.processing.scan import Report
from app.query.frames import TraceDecoder
from app.storage.local import LocalStorage

BUS = "bus-5.json"
CHECKS = "checks-3"


def _checks_name(s: Session, measurement_id: str) -> str:
    rows = s.execute(
        select(
            DatabaseAttachment.can_channel, DatabaseAttachment.database_id, DatabaseAttachment.j1939
        )
        .where(DatabaseAttachment.measurement_id == measurement_id)
        .order_by(DatabaseAttachment.created_at, DatabaseAttachment.id)
    )
    text = repr([tuple(r) for r in rows])
    return f"{CHECKS}-{hashlib.sha256(text.encode()).hexdigest()[:16]}.json"


def run(measurement_id: str, storage: LocalStorage, report: Report) -> None:
    with session_scope() as s:
        decoder = TraceDecoder(s, measurement_id, storage)
        checks_name = _checks_name(s, measurement_id)
    folder, frames = storage.processed_dir(measurement_id), storage.frames_path(measurement_id)

    if not (folder / BUS).exists():
        path = storage.states_path(measurement_id)
        states = pq.read_table(path) if path.exists() else None
        _save(bus.analyze(frames, report, states), measurement_id, BUS, storage, report)
    if not (folder / checks_name).exists():
        messages = json.loads((folder / BUS).read_text())["messages"]
        cycles = {(m["channel"], m["can_id"], m["extended"]): m["cycle_ns"] for m in messages}
        result = checks.analyze(frames, cycles, decoder.find, report)
        _save(result, measurement_id, checks_name, storage, report)
        for old in folder.glob("checks-*.json"):
            if old.name != checks_name:
                old.unlink(missing_ok=True)


def _save(result, measurement_id: str, name: str, storage: LocalStorage, report: Report) -> None:
    tmp: Path = storage.tmp / f"{new_id()}.json"
    try:
        tmp.write_text(json.dumps(result, separators=(",", ":")))
        report(None)
        storage.publish(tmp, measurement_id, name)
    finally:
        tmp.unlink(missing_ok=True)


def load(s: Session, measurement_id: str, storage: LocalStorage) -> dict | None:
    """The whole result with the message names, or None when it must be computed first."""
    folder = storage.processed_dir(measurement_id)
    try:
        result = json.loads((folder / BUS).read_text())
        found = json.loads((folder / _checks_name(s, measurement_id)).read_text())
    except FileNotFoundError:
        return None
    by_message = {(m["channel"], m["can_id"], m["extended"]): m for m in found}
    decoder = TraceDecoder(s, measurement_id, storage)

    def name(*key) -> str | None:
        match = decoder.find(*key)
        if not match or match.source_address is None:
            return match and match.message.name
        return f"{match.message.name} (SA 0x{match.source_address:02X})"

    for c in result["channels"]:
        for burst in c["errors"]["list"]:
            for x in burst["ids"]:
                x["name"] = name(c["channel"], x["can_id"], x["extended"])
    for m in result["messages"]:
        key = m["channel"], m["can_id"], m["extended"]
        m.update(by_message[key])
        m["name"] = name(*key)
    return result
