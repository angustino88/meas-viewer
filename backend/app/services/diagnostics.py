"""Diagnostic messages of a recording: the job that finds them, and its saved result.

There are two files for each choice of identifiers: the list, and the bytes of its messages, of
which only one is read at a time. The number in their names counts up when the content changes, so
that old results are not used.
"""

import hashlib
import json
from collections.abc import Sequence
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from app.decoders import isotp, uds
from app.decoders.uds_names import ANSWER, NEGATIVE, STATUS_BITS
from app.domain import buses
from app.domain.models import new_id
from app.processing import diagnostics, dtcs
from app.processing.diagnostics import Exchange, Key, Link
from app.processing.dtcs import Dtc
from app.processing.scan import Report
from app.query import duck
from app.query.frames import read_identifiers
from app.services.errors import ServiceError
from app.storage.local import LocalStorage

NAME = "uds-2"
CHOICES = 10  # of identifiers, whose results are kept
MOST_LINKS = 100
TEXT = 300  # letters of a summary

_MESSAGE = pa.struct([("data", pa.binary()), ("length", pa.int64()), ("problem", pa.string())])
_CONTENT = pa.schema([("request", _MESSAGE), ("response", _MESSAGE)])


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


def run(measurement_id: str, text: str, storage: LocalStorage, report: Report) -> None:
    links = read_links(text)
    name = _name(links)
    folder = storage.processed_dir(measurement_id)
    if (folder / f"{name}.json").exists():
        return
    found = diagnostics.analyze(storage.frames_path(measurement_id), report, links)
    keys = list(dict.fromkeys(k for pair in found.links for k in pair if k))
    number = {key: i for i, key in enumerate(keys)}
    rows = []
    for i, x in enumerate(found.exchanges):
        if i % 5000 == 0:
            report(None)
        rows.append(_row(x, number))
    codes, more = dtcs.overview(found.exchanges, report)
    # An ECU can also report hundreds of DTCs that never had a fault.
    codes.sort(key=lambda d: (not d.fault, d.key, d.memory or "", d.number))
    content = pa.Table.from_pylist(
        [
            {"request": _content(x.request), "response": _content(x.response)}
            for x in found.exchanges
        ],
        _CONTENT,
    )
    result = {
        "status": "ready",
        "ids": [{"channel": ch, "can_id": i, "extended": e} for ch, i, e in keys],
        "links": [[k and number[k] for k in pair] for pair in found.links],
        "until_ns": found.until_ns,
        "rows": rows,
        "status_bits": STATUS_BITS,
        "dtcs": [_dtc(d, number) for d in codes],
        "more_dtcs": more,
    }
    tmp: Path = storage.tmp / new_id()
    try:
        pq.write_table(content, tmp, row_group_size=1000, compression="zstd")
        report(None)
        storage.publish(tmp, measurement_id, f"{name}.parquet")
        # The list comes last, so that the messages of its rows are always there.
        tmp.write_text(json.dumps(result, separators=(",", ":")))
        storage.publish(tmp, measurement_id, f"{name}.json")
    finally:
        tmp.unlink(missing_ok=True)
    chosen = sorted(folder.glob(f"{NAME}-*.json"), key=lambda p: p.stat().st_mtime)
    for old in chosen[:-CHOICES]:
        old.unlink(missing_ok=True)
        old.with_suffix(".parquet").unlink(missing_ok=True)


def _row(x: Exchange, number: dict[Key, int]) -> dict:
    asked = _decoded(x.request)
    answered = _decoded(x.response, x.request)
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
        "state": _state(x),
        # From the end of the request to the beginning of the response
        "after_ns": x.response.start_ns - x.request.end_ns if x.request and x.response else None,
        "pending": len(x.pending),
        "problem": " ".join(problems) or None,
    }


def _dtc(d: Dtc, number: dict[Key, int]) -> dict:
    return {
        "ecu": number[d.key],
        "memory": d.memory,
        "number": d.number,
        "text": d.text,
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


def _content(m: isotp.Message | None) -> dict | None:
    return m and {"data": m.data, "length": m.length, "problem": m.problem}


def _decoded(m: isotp.Message | None, request: isotp.Message | None = None) -> uds.Decoded | None:
    if m is None:
        return None
    return uds.decode(m.data, request.data if request else None, m.length == len(m.data))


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
    return "silent" if x.request and uds.wants_silence(x.request.data) else "none"


def load(measurement_id: str, links: Sequence[Link], storage: LocalStorage) -> bytes | None:
    """The list as JSON, or None when it must be computed first."""
    try:
        return (storage.processed_dir(measurement_id) / f"{_name(links)}.json").read_bytes()
    except FileNotFoundError:
        return None


def read_one(measurement_id: str, links: Sequence[Link], row: int, storage: LocalStorage) -> dict:
    """Both messages of a row, with the meaning of their bytes."""
    path = storage.processed_dir(measurement_id) / f"{_name(links)}.parquet"
    if not path.exists():
        raise ServiceError(404, "This list is not there any more. Open the recording again.")
    with duck.cursor() as c:
        found = c.execute(
            "SELECT request, response FROM read_parquet(?, file_row_number = true)"
            " WHERE file_row_number = ?",
            [str(path), row],
        ).fetchone()
    if found is None:
        raise ServiceError(404, "This message does not exist.")
    request, response = found
    return {
        "request": _message(request),
        "response": _message(response, request),
    }


def _message(x: dict | None, request: dict | None = None) -> dict | None:
    if x is None:
        return None
    data = x["data"]
    decoded = uds.decode(data, request["data"] if request else None, x["length"] == len(data))
    return {
        "data": data.hex().upper(),
        "length": x["length"],
        "fields": decoded.fields,
        "problem": x["problem"] or decoded.problem,
        "note": decoded.note,
    }
