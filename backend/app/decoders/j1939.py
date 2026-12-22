"""J1939 identifiers. Works on single integers and on NumPy arrays."""

import numpy as np


def pgn(can_id):
    """Parameter group number of a 29-bit ID.

    Below PDU format 240 the lower byte is the destination address, so it is not
    part of the PGN.
    """
    pdu_format = (can_id >> 16) & 0xFF
    value = (can_id >> 8) & 0x3FFFF
    if isinstance(can_id, np.ndarray):
        return np.where(pdu_format < 240, value & 0x3FF00, value)
    return value & 0x3FF00 if pdu_format < 240 else value


def source_address(can_id):
    return can_id & 0xFF


def destination_address(can_id: int) -> int | None:
    """None means the message is broadcast by definition (PDU2)."""
    return (can_id >> 8) & 0xFF if (can_id >> 16) & 0xFF < 240 else None
