"""Bit timing of a CAN bus, as CANoe and CANalyzer write it into BLF and ASC files.

The layout is the one of `btrCfgArb` in the public description of the BLF format.
"""

from dataclasses import dataclass

# The measured length of a frame ends before the pause of 3 bits between two frames, and for
# a received frame also before the last bit of the frame itself.
PAUSE_BITS = 3
LAST_BIT = 1

# In kbit/s. A rate that was calculated from the length of the frames must be one of them.
USUAL = (33.333, 50, 83.333, 100, 125, 250, 500, 800, 1000)
FASTEST = 20_000


@dataclass(frozen=True)
class BitTiming:
    rate: float  # kbit/s
    sample_point: int | None = None  # percent of a bit. The file has no decimals
    clock_mhz: int | None = None
    prescaler: int | None = None
    quanta: int | None = None  # time quanta of one bit


def read(value: int) -> BitTiming | None:
    """None: the logger did not write it, or something that cannot be a bit timing."""
    clock, prescaler, quanta, point = value.to_bytes(4, "little")
    if not clock or not prescaler or not quanta:
        return None
    rate = clock * 1000 / (prescaler * quanta)
    if not 5 <= rate <= FASTEST:
        return None
    return BitTiming(rate, point if 0 < point < 100 else None, clock, prescaler, quanta)


def usual(rate: float) -> BitTiming | None:
    near = min(USUAL, key=lambda x: abs(x - rate))
    return BitTiming(near) if abs(near - rate) <= 0.01 * near else None
