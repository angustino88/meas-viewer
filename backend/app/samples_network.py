"""Sample files of LIN, FlexRay, Ethernet and containers on CAN FD, and one ARXML file for all.

They are written byte by byte, because python-can knows only CAN. `samples.py` calls this.
"""

import struct
from pathlib import Path
from typing import NamedTuple

import can
import numpy as np

SECONDS_OF_CYCLE = 0.005  # of FlexRay
LIN_ID = 0x2D
DYNAMIC, FIXED = 0x300, 0x301  # CAN FD frames with several PDUs, with and without headers
RADAR, STATE = 0x00010001, 0x12348001  # IDs of the PDUs on Ethernet. The second one is SOME/IP


class Field(NamedTuple):
    name: str
    start: int
    bits: int
    factor: float = 1
    offset: float = 0
    unit: str = ""
    big_endian: bool = False
    texts: tuple[str, ...] = ()


_SEAT = [Field("SeatPosition", 0, 16, 0.1, 0, "%")]
PDUS: dict[str, tuple[int, float, list[Field]]] = {  # length, cycle in s and signals
    "SteeringPdu": (
        8,
        0.01,
        [Field("SteeringAngle", 7, 16, 0.1, -1000, "deg", True), Field("SteeringValid", 16, 1)],
    ),
    "WindowPdu": (
        4,
        0.05,
        [
            Field("WindowPosition", 0, 8, 0.5, 0, "%"),
            Field("MotorCurrent", 15, 12, 0.01, 0, "A", True),
            Field("WindowState", 24, 2, texts=("Stopped", "Opening", "Closing")),
        ],
    ),
    "WheelSpeedPdu": (
        8,
        0.01,
        [
            Field("WheelSpeedLeft", 0, 16, 0.01, 0, "km/h"),
            Field("WheelSpeedRight", 16, 16, 0.01, 0, "km/h"),
        ],
    ),
    "BrakePdu": (8, 0.01, [Field("BrakePressure", 7, 16, 0.01, 0, "bar", True)]),
    "YawPdu": (4, 0.005, [Field("YawRate", 0, 16, 0.01, -300, "deg/s")]),
    "RollPdu": (4, 0.005, [Field("RollRate", 0, 16, 0.01, -300, "deg/s")]),
    "RadarPdu": (
        8,
        0.05,
        [
            Field("ObjectDistance", 7, 16, 0.01, 0, "m", True),
            Field("ObjectSpeed", 23, 16, 0.01, -300, "m/s", True),
        ],
    ),
    # After the second half of the SOME/IP header, which belongs to the PDU
    "StatePdu": (12, 0.1, [Field("BatteryCharge", 71, 16, 0.1, 0, "%", True)]),
    # In containers
    "MotorPdu": (
        8,
        0.01,
        [
            Field("RotorSpeed", 0, 16, 0.5, 0, "rpm"),
            Field("RotorTorque", 23, 16, 0.1, -1000, "Nm", True),
            Field("MotorCheck", 32, 8),
            Field("MotorSequence", 40, 4),
        ],
    ),
    "CellPdu": (
        4,
        0.1,
        [
            Field("CellVoltage", 0, 16, 0.001, 0, "V"),
            Field("CellTemperature", 16, 8, 1, -40, "degC"),
        ],
    ),
    "LampPdu": (2, 1, [Field("LampState", 0, 2, texts=("Off", "On", "Blinking"))]),
    "SeatPdu": (4, 0.05, [*_SEAT, Field("SeatCRC", 16, 8), Field("SeatCounter", 24, 4)]),
    "MirrorPdu": (4, 0.05, [Field("MirrorAngle", 0, 16, 0.1, -90, "deg")]),
}
# The properties of a PDU in a container: its header ID, or its first byte and its update bit
CONTAINED = {
    "MotorPdu": (0x0A01, None, None),
    "CellPdu": (0x0A02, None, None),
    "LampPdu": (0x0A03, None, None),
    "SeatPdu": (None, 0, 64),
    "MirrorPdu": (None, 4, 65),
}
CONTAINERS = {  # length, type of the header, and the PDUs
    "PowertrainContainer": (32, "SHORT-HEADER", ("MotorPdu", "CellPdu", "LampPdu")),
    "BodyContainer": (12, "NO-HEADER", ("SeatPdu", "MirrorPdu")),
}


