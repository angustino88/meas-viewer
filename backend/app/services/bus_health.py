"""Bus health of a recording: the job that computes it, and its saved result.

There are two files, because counters, checksums and invalid values depend on the attached
DBC files and the names that the user has given, and the rest does not. The numbers in their
names count up when the content changes, so that old results are not used.
"""

import hashlib
import json
import re
from dataclasses import replace
from pathlib import Path

import pyarrow.parquet as pq
from sqlalchemy.orm import Session

from app.core.db import session_scope
from app.decoders import containers
from app.domain import buses
from app.domain.models import CheckNames, Measurement, new_id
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
CHECKS = "checks-10"
TRIED_EACH = 500  # frames of each message, when a formula is tried with many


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


Place = tuple[tuple[int, int, bool], str | None]  # the message, and the PDU inside of it


def try_formula(
    s: Session, measurement_id: str, storage: LocalStorage, place: Place, text: str, use: Use
) -> dict:
    """What a formula gives for the frames of one message, or for one PDU of a container, before
    it is saved. The message is one of the containers then."""
    decoder, names = TraceDecoder(s, measurement_id, storage), names_for(s, measurement_id)
    try:
        trial = _trial(decoder, names, place, text, use)
    except FormulaError as e:
        raise ServiceError(400, str(e)) from e
    checks.try_formulas(storage.frames_path(measurement_id), [trial])
    return trial.result()


def try_everywhere(
    s: Session,
    measurement_id: str,
    storage: LocalStorage,
    places: list[tuple[Place, str]],
    text: str,
    use: Use,
) -> list[dict]:
    """Whether the formula fits each of these places and signals."""
    try:
        FrameFormula(text)
    except FormulaError as e:
        raise ServiceError(400, str(e)) from e
    decoder, names = TraceDecoder(s, measurement_id, storage), names_for(s, measurement_id)
    trials: list[checks.Trial | dict] = []
    for place, signal in places:
        try:
            trials.append(_trial(decoder, names, place, text, replace(use, signal=signal)))
        except (FormulaError, ServiceError) as e:  # only this one cannot be calculated
            nothing = {"needs": [], "frames": 0, "right": 0, "fits": False}
            trials.append({**nothing, "problem": str(e)})
    path = storage.frames_path(measurement_id)
    checks.try_formulas(path, [x for x in trials if isinstance(x, checks.Trial)], TRIED_EACH)
    return [x if isinstance(x, dict) else x.summary() for x in trials]


def _trial(
    decoder: TraceDecoder, names: checks.Names, place: Place, text: str, use: Use
) -> checks.Trial:
    key, pdu = place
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
    own = checks.OwnChecksum(message, found, key[1] if pdu is None else None, text, use, names)
    return checks.Trial(choose, own, message)


def names_for(s: Session, measurement_id: str) -> checks.Names:
    """Those of its workspace, so that everyone sees the same findings in a recording."""
    return names_of(s, s.get_one(Measurement, measurement_id).workspace_id)


def _checks_name(decoder: TraceDecoder, names: checks.Names) -> str:
    """For exactly what this decoder has read. Another file can be attached at any moment, and a
    result without it must not get the name of the one with it."""
    chosen = [(a.can_channel, a.database_id, a.j1939, a.cluster) for a in decoder.attachments]
    # Without the bus of a DBC file, which has only one
    text = repr([x if x[-1] else x[:-1] for x in chosen])
    if names != checks.Names():
        text += repr(names)
    return f"{CHECKS}-{hashlib.sha256(text.encode()).hexdigest()[:16]}.json"


def run(measurement_id: str, storage: LocalStorage, report: Report) -> None:
    with session_scope() as s:
        decoder = TraceDecoder(s, measurement_id, storage)
        names = names_for(s, measurement_id)
    checks_name = _checks_name(decoder, names)
    folder, frames = storage.processed_dir(measurement_id), storage.frames_path(measurement_id)

    if not (folder / BUS).exists():
        states = pq.read_table(storage.states_path(measurement_id))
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
    decoder = TraceDecoder(s, measurement_id, storage)
    checks_name = _checks_name(decoder, names_for(s, measurement_id))
    try:
        result = json.loads((folder / BUS).read_text())
        found = json.loads((folder / checks_name).read_text())
    except FileNotFoundError:
        return None
    by_message = {(m["channel"], m["can_id"], m["extended"]): m for m in found["messages"]}
    result["pdus"] = found["pdus"]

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
