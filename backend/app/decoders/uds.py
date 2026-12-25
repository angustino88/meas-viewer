"""Reads diagnostic messages of ISO 14229-1 (UDS).

What a log contains can be cut off, not from the standard, or of a maker. So nothing here refuses a
message: what cannot be read stays as bytes. `problem` says what is wrong with the message, and
`note` what only a description file of the ECU could tell.

A message does not say how long the data of an identifier are. They are only split where this is
certain, and never by a guess, because a wrong value looks like a right one.
"""

from collections.abc import Callable
from dataclasses import dataclass, field

from app.decoders.uds_catalog import UNNAMED, Names
from app.decoders.uds_names import (
    ANSWER,
    COMMUNICATION,
    COMMUNICATION_TYPES,
    CONTROLS,
    DATA_IDENTIFIERS,
    DATA_LENGTHS,
    FORMATS,
    GROUPS,
    NEGATIVE,
    OBD,
    REPORTS,
    RESETS,
    RESPONSE_CODES,
    ROUTINE_IDENTIFIERS,
    ROUTINES,
    SERVICES,
    SESSIONS,
    SETTINGS,
    SEVERITY_BITS,
    SILENT,
    STATUS_BITS,
    WITH_SUBFUNCTION,
)
from app.decoders.uds_values import (
    SHOWN,
    Field,
    Node,
    Number,
    Reading,
    Unfit,
    data_text,
    dtc_text,
    hex_text,
    read,
    static_size,
)

ALL = 0xFF  # every record
MOST_VALUES = 8  # in a summary
Texts = list[tuple[str, str]]  # names of values, and the values


@dataclass(slots=True)
class Decoded:
    text: str = ""  # the message in a few words
    fields: list[Field] = field(default_factory=list)
    problem: str | None = None
    note: str | None = None
    used: list[tuple[str, int]] = field(default_factory=list)  # of the names, see KINDS
    # Of identifiers and routines: `text` has only the name, but people search for the number too.
    numbers: list[str] = field(default_factory=list)
    # The numbers in the data of identifiers, where these are as a file says
    values: list[tuple[int, list[Number]]] = field(default_factory=list)


class _Short(Exception):
    pass


def service_name(sid: int) -> str:
    if sid in OBD:
        return f"OBD service {sid:02X}"
    return SERVICES.get(sid, "Unknown service")


def code_name(code: int) -> str:
    if code in RESPONSE_CODES:
        return RESPONSE_CODES[code]
    if 0x38 <= code <= 0x4F:
        return "reservedByExtendedDataLinkSecurityDocument"
    return "vehicleManufacturerSpecific" if 0xF0 <= code <= 0xFE else "unknown code"


def status_text(status: int) -> str:
    return ", ".join(name for i, name in enumerate(STATUS_BITS) if status >> i & 1) or "no bit set"


def _status(data: bytes) -> str:
    return f"0x{data[0]:02X}: {status_text(data[0])}"


def _available(data: bytes) -> str:
    missing = [name for i, name in enumerate(STATUS_BITS) if not data[0] >> i & 1]
    return f"0x{data[0]:02X}: {f'without {", ".join(missing)}' if missing else 'all bits'}"


def _severity(data: bytes) -> str:
    names = [name for i, name in SEVERITY_BITS.items() if data[0] >> i & 1]
    if classes := [str(i) for i in range(5) if data[0] >> i & 1]:
        names.append(f"class {', '.join(classes)}")
    return f"0x{data[0]:02X}: {', '.join(names) or 'no severity'}"


def _hex(data: bytes) -> str:
    return f"0x{data.hex().upper()}"


def _record(data: bytes) -> str:
    return f"{_hex(data)}: all records" if data[0] == ALL else _hex(data)


def _number(data: bytes) -> str:
    return str(int.from_bytes(data))


def _counter(data: bytes) -> str:
    return str(int.from_bytes(data, signed=True))


