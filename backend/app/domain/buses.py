"""The buses of a recording, and how its identifiers are kept in one number.

All buses share the columns of a CAN frame. A channel number belongs to one bus only: 1 is CAN 1,
1001 is LIN 1. So an identifier is always found by (channel, identifier, extended).

- LIN: the identifier without its parity bits, 0 to 63.
- FlexRay: slot, channel A or B, and cycle, see `flexray_id`. Several messages can share a slot, in
  different cycles.
- Ethernet: what a frame is for, see `ethernet_id`.
- PDU: what is packed in the UDP and TCP frames of the Ethernet channel with the same number: the
  32-bit header ID of an AUTOSAR PDU, or service and method of a SOME/IP message.
- DoIP: only in the results of the diagnostics, not a bus of frames. What is in the TCP connections
  of the Ethernet channel with the same number, see `doip_id`.
"""

CAN, LIN, FLEXRAY, ETHERNET, PDU, DOIP = range(6)
NAMES = ("CAN", "LIN", "FlexRay", "Ethernet", "Ethernet PDU", "DoIP")
STEP = 1000


def channel_number(bus: int, channel: int) -> int:
    return bus * STEP + min(channel, STEP - 1)


def bus_of(channel: int) -> int:
    return channel // STEP


def channel_name(channel: int) -> str:
    return f"{NAMES[bus_of(channel)]} {channel % STEP}"


# FlexRay

A, B = 1, 2  # both: 3
_CYCLE, ANY_CYCLE = 0x3F, 0x40


def flexray_id(slot: int, sides: int, cycle: int) -> int:
    return slot << 9 | (sides & 3) << 7 | cycle & _CYCLE


def flexray_parts(identifier: int) -> tuple[int, int, int | None]:
    """Slot, A or B, and the cycle. None: any."""
    cycle = None if identifier & ANY_CYCLE else identifier & _CYCLE
    return identifier >> 9, identifier >> 7 & 3, cycle


def without_cycle(channel: int, identifier: int) -> int:
    """Other cycles of a FlexRay slot are the same row of a list, as other identifiers are not."""
    if bus_of(channel) != FLEXRAY:
        return identifier
    return identifier & ~_CYCLE | ANY_CYCLE


# Ethernet

TCP, UDP = 6, 17
_PROTOCOLS = {1: "ICMP", 2: "IGMP", 58: "ICMPv6", TCP: "TCP", UDP: "UDP"}
_ETHER_TYPES = {
    0x0800: "IPv4",
    0x0806: "ARP",
    0x86DD: "IPv6",
    0x22F0: "AVTP",
    0x88B5: "Experimental",
    0x88CC: "LLDP",
    0x88E5: "MACsec",
    0x88F7: "PTP",
    0x892D: "FlexRay tunnel",
}


def ethernet_id(ether_type: int, protocol: int = 0, port: int = 0) -> int:
    """The EtherType, or the protocol and the port of an IP packet."""
    return protocol << 16 | port if protocol else ether_type


# DoIP. An ECU has a logical address there instead of CAN identifiers.

LOGICAL = 1 << 32  # in a number of an ECU: this is a logical address, and no CAN identifier


def doip_id(source: int, target: int) -> int:
    """Of a request: from the tester to the ECU. Of a response, the target is left out (0), because
    it is the same ECU for every tester."""
    return source << 16 | target


def ecu_number(channel: int, identifier: int) -> int:
    """By which files with names know an ECU: a CAN identifier or a logical address."""
    if bus_of(channel) != DOIP:
        return identifier
    return LOGICAL | (identifier & 0xFFFF or identifier >> 16)


def plain_number(number: int) -> int:
    """As the user writes it in a file, where nothing says which of both it is."""
    return number & ~LOGICAL


def ecu_name(channel: int, identifier: int, extended: bool) -> str:
    """As the browser writes it."""
    if bus_of(channel) == DOIP:
        return f"0x{plain_number(ecu_number(channel, identifier)):04X}"
    return f"0x{identifier:0{8 if extended else 3}X}"


def identifier_name(channel: int, identifier: int, extended: bool) -> str:
    """An identifier as the user reads it."""
    bus = bus_of(channel)
    if bus == FLEXRAY:
        slot, sides, cycle = flexray_parts(identifier)
        side = {A: " A", B: " B", A | B: " A+B"}.get(sides, "")
        return f"{slot}{side}" + ("" if cycle is None else f" [{cycle}]")
    if bus == ETHERNET:
        protocol, port = identifier >> 16, identifier & 0xFFFF
        if not protocol:
            return _ETHER_TYPES.get(port, f"0x{port:04X}")
        return _PROTOCOLS.get(protocol, f"IP {protocol}") + (f" {port}" if port else "")
    if bus == PDU:
        return f"{identifier:08X}"
    return f"{identifier:X}{'x' if extended else ''}"


# One integer for DuckDB and NumPy: channel, extended (1 bit) and identifier (32 bit)

_EXTENDED, _CHANNEL = 32, 40
KEY_BITS = _CHANNEL  # without the channel


def pack(channel, identifier, extended):
    """Also for whole NumPy columns of int64."""
    return (channel << _CHANNEL) | (extended << _EXTENDED) | identifier


def unpack(key: int) -> tuple[int, int, bool]:
    return key >> _CHANNEL, key & 0xFFFFFFFF, bool(key >> _EXTENDED & 1)


def key_sql(identifier: str = "can_id") -> str:
    return f"((channel::BIGINT << {_CHANNEL}) | (extended::BIGINT << {_EXTENDED}) | ({identifier}))"


KEY = key_sql()
IS_FLEXRAY = f"channel BETWEEN {FLEXRAY * STEP} AND {(FLEXRAY + 1) * STEP - 1}"
# As `without_cycle`
ROW_ID = f"CASE WHEN {IS_FLEXRAY} THEN can_id & ~{_CYCLE} | {ANY_CYCLE} ELSE can_id END"
