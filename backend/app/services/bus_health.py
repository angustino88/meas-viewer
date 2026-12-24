"""Bus health of a recording: the job that computes it, and its saved result.

There are two files, because counters, checksums and invalid values depend on the attached
DBC files and the names that the user has given, and the rest does not. The numbers in their
names count up when the content changes, so that old results are not used.
"""

import hashlib
import json
import re
from pathlib import Path

import pyarrow.parquet as pq
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import session_scope
from app.decoders import containers
from app.domain import buses
from app.domain.models import CheckNames, DatabaseAttachment, Measurement, new_id
from app.processing import bus, checks
from app.processing.algorithms import KNOWN, Use, read_value
from app.processing.formula import FormulaError
from app.processing.frame_formula import FrameFormula
from app.processing.scan import Report
from app.query import expected
from app.query.frames import TraceDecoder
from app.services.errors import ServiceError
from app.storage.local import LocalStorage

BUS = "bus-7.json"
CHECKS = "checks-9"


def names_of(s: Session, workspace_id: str | None) -> checks.Names:
    row = s.get(CheckNames, workspace_id or "")
    if not row:
        return checks.Names()
    return checks.Names(
        tuple(row.counters),
        tuple(row.checksums),
        tuple((x["name"], x["formula"]) for x in row.algorithms),
        tuple(Use(**{**x, "values": tuple(x["values"].items())}) for x in row.uses),
    )


def save_names(s: Session, workspace_id: str, names: checks.Names) -> checks.Names:
    counters, checksums = (
        list(dict.fromkeys(x.strip() for x in y if x.strip()))
        for y in (names.counters, names.checksums)
    )
    algorithms = _algorithms(names.algorithms)
    known = {x["name"] for x in algorithms} | {k.name for k in KNOWN}
    uses = [_use(x, known) for x in names.uses]
    in_uses = [y for x in uses for y in (x["message"], x["signal"]) if re.search(r"[*?]", y)]
    for name in [*counters, *checksums, *in_uses]:
        # Less fits nearly every signal, and all of them would be reported as wrong.
        if len(name.replace("*", "").replace("?", "").strip()) < 2:
            raise ServiceError(400, f"“{name}” is too short. Enter at least 2 letters.")
    row = CheckNames(
        workspace=workspace_id,
        counters=counters,
        checksums=checksums,
        algorithms=algorithms,
        uses=uses,
    )
    s.merge(row)
    s.commit()
    return names_of(s, workspace_id)


def _algorithms(given: tuple[tuple[str, str], ...]) -> list[dict]:
    result = []
    taken = {k.name.casefold(): "belongs to a standard" for k in KNOWN}
    for name, text in given:
        name = " ".join(name.split())
        if not name:
            raise ServiceError(400, "Enter a name for the algorithm.")
        if name.casefold() in taken:
            raise ServiceError(400, f"The name “{name}” {taken[name.casefold()]}.")
        taken[name.casefold()] = "is used twice"
        try:
            result.append({"name": name, "formula": FrameFormula(text).text})
        except FormulaError as e:
            raise ServiceError(400, f"{name}: {e}") from e
    return result


def _use(x: Use, known: set[str]) -> dict:
    if not x.signal.strip():
        raise ServiceError(400, "Enter the signal of the checksum.")
    algorithm = " ".join(x.algorithm.split())
    if algorithm not in known:
        raise ServiceError(400, f"There is no algorithm “{algorithm}”.")
    if x.first is not None and x.last is not None and x.first > x.last:
        raise ServiceError(400, "The first protected byte must be before the last one.")
    values = {name: text.strip() for name, text in x.values if text.strip()}
    for name, text in values.items():
        try:
            read_value(text)
        except FormulaError as e:
            raise ServiceError(400, f"{name}: {e}") from e
    place = {"message": x.message.strip(), "signal": x.signal.strip()}
    return {**place, "algorithm": algorithm, "values": values, "first": x.first, "last": x.last}


