"""LIN, FlexRay and Ethernet frames in BLF and ASC files, which python-can skips."""

import struct
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import NamedTuple

from app.domain import buses
from app.domain.can_errors import (
    CHECKSUM_ERROR,
    FRAME_ERROR,
    NO_RESPONSE,
    RECEIVE_ERROR,
    SYNC_ERROR,
)


class BusFrame(NamedTuple):
    """A row of the frame table, see domain/buses.py for the channel and the identifier."""

    channel: int
    identifier: int = 0
    data: bytes = b""
    rx: bool = True
    error: int = 0  # index in can_errors.TYPES
    empty: bool = False  # a FlexRay null frame: its bytes are no data


class BusEvent(NamedTuple):
    """One object of a BLF file or one line of an ASC file."""

    timestamp: float  # in seconds, as in the messages of python-can
    frames: list[BusFrame]


# LIN


def _lin(channel: int, identifier: int = 0, data: bytes = b"", direction: int = 0, error: int = 0):
    number = buses.channel_number(buses.LIN, channel)
    return [BusFrame(number, identifier & 0x3F, data, not direction, error)]


# FlexRay

_NULL_FRAME, _FAULTY = 0x01, 0x40  # flags of a received frame


def _flexray(
    channel: int, sides: int, slot: int, cycle: int, data: bytes, direction: int, flags: int = 0
):
    empty = bool(flags & _NULL_FRAME)
    return [
        BusFrame(
            buses.channel_number(buses.FLEXRAY, channel),
            buses.flexray_id(slot & 0x7FF, sides, cycle),
            b"" if empty else data,
            not direction,
            FRAME_ERROR if flags & _FAULTY else 0,
            empty,
        )
    ]


# Ethernet

_VLAN_TAGS = (0x8100, 0x88A8, 0x9100)
_IPV6_EXTENSIONS = (0, 43, 60)
_MOST_PDUS = 1000  # in one frame


def ethernet(channel: int, frame: bytes, rx: bool, error: int = 0) -> list[BusFrame]:
    """The frame, followed by the PDUs and SOME/IP messages that are packed in it."""
    identifier, payload = _dissect(frame)
    result = [BusFrame(buses.channel_number(buses.ETHERNET, channel), identifier, frame, rx, error)]
    if payload and not error:
        number = buses.channel_number(buses.PDU, channel)
        result += [BusFrame(number, header, data, rx) for header, data in packed_pdus(payload)]
    return result


def packed_pdus(payload: bytes) -> list[tuple[int, bytes]]:
    """Header ID and content of each PDU, when nothing else is in this payload.

    AUTOSAR writes an ID and a length, of 32 bits each, before every PDU. SOME/IP begins with the
    same two numbers. The lengths of other content do not end exactly at the end of the payload.
    """
    found, at = [], 0
    while at < len(payload):
        if at + 8 > len(payload) or len(found) == _MOST_PDUS:
            return []
        header, length = struct.unpack_from(">II", payload, at)
        at += 8
        if header in (0, 0xFFFFFFFF) or at + length > len(payload):
            return []
        found.append((header, payload[at : at + length]))
        at += length
    return found


@dataclass(slots=True)
class _IpPacket:
    protocol: int
    at: int  # where its content begins
    end: int  # as it says
    first: bool  # not a later fragment
    whole: bool  # not a fragment
    ends: bytes  # both addresses


def _ip_packet(frame: bytes) -> tuple[int, _IpPacket | None]:
    """The EtherType, and what is in the frame if it is an IP packet."""
    at = 12
    kind = int.from_bytes(frame[at : at + 2])
    while kind in _VLAN_TAGS and at + 6 <= len(frame):
        at += 4
        kind = int.from_bytes(frame[at : at + 2])
    at += 2
    if kind == 0x0800 and len(frame) >= at + 20:
        size, total = 4 * (frame[at] & 15), int.from_bytes(frame[at + 2 : at + 4])
        parts = int.from_bytes(frame[at + 6 : at + 8]) & 0x3FFF  # more to come, or not the first
        protocol, end, ends = frame[at + 9], at + total, frame[at + 12 : at + 20]
        first, whole = not parts & 0x1FFF, not parts
        at += max(size, 20)
    elif kind == 0x86DD and len(frame) >= at + 40:
        protocol, end = frame[at + 6], at + 40 + int.from_bytes(frame[at + 4 : at + 6])
        first = whole = True
        ends = frame[at + 8 : at + 40]
        at += 40
        while protocol in _IPV6_EXTENSIONS and at + 8 <= len(frame):
            protocol, at = frame[at], at + 8 * (frame[at + 1] + 1)
    else:
        return kind, None
    return kind, _IpPacket(protocol, at, end, first, whole, ends)