def _named(names: dict[int, str], unknown: str = "") -> Callable[[bytes], str]:
    def show(data: bytes) -> str:
        name = names.get(int.from_bytes(data), unknown)
        return f"{_hex(data)} {name}".rstrip()

    return show


def identifier_name(did: int) -> str:
    if did in DATA_IDENTIFIERS:
        return DATA_IDENTIFIERS[did]
    if 0xF400 <= did <= 0xF4FF:
        return f"OBD PID {did & 0xFF:02X}"
    return ""


class _Reader:
    def __init__(self, data: bytes, names: Names, complete: bool):
        self.data, self.at = data, 0
        self.names, self.complete = names, complete
        self.fields: list[Field] = []
        self.problem: str | None = None
        self.note: str | None = None
        self.used: list[tuple[str, int]] = []
        self.numbers: list[str] = []
        self.values: list[tuple[int, list[Number]]] = []

    @property
    def left(self) -> int:
        return len(self.data) - self.at

    def take(self, name: str, size: int, show: Callable[[bytes], str] = _hex) -> bytes:
        part = self.data[self.at : self.at + size]
        if len(part) < size:
            self.rest("Incomplete")
            raise _Short(name)
        self.fields.append(Field(name, show(part), self.at, size))
        self.at += size
        return part

    def number(self, name: str, size: int, show: Callable[[bytes], str] = _hex) -> int:
        return int.from_bytes(self.take(name, size, show))

    def rest(self, name: str) -> bytes:
        part = self.data[self.at :]
        if part:
            self.fields.append(Field(name, data_text(part), self.at, len(part)))
            self.at = len(self.data)
        return part

    def did(self) -> bytes:
        did = self.take("Identifier (DID)", 2, lambda x: f"{_hex(x)} {self._name(x)}".rstrip())
        self.numbers.append(_hex(did))
        return did

    def _name(self, did: bytes) -> str:
        number = int.from_bytes(did)
        if name := self.names.identifier(number):
            self.used.append(("dids", number))
        return name or identifier_name(number)

    def short(self, did: bytes) -> str:
        """In a summary, the name says enough."""
        return self._name(did) or _hex(did)

    def parts(self, did: bytes) -> tuple[Node, ...]:
        """How the data of this identifier are split, if a file says it."""
        number = int.from_bytes(did)
        return self.names.dids[number].parts if number in self.names.dids else ()

    def size(self, did: bytes) -> int | None:
        """How long the data of this identifier are, which come next, if that is known."""
        if not (parts := self.parts(did)):
            return DATA_LENGTHS.get(int.from_bytes(did))
        if (size := static_size(parts)) is not None or any(p.is_open for p in parts):
            return size
        try:
            return read(parts, self.data, self.at).end - self.at
        except Unfit, ArithmeticError:  # such as an exponent without any sense in the file
            return None

    def described(self, parts: tuple[Node, ...], size: int, what: str) -> Reading | None:
        """The next bytes as a file of the user describes them. None if they are something else:
        then no value is shown at all, because all of them could be wrong."""
        if not parts or not size:
            return None
        end = self.at + size
        try:
            found = read(parts, self.data[:end], self.at)
        except Unfit, ArithmeticError:  # such as an exponent without any sense in the file
            found = None
        if found and found.end == end:
            self.fields += found.fields
            self.at = end
            return found
        if self.complete:
            is_open = parts[-1].is_open
            known = static_size(parts[:-1] if is_open else parts)
            if known is None or known == size or is_open and known < size:
                says = f"The data of {what} are not as the file in “Names” says."
            else:
                has = f"{known} byte{'' if known == 1 else 's'}"
                says = f"The file in “Names” says that {what} has {has}, but {size} follow here."
            self.note = f"{says} So its values are not shown."
        return None

    def dtc(self) -> bytes:
        def show(data: bytes) -> str:
            number = int.from_bytes(data)
            if name := self.names.dtc(number):
                self.used.append(("dtcs", number))
            return f"{dtc_text(number)} ({_hex(data)}) {name}".rstrip()

        return self.take("DTC", 3, show)

    def below(self, start: int) -> None:
        """Everything since the field `start` belongs to that one."""
        parent, *children = self.fields[start:]
        parent.children = children
        self.fields[start:] = [parent]
        parent.length = self.at - parent.first


