"""What a recording says about each trouble code (DTC) of each ECU, one read after the other.

A list without a DTC says something about it only when the tester has asked for a status bit that
was set before. And a DTC counts as cleared only when it is certain that the request meant it.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from app.decoders import uds
from app.decoders.uds_names import ANSWER, GROUPS, SILENT
from app.processing.diagnostics import Exchange, Key

MOST = 10_000  # DTCs in one result
ENTRIES = 200  # in the history of one DTC
TOGETHER = 100_000  # in all of them
RECORDS = 20  # snapshots and extended data of one DTC

# The bits that a fault sets, and that clearing resets. The others say that a test did not run yet.
FAULT = 0x2F
# Lists of all DTCs whose status fits to the mask in the request. In others, more has to fit.
BY_STATUS = {0x02, 0x0F, 0x17}
ALL_DTCS, FIRST_GROUP = 0xFFFFFF, 0xFFFF00
CLEAR, READ = 0x14, 0x19


@dataclass(slots=True)
class Entry:
    row: int  # of the list of messages
    at_ns: int  # beginning of the response
    # read: with this status. missing: although it was asked for these bits. cleared.
    # group: a group was cleared, and it is not known whether the DTC belongs to it.
    kind: str
    status: int | None = None
    group: str | None = None


@dataclass(slots=True)
class Dtc:
    key: Key  # of the responses
    memory: str | None
    number: int
    text: str
    history: list[Entry] = field(default_factory=list)  # only what is new
    left_out: int = 0  # entries after the first one that are not kept
    first_status: int = 0
    changes: int = 0  # of the status, without clearing
    clears: int = 0
    cleared_ns: int | None = None  # the last time
    back_ns: int | None = None  # the first time that it had a fault again after that
    fault: bool = False  # at any time
    unasked: int = 0  # later lists for other status bits, which say nothing about it
    records: list[int] = field(default_factory=list)  # rows with snapshots and extended data
    _bits: int = 0  # of the status that are set, as far as it is known
    _seen: dict[bytes, int] = field(default_factory=dict)

    def add(self, entry: Entry) -> None:
        self.history.append(entry)
        if len(self.history) > ENTRIES:
            del self.history[1]
            self.left_out += 1

    def read(self, row: int, at_ns: int, status: int) -> None:
        self.unasked = 0
        last = self.history[-1] if self.history else None
        if last and (last.kind, last.status) == ("read", status):
            return
        if last is None:
            self.first_status = status
        elif status != self._bits or last.kind == "missing":
            self.changes += 1
        if status & FAULT:
            self.fault = True
            if self.cleared_ns is not None and self.back_ns is None:
                self.back_ns = at_ns
        self._bits = status
        self.add(Entry(row, at_ns, "read", status))

    def missing(self, row: int, at_ns: int, asked: int) -> None:
        """It is not in a list of all DTCs with one of these bits."""
        if not asked:
            return
        cleared = self.history[-1].kind == "cleared"
        gone = self._bits & asked
        if not gone and not cleared:
            self.unasked += bool(self._bits)
            return
        self.unasked = 0
        self.changes += bool(gone)
        self._bits &= ~asked & (~FAULT if cleared else 0xFF)
        self.add(Entry(row, at_ns, "missing", asked))

    def clear(self, row: int, at_ns: int) -> None:
        self.clears += 1
        self.cleared_ns, self.back_ns = at_ns, None
        self.unasked = 0
        self.add(Entry(row, at_ns, "cleared"))

    def keep(self, row: int, data: bytes) -> None:
        """The newest ones, and the same content only once."""
        self._seen.pop(data, None)
        self._seen[data] = row
        if len(self._seen) > RECORDS:
            del self._seen[next(iter(self._seen))]


def overview(
    exchanges: Sequence[Exchange], report: Callable[[None], None] = lambda _: None
) -> tuple[list[Dtc], bool]:
    """All DTCs of a list of messages, and whether there were more than fit into a result."""
    found: dict[tuple[Key, str | None], dict[int, Dtc]] = {}
    total, more = 0, False
    answered = [
        (x.response.start_ns, row, x)
        for row, x in enumerate(exchanges)
        if x.response and x.response_key and x.response.data
    ]
    answered.sort(key=lambda a: a[:2])
    for n, (at_ns, row, x) in enumerate(answered):
        if n % 1000 == 0:
            report(None)
        assert x.response and x.response_key
        data = x.response.data
        if data[0] == CLEAR + ANSWER:
            _clear(found, x, row, at_ns)
        if (r := uds.reported(data)) is None:
            continue
        known = found.setdefault((x.response_key, r.memory), {})
        for number, status in r.states.items():
            if (dtc := known.get(number)) is None:
                if total >= MOST:
                    more = True
                    continue
                total += 1
                dtc = Dtc(x.response_key, r.memory, number, uds.dtc_text(number))
                known[number] = dtc
            dtc.read(row, at_ns, status)
            if r.record:
                dtc.keep(row, data)
        if r.whole and x.response.length == len(data) and not x.response.problem:
            asked = _asked(x, r.kind) & r.available
            for number, dtc in known.items():
                if number not in r.states:
                    dtc.missing(row, at_ns, asked)
    result = [dtc for known in found.values() for dtc in known.values()]
    for dtc in result:
        dtc.records = list(dtc._seen.values())
        if (above := len(dtc.history) - max(TOGETHER // len(result), 2)) > 0:
            del dtc.history[1 : 1 + above]
            dtc.left_out += above
    return result, more


def _asked(x: Exchange, kind: int) -> int:
    """The status bits for which the tester has asked. 0 when the list is not of this kind."""
    data = x.request.data if x.request else b""
    if kind not in BY_STATUS or len(data) < 3 or data[0] != READ or data[1] & ~SILENT != kind:
        return 0
    return data[2]


def _clear(
    found: dict[tuple[Key, str | None], dict[int, Dtc]], x: Exchange, row: int, at_ns: int
) -> None:
    data = x.request.data if x.request else b""
    group = int.from_bytes(data[1:4]) if len(data) >= 4 and data[0] == CLEAR else None
    memory = f"0x{data[4]:02X}" if len(data) > 4 else None  # since 2020
    assert x.response_key
    known = found.get((x.response_key, memory), {})
    if group == ALL_DTCS:
        for dtc in known.values():
            dtc.clear(row, at_ns)
    elif group is not None and group in known:
        known[group].clear(row, at_ns)
    elif group is None or group >= FIRST_GROUP or not group & 0xFFFFF:
        # The makers have groups such as 0x400000. A single DTC that was never read is no news.
        name = None if group is None else GROUPS.get(group) or f"0x{group:06X}"
        for dtc in known.values():
            dtc.add(Entry(row, at_ns, "group", group=name))
