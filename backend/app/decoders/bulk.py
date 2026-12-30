"""Decode all frames of one CAN message at once with NumPy.

cantools decodes one frame at a time and stays the reference: test_decoders.py
compares both on random data.
"""

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
import pyarrow as pa
from cantools.database.can import Message
from cantools.database.can import Signal as DbcSignal


@dataclass
class Decoded:
    values: np.ndarray
    valid: np.ndarray
    # Multiplexed signals only: frames that carry this signal at all.
    present: np.ndarray | None = None
    raw: np.ndarray | None = None  # before scaling


def payload_matrix(payloads: list[bytes], length: int) -> tuple[np.ndarray, np.ndarray]:
    """(frames x length) byte matrix, zero padded, and the real length of each frame."""
    sizes = np.fromiter((len(p) for p in payloads), "int64", len(payloads))
    if len(payloads) and np.all(sizes == length):
        joined = b"".join(payloads)
    else:
        joined = b"".join(p[:length].ljust(length, b"\0") for p in payloads)
    return np.frombuffer(joined, "uint8").reshape(len(payloads), length), sizes


def binary(column: pa.Array) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The bytes of all values as one array, without a copy, and where each begins and its size."""
    _, offsets, content = column.buffers()
    offsets = np.frombuffer(offsets, "int32")[column.offset : column.offset + len(column) + 1]
    content = np.frombuffer(content or b"", "uint8")
    return content, offsets[:-1].astype("int64"), np.diff(offsets).astype("int64")


def gather(content: np.ndarray, starts: np.ndarray, sizes: np.ndarray, length: int) -> np.ndarray:
    """The same matrix as `payload_matrix` for some parts of `binary`."""
    if not len(content) or not length:
        return np.zeros((len(starts), length), "uint8")
    data = content[np.minimum(starts[:, None] + np.arange(length), len(content) - 1)]
    if (sizes < length).any():
        data[np.arange(length) >= sizes[:, None]] = 0
    return data


def segments(signal: DbcSignal) -> list[tuple[int, int, int]]:
    """(byte, right shift, bit count) from the least significant part upwards."""
    parts = []
    remaining = signal.length
    if signal.byte_order == "little_endian":
        bit = signal.start
        while remaining > 0:
            take = min(8 - bit % 8, remaining)
            parts.append((bit // 8, bit % 8, take))
            bit += take
            remaining -= take
        return parts
    # Big endian: start is the most significant bit.
    byte, bit = divmod(signal.start, 8)
    while remaining > 0:
        take = min(bit + 1, remaining)
        parts.append((byte, bit + 1 - take, take))
        remaining -= take
        byte, bit = byte + 1, 7
    return parts[::-1]


def signal_bits(signal: DbcSignal) -> set[int]:
    """Numbers of its bits, eight for each byte."""
    parts = segments(signal)
    return {8 * byte + right + i for byte, right, count in parts for i in range(count)}


def raw_values(signal: DbcSignal, data: np.ndarray, sizes: np.ndarray) -> Decoded:
    """One signal before scaling, without a look at its multiplexer."""
    parts = segments(signal)
    value = np.zeros(len(data), "uint64")
    shift = 0
    for byte, right, count in parts:
        if byte < data.shape[1]:
            chunk = (data[:, byte] >> np.uint8(right)) & np.uint8((1 << count) - 1)
            value |= chunk.astype("uint64") << np.uint64(shift)
        shift += count
    valid = sizes > max(p[0] for p in parts)

    n = signal.length
    if signal.is_float:
        if n == 32:
            return Decoded(value.astype("uint32").view("float32").astype("float64"), valid)
        if n == 16:
            return Decoded(value.astype("uint16").view("float16").astype("float64"), valid)
        return Decoded(value.view("float64"), valid)
    if signal.is_signed:
        signed = value.view("int64")
        if n < 64:
            sign = np.int64(1 << (n - 1))
            signed = (signed ^ sign) - sign
        return Decoded(signed, valid)
    return Decoded(value if n == 64 else value.view("int64"), valid)


def raw_range(signal: DbcSignal) -> tuple[int, int]:
    """The lowest and the highest value of a whole number, before scaling."""
    n = signal.length
    return (-(1 << (n - 1)), (1 << (n - 1)) - 1) if signal.is_signed else (0, (1 << n) - 1)


def write_raw(signal: DbcSignal, data: np.ndarray, rows: np.ndarray, raw: np.ndarray) -> None:
    """The other way round of `raw_values`: puts a value into each of these rows of `data`, which
    must be long enough for the signal. The type of `raw` is as in `raw_values`."""
    if signal.is_float:
        kind = {16: "2", 32: "4", 64: "8"}[signal.length]
        with np.errstate(over="ignore"):
            bits = raw.astype(f"float{8 * int(kind)}").view(f"uint{8 * int(kind)}")
        raw = bits.astype("uint64")
    else:
        raw = raw.astype("uint64")  # of a negative number: its two's complement
    for byte, right, count in segments(signal):
        mask = (1 << count) - 1
        part = ((raw & np.uint64(mask)).astype("uint8") << np.uint8(right)).astype("uint8")
        data[rows, byte] = data[rows, byte] & np.uint8(0xFF ^ mask << right) | part
        raw = raw >> np.uint64(count)


def decode_message(message: Message, payloads: list[bytes]) -> dict[str, Decoded]:
    """Physical values of every signal. Frames that are too short, or that carry
    another multiplexer value, are marked invalid instead of getting a made-up value."""
    return decode_matrix(message, *payload_matrix(payloads, message.length))


def presence(message: Message, raw: dict[str, Decoded], n: int) -> Callable[[str], np.ndarray]:
    """Tells which of the `n` frames carry a signal. `raw` has at least the multiplexers."""
    by_name = {s.name: s for s in message.signals}
    active: dict[str, np.ndarray] = {}

    def is_active(name: str) -> np.ndarray:
        if name not in active:
            signal = by_name[name]
            valid = np.ones(n, bool)
            if signal.multiplexer_ids and signal.multiplexer_signal in by_name:
                parent = signal.multiplexer_signal
                valid = (
                    raw[parent].valid
                    & is_active(parent)
                    & np.isin(raw[parent].values, list(signal.multiplexer_ids))
                )
            active[name] = valid
        return active[name]

    return is_active


def decode_matrix(message: Message, data: np.ndarray, sizes: np.ndarray) -> dict[str, Decoded]:
    """The same for the output of `payload_matrix`."""
    raw = {s.name: raw_values(s, data, sizes) for s in message.signals}
    is_active = presence(message, raw, len(data))
    result = {}
    for signal in message.signals:
        name = signal.name
        values = raw[name].values
        if signal.scale != 1 or signal.offset != 0:
            if (
                float(signal.scale).is_integer()
                and float(signal.offset).is_integer()
                and values.dtype == "int64"
                and signal.length <= 32
            ):
                values = values * int(signal.scale) + int(signal.offset)
            else:
                values = values * float(signal.scale) + float(signal.offset)
        present = is_active(name)
        multiplexed = present if signal.multiplexer_ids else None
        result[name] = Decoded(values, raw[name].valid & present, multiplexed, raw[name].values)
    return result
