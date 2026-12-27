"""Diagnostic messages of a recording: the job that finds them, and its saved result.

There are two files for each choice of identifiers: the bytes of the messages, of which only one is
read at a time, and the list. Its texts have names from the files of the user, so it is another one
when they change. The number in their names counts up when the content changes, so that old results
are not used.
"""

import hashlib
import json
from collections.abc import Iterator, Sequence
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from app.decoders import isotp, uds
from app.decoders.uds_catalog import Names
from app.decoders.uds_csv import COLUMNS
from app.decoders.uds_names import ANSWER, NEGATIVE, STATUS_BITS
from app.decoders.uds_values import Part
from app.domain import buses
from app.domain.models import new_id
from app.processing import diagnostics, doip, dtcs
from app.processing.diagnostics import Exchange, Key, Link
from app.processing.dtcs import Dtc
from app.processing.scan import Report
from app.query import duck
from app.query.frames import read_identifiers
from app.services import names as names_files
from app.services.errors import ServiceError
from app.services.names import Used
from app.storage.local import LocalStorage

NAME = "uds-8"
CHOICES = 10  # of identifiers and files with names, whose results are kept
MOST_LINKS = 100
TEXT = 300  # letters of a summary
BYTES = 64  # of a message in the list. All of them come when it is opened

_MESSAGE = pa.struct([("data", pa.binary()), ("length", pa.int64()), ("problem", pa.string())])
_CONTENT = pa.schema(
    [
        ("request", _MESSAGE),
        ("response", _MESSAGE),
        ("ecu", pa.list_(pa.int64())),  # the numbers of this ECU, see _Ecus
        ("answered_ns", pa.int64()),  # when the response begins
        ("answers", pa.int64()),  # its channel and identifier, see buses.pack
    ]
)


def read_links(text: str) -> tuple[Link, ...]:
    """As in the address: "1-7E0.1-7E8,1-712.", each with the identifier of the requests first. One
    of the two can be missing. An empty text: they are found automatically."""
    if not text:
        return ()
    result = []
    for part in text.split(","):
        try:
            request, response = (read_identifiers(x)[0] if x else None for x in part.split("."))
        except ValueError as e:
            raise ServiceError(400, f"“{part[:40]}” are not two identifiers.") from e
        given = [x for x in (request, response) if x]
        if not given or any(buses.bus_of(x[0]) for x in given):
            raise ServiceError(400, "Enter an identifier of a CAN channel.")
        if request == response or len({x[0] for x in given}) > 1:
            raise ServiceError(400, "Enter two different identifiers of the same channel.")
        result.append(Link(request, response))
    if len(result) > MOST_LINKS:
        raise ServiceError(400, f"Enter at most {MOST_LINKS} pairs of identifiers.")
    return tuple(dict.fromkeys(result))


def _name(links: Sequence[Link]) -> str:
    if not links:
        return NAME
    return f"{NAME}-{hashlib.sha256(repr(sorted(links, key=repr)).encode()).hexdigest()[:16]}"


def _list_name(links: Sequence[Link], files: Used) -> str:
    if not files:
        return f"{_name(links)}.json"
    text = json.dumps(files, sort_keys=True)
    return f"{_name(links)}.{hashlib.sha256(text.encode()).hexdigest()[:16]}.json"


class _Ecus:
    """The numbers of the ECU of a message: that of the requests and of the responses. A file with
    names can have any of them. See buses.ecu_number."""

    def __init__(self, links: Sequence[tuple[Key | None, Key | None]]):
        self._asked: dict[Key, set[Key]] = {}
        self._answering: dict[Key, set[Key]] = {}
        for request, response in links:
            if request and response:
                self._asked.setdefault(response, set()).add(request)
                self._answering.setdefault(request, set()).add(response)

    def of(self, request: Key | None, response: Key | None) -> list[int]:
        keys = {k for k in (request, response) if k}
        if response:
            keys |= self._asked.get(response, set())
        elif request and len(others := self._answering.get(request, set())) == 1:
            keys |= others
        return sorted({buses.ecu_number(channel, i) for channel, i, _ in keys})


