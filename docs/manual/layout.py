"""Writes layout.blf into a folder: a tester reads a DID of an invented ECU, whose data have a
layout with bits. ../example/diagnostics_layout.csv describes it.
Used as `python layout.py folder`."""

import math
import sys
from pathlib import Path

import can


def data(i: int) -> bytes:
    speed = 4 * round(1800 + 900 * math.sin(i / 8))
    state = 8 << 4 | (1 + i // 20) << 1 | 1  # oil level, gear and ignition
    voltage = 14100 + 10 * (i % 5)
    torque = round(600 + 900 * math.cos(i / 8))
    return (
        speed.to_bytes(2)
        + bytes([state])
        + voltage.to_bytes(2, "little")
        + torque.to_bytes(2, signed=True)
    )


def main(folder: Path) -> None:
    with can.BLFWriter(str(folder / "layout.blf")) as file:

        def send(t: float, sender: int, content: bytes) -> None:
            file.on_message_received(
                can.Message(
                    timestamp=1_700_000_000 + t,
                    arbitration_id=sender,
                    is_extended_id=False,
                    data=content.ljust(8, b"\xcc"),
                    channel=0,
                )
            )

        for i in range(60):
            t, answer = i / 5, bytes.fromhex("62F500") + data(i)
            send(t, 0x7E0, bytes.fromhex("0322F500"))
            send(t + 0.008, 0x7E8, bytes([0x10, len(answer)]) + answer[:6])
            send(t + 0.009, 0x7E0, bytes.fromhex("300000"))
            send(t + 0.010, 0x7E8, bytes([0x21]) + answer[6:])


main(Path(sys.argv[1]))