class Protection(NamedTuple):
    """End-to-end protection of AUTOSAR, for all bytes of a PDU. The counter is in 4 bits."""

    profile: str
    ids: tuple[int, ...]  # one, or one for each value of the counter
    checksum: int  # byte
    counter: int
    highest: int  # value of the counter


# The names of the first two signals do not tell what they are. Only the ARXML file does. It has
# one of these as a transformer, and the other in the older way, as a protection set.
MOTOR = Protection("PROFILE_01", (0x0A17,), 4, 5, 14)
SEAT = Protection("PROFILE_02", tuple(0x51 + 7 * i for i in range(16)), 2, 3, 15)
PROTECTED = {"MotorPdu": MOTOR, "SeatPdu": SEAT}
WRONG_AT, LOST_AT = (300, 301, 302), 700  # cycles with a wrong checksum, and without the MotorPdu


# Frame: length, and the PDUs with the byte where they begin
FRAMES = {
    "SteeringFrame": (8, [("SteeringPdu", 0)]),
    "WindowFrame": (4, [("WindowPdu", 0)]),
    "WheelSpeedFrame": (8, [("WheelSpeedPdu", 0)]),
    "BrakeFrame": (8, [("BrakePdu", 0)]),
    "MotionFrame": (16, [("YawPdu", 0), ("RollPdu", 8)]),
    "PowertrainFrame": (32, [("PowertrainContainer", 0)]),
    "BodyFrame": (12, [("BodyContainer", 0)]),
}
SLOTS = (  # slot, first cycle, repetition and frame
    (23, 0, 2, "WheelSpeedFrame"),
    (23, 1, 2, "BrakeFrame"),
    (40, 0, 1, "MotionFrame"),
)


