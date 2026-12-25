"""Invented diagnostics: a workshop tester that talks to four ECUs. `samples.py` puts it among the
other messages of a log."""

from collections.abc import Callable, Iterator

ENGINE, BRAKES, SILENT = (0x7E0, 0x7E8), (0x712, 0x77C), (0x7E3, 0x7EB)
GATEWAY = (0x18DA10F1, 0x18DAF110)  # on CAN 2, with CAN FD
EVERYONE = 0x7DF

# Names for them, as a user would write them
NAMES = """\
type,id,ecu,name,length,factor,offset,unit,signed
DID,0xF187,,Part number,11,,,,
DID,0xF189,,Software version,4,,,,
DID,0xF198,,Workshop,,,,,
DID,0xF40C,0x7E8,Engine speed,2,0.25,0,rpm,no
DID,0xF40D,0x7E8,Vehicle speed,1,1,0,km/h,no
DID,0x0142,0x77C,Test valve,1,,,,
DTC,P0301,,Cylinder 1 misfire,,,,,
DTC,P0100,,Air mass sensor circuit,,,,,
DTC,P0420,,Catalyst efficiency too low (bank 1),,,,,
DTC,P0442,,Small leak in the fuel vapour system,,,,,
DTC,P0171-13,,Mixture too lean (bank 1),,,,,
DTC,U0100,,No messages from another ECU,,,,,
DTC,C0123,,Front left wheel speed sensor,,,,,
DTC,C0030-62,0x77C,Brake pressure signals do not agree,,,,,
DTC,C0031-04,0x77C,Memory of the brake ECU,,,,,
"""

VIN = b"XMD000SAMPLE00001"
CODES = (
    "030100", "010000", "C10000", "412311", "044200", "C12183", "042000", "900A49", "017113",
    "C14087", "056200", "010162",
)  # fmt: skip
STATES = (0x2F, 0x28, 0x2F, 0x08, 0x24, 0x28, 0x50, 0x40, 0x50, 0x40, 0x50, 0x00)

Frame = tuple[float, int, int, bool, bytes]  # as the events of `samples.can_messages`


def _dtcs(mask: int, only: str = "") -> str:
    found = zip(CODES, STATES, strict=True)
    return "".join(f"{c}{state:02X}" for c, state in found if state & mask and only in c)


def segments(data: bytes, fd: bool = False) -> list[bytes]:
    """The frames of a message, as ISO 15765-2 says."""
    most = 64 if fd else 8
    if len(data) < 8:
        return [(bytes([len(data)]) + data).ljust(8, b"\xcc")]
    if fd and len(data) <= 62:
        return [_full(bytes([0, len(data)]) + data)]
    result = [bytes([0x10 | len(data) >> 8, len(data) & 0xFF]) + data[: most - 2]]
    for i, at in enumerate(range(most - 2, len(data), most - 1), 1):
        result.append(_full(bytes([0x20 | i & 0xF]) + data[at : at + most - 1]))
    return result


def _full(frame: bytes) -> bytes:
    size = next(n for n in (8, 12, 16, 20, 24, 32, 48, 64) if n >= len(frame))
    return frame.ljust(size, b"\xcc")


