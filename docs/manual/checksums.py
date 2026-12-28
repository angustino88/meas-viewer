"""Writes checksums.blf and checksums.dbc into a folder: messages of an invented supplier, whose
checksum no standard has. Used as `python checksums.py folder`."""

import random
import sys
from pathlib import Path

import can

# The checksum adds the half bytes and a Data ID that each message has.
OWN = {"DoorStatus": 0x21, "MirrorStatus": 0x35, "SeatStatus": 0x48, "WiperStatus": 0x5C}
OWN |= {"LampStatus": 0x63, "WindowStatus": 0x7A, "HornStatus": 0x86}
OTHER = ("ClimateStatus", "RadioStatus")  # only the bytes, without a Data ID
SECONDS = 20


def checksum(data: bytes, data_id: int | None) -> int:
    if data_id is None:
        return sum(data) & 0xFF
    return (sum((x & 15) + (x >> 4) for x in data) + data_id & 0xFF) ^ 0x5A


def main(folder: Path) -> None:
    names = [*OWN, *OTHER]
    dbc = ['VERSION ""', "NS_ :", "BS_:", "BU_: Body"]
    for i, name in enumerate(names):
        short = name.removesuffix("Status")
        dbc += [
            f"BO_ {0x610 + i} {name}: 8 Body",
            f' SG_ {short}Checksum : 0|8@1+ (1,0) [0|255] "" Vector__XXX',
            f' SG_ {short}State : 8|8@1+ (1,0) [0|255] "" Vector__XXX',
            f' SG_ {short}Value : 16|16@1+ (1,0) [0|65535] "" Vector__XXX',
        ]
    (folder / "checksums.dbc").write_text("\n".join(dbc) + "\n")
    rng = random.Random(1)
    with can.BLFWriter(str(folder / "checksums.blf")) as file:
        for step in range(SECONDS * 20):
            for i, name in enumerate(names):
                data = rng.randbytes(3) + bytes(4)
                message = can.Message(
                    timestamp=1_700_000_000 + step * 0.05 + i * 0.001,
                    arbitration_id=0x610 + i,
                    is_extended_id=False,
                    data=bytes([checksum(data, OWN.get(name))]) + data,
                    channel=0,
                )
                file.on_message_received(message)


main(Path(sys.argv[1]))