def decode(
    data: bytes,
    request: bytes | None = None,
    complete: bool = True,
    names: Names = UNNAMED,
) -> Decoded:
    """One message. A response needs its request, because only that says which identifiers were
    asked for. `complete` is False when frames of it are missing. `names` are those of the ECU."""
    if not data:
        return Decoded(problem="The message is empty.")
    sid = data[0]
    r = _Reader(data, names, complete)
    if sid == NEGATIVE:
        read, name = _negative, "Negative response"
    elif is_request(data):
        read, name = _REQUESTS.get(sid, _unread), service_name(sid)
    else:
        read, name = _RESPONSES.get(sid - ANSWER, _unread), service_name(sid - ANSWER)
    text = ""
    try:
        r.take("Service", 1, lambda x: f"{_hex(x)} {name}")
        text = read(r, request or b"")
        if r.left:
            r.rest("More bytes than expected")
            r.problem = "The message is longer than the standard says."
    except _Short as e:
        # A message whose frames are missing has a better explanation already.
        r.problem = f"The message ends before “{e}”." if complete else None
    used, numbers = (list(dict.fromkeys(x)) for x in (r.used, r.numbers))
    return Decoded(text, r.fields, r.problem, r.note, used, numbers, r.values)


def is_request(data: bytes) -> bool:
    return data[0] in SERVICES or data[0] in OBD


def is_response(data: bytes) -> bool:
    return data[0] == NEGATIVE or data[0] - ANSWER in SERVICES or data[0] - ANSWER in OBD


def wants_silence(request: bytes) -> bool:
    """Only a negative response will come."""
    return request[0] in WITH_SUBFUNCTION and len(request) > 1 and bool(request[1] & SILENT)


def _subfunction(r: _Reader, names: dict[int, str], what: str = "Sub-function") -> int:
    def show(data: bytes) -> str:
        silent = ", no positive response wanted" if data[0] & SILENT else ""
        name = names.get(data[0] & ~SILENT, "unknown")
        return f"{_hex(data)} {name}{silent}"

    return r.number(what, 1, show) & ~SILENT


def _name(names: dict[int, str], value: int) -> str:
    return names.get(value, f"0x{value:02X}")


def _unread(r: _Reader, _: bytes) -> str:
    return data_text(r.rest("Data"), SHOWN)


def _negative(r: _Reader, _: bytes) -> str:
    r.take("Refused service", 1, lambda x: f"{_hex(x)} {service_name(x[0])}")
    code = r.number("Response code (NRC)", 1, lambda x: f"{_hex(x)} {code_name(x[0])}")
    return f"0x{code:02X} {code_name(code)}"


# 0x10, 0x11, 0x14, 0x27, 0x28, 0x3E, 0x85


def _session(r: _Reader, _: bytes) -> str:
    return _name(SESSIONS, _subfunction(r, SESSIONS))


def _session_answer(r: _Reader, _: bytes) -> str:
    text = _name(SESSIONS, _subfunction(r, SESSIONS))
    if not r.left:  # before 2013 the times were optional
        return text
    short = r.number("P2 of the ECU", 2, lambda x: f"{int.from_bytes(x)} ms")
    long = r.number("P2* of the ECU", 2, lambda x: f"{int.from_bytes(x) * 10} ms")
    return f"{text}, answers within {short} ms, or {long * 10} ms after “pending”"


def _reset(r: _Reader, _: bytes) -> str:
    return _name(RESETS, _subfunction(r, RESETS))


