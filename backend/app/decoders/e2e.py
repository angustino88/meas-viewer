"""End-to-end protection of AUTOSAR: where the counter and the checksum of some bytes are, and how
the checksum is calculated.

An ARXML file can say this in two ways: with an `END-TO-END-PROTECTION`, which is about a group of
signals in a PDU, or with the settings of a transformer at the group itself. Both give the profile,
the Data ID and the protected bytes. The layout of the header and its byte order belong to the
profile, see the "E2E Protocol Specification" of AUTOSAR.
"""

import copy
import re
from dataclasses import dataclass, field, replace
from typing import NamedTuple

from cantools.database.can import Message, Signal

from app.decoders.bulk import signal_bits


class Profile(NamedTuple):
    algorithm: str  # in processing/algorithms.py
    crc_at: int  # bits from the beginning of the header
    crc_bits: int
    counter_at: int
    counter_bits: int
    highest: int  # value of the counter
    big_endian: bool
    ids: int  # how many Data IDs the checksum needs. 0: the only one is in the frame


# The profiles with an "m" have more fields behind the same header.
PROFILES = {
    1: Profile("E2E P01", 0, 8, 8, 4, 14, False, 1),
    2: Profile("E2E P02", 0, 8, 8, 4, 15, False, 16),
    4: Profile("E2E P04", 64, 32, 16, 16, 0xFFFF, True, 0),
    5: Profile("E2E P05", 0, 16, 16, 8, 0xFF, False, 1),
    6: Profile("E2E P06", 0, 16, 32, 8, 0xFF, True, 1),
    7: Profile("E2E P07", 0, 64, 96, 32, 0xFFFFFFFF, True, 0),
    8: Profile("E2E P08", 0, 32, 64, 32, 0xFFFFFFFF, True, 0),
    11: Profile("E2E P11", 0, 8, 8, 4, 14, False, 1),
    22: Profile("E2E P22", 0, 8, 8, 4, 15, False, 16),
    44: Profile("E2E P44", 64, 32, 16, 16, 0xFFFF, True, 0),
}
# How the Data ID is used in profiles 1 and 11, as a number and as a name
MODES = {
    "0": "",
    "1": " alternating",
    "2": " low byte",
    "3": " nibble",
    "ALL-16-BIT": "",
    "ALTERNATING-8-BIT": " alternating",
    "LOWER-8-BIT": " low byte",
    "LOWER-12-BIT": " nibble",
}


def profile_of(name: str) -> Profile | None:
    """PROFILE_01, Profile1 or PROFILE_04m. A manufacturer can have names of its own."""
    found = re.fullmatch(r"(?:E2E_?)?(?:PROFILE|P)_?0*(\d+)(M?)", name.strip(), re.I)
    return PROFILES.get(int(found[1])) if found else None


@dataclass(frozen=True)
class Protection:
    """How some bytes of a message are protected. The signals have the byte order of the profile.
    If the file has no signal at the place, they have a name that is not in the message."""

    algorithm: str  # "": the file does not say enough to calculate the checksum
    crc: Signal
    counter: Signal
    highest: int  # value of the counter
    first: int  # protected byte
    last: int
    shorter: bool  # whether there can be fewer bytes
    ids: tuple[int, ...]

    @property
    def values(self) -> tuple[tuple[str, str], ...]:
        """What the algorithm has to know, as a user would type it."""
        if not self.ids:
            return ()
        name = "DataIDList" if len(self.ids) > 1 else "DataID"
        text = ", ".join(f"0x{x:0{2 if len(self.ids) > 1 else 4}X}" for x in self.ids)
        if len(self.ids) > 1 or self.algorithm.endswith("alternating"):
            return (name, text), ("Counter", self.counter.name)
        return ((name, text),)


def of(message: Message) -> list[Protection]:
    """Only the ARXML loader finds some."""
    return getattr(message, "protections", [])


@dataclass(frozen=True)
class Found:
    """A protection in the PDU that is being read. The PDU can begin anywhere in the frame."""

    profile: Profile
    algorithm: str
    name: str  # of the group
    ids: tuple[int, ...]
    crc_at: int  # bits
    counter_at: int
    first: int
    last: int
    shorter: bool
    signals: list[Signal] = field(repr=False)  # of the PDU

    def moved(self, count: int) -> Found:
        """By some bytes."""
        return replace(
            self,
            crc_at=self.crc_at + 8 * count,
            counter_at=self.counter_at + 8 * count,
            first=self.first + count,
            last=self.last + count,
        )

    def settled(self, message: Message) -> Protection | None:
        """With the signals of the message, whose names can have changed."""
        crc = self._signal(message, "CRC", self.crc_at, self.profile.crc_bits)
        counter = self._signal(message, "Counter", self.counter_at, self.profile.counter_bits)
        if not crc or not counter:
            return None
        return Protection(
            self.algorithm,
            crc,
            counter,
            self.profile.highest,
            self.first,
            self.last,
            self.shorter,
            self.ids,
        )

    def _signal(self, message: Message, what: str, start: int, length: int) -> Signal | None:
        order = "big_endian" if self.profile.big_endian and length > 8 else "little_endian"
        begin = start + 7 if order == "big_endian" else start  # there, the highest bit of a byte
        bits = set(range(start, start + length))
        own = {id(x) for x in self.signals}
        for x in message.signals:
            if id(x) in own and x.length == length and signal_bits(x) == bits:
                found = copy.copy(x)
                found.byte_order, found.start, found.is_signed = order, begin, False
                return None if x.is_float else found
        if any(x.multiplexer_ids for x in message.signals):
            return None  # nobody knows which frames have it
        return Signal(f"{self.name}_E2E_{what}", begin, length, order)


def algorithm_of(profile: Profile, mode: str, ids: tuple[int, ...]) -> str:
    if len(ids) < profile.ids or mode not in MODES:
        return ""
    name = profile.algorithm + (MODES[mode] if profile.ids == 1 else "")
    return "" if name == "E2E P11 alternating" else name
