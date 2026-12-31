"""The trace sorted by one of its columns.

Sorting reads the whole recording, which takes about a second for 10 million frames. So the order is
kept in memory: afterwards every page only reads its own rows.
"""

import threading
from collections import OrderedDict
from dataclasses import replace
from pathlib import Path
from typing import Literal, NamedTuple

import numpy as np

from app.domain import buses
from app.query.duck import cursor
from app.query.frames import SAME, TraceFilter, first_at, row_of
from app.query.layout import NO_PAGE
from app.query.pdus import Index, Messages

Column = Literal[
    "time", "gap", "cycle", "channel", "id", "name", "direction", "type", "dlc", "length", "data"
]
MOST_FRAMES = 20_000_000
MOST_BYTES = 500_000_000  # for all orders in memory together

NO_ID = "error AND can_id = 0"  # an error frame without an identifier is stored with 0
BY: dict[str, list[str]] = {
    "time": ["frame"],
    "gap": ["t_ns - lag(t_ns) OVER (ORDER BY frame)"],
    "cycle": [f"t_ns - lag(t_ns) OVER (PARTITION BY {SAME} ORDER BY frame)"],
    "channel": ["channel"],
    "id": [f"CASE WHEN {NO_ID} THEN NULL ELSE can_id END", "extended"],
    "name": ["name_rank"],
    "direction": ["rx"],
    "type": ["error", "error_type", "remote", "fd", "brs", "esi"],
    "dlc": ["dlc"],
    "length": ["octet_length(data)"],
    "data": ["data"],
}


def pdu_index(path: Path, messages: Messages) -> Index:
    """Where the PDUs in containers are. Attaching another file changes the messages."""
    key = (str(path), "pdus", tuple(sorted(messages.items(), key=lambda x: x[0])))
    return _remember(key, lambda: Index(path, messages))


class _Sorted(NamedTuple):
    frames: np.ndarray  # frame numbers in the wanted order
    kept: np.ndarray | None  # the same in the order of the recording. None: all frames

    @property
    def nbytes(self) -> int:
        return self.frames.nbytes + (0 if self.kept is None else self.kept.nbytes)


_known: OrderedDict[tuple, _Sorted | np.ndarray | Index] = OrderedDict()
_lock = threading.Lock()
_building = threading.Lock()  # one at a time, because the pages of a trace are asked for together


def _remember(key: tuple, build):
    def find():
        with _lock:
            if key in _known:
                _known.move_to_end(key)
            return _known.get(key)

    if (found := find()) is not None:
        return found
    with _building:
        if (found := find()) is not None:
            return found
        result = build()
        with _lock:
            _known[key] = result
            while len(_known) > 1 and sum(x.nbytes for x in _known.values()) > MOST_BYTES:
                _known.popitem(last=False)
        return result


def _previous(path: Path, same: str) -> np.ndarray:
    """For every frame, the number of the one before for which all of `same` is equal, or -1."""

    def build() -> np.ndarray:
        found = (
            cursor()
            .execute(
                f"SELECT frame, coalesce(lag(frame) OVER (PARTITION BY {same} ORDER BY frame), -1)"
                "::INTEGER AS before FROM read_parquet($p)",
                {"p": str(path)},
            )
            .fetchnumpy()
        )
        result = np.empty(len(found["frame"]), np.int32)
        result[found["frame"]] = found["before"]
        return result

    return _remember((str(path), "previous", same), build)