def _reset_answer(r: _Reader, _: bytes) -> str:
    kind = _subfunction(r, RESETS)
    if kind == 0x04:
        r.take("Power down time", 1, lambda x: "unknown" if x[0] == 0xFF else f"{x[0]} s")
    return _name(RESETS, kind)


def _group(value: int) -> str:
    return GROUPS.get(value) or dtc_text(value)


def _group_name(r: _Reader, value: int) -> str:
    return f"{_group(value)} {'' if value in GROUPS else r.names.dtc(value)}".rstrip()


def _clear(r: _Reader, _: bytes) -> str:
    group = r.number("Group of DTCs", 3, lambda x: f"{_hex(x)} {_group_name(r, int.from_bytes(x))}")
    text = _group(group)
    if r.left:  # since 2020
        text += f", memory 0x{r.number('Memory', 1):02X}"
    return text


def _nothing(r: _Reader, _: bytes) -> str:
    return ""


def _access(value: int) -> str:
    level = (value + 1) // 2
    return f"{'requestSeed' if value & 1 else 'sendKey'}, level {level}"


def _security(r: _Reader, _: bytes, answer: bool = False) -> str:
    def show(data: bytes) -> str:
        silent = ", no positive response wanted" if data[0] & SILENT else ""
        return f"{_hex(data)} {_access(data[0] & ~SILENT)}{silent}"

    kind = r.number("Sub-function", 1, show) & ~SILENT
    seed = bool(kind & 1)
    name = ("Seed" if answer else "Data") if seed else "Key"
    data = r.rest(name)
    if answer and not seed:
        return f"{_access(kind)}: unlocked"
    if answer and data and not any(data):
        return f"{_access(kind)}: is unlocked already"
    return _access(kind) + (f": {hex_text(data[:SHOWN])}" if data else "")


def _security_answer(r: _Reader, request: bytes) -> str:
    return _security(r, request, answer=True)


def _communication(r: _Reader, _: bytes) -> str:
    kind = _subfunction(r, COMMUNICATION, "Control type")
    what = r.number(
        "Communication type", 1, lambda x: f"{_hex(x)} {COMMUNICATION_TYPES.get(x[0] & 3, '')}"
    )
    if kind in (0x04, 0x05):
        r.take("Node", 2)
    return f"{_name(COMMUNICATION, kind)}, {COMMUNICATION_TYPES.get(what & 3, f'0x{what:02X}')}"


def _communication_answer(r: _Reader, _: bytes) -> str:
    return _name(COMMUNICATION, _subfunction(r, COMMUNICATION, "Control type"))


def _present(r: _Reader, _: bytes) -> str:
    _subfunction(r, {0: "zeroSubFunction"})
    return ""


def _setting(r: _Reader, _: bytes) -> str:
    kind = _subfunction(r, SETTINGS)
    r.rest("Option")
    return f"DTC setting {_name(SETTINGS, kind)}"


# 0x22, 0x2E, 0x2F, 0x31


def _read_data(r: _Reader, _: bytes) -> str:
    names = [r.short(r.did())]
    while r.left:
        names.append(r.short(r.did()))
    return ", ".join(names)


def _data(r: _Reader, did: bytes, size: int | None = None) -> str:
    """The data of an identifier, in a few words. Without a size, all that is left."""
    size = r.left if size is None else size
    found = r.described(r.parts(did), size, _hex(did))
    if found:
        r.values.append((int.from_bytes(did), found.numbers))
        name = r.names.dids[int.from_bytes(did)].name  # empty: the names of the values say enough
        return _summary(found.texts, name)
    data = r.take("Data", size, data_text) if size else b""
    return f"{r.short(did)} = {data_text(data, SHOWN)}"


def _summary(texts: Texts, name: str = "") -> str:
    if name and len(texts) == 1:
        return f"{name} = {texts[0][1]}"
    shown = ", ".join(f"{name} = {value}" for name, value in texts[:MOST_VALUES])
    more = f" … ({len(texts)} values)" if len(texts) > MOST_VALUES else ""
    return f"{name}: {shown}{more}" if name else shown + more