def try_formula(
    s: Session,
    measurement_id: str,
    storage: LocalStorage,
    key: tuple[int, int, bool],
    text: str,
    use: Use,
    pdu: str | None = None,
) -> dict:
    """What a formula gives for the frames of one message, or for one PDU of a container, before
    it is saved. `key` is one of the containers then."""
    decoder = TraceDecoder(s, measurement_id, storage)
    match = decoder.find(*key)
    message = match and match.message
    choose = checks.frames_of(key)
    if pdu is not None:
        inside = containers.pdus_of(message) if message else []
        message = next((p.message for p in inside if p.name == pdu), None)
        choose = checks.pdus_of(key[0], pdu, decoder.find)
    found = message and checks.signals_of(message).get(use.signal)
    if not found:
        raise ServiceError(404, "The attached files have no such signal.")
    try:
        names = names_for(s, measurement_id)
        can_id = key[1] if pdu is None else None
        own = checks.OwnChecksum(message, found, can_id, text, use, names)
        return checks.try_formula(storage.frames_path(measurement_id), choose, own, message)
    except FormulaError as e:
        raise ServiceError(400, str(e)) from e


def names_for(s: Session, measurement_id: str) -> checks.Names:
    """Those of its workspace, so that everyone sees the same findings in a recording."""
    return names_of(s, s.get_one(Measurement, measurement_id).workspace_id)


def _checks_name(s: Session, measurement_id: str) -> str:
    rows = s.execute(
        select(
            DatabaseAttachment.can_channel,
            DatabaseAttachment.database_id,
            DatabaseAttachment.j1939,
            DatabaseAttachment.cluster,
        )
        .where(DatabaseAttachment.measurement_id == measurement_id)
        .order_by(DatabaseAttachment.created_at, DatabaseAttachment.id)
    )
    # Without the bus of a DBC file, which has only one
    chosen = [tuple(r) if r.cluster else tuple(r)[:-1] for r in rows]
    text, names = repr(chosen), names_for(s, measurement_id)
    if names != checks.Names():
        text += repr(names)
    return f"{CHECKS}-{hashlib.sha256(text.encode()).hexdigest()[:16]}.json"


def run(measurement_id: str, storage: LocalStorage, report: Report) -> None:
    with session_scope() as s:
        decoder = TraceDecoder(s, measurement_id, storage)
        checks_name = _checks_name(s, measurement_id)
        names = names_for(s, measurement_id)
    folder, frames = storage.processed_dir(measurement_id), storage.frames_path(measurement_id)

    if not (folder / BUS).exists():
        path = storage.states_path(measurement_id)
        states = pq.read_table(path) if path.exists() else None
        _save(bus.analyze(frames, report, states), measurement_id, BUS, storage, report)
    if not (folder / checks_name).exists():
        messages = json.loads((folder / BUS).read_text())["messages"]
        cycles = {(m["channel"], m["can_id"], m["extended"]): m["cycle_ns"] for m in messages}
        result = checks.analyze(frames, cycles, decoder.find, report, names)
        _save(result._asdict(), measurement_id, checks_name, storage, report)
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
    by_message = {(m["channel"], m["can_id"], m["extended"]): m for m in found["messages"]}
    result["pdus"] = found["pdus"]
    decoder = TraceDecoder(s, measurement_id, storage)

    def name(*key) -> str | None:
        match = decoder.find(*key)
        if not match or match.source_address is None:
            return decoder.name(*key)
        return f"{match.message.name} (SA 0x{match.source_address:02X})"

    for c in result["channels"]:
        for burst in c["errors"]["list"]:
            for x in burst["ids"]:
                x["name"] = name(c["channel"], x["can_id"], x["extended"])
        ids = [
            (m["can_id"], m["extended"]) for m in result["messages"] if m["channel"] == c["channel"]
        ]
        c["never_sent"] = expected.never_sent(decoder.matchers(c["channel"]), ids)
    for m in result["messages"]:
        key = m["channel"], m["can_id"], m["extended"]
        m.update(by_message[key])
        m["name"] = name(*key)
        match = decoder.find(*key)
        m["expected"] = match and expected.of(match, buses.bus_of(m["channel"]))
    return result