class Order:
    def __init__(
        self,
        path: Path,
        f: TraceFilter,
        column: Column,
        descending: bool,
        names: list[tuple[int, int, bool, str]],
    ):
        self.path, self.pages = path, f.pages
        where, params = f.where()
        ranks = {name: i for i, name in enumerate(sorted({n[3] for n in names}, key=str.lower))}
        packed = {buses.pack(c, i, int(x)): ranks[name] for c, i, x, name in names}
        key = (str(path), where, repr(params), column, descending, tuple(sorted(packed.items())))
        self._sorted = _remember(
            key, lambda: self._build(where, params, column, descending, packed)
        )

    def _build(self, where, params, column, descending, packed) -> _Sorted:
        source = "read_parquet($p)"
        if column == "name":
            source += (
                " LEFT JOIN (SELECT unnest($keys) AS name_key, unnest($ranks) AS name_rank)"
                f" ON name_key = {buses.KEY}"
                f" AND NOT ({NO_ID})"
            )
            params = {**params, "keys": list(packed), "ranks": list(packed.values())}
        by = BY[column]
        columns = ", ".join(f"{sql} AS by{i}" for i, sql in enumerate(by))
        way = "DESC" if descending else "ASC"
        order = ", ".join(f"by{i} {way} NULLS LAST" for i in range(len(by)))
        frames = (
            cursor()
            .execute(
                f"SELECT frame::INTEGER AS frame FROM (SELECT frame, {columns} FROM {source} "
                f"WHERE {where}) ORDER BY {order}, frame",
                {"p": str(self.path), **params},
            )
            .fetchnumpy()["frame"]
        )
        return _Sorted(np.asarray(frames), None if where == "true" else np.sort(frames))

    def __len__(self) -> int:
        return len(self._sorted.frames)

    @property
    def frames(self) -> np.ndarray:
        """Their numbers, from top to bottom"""
        return self._sorted.frames

    def seek(self, t_ns: int) -> int:
        """Where the first frame at or after this time is."""
        frame = first_at(self.path, t_ns)
        kept = self._sorted.kept
        if frame is None or not len(self):
            return self.position(len(self))
        return self.position(frame if kept is None else int(np.searchsorted(kept, frame)))

    def position(self, row: int) -> int:
        """Where a row of the recording, counted with the same filter, is in this order."""
        frames, kept = self._sorted
        if not len(frames):
            return 0
        row = min(row, len(frames) - 1)  # after the last frame, there is no such row
        frame = row if kept is None else kept[row]
        return int(np.argmax(frames == frame))

    def places(self, wanted: np.ndarray) -> np.ndarray:
        """Where these frames are in this order, from top to bottom."""
        frames = self._sorted.frames
        if not len(frames):
            return np.empty(0, np.int64)
        chosen = np.zeros(max(frames.max(), wanted.max(initial=0)) + 1, bool)
        chosen[wanted] = True
        return np.flatnonzero(chosen[frames])

    def page(self, offset: int, limit: int) -> list[dict]:
        """As `page_with_gaps`. Both times are those in the recording, not between sorted rows."""
        frames, kept = self._sorted
        numbers = frames[offset : offset + limit]
        if not len(numbers):
            return []
        if kept is None:
            above = numbers - 1
        else:
            at = np.searchsorted(kept, numbers)
            above = np.where(at > 0, kept[at - 1], -1)
        before = _previous(self.path, SAME)[numbers]
        alike = before
        if self.pages != NO_PAGE:
            alike = _previous(self.path, f"{SAME}, {self.pages}")[numbers]
        others = np.concatenate([above, before, alike])
        others = self._read("frame, t_ns, data", others).fetchall()
        times = {frame: t for frame, t, _ in others}
        contents = {frame: data for frame, _, data in others}
        rel = self._read(f"*, {self.pages} AS page", numbers)
        names = [d[0] for d in rel.description]
        rows = {row[0]: dict(zip(names, row, strict=True)) for row in rel.fetchall()}
        result = []
        columns = [x.tolist() for x in (numbers, above, before, alike)]
        for number, a, b, c in zip(*columns, strict=True):
            row = rows[number]
            row["gap_ns"] = row["t_ns"] - times[a] if a >= 0 else None
            row["cycle_ns"] = row["t_ns"] - times[b] if b >= 0 else None
            row["previous"] = contents[c] if c >= 0 else None
            result.append(row)
        return result

    def _read(self, columns: str, frames: np.ndarray):
        # Written into the query, because DuckDB skips parts of the file only for constants.
        wanted = ", ".join(str(n) for n in {-1, *frames.tolist()})
        return cursor().execute(
            f"SELECT {columns} FROM read_parquet($p) WHERE frame IN ({wanted})",
            {"p": str(self.path)},
        )


class TooManyFrames(Exception):
    pass


def find(
    path: Path,
    f: TraceFilter,
    order: Order | None,
    after: int | None,
    back: bool,
    data: str = "",
    like: tuple[int, int, bool] | None = None,
    page: str | None = None,
    inside: np.ndarray | None = None,
) -> dict | None:
    """The next frame with these bytes, or with the identifier `like`, from the frame `after` on, in
    the order of the trace. From the last one it goes on with the first. With a `page`, only frames
    with this multiplexer value, and with `inside` only these."""
    # A row with this identifier passes the filter, so nothing is lost when it replaces the others.
    # An order has only its own frames, so there is no need to compare all of them again.
    wanted = replace(f, data=data or f.data, page=page, changed=None if order else f.changed)
    where, params = (replace(wanted, identifiers=[like]) if like else wanted).where()
    if data and f.data:  # one name for two patterns is not possible
        kept, extra = f.where()
        extra["shown"] = extra.pop("data")
        where, params = f"{where} AND {kept.replace('$data', '$shown')}", {**params, **extra}

    def build() -> np.ndarray:
        found = cursor().execute(
            f"SELECT frame::INTEGER AS frame FROM read_parquet($p) WHERE {where} "
            f"ORDER BY frame LIMIT {MOST_FRAMES + 1}",
            {"p": str(path), **params},
        )
        return np.asarray(found.fetchnumpy()["frame"])

    hits = _remember((str(path), "hits", where, repr(params)), build)
    if len(hits) > MOST_FRAMES:
        raise TooManyFrames
    if inside is not None:
        hits = np.intersect1d(hits, inside, assume_unique=True)
    places = order.places(hits) if order else hits
    if not len(places):
        return None
    here = after
    if order and after is not None:
        at = order.places(np.array([after]))
        here = int(at[0]) if len(at) else None
    if here is None:
        i = -1 if back else 0
    elif back:
        i = int(np.searchsorted(places, here, "left")) - 1
    else:
        i = int(np.searchsorted(places, here, "right"))
    i %= len(places)
    place = int(places[i])
    return {
        "number": i + 1,
        "count": len(places),
        "offset": place if order else row_of(path, f, place),
    }