def _action(r: _Reader, key: bytes, what: str, rest: str) -> str:
    """What follows the first four bytes of a message about a routine, or about a control."""
    number = int.from_bytes(key)
    found = r.described(r.names.actions.get(number, ()), r.left, what)
    if found:
        r.used.append(("actions", number))
        return _summary(found.texts)
    return data_text(data, SHOWN) if (data := r.rest(rest)) else ""


def requested(request: bytes) -> list[int]:
    """The identifiers of a request to read data."""
    if len(request) < 3 or request[0] != 0x22:
        return []
    return [int.from_bytes(request[i : i + 2]) for i in range(1, len(request) - 1, 2)]


def _read_data_answer(r: _Reader, request: bytes) -> str:
    """The ECU leaves out identifiers that it does not support, but keeps their order."""
    asked = requested(request)
    texts = []
    while True:
        start = len(r.fields)
        raw = r.did()
        did = int.from_bytes(raw)
        # Without the request, more than one identifier can be in it.
        later = asked[asked.index(did) + 1 :] if did in asked else asked
        size = r.size(raw)
        if later and size and r.left >= size + 2:
            following = int.from_bytes(r.data[r.at + size : r.at + size + 2])
            if following in later:
                texts.append(_data(r, raw, size))
                r.below(start)
                continue
        if later and r.left and (not size or static_size(r.parts(raw) or ()) is None):
            data = r.rest("Data of this and the other identifiers")
            texts.append(f"{r.short(raw)} and others: {len(data)} bytes")
            r.note = (
                f"The data cannot be split, because the length of {_hex(raw)} is not known. "
                "A file in “Names” can say it."
            )
        else:
            texts.append(_data(r, raw))
        r.below(start)
        return ", ".join(texts)


def _write_data(r: _Reader, _: bytes) -> str:
    return _data(r, r.did())


def _write_data_answer(r: _Reader, _: bytes) -> str:
    return r.short(r.did())


def _control(r: _Reader, _: bytes) -> str:
    did = r.did()
    kind = r.number("Control", 1, _named(CONTROLS))
    text = _action(r, r.data[:4], f"the control of {_hex(did)}", "State and mask")
    return f"{r.short(did)}, {_name(CONTROLS, kind)}" + (f": {text}" if text else "")


def _routine(r: _Reader, _: bytes) -> str:
    kind = _subfunction(r, ROUTINES)

    def name(data: bytes) -> str:
        number = int.from_bytes(data)
        if number in r.names.routines:
            r.used.append(("routines", number))
            return r.names.routines[number]
        return ROUTINE_IDENTIFIERS.get(number, "")

    rid = r.take("Routine (RID)", 2, lambda x: f"{_hex(x)} {name(x)}".rstrip())
    r.numbers.append(_hex(rid))
    text = _action(r, bytes([r.data[0], kind]) + rid, f"routine {_hex(rid)}", "Data")
    return f"{_name(ROUTINES, kind)} {name(rid) or _hex(rid)}" + (f": {text}" if text else "")


# 0x34 to 0x37


def _load(r: _Reader, _: bytes) -> str:
    r.take(
        "Data format", 1, lambda x: f"{_hex(x)}: compression {x[0] >> 4}, encryption {x[0] & 15}"
    )
    sizes = r.number(
        "Lengths", 1, lambda x: f"{_hex(x)}: address {x[0] & 15} bytes, size {x[0] >> 4} bytes"
    )
    address = r.take("Address", sizes & 0xF)
    size = r.number("Size", sizes >> 4, lambda x: f"{int.from_bytes(x):,} bytes")
    return f"{size:,} bytes at {_hex(address)}"


def _load_answer(r: _Reader, _: bytes) -> str:
    size = r.number("Lengths", 1, lambda x: f"{_hex(x)}: block length {x[0] >> 4} bytes")
    block = r.number("Longest block", size >> 4, lambda x: f"{int.from_bytes(x):,} bytes")
    return f"blocks of up to {block:,} bytes"