@dataclass(slots=True)
class TcpSegment:
    ends: bytes  # addresses and ports: from whom to whom
    ports: tuple[int, int]
    sequence: int
    flags: int
    data: bytes


def tcp_segment(frame: bytes) -> TcpSegment | None:
    """None: something else, or not a whole packet."""
    if len(frame) < 14:
        return None
    _, ip = _ip_packet(frame)
    if ip is None or ip.protocol != buses.TCP or not ip.whole or ip.at + 20 > len(frame):
        return None
    at = ip.at
    source, target, sequence, _, size, flags = struct.unpack_from(">HHIIBB", frame, at)
    data = frame[at + max(4 * (size >> 4), 20) : max(ip.end, at)]
    return TcpSegment(ip.ends + frame[at : at + 4], (source, target), sequence, flags, data)


def _dissect(frame: bytes) -> tuple[int, bytes]:
    """The identifier of an Ethernet frame, and what UDP or TCP carry in it."""
    if len(frame) < 14:
        return 0, b""
    kind, ip = _ip_packet(frame)
    if ip is None:
        return buses.ethernet_id(kind), b""
    protocol, at, end, first, whole = ip.protocol, ip.at, ip.end, ip.first, ip.whole
    if protocol not in (buses.TCP, buses.UDP) or not first or at + 8 > len(frame):
        return buses.ethernet_id(kind, protocol), b""
    # One of the two is the known port of a service, and the other can be any free one, which
    # is nearly always higher.
    port = min(struct.unpack_from(">HH", frame, at))
    if protocol == buses.UDP:
        end = min(end, at + int.from_bytes(frame[at + 4 : at + 6]))
        at += 8
    elif at + 20 > len(frame):
        whole = False
    else:
        at += max(4 * (frame[at + 12] >> 4), 20)
    whole = whole and end <= len(frame)
    return buses.ethernet_id(kind, protocol, port), frame[at:end] if whole else b""


# BLF. The layouts are those that Wireshark (wiretap/blf.h) and vector_blf document.

_LIN_MESSAGE = struct.Struct("<HBB8s4xHB")  # channel, identifier, length, data, checksum, direction
_LIN_RECEIVE_ERROR = struct.Struct("<HBB")
# Start of frame, baud rate, channel, length of break and delimiter, supplier, message, node,
# identifier, length, kind of the checksum, times of the bytes
_LIN_EVENT2 = struct.Struct("<QIH2xQQHHBBBB72x")
_LIN_BYTES2 = struct.Struct("<8sHB")  # data, checksum, direction
_FLEXRAY_DATA = struct.Struct("<HBBHHB3x")  # channel, cycle, length, slot, CRC, direction
# channel, direction, slot, CRC, flags, length, cycle
_FLEXRAY_V6 = struct.Struct("<HB17xHHHBB4x")
# channel, version, sides, direction, client, cluster, slot, two CRCs, bytes, valid bytes, cycle,
# tag, controller, flags, parameter
_FLEXRAY_RECEIVED = struct.Struct("<HHHHIIHHHHHHIIII")
_FLEXRAY_EXTRA = 40  # bytes that the newer record has before the data
_V6_NULL_FRAME = 0x08
# source, channel, destination, direction, EtherType, TPID, TCI, length
_ETHERNET = struct.Struct("<6sH6sHHHHHQ")
# size, flags, channel, hardware channel, duration, checksum, direction, length, handle, error
_ETHERNET_EX = struct.Struct("<HHHHQIHHII")
_ETHERNET_ERROR = struct.Struct("<HHHHIHHI")  # size, channel, direction, .., checksum, length, ..


def _lin_message(error: int = 0) -> Callable[[bytes], list[BusFrame]]:
    def read(content: bytes) -> list[BusFrame]:
        channel, identifier, length, data, _, direction = _LIN_MESSAGE.unpack_from(content)
        return _lin(channel, identifier, data[: length & 15], direction, error)

    return read


def _lin_message2(error: int = 0) -> Callable[[bytes], list[BusFrame]]:
    def read(content: bytes) -> list[BusFrame]:
        _, _, channel, *_, identifier, length, _ = _LIN_EVENT2.unpack_from(content)
        data, _, direction = _LIN_BYTES2.unpack_from(content, _LIN_EVENT2.size)
        return _lin(channel, identifier, data[: length & 15], direction, error)

    return read


