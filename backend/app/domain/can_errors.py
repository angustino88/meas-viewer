"""What a controller reports about error frames and itself, as Vector tools log it."""

import re

# By the error code of the Vector CAN core, plus one. 0: not recorded.
TYPES = (
    None,
    "Bit error",
    "Form error",
    "Stuff error",
    "Other error",
    "CRC error",
    "ACK delimiter error",
    "Other error",
    "ACK error",
    "Overload",
    "Bit error",
    # Of other buses
    "Checksum error",
    "Receive error",
    "No response",
    "Sync error",
    "Frame error",
)
_CAN_TYPES = 11
CHECKSUM_ERROR, RECEIVE_ERROR, NO_RESPONSE, SYNC_ERROR, FRAME_ERROR = range(_CAN_TYPES, 16)

# Segment codes of the SJA1000 controller, the same as CAN_ERR_PROT_LOC in linux/can/error.h
PLACES = {
    0x03: "start of frame",
    **dict.fromkeys((0x02, 0x06, 0x07, 0x0F, 0x0E), "identifier"),
    0x04: "RTR bit",
    0x05: "IDE bit",
    0x0C: "RTR bit",
    **dict.fromkeys((0x0D, 0x09), "reserved bit"),
    0x0B: "DLC",
    0x0A: "data",
    0x08: "CRC",
    0x18: "CRC delimiter",
    0x19: "ACK slot",
    0x1B: "ACK delimiter",
    0x1A: "end of frame",
    0x12: "pause after the frame",
}

# States of the controller. 0: a message of the driver whose meaning is not known.
UNKNOWN, ACTIVE, WARNING, PASSIVE, BUS_OFF = range(5)
STATES = ("unknown", "active", "warning", "passive", "bus_off")
_STATE_TEXTS = (
    (BUS_OFF, re.compile(r"\bbus[ -]?off\b", re.IGNORECASE)),
    (PASSIVE, re.compile(r"\berror[ -]?passive\b", re.IGNORECASE)),
    (WARNING, re.compile(r"\bwarning\b", re.IGNORECASE)),
    (ACTIVE, re.compile(r"\berror[ -]?active\b", re.IGNORECASE)),
)
PASSIVE_FROM = 128  # ISO 11898-1, for either of the two error counters

SJA1000, CAN_CORE = 1, 2  # flags: which of the two registers is valid


def from_registers(flags: int, ecc: int, extended: int) -> tuple[int, int]:
    """(index in TYPES, key in PLACES or 0)"""
    if flags & CAN_CORE:
        return from_can_core(extended), 0
    if flags & SJA1000:
        return (ecc >> 6) + 1, ecc & 0x1F
    return 0, 0


def from_can_core(extended: int) -> int:
    kind = (extended >> 6 & 0x3F) + 1
    return kind if kind < _CAN_TYPES else 0


def state_from_text(text: str) -> int | None:
    return next((state for state, pattern in _STATE_TEXTS if pattern.search(text)), None)


def state_from_counters(tx: int, rx: int) -> int:
    """Low counters prove nothing: they are also low after the controller went bus off."""
    return PASSIVE if max(tx, rx) >= PASSIVE_FROM else UNKNOWN
