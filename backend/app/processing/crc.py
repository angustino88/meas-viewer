"""CRCs of many frames at the same time, one byte position after the other."""

from functools import lru_cache

import numpy as np


def mirror(value: int, width: int) -> int:
    return int(f"{value:0{width}b}"[::-1], 2)


@lru_cache(4096)
def table(width: int, polynomial: int, reflected: bool) -> np.ndarray:
    """What each value of a byte adds to the CRC."""
    mask = (1 << width) - 1
    mirrored = mirror(polynomial, width)
    # Only the single bits are calculated. The CRC of all others is their XOR.
    result = np.zeros(256, f"uint{width}")
    for bit in range(8):
        value = 1 << bit
        if reflected:
            for _ in range(8):
                value = (value >> 1) ^ (mirrored if value & 1 else 0)
        else:
            value <<= width - 8
            for _ in range(8):
                value = ((value << 1) & mask) ^ (polynomial if value >> (width - 1) else 0)
        result[1 << bit : 2 << bit] = result[: 1 << bit] ^ np.array(value, result.dtype)
    result.setflags(write=False)
    return result


def after_zero(table: np.ndarray, state: np.ndarray, reflected: bool) -> np.ndarray:
    """The CRC after one more byte that is zero."""
    dtype, width = table.dtype.type, 8 * table.itemsize
    if width == 8:
        return table[state]
    if reflected:
        return (state >> dtype(8)) ^ table[(state & dtype(0xFF)).astype("intp")]
    return (state << dtype(8)) ^ table[(state >> dtype(width - 8)).astype("intp")]


def crc(
    width: int, polynomial: int, start: int, final: int, reflected: bool, columns: list[np.ndarray]
) -> np.ndarray:
    """With the numbers as in the usual lists of CRCs. A column is one byte of every frame."""
    t = table(width, polynomial, reflected)
    dtype = t.dtype.type
    state = np.array(mirror(start, width) if reflected else start, t.dtype)
    for column in columns:
        state = after_zero(t, state, reflected) ^ t[column]
    return state ^ dtype(final)
