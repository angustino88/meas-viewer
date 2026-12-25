"""Invented diagnostics over Ethernet (DoIP): a tester and two ECUs behind a gateway, in one TCP
connection."""

import struct
from collections.abc import Callable
from pathlib import Path

from app.samples_network import ARP, write_events
from app.samples_uds import VIN

TESTER, ENGINE, BRAKES, SILENT, EVERYONE = 0x0E80, 0x1001, 0x1002, 0x1003, 0xE400
PORT, MOST = 13400, 1460  # bytes in one TCP segment

NAMES = """\
type,id,ecu,name,length,factor,offset,unit,signed
DID,0xF189,,Software version,4,,,,
DID,0xF40C,0x1001,Engine speed,2,0.25,0,rpm,no
DID,0xF40D,0x1001,Vehicle speed,1,1,0,km/h,no
DTC,P0301,,Cylinder 1 misfire,,,,,
DTC,P0100,,Air mass sensor circuit,,,,,
DTC,C0030-62,0x1002,Brake pressure signals do not agree,,,,,
"""


def packet(kind: int, content: bytes, version: int = 2) -> bytes:
    return struct.pack(">BBHI", version, version ^ 0xFF, kind, len(content)) + content


def diagnostic(source: int, target: int, message: bytes, kind: int = 0x8001) -> bytes:
    return packet(kind, struct.pack(">HH", source, target) + message)


def tcp(asks: bool, sequence: int, data: bytes, flags: int = 0x18, client: int = 50123) -> bytes:
    """An Ethernet frame from the tester to the vehicle, or back."""
    ports = (client, PORT) if asks else (PORT, client)
    head = struct.pack(">HHIIBBHHH", *ports, sequence & 0xFFFFFFFF, 0, 5 << 4, flags, 65535, 0, 0)
    ends = (b"\xc0\0\2\x0a", b"\xc0\0\2\1")
    source, target = ends if asks else ends[::-1]
    size = 20 + len(head) + len(data)
    ip = struct.pack(">BBHHHBBH4s4s", 0x45, 0, size, 1, 0, 64, 6, 0, source, target)
    macs = bytes.fromhex("020000000001 020000000002" if asks else "020000000002 020000000001")
    return (macs + b"\x08\0" + ip + head + data).ljust(60, b"\0")


class Talk:
    """Both directions of the connection."""

    def __init__(self) -> None:
        self.frames: list[tuple[float, bytes]] = []
        self._next = {True: 1000, False: 0xFFFFFE00}  # the second one begins again at 0 soon

    def begin(self, t: float) -> None:
        for asks, flags, wait in ((True, 0x02, 0), (False, 0x12, 0.001)):
            self.frames.append((t + wait, tcp(asks, self._next[asks], b"", flags)))
            self._next[asks] += 1

    def send(self, t: float, asks: bool, data: bytes, lost: int = -1, twice: bool = False) -> float:
        """Returns when its last frame ends. `lost`: this frame is not in the recording."""
        for i, at in enumerate(range(0, len(data), MOST)):
            frame = tcp(asks, self._next[asks] + at, data[at : at + MOST])
            if i != lost:
                self.frames += [(t, frame)] + [(t + 0.0002, frame)] * twice
            t += 0.0004
        self._next[asks] += len(data)
        return t - 0.0004


# When, with whom, the request, and what comes after how many milliseconds
_TALK = [
    (2.5, ENGINE, "22F190", [(9, f"62F190{VIN.hex()}")]),
    (2.8, BRAKES, "22F190", [(7, f"62F190{VIN.hex()}")]),
    (3.1, ENGINE, "22F189", [(8, f"62F189{b'0512'.hex()}")]),
    (3.4, BRAKES, "22F19E", [(5, "7F2231")]),
    (4.0, ENGINE, "1902FF", [(15, "7F1978"), (420, "5902FF" + "0301002F" + "01000028")]),
    (4.8, BRAKES, "1902FF", [(8, "5902FF" + "4030622F")]),
    (5.4, ENGINE, "14FFFFFF", [(9, "7F1478"), (260, "54")]),
    (6.2, ENGINE, "1902FF", [(8, "5902FF")]),
    (16.5, ENGINE, "1902FF", [(8, "5902FF" + "0301002F")]),
    (18.0, BRAKES, "1002", [(12, "5002003201F4")]),
    (18.4, BRAKES, "34004400010000000020E0", [(10, "74200FFE")]),
    (18.6, BRAKES, "3601" + "A5" * 4092, [(14, "7601")]),
    (18.8, BRAKES, "3602" + "A5" * 4092, [(14, "7602")]),
    (19.2, BRAKES, "37", [(9, "77")]),
    (19.5, BRAKES, "1101", [(9, "5101")]),
]  # fmt: skip


def frames(drive: Callable[[float], tuple[float, float]]) -> list[tuple[float, bytes]]:
    """`drive`: engine speed and vehicle speed at a time."""
    talk = Talk()
    talk.frames.append((0, ARP))
    h = bytes.fromhex
    events: list[tuple[float, int, str, list[tuple[float, str]]]] = list(_TALK)
    for i in range(45):
        t = 7 + i / 5
        rpm, speed = drive(t)
        answer = f"62F40C{round(rpm * 4):04X}F40D{round(speed):02X}"
        events.append((t, ENGINE, "22F40CF40D", [(6, answer)]))
    talk.begin(1.0)
    talk.send(1.1, True, packet(0x0005, h("0E8000 00000000")))
    talk.send(1.103, False, packet(0x0006, h("0E80 1000 10 00000000")))

    # To all ECUs at once. Both answers are in the same frame.
    talk.send(2.0, True, diagnostic(TESTER, EVERYONE, h("1003")))
    talk.send(2.001, False, diagnostic(EVERYONE, TESTER, b"\0", 0x8002))
    answers = (diagnostic(x, TESTER, h("5003003201F4")) for x in (ENGINE, BRAKES))
    talk.send(2.009, False, b"".join(answers))
    alive = [(2.2 + 2 * i, EVERYONE, "3E80", []) for i in range(9)]
    for start, ecu, request, answers in sorted([*events, *alive]):
        t = talk.send(start, True, diagnostic(TESTER, ecu, h(request)), twice=start == 3.1)
        talk.send(t + 0.001, False, diagnostic(ecu, TESTER, b"\0", 0x8002))
        for wait, answer in answers:
            t = talk.send(t + wait / 1000, False, diagnostic(ecu, TESTER, h(answer)))
    # The gateway cannot reach this one.
    talk.send(20.0, True, diagnostic(TESTER, SILENT, h("22F190")))
    talk.send(20.002, False, diagnostic(SILENT, TESTER, b"\6", 0x8003))
    # The logger has missed a frame of this long answer.
    talk.send(21.0, True, diagnostic(TESTER, BRAKES, h("23240001A0000BB8")))
    talk.send(21.012, False, diagnostic(BRAKES, TESTER, b"\x63" + bytes(3000)), lost=1)
    talk.send(21.5, True, diagnostic(TESTER, BRAKES, h("22F18C")))
    talk.send(21.508, False, diagnostic(BRAKES, TESTER, h("62F18C") + b"SN-000815"))
    return talk.frames


def write_log(path: Path, start: float, drive: Callable[[float], tuple[float, float]]) -> None:
    write_events(path, [(t, "ethernet", (frame,)) for t, frame in frames(drive)], start)
