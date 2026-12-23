"""Bytes to look for in the data of frames.

The browser sends them as "8B??30", or "2:8B" for a fixed place, counted from 0. A "?" is any digit.
"""

import re

SYNTAX = r"^([0-9]{1,2}:)?([0-9A-F?]{2}){1,64}$"


def regex(pattern: str) -> str:
    """The same for the data written as "8B0030"."""
    place, _, digits = pattern.rpartition(":")
    before = f".{{{int(place) * 2}}}" if place else "(?:..)*?"  # whole bytes
    return f"^{before}{re.sub('[?]', '.', digits)}"
