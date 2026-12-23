"""Checksum algorithms: the ones that everyone can use, and how signals use an algorithm.

Those of a manufacturer are added by the user, as text for processing/frame_formula.py.

The E2E profiles are from the AUTOSAR E2E Protocol Specification (document 849, R20-11), and the
tests have its examples. Nothing here depends on the place of the checksum, because the DBC gives
it. `DataID`, `DataIDList` and `Counter` are asked from the user, see `OwnChecksum`.
"""

import re
from dataclasses import dataclass
from functools import lru_cache

from app.processing.formula import FormulaError
from app.processing.frame_formula import MOST_VALUES


@dataclass(frozen=True)
class Known:
    name: str
    group: str
    about: str
    formula: str


_E2E, _OTHER = "AUTOSAR E2E", "Other"
_BOTH = "crc8(0x1D, 0, 0, DataID, DataID >> 8, data)"
_NIBBLE = "crc8(0x1D, 0, 0, DataID, 0, data)"
_LIST = "crc8(0x2F, 0xFF, 0xFF, data, DataIDList[Counter])"
_P4 = "crc32r(0xF4ACFB13, 0xFFFFFFFF, 0xFFFFFFFF, data)"
_IN_FRAME = "The Data ID is in the frame, so it is a part of the data."

KNOWN = (
    Known(
        "E2E P01",
        _E2E,
        "Profile 1, both bytes of the Data ID (E2E_P01_DATAID_BOTH).",
        _BOTH,
    ),
    Known(
        "E2E P01 alternating",
        _E2E,
        "Profile 1, the low byte of the Data ID for even and the high byte for odd values of the "
        "counter (E2E_P01_DATAID_ALT).",
        "crc8(0x1D, 0, 0, where(Counter % 2, DataID >> 8, DataID), data)",
    ),
    Known(
        "E2E P01 low byte",
        _E2E,
        "Profile 1, only the low byte of the Data ID (E2E_P01_DATAID_LOW).",
        "crc8(0x1D, 0, 0, DataID, data)",
    ),
    Known(
        "E2E P01 nibble",
        _E2E,
        "Profile 1, the low byte of the Data ID. The low half of its high byte is in the frame "
        "(E2E_P01_DATAID_NIBBLE).",
        _NIBBLE,
    ),
    Known("E2E P02", _E2E, "Profile 2, one Data ID for each value of the counter.", _LIST),
    Known("E2E P04", _E2E, f"Profile 4. {_IN_FRAME}", _P4),
    Known(
        "E2E P05",
        _E2E,
        "Profile 5, the Data ID behind the data, its low byte first.",
        "crc16(0x1021, 0xFFFF, 0, data, DataID, DataID >> 8)",
    ),
    Known(
        "E2E P06",
        _E2E,
        "Profile 6, the Data ID behind the data, its high byte first.",
        "crc16(0x1021, 0xFFFF, 0, data, DataID >> 8, DataID)",
    ),
    Known(
        "E2E P07",
        _E2E,
        f"Profile 7. {_IN_FRAME}",
        "crc64r(0x42F0E1EBA9EA3693, 0xFFFFFFFFFFFFFFFF, 0xFFFFFFFFFFFFFFFF, data)",
    ),
    Known("E2E P08", _E2E, f"Profile 8. {_IN_FRAME}", _P4),
    Known("E2E P11", _E2E, "Profile 11, both bytes of the Data ID (E2E_P11_DATAID_BOTH).", _BOTH),
    Known(
        "E2E P11 nibble",
        _E2E,
        "Profile 11, the low byte of the Data ID. The low half of its high byte is in the frame "
        "(E2E_P11_DATAID_NIBBLE).",
        _NIBBLE,
    ),
    Known("E2E P22", _E2E, "Profile 22, one Data ID for each value of the counter.", _LIST),
    # Its two examples in the specification are only right when the Data ID in the frame is 0.
    Known("E2E P44", _E2E, f"Profile 44. {_IN_FRAME}", _P4),
    Known(
        "CRC-8 SAE J1850", _OTHER, "Without a Data ID.", "crc8(0x1D, 0xFF, 0xFF, data)"
    ),
    Known("CRC-8 0x07", _OTHER, "Without a Data ID.", "crc8(0x07, 0, 0, data)"),
    Known("CRC-16 CCITT", _OTHER, "Without a Data ID.", "crc16(0x1021, 0xFFFF, 0, data)"),
    Known(
        "CRC-32 Ethernet",
        _OTHER,
        "Without a Data ID.",
        "crc32r(0x04C11DB7, 0xFFFFFFFF, 0xFFFFFFFF, data)",
    ),
    Known("Sum", _OTHER, "All other bytes added.", "sum(data)"),
    Known("Inverted sum", _OTHER, "0xFF minus the sum of all other bytes.", "0xFF - sum(data)"),
    Known("XOR", _OTHER, "The XOR of all other bytes.", "xor(data)"),
    Known(
        "J1939 TSC1",
        _OTHER,
        "The 3 bits in the message TSC1 of J1939, over the data, the counter and the CAN ID.",
        "s = sum(data, id & 0xFF, id >> 8 & 0xFF, id >> 16 & 0xFF, id >> 24)\n"
        "((s >> 6 & 3) + (s >> 3) + s) & 7",
    ),
)  # fmt: skip


@dataclass(frozen=True)
class Use:
    """Which algorithm calculates a checksum, and what it has to know for this."""

    message: str  # empty: every message
    signal: str
    algorithm: str
    values: tuple[tuple[str, str], ...] = ()  # name in the algorithm, what the user has typed
    first: int | None = None  # the first and the last protected byte. None: the whole frame
    last: int | None = None


NUMBER = re.compile(r"0x[0-9a-f]+|\d[0-9a-f]*h|\d+", re.I)


def _number(text: str) -> int:
    if text[:2].lower() == "0x":
        value = int(text, 16)
    else:
        value = int(text[:-1], 16) if text[-1] in "hH" else int(text)
    if value >> 64:
        raise FormulaError("A number can have 64 bits.")
    return value


def _numbers(text: str) -> list[int] | None:
    parts = [x for x in re.split(r"[\s,;]+", text) if x]
    if not parts or not all(NUMBER.fullmatch(x) for x in parts):
        return None
    if len(parts) > MOST_VALUES:
        raise FormulaError(f"A list can have {MOST_VALUES} values.")
    return [_number(x) for x in parts]


Given = list[int] | str | dict[str, list[int]]


@lru_cache(64)
def read_value(text: str) -> Given:
    """Numbers, the name of a signal, or a table with the numbers of each message, for example
    copied from a spreadsheet. Its first line can be a title. The messages are in lower case."""
    text = text.strip()
    if (numbers := _numbers(text)) is not None:
        return numbers
    if re.fullmatch(r"[^\W\d]\w*", text):
        return text
    table: dict[str, list[int]] = {}
    lines = [x.strip() for x in text.splitlines() if x.strip()]
    for i, line in enumerate(lines):
        name, _, rest = re.sub(r"[\s,;:=]+", " ", line).partition(" ")
        if numbers := _numbers(rest):
            table.setdefault(name.casefold(), numbers)
        elif i or len(lines) == 1:
            raise FormulaError(
                f"“{line[:40]}” is not a value. Enter a number such as 0x1234, several numbers, "
                "the name of a signal, or lines with a message and its number."
            )
    return table