def _transfer(r: _Reader, _: bytes) -> str:
    block = r.number("Block", 1, _number)
    r.rest("Data")
    return f"block {block}"


def _transfer_exit(r: _Reader, _: bytes) -> str:
    return data_text(r.rest("Data"), SHOWN)


# 0x19: what follows the sub-function

_PARTS: dict[str, tuple[str, int, Callable[[bytes], str]]] = {
    "mask": ("Status mask", 1, _status),
    "severity mask": ("Severity mask", 1, _severity),
    "available": ("Status bits of the ECU", 1, _available),
    "severity available": ("Severity bits of the ECU", 1, _hex),
    "format": ("DTC format", 1, _named(FORMATS, "unknown")),
    "count": ("Number of DTCs", 2, _number),
    "dtc": ("DTC", 3, _hex),  # see _Reader.dtc
    "status": ("Status", 1, _status),
    "severity": ("Severity", 1, _severity),
    "unit": ("Functional unit", 1, _hex),
    "counter": ("Fault detection counter", 1, _counter),
    "record": ("Record", 1, _record),
    "memory": ("Memory", 1, _hex),
    "group": ("Functional group", 1, _hex),
    "readiness": ("Readiness group", 1, _hex),
}
_ASKED = {
    **dict.fromkeys((0x01, 0x02, 0x0F, 0x11, 0x12, 0x13), ("mask",)),
    **dict.fromkeys((0x04, 0x06, 0x10), ("dtc", "record")),
    **dict.fromkeys((0x05, 0x16, 0x1A), ("record",)),
    **dict.fromkeys((0x07, 0x08), ("severity mask", "mask")),
    0x09: ("dtc",),
    0x17: ("mask", "memory"),
    **dict.fromkeys((0x18, 0x19), ("dtc", "record", "memory")),
    0x42: ("group", "mask", "severity mask"),
    0x55: ("group",),
    0x56: ("group", "readiness"),
}
_COUNT = ("available", "format", "count")
_LIST = ("available",), ("dtc", "status")
# What comes once, and what is repeated for each DTC
_REPORTED: dict[int, tuple[tuple[str, ...], tuple[str, ...]]] = {
    **dict.fromkeys((0x01, 0x07, 0x11, 0x12), (_COUNT, ())),
    **dict.fromkeys((0x02, 0x0A, 0x0B, 0x0C, 0x0D, 0x0E, 0x0F, 0x13, 0x15), _LIST),
    0x03: ((), ("dtc", "record")),
    **dict.fromkeys((0x08, 0x09), (("available",), ("severity", "unit", "dtc", "status"))),
    0x14: ((), ("dtc", "counter")),
    0x17: (("memory", "available"), ("dtc", "status")),
    0x1A: (("available", "record"), ("dtc", "status")),
    0x42: (
        ("group", "available", "severity available", "format"),
        ("severity", "dtc", "status"),
    ),
    0x55: (("group", "available", "format"), ("dtc", "status")),
    0x56: (("group", "available", "format", "readiness"), ("dtc", "status")),
}
_SNAPSHOT, _EXTENDED = {0x04, 0x18}, {0x06, 0x10, 0x19}


MIRROR, USER_DEFINED = {0x0F, 0x10, 0x11}, {0x17, 0x18, 0x19}


@dataclass(slots=True)
class Reported:
    """The DTCs of a response to service 0x19, and the status of each."""

    kind: int  # sub-function
    memory: str | None  # None: the usual one
    available: int  # status bits that the ECU supports
    states: dict[int, int]
    whole: bool  # nothing is cut off, and all of it could be read
    record: bool  # snapshots or extended data follow