# When, with whom, the request, and what comes after how many milliseconds
_ENGINE = [
    (10.0, "1003", [(8, "5003003201F4")]),
    (10.3, "22F190", [(12, f"62F190{VIN.hex()}")]),
    (10.6, "22F187F189", [(14, f"62F187{b'00A-906-023'.hex()}F189{b'0412'.hex()}")]),
    (10.9, "22F40C", [(9, "62F40C1AF8")]),
    (11.2, "190108", [(10, "5901FF010005")]),
    (11.5, "190208", [(15, f"5902FF{_dtcs(0x08)}")]),
    (12.0, "1902FF", [(20, "7F1978"), (870, f"5902FF{_dtcs(0xFF)}")]),
    (13.5, "190403010001", [(18, "5904030100" + "2F" + "0101F40C1AF8")]),
    (13.8, "1904030100FF", [(18, "5904030100" + "2F" + "0102F40C1AF8F40D55")]),
    (14.1, "190603010001", [(16, "5906030100" + "2F" + "01030A0C")]),
    (14.4, "191403", [(6, "7F1913")]),
    (15.0, "2701", [(11, "67015A3C71E8")]),
    (15.2, "270211223344", [(12, "7F2735")]),
    (15.6, "2701", [(11, "67019B04D2F6")]),
    (15.8, "2702C4A19E07", [(13, "6702")]),
    (16.2, "2EF198" + b"SHOP-0042".hex(), [(30, "6EF198")]),
    (16.6, "31010203", [(21, "7F3178"), (400, "7101020300")]),
    (17.6, "31030203", [(12, "710302030001F4")]),
    (17.9, "190201", [(12, f"5902FF{_dtcs(0x01, 'C10000')}")]),
    (18.2, "14FFFFFF", [(9, "7F1478"), (310, "54")]),
    (19.0, "1902FF", [(14, "5902FF")]),
    (19.6, "1101", [(10, "5101")]),
    # After some time, one of the DTCs is there again.
    (26.0, "1902FF", [(13, "5902FF" + "03010050" + "01000050")]),
    (27.0, "1902FF", [(13, "5902FF" + "03010026" + "01000050")]),
    (28.0, "190209", [(13, "5902FF" + "0301002F")]),
]
_BRAKES = [
    (22.0, "1003", [(7, "5003003200C8")]),
    (22.3, "22F190", [(9, f"62F190{VIN.hex()}")]),
    (22.6, "22F19E", [(6, "7F2231")]),
    (22.9, "19022F", [(12, "5902FF4030622F" + "4031042F" + "C1210028")]),
    (23.4, "2F0142030101", [(9, "6F01420301")]),
    (24.2, "2F014200", [(9, "6F014200")]),
    (24.8, "190A", [(12, "590AFF" + "".join(f"4{i:03X}0050" for i in range(24)))]),
]
_GATEWAY = [
    (29.0, "1917FF18", [(12, "591718FF" + "D0210A28")]),  # a memory of the maker
    (30.0, "1002", [(25, "7F1078"), (480, "5002003201F4")]),
    (31.0, "2711", [(12, "67110123456789ABCDEF")]),
    (31.2, "2712FEDCBA9876543210", [(14, "6712")]),
    (31.6, "3101FF004400010000", [(20, "7F3178"), (900, "7101FF0000")]),
    (33.0, "34004400010000000003F0", [(16, "74200082")]),
    *((33.2 + i / 10, f"36{i + 1:02X}" + "A5" * 126, [(9, f"76{i + 1:02X}")]) for i in range(8)),
    (34.2, "37", [(12, "77")]),
    (34.5, "3101FF01", [(60, "7101FF0100")]),
    (35.0, "1101", [(10, "5101")]),
]


def _live_values(drive: Callable[[float], tuple[float, float]]) -> list[tuple]:
    """The tester shows engine speed and vehicle speed for some seconds."""
    talk = []
    for i in range(28):
        start = 20.2 + i / 5
        rpm, speed = drive(start)
        answer = f"62F40C{round(rpm * 4):04X}F40D{round(speed):02X}"
        talk.append((start, "22F40CF40D", [(9, answer)]))
    return talk


def frames(drive: Callable[[float], tuple[float, float]]) -> Iterator[Frame]:
    """`drive`: engine speed and vehicle speed at a time."""
    engine = sorted([*_ENGINE, *_live_values(drive)])
    events: list[Frame] = []

    def send(t: float, channel: int, sender: int, receiver: int, data: bytes) -> float:
        extended = sender > 0x7FF
        parts = segments(data, extended)
        for i, part in enumerate(parts):
            events.append((t, channel, sender, extended, part))
            t += 0.001
            if i == 0 and len(parts) > 1:
                go_on = bytes([0x30, 0, 0]).ljust(8, b"\xcc")
                events.append((t, channel, receiver, extended, go_on))
                t += 0.001
        return t - 0.001

    talks = ((0, ENGINE, engine), (0, BRAKES, _BRAKES), (1, GATEWAY, _GATEWAY))
    for channel, (request_id, response_id), talk in talks:
        for start, request, answers in talk:
            t = send(start, channel, request_id, response_id, bytes.fromhex(request))
            for wait, answer in answers:
                t = send(t + wait / 1000, channel, response_id, request_id, bytes.fromhex(answer))
    for start in (21.0, 21.4):
        send(start, 0, *SILENT, bytes.fromhex("22F190"))
    # To all ECUs at once. Two of them answer.
    send(9.5, 0, EVERYONE, 0, bytes.fromhex("1001"))
    for wait, (_, response_id) in ((0.008, ENGINE), (0.011, BRAKES)):
        send(9.5 + wait, 0, response_id, EVERYONE, bytes.fromhex("5001003201F4"))
    for i in range(16):
        send(9.7 + 2 * i, 0, EVERYONE, 0, bytes.fromhex("3E80"))
    events.sort(key=lambda e: e[0])
    # The logger has missed one frame of a long answer.
    events.remove(next(e for e in events if e[0] > 24.8 and e[2] == BRAKES[1] and e[4][0] == 0x27))
    return iter(events)
