"""Writes frames of the trace into a file for other programs."""

from collections.abc import Iterator
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.csv as pa_csv
from can.util import CAN_FD_DLC

from app.domain import buses, can_errors
from app.parsers.can_log import FRAME_SCHEMA
from app.parsers.can_writer import CanWriter
from app.query.duck import cursor
from app.query.frames import TraceDecoder, TraceFilter
from app.query.trace_order import NO_ID, Order

MOST_FRAMES = 5_000_000
BATCH = 100_000

_BUS = f"channel // {buses.STEP}"
_CAN = f"channel < {buses.STEP}"


class TooMany(Exception):
    pass


class Nothing(Exception):
    pass


class Selection:
    """Frames of a trace: its rows in `rows`, both ends included and counted from 0, or all of them.
    `start` and `end` are times."""

    def __init__(
        self,
        path: Path,
        f: TraceFilter,
        order: Order | None,
        rows: list[tuple[int, int]] | None,
        start: int | None,
        end: int | None,
        can_only: bool,
    ):
        where, params = f.where()
        self._numbers = None
        if rows is not None:
            # The filter is in the numbers of the frames already.
            self._numbers = _numbers(path, where, params, order, rows)
            where, params = "frame IN (SELECT frame FROM chosen)", {}
        for sql, name, t in (("t_ns >= $start", "start", start), ("t_ns <= $end", "end", end)):
            if t is not None:
                where += f" AND {sql}"
                params[name] = t
        if can_only:
            where += f" AND {_CAN}"
        self._where, self._params = where, {"p": str(path), **params}
        count = self._run("SELECT count(*) FROM read_parquet($p)").fetchall()[0][0]
        if not count:
            raise Nothing
        if count > MOST_FRAMES:
            raise TooMany

    def _run(self, select: str, **tables: pa.Table):
        c = cursor()
        if self._numbers is not None:
            tables["chosen"] = pa.table({"frame": self._numbers})
        for name, table in tables.items():
            c.register(name, table)
        return c.sql(f"{select} WHERE {self._where}", params=self._params)

    def tables(self, columns: str, source: str = "", **tables: pa.Table) -> Iterator[pa.Table]:
        """In the order of the recording"""
        self._where += " ORDER BY frame"
        found = self._run(f"SELECT {columns} FROM read_parquet($p) {source}", **tables)
        for batch in found.to_arrow_reader(BATCH):
            yield pa.Table.from_batches([batch])


def _numbers(
    path: Path, where: str, params: dict, order: Order | None, rows: list[tuple[int, int]]
) -> np.ndarray:
    if sum(last - first + 1 for first, last in rows) > MOST_FRAMES:
        raise TooMany
    if order is None and where == "true":  # the number of a row is that of its frame
        return np.unique(np.concatenate([np.arange(a, b + 1, dtype=np.int64) for a, b in rows]))
    if order is None:
        frames = (
            cursor()
            .execute(
                f"SELECT frame FROM read_parquet($p) WHERE {where} LIMIT $most",
                {"p": str(path), "most": max(b for _, b in rows) + 1, **params},
            )
            .fetchnumpy()["frame"]
        )
    else:
        frames = order.frames
    found = np.concatenate([np.asarray(frames[a : b + 1], np.int64) for a, b in rows])
    return np.unique(found)


def write_log(target: Path, selection: Selection, start_time_ns: int | None) -> None:
    """A BLF or ASC file with the times of the recording."""
    writer = CanWriter(target, target.suffix[1:], start_time_ns)
    try:
        for table in selection.tables(", ".join(FRAME_SCHEMA.names)):
            writer.write(table.cast(FRAME_SCHEMA))
    except BaseException:
        writer.abort()
        raise
    writer.close()


def write_csv(
    target: Path,
    selection: Selection,
    identifiers: list[tuple[int, int, bool]],
    decoder: TraceDecoder,
) -> None:
    """One row for each frame, with the texts of the trace."""
    matches = [decoder.find(*key) for key in identifiers]
    known = pa.table(
        {
            "known_key": pa.array([buses.pack(c, i, int(x)) for c, i, x in identifiers], "int64"),
            "id_text": pa.array([_id_text(*key) for key in identifiers], "string"),
            "message": pa.array([m and m.message.name for m in matches], "string"),
            "sender": pa.array([m and ", ".join(m.message.senders) for m in matches], "string"),
        }
    )
    names = pa.table({"bus": range(len(buses.NAMES)), "bus_name": list(buses.NAMES)})
    types = pa.table({"kind": range(len(can_errors.TYPES)), "kind_name": list(can_errors.TYPES)})
    columns = f"""
        (t_ns // 1000000000) || '.' || lpad((t_ns % 1000000000)::VARCHAR, 9, '0') AS "Time [s]",
        bus_name || ' ' || (channel % {buses.STEP}) AS "Channel",
        CASE WHEN {NO_ID} THEN NULL ELSE id_text END AS "ID",
        CASE WHEN {NO_ID} THEN NULL ELSE message END AS "Message",
        CASE WHEN {NO_ID} OR sender = '' THEN NULL ELSE sender END AS "Send node",
        CASE WHEN rx THEN 'Rx' ELSE 'Tx' END AS "Direction",
        CASE WHEN error THEN coalesce(kind_name, 'Error')
            WHEN {_BUS} = {buses.FLEXRAY} AND remote THEN 'Null frame'
            WHEN {_BUS} = {buses.PDU} THEN 'PDU'
            WHEN {_BUS} != {buses.CAN} THEN bus_name
            WHEN remote THEN 'Remote'
            WHEN fd THEN 'FD' || CASE WHEN brs THEN ' BRS' ELSE '' END
                || CASE WHEN esi THEN ' ESI' ELSE '' END
            ELSE 'CAN' END AS "Type",
        CASE WHEN {_BUS} > {buses.LIN} THEN NULL
            WHEN fd THEN coalesce(list_position({list(CAN_FD_DLC)}, dlc::INTEGER) - 1, dlc)
            ELSE dlc END::INTEGER AS "DLC",
        octet_length(data)::INTEGER AS "Length",
        rtrim(regexp_replace(hex(data), '(..)', '\\1 ', 'g')) AS "Data"
    """
    source = (
        f"LEFT JOIN known ON known_key = {buses.KEY} LEFT JOIN names ON bus = {_BUS} "
        "LEFT JOIN types ON kind = error_type"
    )
    writer = None
    try:
        for table in selection.tables(columns, source, known=known, names=names, types=types):
            if writer is None:
                options = pa_csv.WriteOptions(quoting_style="needed")
                writer = pa_csv.CSVWriter(target, table.schema, write_options=options)
            writer.write_table(table)
    finally:
        if writer:
            writer.close()


def _id_text(channel: int, identifier: int, extended: bool) -> str:
    """As in the trace"""
    digits = {buses.CAN: 8 if extended else 3, buses.LIN: 2, buses.PDU: 8}
    if width := digits.get(buses.bus_of(channel)):
        return f"0x{identifier:0{width}X}"
    return buses.identifier_name(channel, identifier, extended)