def _lin_error(error: int) -> Callable[[bytes], list[BusFrame]]:
    def read(content: bytes) -> list[BusFrame]:
        channel, identifier, _ = _LIN_RECEIVE_ERROR.unpack_from(content)
        return _lin(channel, identifier, error=error)

    return read


def _lin_error2(error: int) -> Callable[[bytes], list[BusFrame]]:
    def read(content: bytes) -> list[BusFrame]:
        channel = int.from_bytes(content[12:14], "little")
        return _lin(channel, content[37], error=error)

    return read


def _lin_sync_error(content: bytes) -> list[BusFrame]:
    return _lin(int.from_bytes(content[:2], "little"), error=SYNC_ERROR)


def _lin_sync_error2(content: bytes) -> list[BusFrame]:
    return _lin(int.from_bytes(content[12:14], "little"), error=SYNC_ERROR)


def _flexray_data(content: bytes) -> list[BusFrame]:
    channel, cycle, length, slot, _, direction = _FLEXRAY_DATA.unpack_from(content)
    data = content[_FLEXRAY_DATA.size :][:length]
    return _flexray(channel, 0, slot, cycle, data, direction)


def _flexray_v6(content: bytes) -> list[BusFrame]:
    channel, direction, slot, _, state, length, cycle = _FLEXRAY_V6.unpack_from(content)
    flags = _NULL_FRAME if state & _V6_NULL_FRAME else 0
    data = content[_FLEXRAY_V6.size :][:length]
    return _flexray(channel, 0, slot, cycle, data, direction, flags)


def _flexray_received(extra: int) -> Callable[[bytes], list[BusFrame]]:
    def read(content: bytes) -> list[BusFrame]:
        fields = _FLEXRAY_RECEIVED.unpack_from(content)
        channel, _, sides, direction, _, _, slot, _, _, size, valid, cycle, _, _, flags, _ = fields
        data = content[_FLEXRAY_RECEIVED.size + extra :][: min(size, valid)]
        # Only the low bytes are defined: older loggers leave something in the others.
        return _flexray(channel, sides, slot, cycle & 0xFF, data, direction & 0xFF, flags)

    return read


def _ethernet_frame(content: bytes) -> list[BusFrame]:
    source, channel, to, direction, kind, tag, control, length, _ = _ETHERNET.unpack_from(content)
    # The record has the parts of the frame, in another order.
    vlan = struct.pack(">HH", tag, control) if tag else b""
    payload = content[_ETHERNET.size :][:length]
    return ethernet(channel, to + source + vlan + struct.pack(">H", kind) + payload, not direction)


def _ethernet_ex(error: int = 0) -> Callable[[bytes], list[BusFrame]]:
    def read(content: bytes) -> list[BusFrame]:
        _, _, channel, _, _, _, direction, length, *_ = _ETHERNET_EX.unpack_from(content)
        frame = content[_ETHERNET_EX.size :][:length]
        return ethernet(channel, frame, not direction, error)

    return read


def _ethernet_error(content: bytes) -> list[BusFrame]:
    _, channel, direction, _, _, length, _, _ = _ETHERNET_ERROR.unpack_from(content)
    frame = content[_ETHERNET_ERROR.size :][:length]
    return ethernet(channel, frame, not direction, RECEIVE_ERROR)


# By the type of the object
BLF_OBJECTS: dict[int, Callable[[bytes], list[BusFrame]]] = {
    11: _lin_message(),
    12: _lin_message(CHECKSUM_ERROR),
    14: _lin_error(RECEIVE_ERROR),
    15: _lin_error(NO_RESPONSE),
    18: _lin_sync_error,
    29: _flexray_data,
    41: _flexray_v6,
    50: _flexray_received(0),
    57: _lin_message2(),
    58: _lin_error2(NO_RESPONSE),
    59: _lin_sync_error2,
    60: _lin_message2(CHECKSUM_ERROR),
    61: _lin_error2(RECEIVE_ERROR),
    66: _flexray_received(_FLEXRAY_EXTRA),
    71: _ethernet_frame,
    102: _ethernet_error,
    120: _ethernet_ex(),
    121: _ethernet_ex(),
    122: _ethernet_ex(RECEIVE_ERROR),
    123: _ethernet_ex(RECEIVE_ERROR),
}