def _encode(pdu: str, values: dict[str, float]) -> bytes:
    length, _, fields = PDUS[pdu]
    data = 0
    for f in fields:
        raw = round((values.get(f.name, 0) - f.offset) / f.factor) & ((1 << f.bits) - 1)
        for i in range(f.bits):
            if f.big_endian:  # from the most significant bit on, downwards in every byte
                place = 8 * (f.start // 8) + 7 - f.start % 8 + i
                bit, at = raw >> (f.bits - 1 - i) & 1, 8 * (place // 8) + 7 - place % 8
            else:
                bit, at = raw >> i & 1, f.start + i
            data |= bit << at
    return data.to_bytes(length, "little")


def _crc8(polynomial: int, start: int, data: bytes) -> int:
    crc = start
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = ((crc << 1) ^ polynomial if crc & 0x80 else crc << 1) & 0xFF
    return crc


def protected(name: str, data: bytes, count: int) -> bytes:
    """With the counter and the checksum, for the PDU that is sent after `count` others."""
    p = PROTECTED[name]
    result, count = bytearray(data), count % (p.highest + 1)
    result[p.counter] = result[p.counter] & 0xF0 | count
    others = bytes(result[: p.checksum] + result[p.checksum + 1 :])
    if p.profile == "PROFILE_01":
        result[p.checksum] = _crc8(0x1D, 0, p.ids[0].to_bytes(2, "little") + others)
    else:
        result[p.checksum] = _crc8(0x2F, 0xFF, others + bytes([p.ids[count]])) ^ 0xFF
    return bytes(result)


def values_at(t: float) -> dict[str, float]:
    """What was recorded, for the tests."""
    wave = float(np.sin(t))
    return {
        "WindowPosition": 50 + round(80 * wave) / 2,
        "MotorCurrent": 5 + round(300 * wave) / 100,
        "WindowState": int(t) % 3,
        "WheelSpeedLeft": 80 + round(1000 * wave) / 100,
        "WheelSpeedRight": 81 + round(1000 * wave) / 100,
        "BrakePressure": 20 + round(1000 * wave) / 100,
        "YawRate": round(1000 * wave) / 100,
        "RollRate": round(-500 * wave) / 100,
        "ObjectDistance": 60 + round(2000 * wave) / 100,
        "ObjectSpeed": round(-700 * wave) / 100,
        "BatteryCharge": 70 + round(50 * wave) / 10,
        "RotorSpeed": 3000 + round(4000 * wave) / 2,
        "RotorTorque": round(1500 * wave) / 10,
        "CellVoltage": 3.7 + round(300 * wave) / 1000,
        "CellTemperature": 30 + round(10 * wave),
        "LampState": int(t) % 3,
        "SeatPosition": 50 + round(200 * wave) / 10,
        "MirrorAngle": round(-300 * wave) / 10,
    }


def _udp(port: int, payload: bytes) -> bytes:
    udp = struct.pack(">HHHH", 50000, port, 8 + len(payload), 0) + payload
    ip = struct.pack(
        ">BBHHHBBH4s4s", 0x45, 0, 20 + len(udp), 1, 0, 64, 17, 0, b"\xa0\0\0\1", b"\xe0\0\0\5"
    )
    mac = bytes.fromhex("01005e000005020000000001 8100 0005 0800")
    return mac + ip + udp


def pdu(header: int, data: bytes) -> bytes:
    return struct.pack(">II", header, len(data)) + data


ARP = bytes.fromhex("ffffffffffff 020000000001 0806 0001080006040001") + bytes(38)


def _events(seconds: float) -> list[tuple[float, str, tuple]]:
    events: list[tuple[float, str, tuple]] = []
    for t in np.arange(0, seconds, 0.05).tolist():
        v = values_at(t)
        events.append((t + 0.001, "lin", (LIN_ID, _encode("WindowPdu", v), "")))
        if round(t / 0.05) % 100 == 50:
            events.append((t + 0.011, "lin", (LIN_ID, _encode("WindowPdu", v), "checksum")))
            events.append((t + 0.021, "lin", (0x31, b"", "no response")))
        payload = pdu(RADAR, _encode("RadarPdu", v))
        if round(t / 0.05) % 2 == 0:
            header = struct.pack(">HHBBBB", 0, 1, 1, 1, 2, 0)  # a notification
            payload += pdu(STATE, header + _encode("StatePdu", v)[8:])
        events.append((t + 0.002, "ethernet", (_udp(30490, payload),)))
        if round(t / 0.05) % 20 == 0:
            events.append((t + 0.003, "ethernet", (ARP,)))
    for i, t in enumerate(np.arange(0, seconds, SECONDS_OF_CYCLE).tolist()):
        v, cycle = values_at(t), i % 64
        for slot, first, repetition, frame in SLOTS:
            if cycle % repetition != first:
                continue
            length, content = FRAMES[frame]
            data = bytearray(length)
            for name, at in content:
                data[at : at + PDUS[name][0]] = _encode(name, v)
            events.append((t + slot * 2e-5, "flexray", (slot, 3, cycle, bytes(data), 0x02)))
        events.append((t + 60 * 2e-5, "flexray", (60, 1, cycle, bytes(8), 0x01)))  # a null frame
    return sorted(events, key=lambda e: e[0])


def _blf(writer: can.BLFWriter, t: float, kind: str, content: tuple) -> None:
    if kind == "lin":
        identifier, data, problem = content
        start = struct.pack("<QIHH", round(t * 1e9), 19200, 1, 0) + bytes(16)
        start += struct.pack("<HHBBBB", 0, 0, 0, identifier, len(data), 1) + bytes(72)
        if problem == "no response":
            body = start[:40] + bytes(24)
            writer._add_object(58, body, t)
        else:
            end = struct.pack("<8sHBB", data, 0x55, 0, 0) + bytes(28)
            writer._add_object(60 if problem else 57, start + end, t)
    elif kind == "flexray":
        slot, sides, cycle, data, flags = content
        head = struct.pack(
            "<HHHHIIHHHHHHIIII",
            1, 1, sides, 0, 0, 0, slot, 0, 0, len(data), len(data), cycle, 5, 0, flags, 0,
        )  # fmt: skip
        writer._add_object(50, head + data, t)
    else:
        (frame,) = content
        head = struct.pack("<HHHHQIHHII", 32, 0, 1, 1, 0, 0, 0, len(frame), 0, 0)
        writer._add_object(120, head + frame, t)


def _asc(writer: can.ASCWriter, t: float, kind: str, content: tuple) -> None:
    if kind == "lin":
        identifier, data, problem = content
        text = " ".join(f"{x:02x}" for x in data)
        if problem == "no response":
            line = f"Li {identifier:x} TransmErr header time = 40, full time = 166"
        elif problem:
            line = f"Li {identifier:x} CSErr Rx {len(data)} {text} checksum = 55 CSM = enhanced"
        else:
            line = f"Li {identifier:x} Rx {len(data)} {text} checksum = 55 CSM = enhanced"
    elif kind == "flexray":
        slot, sides, cycle, data, flags = content
        text = " ".join(f"{x:02x}" for x in data)
        n = f"{len(data):x}"
        line = (
            f"Fr RMSG 0 0 1 {sides} {slot:x} {cycle:x} Rx 0 {flags:x} 5 0 0 x {n} {n} {text} 0 0 0"
        )
    else:
        (frame,) = content
        line = f"ETH 1 Rx {len(frame):x}:{frame.hex().upper()}"
    writer.log_event(line, t)


def write_log(path: Path, seconds: float, start: float) -> None:
    write_events(path, _events(seconds), start)


def write_events(path: Path, events: list[tuple[float, str, tuple]], start: float) -> None:
    with can.Logger(path) as writer:
        write = _asc if isinstance(writer, can.ASCWriter) else _blf
        for t, kind, content in events:
            write(writer, start + t, kind, content)


def contained(header: int, data: bytes) -> bytes:
    """A PDU in a container with short headers."""
    return header.to_bytes(3, "big") + bytes([len(data)]) + data


def _padded(data: bytes) -> bytes:
    return data.ljust(next(n for n in (8, 12, 16, 20, 24, 32, 48, 64) if n >= len(data)), b"\0")


def container_messages(seconds: float) -> list[can.Message]:
    result = []

    def send(t: float, can_id: int, data: bytes) -> None:
        about = {"is_fd": True, "bitrate_switch": True, "is_extended_id": False}
        result.append(can.Message(t, can_id, data=_padded(data), dlc=len(_padded(data)), **about))

    for i, t in enumerate(np.arange(0, seconds, 0.01).tolist()):
        v = values_at(t)
        # Which PDUs are in it, and in which order, is not always the same.
        names = ["MotorPdu"]
        names += ["CellPdu"] if i % 10 == 0 else []
        names = ["LampPdu", *names] if i % 100 == 50 else names
        data = {p: _encode(p, v) for p in names}
        motor = protected("MotorPdu", data["MotorPdu"], i)
        if i in WRONG_AT:
            motor = motor[:4] + bytes([motor[4] ^ 0x10]) + motor[5:]
        data["MotorPdu"] = motor
        if i == LOST_AT:
            del data["MotorPdu"]
        parts = (contained(CONTAINED[p][0], x) for p, x in data.items())
        send(t, DYNAMIC, b"".join(parts))
        if i % 5 == 0:
            seat = protected("SeatPdu", _encode("SeatPdu", v), i // 5)
            data = bytearray(seat + _encode("MirrorPdu", v) + bytes(4))
            data[8] = 1 if i % 20 else 3  # the mirror is only new in every fourth frame
            send(t + 0.002, FIXED, bytes(data))
    return result


def write_container_log(path: Path, seconds: float, start: float) -> None:
    with can.Logger(path) as writer:
        for message in container_messages(seconds):
            message.timestamp += start
            writer.on_message_received(message)


# The ARXML file


def _tag(name: str, *content: str, dest: str = "") -> str:
    attribute = f' DEST="{dest}"' if dest else ""
    return f"<{name}{attribute}>{''.join(content)}</{name}>"


def _short(name: str) -> str:
    return _tag("SHORT-NAME", name)


def _elements(package: str, *elements: str) -> str:
    return _tag("AR-PACKAGE", _short(package), _tag("ELEMENTS", *elements))


def _compu(f: Field) -> str:
    if f.texts:
        scales = [
            _tag(
                "COMPU-SCALE",
                _tag("LOWER-LIMIT", str(i)),
                _tag("UPPER-LIMIT", str(i)),
                _tag("COMPU-CONST", _tag("VT", text)),
            )
            for i, text in enumerate(f.texts)
        ]
        category = "TEXTTABLE"
    else:
        up = _tag("COMPU-NUMERATOR", _tag("V", str(f.offset)), _tag("V", str(f.factor)))
        down = _tag("COMPU-DENOMINATOR", _tag("V", "1"))
        scales = [_tag("COMPU-SCALE", _tag("COMPU-RATIONAL-COEFFS", up, down))]
        category = "LINEAR"
    unit = _tag("UNIT-REF", f"/Units/{_unit_name(f.unit)}", dest="UNIT") if f.unit else ""
    scales_of = _tag("COMPU-INTERNAL-TO-PHYS", _tag("COMPU-SCALES", *scales))
    name = _short(f"{f.name}Compu")
    return _tag("COMPU-METHOD", name, _tag("CATEGORY", category), unit, scales_of)


def _unit_name(unit: str) -> str:
    return "Unit_" + "".join(c if c.isalnum() else "_" if c == "/" else "Percent" for c in unit)


def _system_signal(f: Field) -> str:
    compu = _tag("COMPU-METHOD-REF", f"/Compu/{f.name}Compu", dest="COMPU-METHOD")
    props = _tag("SW-DATA-DEF-PROPS-VARIANTS", _tag("SW-DATA-DEF-PROPS-CONDITIONAL", compu))
    return _tag("SYSTEM-SIGNAL", _short(f.name), _tag("PHYSICAL-PROPS", props))


def _i_signal(f: Field) -> str:
    reference = _tag("SYSTEM-SIGNAL-REF", f"/Signals/{f.name}", dest="SYSTEM-SIGNAL")
    return _tag("I-SIGNAL", _short(f.name), _tag("LENGTH", str(f.bits)), reference)


def _system_group(pdu: str) -> str:
    references = [
        _tag("SYSTEM-SIGNAL-REF", f"/Signals/{f.name}", dest="SYSTEM-SIGNAL") for f in PDUS[pdu][2]
    ]
    return _tag(
        "SYSTEM-SIGNAL-GROUP", _short(f"{pdu}Group"), _tag("SYSTEM-SIGNAL-REFS", *references)
    )


def _group(pdu: str) -> str:
    """The signals that are protected together."""
    chain, props = "", ""
    if pdu == "MotorPdu":
        reference = "/Protection/Transformers/MotorChain"
        reference = _tag("DATA-TRANSFORMATION-REF", reference, dest="DATA-TRANSFORMATION")
        reference = _tag("DATA-TRANSFORMATION-REF-CONDITIONAL", reference)
        chain = _tag("COM-BASED-SIGNAL-GROUP-TRANSFORMATIONS", reference)
        tag = "END-TO-END-TRANSFORMATION-I-SIGNAL-PROPS"
        transformer = "/Protection/Transformers/MotorE2E"
        content = _tag(
            f"{tag}-CONDITIONAL",
            _tag("TRANSFORMER-REF", transformer, dest="TRANSFORMATION-TECHNOLOGY"),
            _data_ids(MOTOR),
            _tag("DATA-LENGTH", str(8 * PDUS[pdu][0])),
        )
        props = _tag("TRANSFORMATION-I-SIGNAL-PROPSS", _tag(tag, _tag(f"{tag}-VARIANTS", content)))
    references = [
        _tag("I-SIGNAL-REF", f"/ISignals/{f.name}", dest="I-SIGNAL") for f in PDUS[pdu][2]
    ]
    system = _tag("SYSTEM-SIGNAL-GROUP-REF", f"/Signals/{pdu}Group", dest="SYSTEM-SIGNAL-GROUP")
    name = _short(f"{pdu}Group")
    return _tag("I-SIGNAL-GROUP", name, chain, _tag("I-SIGNAL-REFS", *references), system, props)


def _data_ids(p: Protection) -> str:
    return _tag("DATA-IDS", *(_tag("DATA-ID", str(x)) for x in p.ids))


def _transformers() -> str:
    """The end-to-end protection as a transformer, as it is described since AUTOSAR 4.2."""
    technology = "/Protection/Transformers/MotorE2E"
    reference = _tag("TRANSFORMER-REF", technology, dest="TRANSFORMATION-TECHNOLOGY")
    chain = _tag(
        "DATA-TRANSFORMATION",
        _short("MotorChain"),
        _tag("EXECUTE-DESPITE-DATA-UNAVAILABILITY", "true"),
        _tag(
            "TRANSFORMER-CHAIN-REFS", reference.replace("TRANSFORMER-REF", "TRANSFORMER-CHAIN-REF")
        ),
    )
    about = _tag(
        "END-TO-END-TRANSFORMATION-DESCRIPTION",
        _tag("COUNTER-OFFSET", str(8 * MOTOR.counter)),
        _tag("CRC-OFFSET", str(8 * MOTOR.checksum)),
        _tag("DATA-ID-MODE", "ALL-16-BIT"),
        _tag("MAX-DELTA-COUNTER", "1"),
        _tag("PROFILE-NAME", MOTOR.profile),
    )
    transformer = _tag(
        "TRANSFORMATION-TECHNOLOGY",
        _short("MotorE2E"),
        _tag("NEEDS-ORIGINAL-DATA", "false"),
        _tag("PROTOCOL", "E2E"),
        _tag("TRANSFORMATION-DESCRIPTIONS", about),
        _tag("TRANSFORMER-CLASS", "SAFETY"),
        _tag("VERSION", "1.0.0"),
    )
    return _tag(
        "DATA-TRANSFORMATION-SET",
        _short("Transformers"),
        _tag("DATA-TRANSFORMATIONS", chain),
        _tag("TRANSFORMATION-TECHNOLOGYS", transformer),
    )


def _protection_set() -> str:
    """The same as it was described before."""
    profile = _tag(
        "END-TO-END-PROFILE",
        _tag("CATEGORY", SEAT.profile),
        _data_ids(SEAT),
        _tag("DATA-LENGTH", str(8 * PDUS["SeatPdu"][0])),
        _tag("CRC-OFFSET", str(8 * SEAT.checksum)),
        _tag("COUNTER-OFFSET", str(8 * SEAT.counter)),
    )
    place = _tag(
        "END-TO-END-PROTECTION-I-SIGNAL-I-PDU",
        _tag("DATA-OFFSET", "0"),
        _tag("I-SIGNAL-GROUP-REF", "/ISignals/SeatPduGroup", dest="I-SIGNAL-GROUP"),
        _tag("I-SIGNAL-I-PDU-REF", "/Pdus/SeatPdu", dest="I-SIGNAL-I-PDU"),
    )
    places = _tag("END-TO-END-PROTECTION-I-SIGNAL-I-PDUS", place)
    protection = _tag("END-TO-END-PROTECTION", _short("SeatProtection"), profile, places)
    return _tag(
        "END-TO-END-PROTECTION-SET",
        _short("Protections"),
        _tag("END-TO-END-PROTECTIONS", protection),
    )


def _pdu(name: str) -> str:
    length, cycle, fields = PDUS[name]
    period = _tag("CYCLIC-TIMING", _tag("TIME-PERIOD", _tag("VALUE", str(cycle))))
    mode = _tag("TRANSMISSION-MODE-DECLARATION", _tag("TRANSMISSION-MODE-TRUE-TIMING", period))
    timing = _tag("I-PDU-TIMING-SPECIFICATIONS", _tag("I-PDU-TIMING", mode))
    mappings = [
        _tag(
            "I-SIGNAL-TO-I-PDU-MAPPING",
            _short(f"{f.name}Mapping"),
            _tag("I-SIGNAL-REF", f"/ISignals/{f.name}", dest="I-SIGNAL"),
            _tag(
                "PACKING-BYTE-ORDER",
                f"MOST-SIGNIFICANT-BYTE-{'FIRST' if f.big_endian else 'LAST'}",
            ),
            _tag("START-POSITION", str(f.start)),
        )
        for f in fields
    ]
    if name in PROTECTED:
        reference = _tag("I-SIGNAL-GROUP-REF", f"/ISignals/{name}Group", dest="I-SIGNAL-GROUP")
        mappings.append(_tag("I-SIGNAL-TO-I-PDU-MAPPING", _short(f"{name}Group"), reference))
    signals = _tag("I-SIGNAL-TO-PDU-MAPPINGS", *mappings)
    size = _tag("LENGTH", str(length))
    props = _contained_props(*CONTAINED[name]) if name in CONTAINED else ""
    return _tag("I-SIGNAL-I-PDU", _short(name), size, props, timing, signals)


def _contained_props(header: int | None, offset: int | None, update_bit: int | None) -> str:
    values = {
        "HEADER-ID-SHORT-HEADER": header,
        "OFFSET": offset,
        "UPDATE-INDICATION-BIT-POSITION": update_bit,
    }
    known = [_tag(name, str(x)) for name, x in values.items() if x is not None]
    return _tag("CONTAINED-I-PDU-PROPS", _tag("COLLECTION-SEMANTICS", "LAST-IS-BEST"), *known)


def _container(name: str) -> str:
    length, header, pdus = CONTAINERS[name]
    references = [
        _tag(
            "CONTAINED-PDU-TRIGGERING-REF",
            f"/Network/Steering/CanChannel/{p}Triggering",
            dest="PDU-TRIGGERING",
        )
        for p in pdus
    ]
    return _tag(
        "CONTAINER-I-PDU",
        _short(name),
        _tag("LENGTH", str(length)),
        _tag("CONTAINED-PDU-TRIGGERING-REFS", *references),
        _tag("HEADER-TYPE", header),
        _tag("RX-ACCEPT-CONTAINED-I-PDU", "ACCEPT-CONFIGURED"),
    )


def _kind(pdu: str) -> str:
    return "CONTAINER-I-PDU" if pdu in CONTAINERS else "I-SIGNAL-I-PDU"


def _triggering(pdu: str) -> str:
    reference = _tag("I-PDU-REF", f"/Pdus/{pdu}", dest=_kind(pdu))
    return _tag("PDU-TRIGGERING", _short(f"{pdu}Triggering"), reference)


def _frame(name: str, kind: str) -> str:
    length, content = FRAMES[name]
    mappings = [
        _tag(
            "PDU-TO-FRAME-MAPPING",
            _short(f"{p}Mapping"),
            _tag("PACKING-BYTE-ORDER", "MOST-SIGNIFICANT-BYTE-LAST"),
            _tag("PDU-REF", f"/Pdus/{p}", dest=_kind(p)),
            _tag("START-POSITION", str(8 * at)),
        )
        for p, at in content
    ]
    size = _tag("FRAME-LENGTH", str(length))
    return _tag(kind, _short(name), size, _tag("PDU-TO-FRAME-MAPPINGS", *mappings))


def _cluster(kind: str, name: str, channels: str) -> str:
    content = _tag("PHYSICAL-CHANNELS", channels)
    variants = _tag(f"{kind}-CLUSTER-VARIANTS", _tag(f"{kind}-CLUSTER-CONDITIONAL", content))
    return _tag(f"{kind}-CLUSTER", _short(name), variants)


def _slots(side: str) -> str:
    triggerings = []
    for slot, first, repetition, frame in SLOTS:
        repeated = _tag("CYCLE-REPETITION", f"CYCLE-REPETITION-{repetition}")
        cycle = _tag("CYCLE-REPETITION", _tag("BASE-CYCLE", str(first)), repeated)
        timing = _tag(
            "FLEXRAY-ABSOLUTELY-SCHEDULED-TIMING",
            _tag("COMMUNICATION-CYCLE", cycle),
            _tag("SLOT-ID", str(slot)),
        )
        triggerings.append(
            _tag(
                "FLEXRAY-FRAME-TRIGGERING",
                _short(f"{frame}Triggering{side}"),
                _tag("FRAME-REF", f"/Frames/{frame}", dest="FLEXRAY-FRAME"),
                _tag("ABSOLUTELY-SCHEDULED-TIMINGS", timing),
            )
        )
    name = _tag("CHANNEL-NAME", f"CHANNEL-{side}")
    slots = _tag("FRAME-TRIGGERINGS", *triggerings)
    return _tag("FLEXRAY-PHYSICAL-CHANNEL", _short(f"Channel{side}"), slots, name)


def arxml() -> str:
    fields = [f for _, _, some in PDUS.values() for f in some]
    units = [
        _tag("UNIT", _short(_unit_name(u)), _tag("DISPLAY-NAME", u))
        for u in sorted({f.unit for f in fields if f.unit})
    ]

    def channel_of(kind: str, *triggerings: str, pdus: str = "") -> str:
        name = _short(f"{kind.title()}Channel")
        frames = _tag("FRAME-TRIGGERINGS", *triggerings)
        return _tag(f"{kind}-PHYSICAL-CHANNEL", name, frames, pdus)

    def triggering(kind: str, frame: str, *more: str) -> str:
        reference = _tag("FRAME-REF", f"/Frames/{frame}", dest=f"{kind}-FRAME")
        if kind == "LIN":
            reference = reference.replace("LIN-FRAME", "LIN-UNCONDITIONAL-FRAME")
        return _tag(f"{kind}-FRAME-TRIGGERING", _short(f"{frame}Triggering"), reference, *more)

    standard = _tag("CAN-ADDRESSING-MODE", "STANDARD")
    fd = _tag("CAN-FRAME-RX-BEHAVIOR", "CAN-FD") + _tag("CAN-FRAME-TX-BEHAVIOR", "CAN-FD")
    can_bus = channel_of(
        "CAN",
        triggering("CAN", "SteeringFrame", standard, _tag("IDENTIFIER", "256")),
        triggering("CAN", "PowertrainFrame", standard, fd, _tag("IDENTIFIER", str(DYNAMIC))),
        triggering("CAN", "BodyFrame", standard, fd, _tag("IDENTIFIER", str(FIXED))),
        pdus=_tag("PDU-TRIGGERINGS", *map(_triggering, [*CONTAINERS, *CONTAINED])),
    )
    identifier = _tag("IDENTIFIER", str(LIN_ID)), _tag("LIN-CHECKSUM", "ENHANCED")
    lin_bus = channel_of("LIN", triggering("LIN", "WindowFrame", *identifier))
    channel = "/Network/Backbone/EthernetChannel"
    pdus = {"RadarPdu": RADAR, "StatePdu": STATE}
    identifiers = [
        _tag(
            "SO-CON-I-PDU-IDENTIFIER",
            _short(f"{p}Identifier"),
            _tag("HEADER-ID", str(header)),
            _tag("PDU-TRIGGERING-REF", f"{channel}/{p}Triggering", dest="PDU-TRIGGERING"),
        )
        for p, header in pdus.items()
    ]
    ethernet = _tag(
        "ETHERNET-PHYSICAL-CHANNEL",
        _short("EthernetChannel"),
        _tag("PDU-TRIGGERINGS", *map(_triggering, pdus)),
    )
    packages = [
        _elements("Units", *units),
        _elements("Compu", *map(_compu, fields)),
        _elements("Signals", *map(_system_signal, fields), *map(_system_group, PROTECTED)),
        _elements("ISignals", *map(_i_signal, fields), *map(_group, PROTECTED)),
        _elements("Protection", _transformers(), _protection_set()),
        _elements("Pdus", *map(_pdu, PDUS), *map(_container, CONTAINERS)),
        _elements(
            "Frames",
            *(_frame(f, "CAN-FRAME") for f in ("SteeringFrame", "PowertrainFrame", "BodyFrame")),
            _frame("WindowFrame", "LIN-UNCONDITIONAL-FRAME"),
            *(_frame(f, "FLEXRAY-FRAME") for f in ("WheelSpeedFrame", "BrakeFrame", "MotionFrame")),
        ),
        _elements(
            "Network",
            _cluster("CAN", "Steering", can_bus),
            _cluster("LIN", "Doors", lin_bus),
            _cluster("FLEXRAY", "Chassis", _slots("A") + _slots("B")),
            _cluster("ETHERNET", "Backbone", ethernet),
            _tag(
                "SOCKET-CONNECTION-IPDU-IDENTIFIER-SET",
                _short("Identifiers"),
                _tag("I-PDU-IDENTIFIERS", *identifiers),
            ),
            _tag(
                "SYSTEM",
                _short("Car"),
                _tag("CATEGORY", "SYSTEM_EXTRACT"),
                _tag("CONTAINER-I-PDU-HEADER-BYTE-ORDER", "MOST-SIGNIFICANT-BYTE-FIRST"),
            ),
        ),
    ]
    head = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<AUTOSAR xmlns="http://autosar.org/schema/r4.0"'
        ' xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"'
        ' xsi:schemaLocation="http://autosar.org/schema/r4.0 AUTOSAR_00050.xsd">\n'
    )
    return head + _tag("AR-PACKAGES", *packages) + "\n</AUTOSAR>\n"