def run(measurement_id: str, text: str, files: Used, storage: LocalStorage, report: Report) -> None:
    """`files`: those with names."""
    links = read_links(text)
    name, list_name = _name(links), _list_name(links, files)
    folder = storage.processed_dir(measurement_id)
    if (folder / list_name).exists():
        return
    catalog = names_files.catalog(files, storage)
    found = diagnostics.analyze(storage.frames_path(measurement_id), report, links)
    keys = list(dict.fromkeys(k for pair in found.links for k in pair if k))
    number = {key: i for i, key in enumerate(keys)}
    ecus = _Ecus(found.links)
    rows, contents = [], []
    for i, x in enumerate(found.exchanges):
        if i % 5000 == 0:
            report(None)
        ecu = ecus.of(x.request_key, x.response_key)
        rows.append(_row(x, number, catalog.names(ecu)))
        contents.append(
            {
                "request": _content(x.request),
                "response": _content(x.response),
                "ecu": ecu,
                "answered_ns": x.response and x.response.start_ns,
                "answers": x.response_key and buses.pack(*x.response_key),
            }
        )
    codes, more = dtcs.overview(found.exchanges, report)
    # An ECU can also report hundreds of DTCs that never had a fault.
    codes.sort(key=lambda d: (not d.fault, d.key, d.memory or "", d.number))
    content = pa.Table.from_pylist(contents, _CONTENT)
    result = {
        "status": "ready",
        "ids": [{"channel": ch, "can_id": i, "extended": e} for ch, i, e in keys],
        "links": [[k and number[k] for k in pair] for pair in found.links],
        "until_ns": found.until_ns,
        "encrypted": doip.is_encrypted(storage.frames_path(measurement_id)),
        "rows": rows,
        "status_bits": STATUS_BITS,
        "dtcs": [_dtc(d, number, catalog.names(ecus.of(None, d.key))) for d in codes],
        "more_dtcs": more,
    }
    tmp: Path = storage.tmp / new_id()
    try:
        pq.write_table(content, tmp, row_group_size=1000, compression="zstd")
        report(None)
        storage.publish(tmp, measurement_id, f"{name}.parquet")
        # The list comes last, so that the messages of its rows are always there.
        tmp.write_text(json.dumps(result, separators=(",", ":")))
        storage.publish(tmp, measurement_id, list_name)
    finally:
        tmp.unlink(missing_ok=True)
    _clean_up(folder)


def messages_path(measurement_id: str, storage: LocalStorage) -> Path:
    """The bytes of the messages with the identifiers that were found automatically."""
    return storage.processed_dir(measurement_id) / f"{_name(())}.parquet"


def _clean_up(folder: Path) -> None:
    lists = sorted(folder.glob(f"{NAME}*.json"), key=lambda p: p.stat().st_mtime)
    for old in lists[:-CHOICES]:
        old.unlink(missing_ok=True)
    kept = {p.name.split(".")[0] for p in lists[-CHOICES:]}
    for content in folder.glob(f"{NAME}*.parquet"):
        if content.stem not in kept:
            content.unlink(missing_ok=True)


def _row(x: Exchange, number: dict[Key, int], names: Names) -> dict:
    asked = _decoded(x.request, None, names)
    answered = _decoded(x.response, x.request, names)
    last = x.response or (x.pending[-1] if x.pending else x.request)
    problems = [
        f"{side}: {problem}"
        for side, m, d in (("Request", x.request, asked), ("Response", x.response, answered))
        if m and d and (problem := m.problem or d.problem)
    ]
    return {
        "start_ns": x.start_ns,
        "end_ns": last.end_ns if last else x.start_ns,
        "request_id": number[x.request_key] if x.request_key else None,
        "response_id": number[x.response_key] if x.response_key else None,
        "sid": (sid := _service(x)),
        "service": uds.service_name(sid),
        "asked": asked.text[:TEXT] if asked else "",
        "answered": answered.text[:TEXT] if answered else "",
        **_bytes("asked", x.request),
        **_bytes("answered", x.response),
        "numbers": " ".join((asked or answered).numbers)[:TEXT] if asked or answered else "",
        "state": (state := _state(x)),
        "refused": x.request.refused if x.request and state == "refused" else None,
        # From the end of the request to the beginning of the response
        "after_ns": x.response.start_ns - x.request.end_ns if x.request and x.response else None,
        "pending": len(x.pending),
        "problem": " ".join(problems) or None,
    }