def reported(data: bytes) -> Reported | None:
    """None when the message says nothing about the status of single DTCs."""
    if len(data) < 2 or data[0] != 0x19 + ANSWER:
        return None
    kind = data[1] & ~SILENT
    result = Reported(kind, "mirror" if kind in MIRROR else None, 0xFF, {}, True, False)
    at = 2

    def number(key: str) -> int:
        nonlocal at
        size = _PARTS[key][1]
        part = data[at : at + size]
        at += size
        if len(part) < size:
            raise _Short(key)
        return int.from_bytes(part)

    once, each = _REPORTED.get(kind, ((), ()))
    alone = kind in _SNAPSHOT or kind in _EXTENDED
    if alone:
        once, each = ("memory",) if kind in USER_DEFINED else (), ("dtc", "status")
    elif kind in (0x05, 0x16):  # what follows the first DTC cannot be split
        once, each, alone = ("record",), ("dtc", "status"), True
    if "status" not in each:
        return None
    try:
        head = {key: number(key) for key in once}
        result.available = head.get("available", 0xFF)
        if "memory" in head:
            result.memory = f"0x{head['memory']:02X}"
        while at < len(data):
            group = {key: number(key) for key in each}
            result.states[group["dtc"]] = group["status"]
            if alone:
                break
    except _Short:
        result.whole = False
    result.record = alone and at < len(data)
    return result


def _part(r: _Reader, key: str) -> bytes:
    if key == "dtc":
        return r.dtc()
    name, size, show = _PARTS[key]
    return r.take(name, size, show)


def _read_dtcs(r: _Reader, _: bytes) -> str:
    kind = _subfunction(r, REPORTS)
    if kind not in REPORTS:
        r.rest("Data")
        return f"0x{kind:02X}"
    texts = [REPORTS[kind]]
    for key in _ASKED.get(kind, ()):
        data = _part(r, key)
        if key == "dtc":
            texts.append(dtc_text(int.from_bytes(data)))
        elif key != "record" or data[0] != ALL:
            texts.append(f"{_PARTS[key][0].lower()} {_hex(data)}")
    return ", ".join(texts)


def _read_dtcs_answer(r: _Reader, request: bytes) -> str:
    kind = _subfunction(r, REPORTS)
    if kind in _REPORTED:
        once, each = _REPORTED[kind]
        found = {key: _part(r, key) for key in once}
        if "count" in found:
            return dtc_count(int.from_bytes(found["count"]))
        return _listed(_repeated(r, each))
    if kind in _SNAPSHOT or kind in _EXTENDED:
        return _records(r, kind, request)
    if kind == 0x05:
        _part(r, "record")
        if not r.left:
            return "no record"
        dtc = _one_dtc(r)
        if r.left:
            _identifiers(r, single=len(request) > 2 and request[2] != ALL)
        if r.left:
            r.rest("More records")
        return dtc
    if kind == 0x16:
        _part(r, "record")
        if not r.left:
            return dtc_count(0)
        start = len(r.fields)
        dtc = _one_dtc(r)
        if r.rest("Data, and maybe more DTCs"):
            r.note = _UNKNOWN_RECORD
        r.below(start)
        return dtc
    return data_text(r.rest("Data"), SHOWN)


_UNKNOWN_RECORD = (
    "The data cannot be split: the length of the records is only in a description file of the ECU."
)


def dtc_count(n: int) -> str:
    return f"{n:,} DTC{'' if n == 1 else 's'}" if n else "no DTC"


def _listed(dtcs: list[str]) -> str:
    text = dtc_count(len(dtcs))
    if dtcs:
        text += f": {', '.join(dtcs[:3])}{' …' if len(dtcs) > 3 else ''}"
    return text


def _repeated(r: _Reader, keys: tuple[str, ...]) -> list[str]:
    result = []
    while r.left:
        start = len(r.fields)
        try:
            for key in keys:
                data = _part(r, key)
                if key == "dtc":
                    result.append(dtc_text(int.from_bytes(data)))
        finally:
            _by_dtc(r, start)
    return list(dict.fromkeys(result))  # one DTC can have several records