def blf_frames(kind: int, content: bytes) -> list[BusFrame]:
    """What is in an object of one of these types. Nothing when it is damaged."""
    try:
        return BLF_OBJECTS[kind](content)
    except struct.error, IndexError:
        return []  # shorter than its kind


# ASC


def asc_frames(fields: list[str], base: int) -> list[BusFrame] | None:
    """The frames in one line, which is split behind its time. None: it is something else.
    Raises ValueError or IndexError when the line is damaged."""
    if fields[0] == "ETH":
        return _asc_ethernet(fields, base)
    if fields[0] == "Fr":
        return _asc_flexray(fields, base)
    return _asc_lin(fields, base)


_DIRECTIONS = {"Rx": 0, "Tx": 1, "TxRq": 2}


def _asc_bytes(fields: list[str], length: int, base: int) -> bytes:
    if len(fields) < length:
        raise ValueError(f"Expected {length} bytes, but found {len(fields)}")
    return bytes(int(x, base) for x in fields[:length])


def _asc_lin(fields: list[str], base: int) -> list[BusFrame] | None:
    """`Li` is the first channel, and `L2` the second one."""
    channel = 1 if fields[0] == "Li" else int(fields[0][1:])
    if fields[1] == "SyncError":
        return _lin(channel, error=SYNC_ERROR)
    if fields[1] in ("Spike", "WakeupFrame"):  # these have a direction too
        return None
    kind, rest = fields[2], fields[3:]
    error = 0
    if kind == "CSErr":
        kind, rest, error = rest[0], rest[1:], CHECKSUM_ERROR
    if kind in _DIRECTIONS:
        length = int(rest[0])
        data = _asc_bytes(rest[1:], length, base)
        return _lin(channel, int(fields[1], base), data, _DIRECTIONS[kind], error)
    if kind == "TransmErr":
        return _lin(channel, int(fields[1], base), error=NO_RESPONSE)
    if fields[1].startswith("RcvError"):
        return _lin(channel, error=RECEIVE_ERROR)
    if any(x.startswith("RcvError") for x in fields[2:4]):
        return _lin(channel, int(fields[1], base), error=RECEIVE_ERROR)
    return None


def _asc_flexray(fields: list[str], base: int) -> list[BusFrame] | None:
    if fields[1] == "RMSG":  # a line with "PDU" repeats a part of such a frame
        channel, sides, slot, cycle = (int(x, base) for x in fields[4:8])
        size, buffer = (int(x, base) for x in fields[15:17])
        flags = int(fields[10], base)
        data = _asc_bytes(fields[17:], min(size, buffer), base)
        direction = _DIRECTIONS[fields[8]]
        return _flexray(channel, sides, slot, cycle, data, direction, flags)
    if fields[1].isdigit() and fields[2].startswith("V"):
        slot, cycle, length = (int(fields[i], base) for i in (3, 4, 9))
        data = _asc_bytes(fields[10:], length, base)
        # In this older layout, the channel is 1 for A and 2 for B.
        return _flexray(int(fields[1]), int(fields[1]), slot, cycle, data, 0)
    return None


def _asc_ethernet(fields: list[str], base: int) -> list[BusFrame] | None:
    channel, kind = int(fields[1]), fields[2]
    if kind in _DIRECTIONS:
        text, error = "".join(fields[3:]), 0
    elif kind == "RxEr":
        text, error = "".join(fields[5:]), RECEIVE_ERROR
    else:
        return None
    length, _, content = text.partition(":")
    frame = bytes.fromhex(content)[: int(length, base)]
    return ethernet(channel, frame, kind in ("Rx", "RxEr"), error)


def blf_objects(data: bytes) -> Iterator[tuple[int, BusEvent]]:
    """Where each of these objects begins, and what is in it. Only complete ones."""
    at = 0
    while (at := data.find(b"LOBJ", at, at + 8)) >= 0 and at + 32 <= len(data):
        header, version, size, kind = struct.unpack_from("<HHLL", data, at + 4)
        if size < 16 or at + size > len(data):
            return
        if kind in BLF_OBJECTS and version in (1, 2):
            unit, t = struct.unpack_from("<L4xQ", data, at + 16)
            if frames := blf_frames(kind, data[at + header : at + size]):
                # 1: ten microseconds, otherwise nanoseconds
                yield at, BusEvent(t / (1e5 if unit == 1 else 1e9), frames)
        at += size