def _dtc(d: Dtc, number: dict[Key, int], names: Names) -> dict:
    return {
        "ecu": number[d.key],
        "memory": d.memory,
        "number": d.number,
        "text": d.text,
        "name": names.dtc(d.number),
        "first_status": d.first_status,
        "changes": d.changes,
        "clears": d.clears,
        "cleared_ns": d.cleared_ns,
        "back_ns": d.back_ns,
        "fault": d.fault,
        "unasked": d.unasked,
        "records": d.records,
        "left_out": d.left_out,
        "history": [
            {"row": e.row, "at_ns": e.at_ns, "kind": e.kind, "status": e.status, "group": e.group}
            for e in d.history
        ],
    }


def _bytes(side: str, m: isotp.Message | None) -> dict:
    """The first bytes, and how many the message has."""
    return {
        f"{side}_data": m.data[:BYTES].hex().upper() if m else None,
        f"{side}_length": m.length if m else None,
    }


def _content(m: isotp.Message | None) -> dict | None:
    return m and {"data": m.data, "length": m.length, "problem": m.problem}


def _decoded(
    m: isotp.Message | None, request: isotp.Message | None, names: Names
) -> uds.Decoded | None:
    if m is None:
        return None
    return uds.decode(m.data, request.data if request else None, m.length == len(m.data), names)


def _service(x: Exchange) -> int:
    data = (x.request or x.response or x.pending[0]).data
    if uds.is_request(data):
        return data[0]
    if data[0] == NEGATIVE:
        return data[1] if len(data) > 1 else NEGATIVE
    return data[0] - ANSWER if uds.is_response(data) else data[0]


def _state(x: Exchange) -> str:
    if x.response:
        if x.response.data[0] == NEGATIVE:
            return "negative"
        return "positive" if x.request else "alone"
    if x.pending:
        return "pending"  # and then nothing
    if x.request and x.request.refused:
        return "refused"
    return "silent" if x.request and uds.wants_silence(x.request.data) else "none"


def load(
    measurement_id: str, links: Sequence[Link], files: Used, storage: LocalStorage
) -> bytes | None:
    """The list as JSON, or None when it must be computed first."""
    try:
        return (storage.processed_dir(measurement_id) / _list_name(links, files)).read_bytes()
    except FileNotFoundError:
        return None


def read_one(
    measurement_id: str,
    links: Sequence[Link],
    files: Used,
    row: int,
    storage: LocalStorage,
) -> dict:
    """Both messages of a row, with the meaning of their bytes."""
    path = storage.processed_dir(measurement_id) / f"{_name(links)}.parquet"
    if not path.exists():
        raise ServiceError(404, "This list is not there any more. Open the recording again.")
    with duck.cursor() as c:
        found = c.execute(
            "SELECT request, response, ecu FROM read_parquet(?, file_row_number = true)"
            " WHERE file_row_number = ?",
            [str(path), row],
        ).fetchone()
    if found is None:
        raise ServiceError(404, "This message does not exist.")
    request, response, ecu = found
    catalog = names_files.catalog(files, storage)
    names, used = catalog.names(ecu), []
    result = {
        "request": _message(request, None, names, used),
        "response": _message(response, request, names, used),
    }
    # Where the names and the values come from, because a wrong variant gives wrong values.
    return result | {"sources": names_files.sources(catalog, files, ecu, used)}


def _message(
    x: dict | None, request: dict | None, names: Names, used: list[tuple[str, int]]
) -> dict | None:
    if x is None:
        return None
    data = x["data"]
    asked = request["data"] if request else None
    decoded = uds.decode(data, asked, x["length"] == len(data), names)
    used += decoded.used
    return {
        "data": data.hex().upper(),
        "length": x["length"],
        "fields": decoded.fields,
        "problem": x["problem"] or decoded.problem,
        "note": decoded.note,
    }