def _by_dtc(r: _Reader, start: int) -> None:
    """The DTC names the group, also when other bytes come first."""
    group = r.fields[start:]
    named = next((f for f in group if f.name == "DTC"), None)
    if named is None:
        return
    others = [f for f in group if f is not named]
    status = next((f"  {f.value}" for f in others if f.name == "Status"), "")
    first = group[0].first
    whole = Field("DTC", named.value + status, first, r.at - first, others)
    r.fields[start:] = [whole]


def _one_dtc(r: _Reader) -> str:
    dtc = dtc_text(int.from_bytes(_part(r, "dtc")))
    _part(r, "status")
    return dtc


def _records(r: _Reader, kind: int, request: bytes) -> str:
    """Snapshots (freeze frames) or extended data of one DTC."""
    if kind in (0x18, 0x19):
        _part(r, "memory")
    dtc = _one_dtc(r)
    if not r.left:
        return f"{dtc}, no record"
    # Only then it is certain that there is not a second one.
    single = len(request) > 5 and request[5] < 0xF0
    if kind in _SNAPSHOT:
        return f"{dtc}, {_snapshots(r, single)}"
    start = len(r.fields)
    found = r.described(
        r.names.records.get(kind, ()),
        r.left,
        f"extended data record {_hex(r.data[r.at : r.at + 1])}",
    )
    if found:
        r.used.append(("records", kind))
        return f"{dtc}, {_summary(found.texts)}"
    record = _part(r, "record")[0]
    if r.rest("Data" if single else "Data, and maybe more records") and not single:
        r.note = _UNKNOWN_RECORD
    r.below(start)
    return f"{dtc}, extended data record 0x{record:02X}"


def _snapshots(r: _Reader, single: bool) -> str:
    texts = []
    whole = True
    while whole and r.left:
        start = len(r.fields)
        texts.append(f"0x{_part(r, 'record')[0]:02X}")
        whole = _identifiers(r, single)
        r.below(start)
    return f"snapshot record {', '.join(texts)}"


def _identifiers(r: _Reader, single: bool) -> bool:
    """Those of one snapshot. False when it is not known where they end."""
    count = r.number("Number of identifiers", 1, lambda x: _number(x) if x[0] else "not known")
    for i in range(count):
        start = len(r.fields)
        did = r.did()
        size = r.size(did)
        if single and i == count - 1 and (not size or int.from_bytes(did) in r.names.dids):
            size = r.left  # so that a wrong length in the file of the user is noticed
        if size is not None:
            _data(r, did, size)
        else:
            r.rest("Data of this identifier, and all that follows")
            r.note = (
                f"The data cannot be split, because the length of {_hex(did)} is not known. "
                "A file in “Names” can say it."
            )
            r.below(start)
            return False
        r.below(start)
    if not count:
        r.rest("Data")
    return bool(count)


_REQUESTS: dict[int, Callable[[_Reader, bytes], str]] = {
    0x10: _session,
    0x11: _reset,
    0x14: _clear,
    0x19: _read_dtcs,
    0x22: _read_data,
    0x27: _security,
    0x28: _communication,
    0x2E: _write_data,
    0x2F: _control,
    0x31: _routine,
    0x34: _load,
    0x35: _load,
    0x36: _transfer,
    0x37: _transfer_exit,
    0x3E: _present,
    0x85: _setting,
}
_RESPONSES: dict[int, Callable[[_Reader, bytes], str]] = {
    0x10: _session_answer,
    0x11: _reset_answer,
    0x14: _nothing,
    0x19: _read_dtcs_answer,
    0x22: _read_data_answer,
    0x27: _security_answer,
    0x28: _communication_answer,
    0x2E: _write_data_answer,
    0x2F: _control,
    0x31: _routine,
    0x34: _load_answer,
    0x35: _load_answer,
    0x36: _transfer,
    0x37: _transfer_exit,
    0x3E: _present,
    0x85: _setting,
}