def starting_file(
    measurement_id: str, links: Sequence[Link], files: Used, storage: LocalStorage
) -> list[list[str]]:
    """The lines of a CSV file with all DIDs and DTCs of the recording, and what CSV files say about
    them. The user has only to fill in the names. What another file describes is left out: a CSV
    file goes before it, and cannot say as much."""
    saved = load(measurement_id, links, files, storage)
    path = storage.processed_dir(measurement_id) / f"{_name(links)}.parquet"
    if saved is None or not path.exists():
        raise ServiceError(409, "The diagnostics are not ready yet.")
    result = json.loads(saved)
    catalog = names_files.catalog(files, storage)
    written = catalog.only("csv")
    of_ecu: dict[int, tuple[Names, Names]] = {}
    lengths: dict[tuple[int, int], set[int | None]] = {}
    batches = pq.ParquetFile(path).iter_batches(1000)
    for row, x in zip(result["rows"], (x for b in batches for x in b.to_pylist()), strict=True):
        if row["response_id"] is None:
            continue
        ecu = _number(result["ids"][row["response_id"]])
        of_ecu.setdefault(ecu, (catalog.names(x["ecu"]), written.names(x["ecu"])))
        for did, length in _identifiers(x["request"], x["response"]):
            lengths.setdefault((ecu, did), set()).add(length)
    lines = [list(COLUMNS)]
    for (ecu, did), found in sorted(lengths.items()):
        start = ["DID", f"0x{did:04X}", _ecu_cell(ecu)]
        known, mine = of_ecu[ecu]
        if did in mine.dids:
            lines += [start + _cells(p) for p in mine.dids[did].parts]
        elif did not in known.dids:
            sizes = found - {None}
            length = sizes.pop() if len(sizes) == 1 else None
            lines.append([*start, uds.identifier_name(did), str(length or ""), "", "", "", ""])
    codes = {(_number(result["ids"][d["ecu"]]), d["number"]): d for d in result["dtcs"]}
    for (ecu, number), d in sorted(codes.items()):
        known, mine = of_ecu.get(ecu, (Names(), Names()))
        if known.dtc(number) and not mine.dtc(number):
            continue
        lines.append(["DTC", d["text"], _ecu_cell(ecu), d["name"], "", "", "", "", ""])
    return lines


def _number(x: dict) -> int:
    return buses.ecu_number(x["channel"], x["can_id"])


def _ecu_cell(ecu: int) -> str:
    return f"0x{buses.plain_number(ecu):{'04X' if ecu & buses.LOGICAL else 'X'}}"


def _cells(p: Part) -> list[str]:
    length = str(p.length or "")
    if not p.number:
        return [p.name, length, "", "", "", ""]
    signed = "yes" if p.signed else "no"
    return [p.name, length, f"{p.factor:f}", f"{p.offset:f}", p.unit, signed]


def _identifiers(request: dict | None, response: dict) -> Iterator[tuple[int, int | None]]:
    """The DIDs that the ECU knows, each with the length of its data if nothing else is there."""
    asked = request["data"] if request else b""
    data = response["data"]
    whole = response["length"] == len(data) and not response["problem"]
    if data[0] == 0x22 + ANSWER and (dids := uds.requested(asked) or [None]):
        for did in dids:
            if did is None and len(data) >= 3:
                yield int.from_bytes(data[1:3]), None
            elif did is not None:
                yield did, len(data) - 3 if len(dids) == 1 and whole else None
    elif data[0] == 0x2E + ANSWER and len(asked) >= 3:
        yield int.from_bytes(asked[1:3]), len(asked) - 3
    elif data[0] == 0x2F + ANSWER and len(data) >= 3:
        yield int.from_bytes(data[1:3]), None
    elif data[0] == 0x19 + ANSWER and data[1:2] == b"\x04" and len(data) >= 10 and data[7]:
        one = data[7] == 1 and len(asked) >= 6 and asked[5] != 0xFF and whole
        yield int.from_bytes(data[8:10]), len(data) - 10 if one else None
