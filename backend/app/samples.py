"""Synthetic sample files: python -m app.samples <folder> [--seconds 120]

They contain no real vehicle data, so they are safe to share and commit.
"""

import argparse
import struct
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from math import ceil
from pathlib import Path

import can
import cantools
import numpy as np
from asammdf import MDF, Source
from asammdf import Signal as MdfSignal
from can.io.blf import (
    CAN_ERROR_EXT,
    CAN_ERROR_EXT_STRUCT,
    CAN_FD_MESSAGE_64,
    CAN_FD_MSG_64_STRUCT,
    CAN_MESSAGE2,
    CAN_MSG_STRUCT,
)

from app import (
    samples_car,
    samples_cdd,
    samples_doip,
    samples_functions,
    samples_network,
    samples_odx,
    samples_sensors,
    samples_traffic,
    samples_uds,
    samples_video,
)
from app.samples_sight import AXLE, HEIGHTS, RANGE, sight

START = datetime(2026, 12, 22, 8, 0, 0, tzinfo=UTC)

# The log differs from it in two ways: Diagnostics is sent every 100 ms, and ClimateStatus never.
DBC = """VERSION ""

NS_ :

BS_:

BU_: ECM TCM BCM

BO_ 256 EngineStatus: 8 ECM
 SG_ EngineSpeed : 0|16@1+ (0.25,0) [0|16383.75] "rpm" TCM
 SG_ ThrottlePos : 16|8@1+ (0.4,0) [0|102] "%" TCM
 SG_ EngineTorque : 24|12@1- (0.5,0) [-1024|1023.5] "Nm" TCM
 SG_ CoolantTemp : 40|8@1+ (1,-40) [-40|215] "degC" TCM
 SG_ EngineState : 48|3@1+ (1,0) [0|7] "" TCM

BO_ 512 VehicleMotion: 8 BCM
 SG_ VehicleSpeed : 7|16@0+ (0.01,0) [0|655.35] "km/h" ECM
 SG_ LongAccel : 23|16@0- (0.001,0) [-32|32] "m/s2" ECM
 SG_ BrakeActive : 39|1@0+ (1,0) [0|1] "" ECM
 SG_ Gear : 38|4@0+ (1,0) [0|15] "" ECM

BO_ 768 Diagnostics: 8 ECM
 SG_ Page M : 0|8@1+ (1,0) [0|255] "" TCM
 SG_ OilTemp m0 : 8|8@1+ (1,-40) [-40|215] "degC" TCM
 SG_ OilPressure m0 : 16|16@1+ (0.1,0) [0|6553.5] "kPa" TCM
 SG_ BatteryVoltage m1 : 8|16@1+ (0.001,0) [0|65.535] "V" TCM

BO_ 1024 SteeringAngle: 8 BCM
 SG_ SteeringCRC : 0|8@1+ (1,0) [0|255] "" ECM
 SG_ AliveCounter : 8|4@1+ (1,0) [0|14] "" ECM
 SG_ Angle : 16|16@1- (0.1,0) [-780|780] "deg" ECM
 SG_ AngleState : 32|2@1+ (1,0) [0|3] "" ECM

BO_ 1280 BatteryStatus: 32 BCM
 SG_ BatteryCRC : 0|16@1+ (1,0) [0|65535] "" ECM
 SG_ BatteryCounter : 16|8@1+ (1,0) [0|255] "" ECM
 SG_ PackCurrent : 24|16@1- (0.1,0) [-1000|1000] "A" ECM
 SG_ PackVoltage : 40|16@1+ (0.01,0) [0|600] "V" ECM
 SG_ ChargeLevel : 56|8@1+ (0.5,0) [0|100] "%" ECM

BO_ 1536 ClimateStatus: 8 BCM
 SG_ CabinTemp : 0|8@1+ (0.5,-40) [-40|87.5] "degC" ECM

CM_ BO_ 256 "Speed, load and temperature of the engine";
CM_ BO_ 768 "Slow values, one page after the other";
CM_ BO_ 1024 "Angle of the steering wheel, protected with E2E profile 1";

BA_DEF_ BO_ "GenMsgCycleTime" INT 0 65535;
BA_DEF_DEF_ "GenMsgCycleTime" 0;
BA_ "GenMsgCycleTime" BO_ 256 10;
BA_ "GenMsgCycleTime" BO_ 512 20;
BA_ "GenMsgCycleTime" BO_ 768 50;
BA_ "GenMsgCycleTime" BO_ 1024 20;
BA_ "GenMsgCycleTime" BO_ 1280 50;
BA_ "GenMsgCycleTime" BO_ 1536 500;

VAL_ 1024 AngleState 0 "OK" 1 "Calibrating" 3 "Invalid" ;
VAL_ 256 EngineState 0 "Off" 1 "Cranking" 2 "Running" 3 "Stopping" ;
VAL_ 512 BrakeActive 0 "Released" 1 "Pressed" ;
VAL_ 512 Gear 0 "N" 1 "D1" 2 "D2" 3 "D3" 4 "D4" 5 "D5" 6 "D6" 14 "R" 15 "P" ;
"""

J1939_ID = 0x0CF00400 | 0x80000000
J1939_DBC = f"""VERSION ""

BU_: Engine

BO_ {J1939_ID} EEC1: 8 Engine
 SG_ EngineSpeed : 24|16@1+ (0.125,0) [0|8031.875] "rpm" Engine
 SG_ DriverDemandTorque : 8|8@1+ (1,-125) [-125|125] "%" Engine

BA_DEF_ BO_ "VFrameFormat" ENUM "StandardCAN","ExtendedCAN","reserved","J1939PG";
BA_DEF_DEF_ "VFrameFormat" "J1939PG";
BA_ "VFrameFormat" BO_ {J1939_ID} 3;
"""


def drive(t: np.ndarray) -> dict[str, np.ndarray]:
    """A simple drive: accelerate, cruise, brake, repeat."""
    phase = (t % 60) / 60
    speed = 90 * np.interp(phase, [0, 0.05, 0.4, 0.7, 0.9, 1], [0, 0, 1, 1.1, 0, 0])
    accel = np.gradient(speed, t) / 3.6 if len(t) > 1 else np.zeros_like(t)
    gear = np.digitize(speed, [1, 15, 30, 48, 66, 85])
    ratio = np.array([0, 130, 78, 54, 42, 34, 28])[gear]
    rpm = np.maximum(800, speed * ratio) + 12 * np.sin(2 * np.pi * 3 * t)
    rpm = np.where(t < 1, 200 * t, rpm)
    throttle = np.clip(accel * 28 + speed * 0.12 + 4, 0, 100)
    return {
        "speed": np.maximum(speed, 0),
        "accel": accel,
        "gear": gear,
        "rpm": rpm,
        "throttle": throttle,
        "torque": np.clip(throttle * 3 - 40, -60, 320),
        "coolant": 90 - 65 * np.exp(-t / 90),
        "brake": (accel < -0.8).astype("uint8"),
        "state": np.where(t < 0.5, 0, np.where(t < 1.5, 1, 2)).astype("uint8"),
    }


def driven(t: float) -> tuple[float, float]:
    """Engine speed and vehicle speed at a time, as they are in the messages."""
    d = drive(np.arange(0, 120, 0.01))
    i = round(t * 100)
    return float(d["rpm"][i]), float(d["speed"][i])


def write_mf4(path: Path, seconds: float, frames: bool = False) -> None:
    """`frames`: as from a data logger that writes the frames of its buses into the same file"""
    mdf = MDF(version="4.10")
    mdf.start_time = START
    rng = np.random.default_rng(1)

    t = np.arange(0, seconds, 0.01)
    d = drive(t)
    speed_ok = (t % 60 < 25) | (t % 60 > 27)  # a sensor dropout in every cycle
    states = {
        "val_0": 0,
        "text_0": b"Off",
        "val_1": 1,
        "text_1": b"Cranking",
        "val_2": 2,
        "text_2": b"Running",
        "default": b"Unknown",
    }
    mdf.append(
        [
            MdfSignal(d["rpm"].astype("float32"), t, name="EngineSpeed", unit="rpm"),
            MdfSignal(d["torque"].astype("float32"), t, name="EngineTorque", unit="Nm"),
            MdfSignal(d["throttle"].astype("float32"), t, name="ThrottlePos", unit="%"),
            MdfSignal(d["state"], t, name="EngineState", conversion=states),
        ],
        acq_name="Engine 10ms",
    )
    mdf.append(
        [
            MdfSignal(
                d["speed"].astype("float32"),
                t,
                name="VehicleSpeed",
                unit="km/h",
                invalidation_bits=~speed_ok,
            ),
            MdfSignal(d["accel"].astype("float32"), t, name="LongAccel", unit="m/s2"),
            MdfSignal(d["brake"], t, name="BrakeActive"),
        ],
        acq_name="Chassis 10ms",
    )
    slow = np.arange(0, seconds, 1.0)
    mdf.append(
        [
            MdfSignal(drive(slow)["coolant"], slow, name="CoolantTemp", unit="degC"),
            MdfSignal(13.8 + rng.normal(0, 0.05, len(slow)), slow, name="BatteryVoltage", unit="V"),
        ],
        acq_name="Slow 1s",
    )
    # Fast and not aligned to the other groups, with nanosecond offsets.
    fast = np.arange(0, seconds, 0.0005) + 0.000000123
    knock = rng.normal(0, 0.02, len(fast))
    knock[::20011] += 1.5
    mdf.append(
        [MdfSignal(knock.astype("float32"), fast, name="KnockSensor", unit="V")],
        acq_name="Fast 0.5ms",
    )
    if frames:
        append_frames(mdf, can_messages(seconds, 0))
    mdf.save(path, overwrite=True, compression=2)
    mdf.close()


def append_frames(mdf: MDF, messages: Iterable[can.Message]) -> None:
    """A group for each bus, and one for error frames, as ASAM describes them for MDF 4"""
    groups: dict[tuple[str, int], list[can.Message]] = {}
    for x in messages:
        kind = "CAN_ErrorFrame" if x.is_error_frame else "CAN_DataFrame"
        groups.setdefault((kind, x.channel + 1), []).append(x)
    for (kind, channel), found in groups.items():
        width = max(len(x.data) for x in found)
        columns = {
            "BusChannel": ("u1", [channel] * len(found)),
            "ID": ("<u4", [x.arbitration_id for x in found]),
            "IDE": ("u1", [x.is_extended_id for x in found]),
            "Dir": ("u1", [not x.is_rx for x in found]),
            "EDL": ("u1", [x.is_fd for x in found]),
            "BRS": ("u1", [x.bitrate_switch for x in found]),
            "DLC": ("u1", [can.util.len2dlc(x.dlc) for x in found]),
            "DataLength": ("u1", [len(x.data) for x in found]),
        }
        if width:
            content = [list(bytes(x.data).ljust(width, b"\0")) for x in found]
            columns["DataBytes"] = (f"({width},)u1", content)
        if kind == "CAN_ErrorFrame":
            columns = {
                "BusChannel": columns["BusChannel"],
                "ErrorType": ("u1", [i % 5 + 1 for i in range(len(found))]),
            }
        rows = np.zeros(len(found), [(f"{kind}.{x}", form) for x, (form, _) in columns.items()])
        for name, (_, values) in columns.items():
            rows[f"{kind}.{name}"] = values
        source = Source(f"CAN{channel}", f"CAN{channel}", "", 2, 2)  # a bus, and CAN
        times = [x.timestamp for x in found]
        signal = MdfSignal(rows, times, name=kind, source=source)
        mdf.append(signal, acq_name=f"CAN{channel}", acq_source=source, common_timebase=True)


def crc8(data: bytes) -> int:
    """As in AUTOSAR E2E profile 1: the polynomial of SAE J1850, but it starts with 0."""
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc << 1) ^ 0x1D if crc & 0x80 else crc << 1
            crc &= 0xFF
    return crc


def steering_frames(seconds: float):
    """A message with a live counter and a checksum, and some faults after 60 s."""
    for i, x in enumerate(np.arange(0, seconds, 0.02)):
        stuck = 70 < x < 70.2
        counter = (3500 if stuck else i) % 15
        angle = int(1200 * np.sin(x / 3))
        state = 3 if 90 < x < 92 else 0
        content = bytes([counter]) + angle.to_bytes(2, "little", signed=True) + bytes([state, 0, 0])
        data = bytes([crc8(b"\x34\x12" + content + b"\0")]) + content + b"\0"
        if 75 < x < 75.1:
            data = data[:2] + bytes([data[2] ^ 0x10]) + data[3:]
        yield x + 0.002, 0, 0x400, False, data


def crc16(data: bytes) -> int:
    """CCITT, as in AUTOSAR E2E profile 5."""
    crc = 0xFFFF
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021 if crc & 0x8000 else crc << 1) & 0xFFFF
    return crc


def battery_frames(seconds: float):
    """CAN FD: 27 bytes with E2E profile 5, filled up to 32. With wrong checksums at 100 s."""
    for i, x in enumerate(np.arange(0, seconds, 0.05)):
        current = int(1500 * np.sin(x / 7))
        content = (
            bytes([i % 256])
            + current.to_bytes(2, "little", signed=True)
            + (40000 - current).to_bytes(2, "little")
            + bytes([int(160 - x / 10)])
        ).ljust(25, b"\0")
        crc = crc16(content + b"\x34\x12").to_bytes(2, "little")
        if 100 < x < 100.2:
            content = content[:3] + bytes([content[3] ^ 1]) + content[4:]
        yield x + 0.003, 0, 0x500, False, (crc + content).ljust(32, b"\xaa")


def can_messages(seconds: float, base: float, more=()):
    db = cantools.database.load_string(DBC, "dbc")
    events = []
    for name, period, offset in (
        ("EngineStatus", 0.01, 0.000200033),
        ("VehicleMotion", 0.02, 0.000400066),
        ("Diagnostics", 0.1, 0.000600099),
    ):
        t = np.arange(0, seconds, period)
        d = drive(t)
        message = db.get_message_by_name(name)
        for i, x in enumerate(t):
            if name == "EngineStatus":
                values = {
                    "EngineSpeed": d["rpm"][i],
                    "ThrottlePos": d["throttle"][i],
                    "EngineTorque": d["torque"][i],
                    "CoolantTemp": d["coolant"][i],
                    "EngineState": int(d["state"][i]),
                }
            elif name == "VehicleMotion":
                values = {
                    "VehicleSpeed": d["speed"][i],
                    "LongAccel": d["accel"][i],
                    "BrakeActive": int(d["brake"][i]),
                    "Gear": int(d["gear"][i]),
                }
            elif i % 2:
                values = {"Page": 1, "BatteryVoltage": 13.8 + 0.1 * np.sin(x)}
            else:
                values = {
                    "Page": 0,
                    "OilTemp": d["coolant"][i] - 5,
                    "OilPressure": 100 + d["rpm"][i] / 20,
                }
            data = message.encode(values, strict=False)
            events.append((x + offset, 0, message.frame_id, False, data))
    # Channel 2: J1939 from two ECUs, and a message that no DBC describes.
    t = np.arange(0, seconds, 0.02)
    rpm = drive(t)["rpm"]
    for i, x in enumerate(t):
        for source, can_id, factor in ((0x00, 0x0CF00400, 1.0), (0x03, 0x0CF00403, 0.5)):
            raw = int(rpm[i] * factor / 0.125)
            data = bytes([0xF0, 125, 125, raw & 0xFF, raw >> 8, 0xFF, 0xFF, 0xFF])
            events.append((x + 0.0007 + source * 1e-4, 1, can_id, True, data))
        if i % 25 == 0:
            events.append((x + 0.0015, 1, 0x3A1, False, bytes([1, 0, 0xFF, i % 256])))
    events.extend(steering_frames(seconds))
    events.extend(battery_frames(seconds))
    events.extend(more)
    events.sort(key=lambda e: e[0])
    for x, channel, can_id, extended, data in events:
        if can_id == 0x200 and 63.2 < x < 63.34:
            continue  # lost frames, for the bus health
        if channel == 1 and 80 < x < 80.2:
            yield can.Message(timestamp=base + x, channel=channel, is_error_frame=True)
            continue
        yield can.Message(
            timestamp=base + x,
            arbitration_id=can_id,
            is_extended_id=extended,
            data=data,
            channel=channel,
            is_fd=len(data) > 8,
            bitrate_switch=len(data) > 8,
            is_rx=channel == 0 or can_id != 0x3A1,
        )


def write_can_log(path: Path, seconds: float, more=()) -> None:
    """`more`: frames as in `can_messages`."""
    # python-can's writer stores float epoch seconds, so sample files are only as
    # precise as that. Real loggers write exact ticks, which the reader keeps.
    with can.Logger(path) as writer:
        errors, states = 0, list(STATES)
        for message in can_messages(seconds, START.timestamp(), more):
            while states and message.timestamp >= START.timestamp() + states[0][0]:
                write_state(writer, *states.pop(0))
            if message.is_error_frame:
                write_error(writer, message, errors)
                errors += 1
            else:
                write_frame(writer, message)


# 500 kbit/s with the sample point at 80%, and 2 Mbit/s at 70%, from a clock of 80 MHz
TIMING, DATA_TIMING = 0x50500250, 0x46140250


def write_frame(writer, message: can.Message) -> None:
    """The way CANoe does it: python-can writes neither the length nor the bit timing."""
    size, extended = len(message.data), 20 * message.is_extended_id
    late = 1 if message.is_rx else 0  # the last bit of a received frame does not count
    can_id = message.arbitration_id | message.is_extended_id << 31
    channel, data = message.channel + 1, bytes(message.data)
    if message.is_fd:
        # About 30 bits are slow. The stuff bits are a guess, they depend on the content.
        fast = 30 + 8 * size + size
        bits, length = 31 + fast, (28 - late) * 2000 + fast * 500
    else:
        bits = 47 + extended + 8 * size + size // 2
        length = (bits - 3 - late) * 2000
    if isinstance(writer, can.ASCWriter):
        text = " ".join(f"{x:02X}" for x in data)
        name = f"{message.arbitration_id:x}{'x' * message.is_extended_id}"
        way = "Rx" if message.is_rx else "Tx"
        if message.is_fd:
            timing = f"{TIMING:x} {DATA_TIMING:x} 0 0"
            line = f"CANFD {channel:>3} {way} {name:>8}  1 0 {can.util.len2dlc(size):x} {size} "
            line += f"{text} {length:>8} {bits:>4} 303000 0 {timing}"
        else:
            line = f"{channel}  {name:<15} {way}   d {size:x} {text}  "
            line += f"Length = {length} BitCount = {bits} ID = {message.arbitration_id}"
            line += "x" * message.is_extended_id
        writer.log_event(line, message.timestamp)
    elif message.is_fd:
        flags = 0x3000  # CAN FD with BRS
        content = CAN_FD_MSG_64_STRUCT.pack(
            channel, can.util.len2dlc(size), size, 0, can_id, length, flags,
            TIMING, DATA_TIMING, 0, 0, bits, not message.is_rx, 0, 0,
        )  # fmt: skip
        writer._add_object(CAN_FD_MESSAGE_64, content + data, message.timestamp)
    else:
        content = CAN_MSG_STRUCT.pack(channel, not message.is_rx, size, can_id, data)
        content += struct.pack("<LBBH", length, bits, 0, 0)
        writer._add_object(CAN_MESSAGE2, content, message.timestamp)


# Time and error counter of the logger on CAN 2, and the state as ASC files have it
STATES = (
    (0.001, 0, "error active"),
    (80.06, 132, "error passive - TxErr: 132 RxErr: 0"),
    (80.15, 0, "busoff"),
    (80.21, 0, "error active"),
)


def write_state(writer, seconds: float, tx_errors: int, text: str) -> None:
    t = START.timestamp() + seconds
    if isinstance(writer, can.ASCWriter):
        writer.log_event(f"CAN 2 Status:chip status {text}", t)
    elif text != "busoff":  # the code that stands for it is not known
        code = 0 if tx_errors else 104
        writer._add_object(31, struct.pack("<HBBL", 2, tx_errors, 0, code), t)


def write_error(writer, message: can.Message, i: int) -> None:
    """The way CANoe does it: python-can writes neither the type nor the identifier."""
    code, extended = (0x82, 0x20A2) if i < 15 else (0xC7, 0x31CA)  # stuff error, ACK error
    channel, can_id = message.channel + 1, 0x0CF00400
    if isinstance(writer, can.ASCWriter):
        text = f"Flags = 0xe CodeExt = {extended:#x} Code = {code:#x} ID = {can_id}x"
        writer.log_event(
            f"{channel}  ErrorFrame {text} DLC = 8 Position = 40 Length = 100000", message.timestamp
        )
    else:
        data = CAN_ERROR_EXT_STRUCT.pack(
            channel, 0, 0xE, code, 40, 8, 100_000, can_id | 1 << 31, extended, b""
        )
        writer._add_object(CAN_ERROR_EXT, data, message.timestamp)


VEHICLE_DBC = """VERSION ""

BU_: ESP GPS RADAR CAMERA CORNER REAR ADAS

BO_ 416 VehicleDynamics: 8 ESP
 SG_ YawRate : 0|16@1- (0.01,0) [-200|200] "deg/s" GPS
 SG_ SteeringWheelAngle : 16|16@1- (0.1,0) [-780|780] "deg" GPS
 SG_ LongAccel : 32|16@1- (0.001,0) [-32|32] "m/s2" GPS
 SG_ LatAccel : 48|16@1- (0.001,0) [-32|32] "m/s2" GPS

BO_ 432 VehicleStatus: 8 ESP
 SG_ VehicleSpeed : 0|16@1+ (0.01,0) [0|400] "km/h" GPS
 SG_ BrakePressed : 16|1@1+ (1,0) [0|1] "" GPS
 SG_ GearPosition : 24|4@1+ (1,0) [0|15] "" GPS
 SG_ BrakePressure : 32|12@1+ (0.1,0) [0|250] "bar" GPS
 SG_ BrakePedalPressure : 48|12@1+ (0.1,0) [0|250] "bar" GPS

BO_ 424 SteeringSensor: 2 ESP
 SG_ SteeringWheelSpeed : 0|16@1- (0.1,0) [-2000|2000] "deg/s" GPS

BO_ 464 WheelSpeeds: 8 ESP
 SG_ WheelSpeedFL : 0|16@1+ (0.01,0) [0|400] "km/h" GPS
 SG_ WheelSpeedFR : 16|16@1+ (0.01,0) [0|400] "km/h" GPS
 SG_ WheelSpeedRL : 32|16@1+ (0.01,0) [0|400] "km/h" GPS
 SG_ WheelSpeedRR : 48|16@1+ (0.01,0) [0|400] "km/h" GPS

BO_ 480 VehicleLights: 2 ESP
 SG_ TurnSignal : 0|2@1+ (1,0) [0|3] "" GPS
 SG_ TurnLampLeft : 2|1@1+ (1,0) [0|1] "" GPS
 SG_ TurnLampRight : 3|1@1+ (1,0) [0|1] "" GPS
 SG_ HazardLights : 4|1@1+ (1,0) [0|1] "" GPS
 SG_ LowBeam : 5|1@1+ (1,0) [0|1] "" GPS
 SG_ HighBeam : 6|1@1+ (1,0) [0|1] "" GPS
 SG_ BrakeLight : 7|1@1+ (1,0) [0|1] "" GPS
 SG_ FogLightFront : 8|1@1+ (1,0) [0|1] "" GPS
 SG_ FogLightRear : 9|1@1+ (1,0) [0|1] "" GPS

BO_ 448 GPS_Position: 8 GPS
 SG_ Latitude : 0|32@1- (1E-007,0) [-90|90] "deg" ESP
 SG_ Longitude : 32|32@1- (1E-007,0) [-180|180] "deg" ESP

"""
_LINE = """BO_ {id} Lane_{side}: 8 CAMERA
 SG_ Lane{side}_Offset : 0|12@1- (0.005,0) [-10|10] "m" ESP
 SG_ Lane{side}_Angle : 12|12@1- (0.0005,0) [-1|1] "rad" ESP
 SG_ Lane{side}_Curvature : 24|16@1- (0.00001,0) [-0.3|0.3] "1/m" ESP
 SG_ Lane{side}_CurvatureRate : 40|12@1- (0.00001,0) [-0.02|0.02] "1/m2" ESP
 SG_ Lane{side}_Range : 52|7@1+ (1,0) [0|127] "m" ESP
 SG_ Lane{side}_Valid : 59|1@1+ (1,0) [0|1] "" ESP

"""
_MORE = """BO_ {id} {name}_Obj{n}: 12 {sender}
 SG_ {name}_Obj{n}_PosX : 0|12@1- (0.05,0) [-102|102] "m" ESP
 SG_ {name}_Obj{n}_PosY : 12|12@1- (0.05,0) [-102|102] "m" ESP
 SG_ {name}_Obj{n}_VelX : 24|12@1- (0.05,0) [-102|102] "m/s" ESP
 SG_ {name}_Obj{n}_VelY : 36|12@1- (0.05,0) [-102|102] "m/s" ESP
 SG_ {name}_Obj{n}_Class : 48|3@1+ (1,0) [0|7] "" ESP
 SG_ {name}_Obj{n}_Valid : 51|1@1+ (1,0) [0|1] "" ESP
 SG_ {name}_Obj{n}_Height : 52|6@1+ (0.1,0) [0|6.3] "m" ESP
 SG_ {name}_Obj{n}_PosZ : 58|6@1- (0.1,0) [-3.2|3.1] "m" ESP
 SG_ {name}_Obj{n}_Heading : 80|10@1- (0.5,0) [-180|180] "deg" ESP
"""
_ZONE = """ SG_ {name}_Obj{n}_Zone : 64|2@1+ (1,0) [0|3] "" ESP
 SG_ {name}_Obj{n}_TTM : 72|8@1+ (0.1,0) [0|25.5] "s" ESP
"""
OBJECTS = 4  # that the camera and the corner radars have in their lists
VEHICLE_DBC += "".join(
    _LINE.format(id=i, side=x) for i, x in enumerate(samples_sensors.LINES, 1312)
)
VEHICLE_DBC += 'VAL_ 432 BrakePressed 0 "Released" 1 "Pressed" ;\n'
VEHICLE_DBC += 'VAL_ 432 GearPosition 0 "N" 1 "D" 14 "R" 15 "P" ;\n'
VEHICLE_DBC += 'VAL_ 480 TurnSignal 0 "Off" 1 "Left" 2 "Right" ;\n'
VEHICLE_DBC += "".join(
    f'VAL_ 480 {name} 0 "Off" 1 "On" ;\n'
    for name in (
        "HazardLights",
        "LowBeam",
        "HighBeam",
        "FogLightFront",
        "FogLightRear",
        "BrakeLight",
    )
)
# More sensors that see the same. x, y and yaw: where they are, from the rear axle, and to
# which side they look.
CAMERA = {
    "name": "Cam",
    "x": 1.9,
    "y": 0.0,
    "z": 0.93,
    "yaw": 0.0,
    "range": 80,
    "half": 50,
    "scale": 1.03,
}
CORNER = {
    "name": "CrFL",
    "x": 3.4,
    "y": 0.8,
    "z": 0.2,
    "yaw": 50.0,
    "range": 50,
    "half": 75,
    "scale": 1.0,
}
REAR = {
    "name": "CrRL",
    "x": -0.8,
    "y": 0.8,
    "z": 0.2,
    "yaw": 130.0,
    "range": 70,
    "half": 75,
    "scale": 1.0,
}
REAR_RIGHT = REAR | {"name": "CrRR", "y": -0.8, "yaw": -130.0}
REARS = {"Left": REAR, "Right": REAR_RIGHT}
MORE = (CAMERA, CORNER, *REARS.values())  # all with a short list
BLIND_SPOT = (-4.5, 1.5, 1.0, 5.0)  # m from the rear axle: from and to, along and to the side
for _first, _sensor, _sender in (
    (1328, CAMERA, "CAMERA"), (1344, CORNER, "CORNER"), (1348, REAR, "REAR"),
    (1352, REAR_RIGHT, "REAR"),
):  # fmt: skip
    VEHICLE_DBC = VEHICLE_DBC.replace("VAL_ ", "\0", 1).replace(
        "\0",
        "".join(
            (_MORE + (_ZONE if _sensor["x"] < 0 else "") + "\n").format(
                id=_first + n,
                n=n + 1,
                name=_sensor["name"],
                sender=_sender,
            )  # fmt: skip
            for n in range(OBJECTS)
        )
        + "VAL_ ",
    )
VEHICLE_DBC += "".join(
    f"VAL_ {first + n} {name}_Obj{n + 1}_Class "
    + " ".join(f'{k} "{v}"' for k, v in samples_sensors.CLASSES.items())
    + " ;\n"
    for first, name in ((1328, "Cam"), (1348, "CrRL"), (1352, "CrRR"))
    for n in range(OBJECTS)
)
VEHICLE_DBC += "".join(
    f'VAL_ {first + n} {name}_Obj{n + 1}_Zone 0 "None" 1 "Blind spot" 2 "Comes closer" ;\n'
    f'VAL_ {first + n} {name}_Obj{n + 1}_TTM 255 "Not available" ;\n'
    for first, name in ((1348, "CrRL"), (1352, "CrRR"))
    for n in range(OBJECTS)
)
VEHICLE_DBC = VEHICLE_DBC.replace(
    "VAL_ ",
    samples_sensors.MESSAGES + samples_functions.MESSAGES + samples_car.MESSAGES + "VAL_ ",
    1,
)
VEHICLE_DBC += samples_sensors.TEXTS + samples_functions.TEXTS + samples_car.TEXTS
WHEELBASE, RATIO = 2.7, 15
YAW_OFFSET = 0.2  # deg/s, as cheap sensors have
TRACK = 1.55  # m between the left and the right wheels
TYRES = {"FL": 1.004, "FR": 0.998, "RL": 1.003, "RR": 0.999}  # they are never equally large


def softly(v: np.ndarray, seconds: float = 0.35) -> np.ndarray:
    """Values for every 10 ms, without the corners: no car changes its acceleration at once."""
    n = round(seconds * 50) * 2 + 1
    for _ in range(2):
        v = np.convolve(np.pad(v, n // 2, mode="edge"), np.ones(n) / n, "valid")
    return np.where(np.abs(v) < 1e-6, 0, v)


def held_on(brake: np.ndarray, seconds: float = 0.5) -> np.ndarray:
    """Without short gaps: nobody lifts the foot just before the car stands."""
    now, found = np.flatnonzero(brake), brake.copy()
    for k in np.flatnonzero((np.diff(now) > 1) & (np.diff(now) < seconds * 100)):
        found[now[k] : now[k + 1]] = True
    return found


def vehicle_drive(t: np.ndarray) -> dict[str, np.ndarray]:
    """Curves, a hard stop, and reversing into a parking space, every 100 s. In SI units."""
    p, grid = t % 100, np.arange(0, 100, 0.01)
    # fmt: off
    speed = softly(np.interp(
        grid,
        [0, 5, 13, 24, 28, 36, 42, 58, 61, 66, 68, 71, 77, 78, 86, 87, 100],
        [0, 0, 14, 14, 7, 7, 15, 15, 8, 8, 0, 0, 0, -1.5, -1.5, 0, 0],
    ))
    wheels = np.radians(np.interp(
        grid,
        [0, 27, 29, 35, 37, 43, 45, 49, 52, 55, 57, 60, 61.5, 65, 67, 76, 77.5, 80.6, 82.4, 86, 90],
        [0, 0, 8, 8, 0, 0, 1.6, 1.6, -1.6, -1.6, 0, 0, -9, -9, 0, 0, 24, 24, -24, -24, 0],
    ))
    # fmt: on
    wheels = softly(wheels, 0.15)  # nor does a hand turn the steering wheel at once
    speed, wheels = (np.interp(p, grid, x) for x in (speed, wheels))
    yaw_rate = speed * np.tan(wheels) / WHEELBASE
    accel = np.gradient(speed, t)
    dt = np.diff(t, prepend=t[0])
    heading = np.radians(60) + np.cumsum(yaw_rate * dt)
    return {
        "speed": speed,
        "wheels": wheels,
        "yaw_rate": yaw_rate,
        "brake": held_on((accel * np.sign(speed) < -0.8) | (speed == 0)),
        "gear": np.where(speed < 0, 14, np.where((p > 88) | (p < 4), 15, 1)),
        "heading": heading,
        "x": np.cumsum(speed * np.cos(heading) * dt),
        "y": np.cumsum(speed * np.sin(heading) * dt),
    }


FLASH = 0.7  # s, from one flash of the turn signal to the next
# Each lamp of the vehicle sample: from and to, in the seconds of each 100 s. It signals before it
# turns, and hazard lights while it parks. The pedestrian who walks across gets a flash.
LAMPS = {
    "left": [(24.5, 35)], "right": [(58.5, 66)], "hazard": [(75, 88)], "low": [(2, 90)],
    "high": [(64.6, 64.9), (65.2, 65.5)],
}  # fmt: skip


def vehicle_lamps(t: np.ndarray, plan: dict[str, list[tuple]]) -> dict[str, np.ndarray]:
    """What the car says about its lamps: the lever, and the lamps themselves, which flash."""
    on, flash = {}, {}
    for name in ("left", "right", "hazard", "low", "high", "fog_front", "fog_rear"):
        on[name] = flash[name] = np.zeros(len(t), bool)
        for start, end in plan.get(name, []):
            now = (t >= start) & (t < end)
            on[name] = on[name] | now
            flash[name] = flash[name] | now & ((t - start) % FLASH < FLASH / 2)
    return {
        "TurnSignal": np.select([on["left"], on["right"]], [1, 2], 0),
        "TurnLampLeft": np.where(on["hazard"], flash["hazard"], flash["left"]),
        "TurnLampRight": np.where(on["hazard"], flash["hazard"], flash["right"]),
        "HazardLights": on["hazard"], "LowBeam": on["low"], "HighBeam": on["high"],
        "FogLightFront": on["fog_front"], "FogLightRear": on["fog_rear"],
        "BrakeLight": np.zeros(len(t), bool),
    }  # fmt: skip


def _slips(p: np.ndarray) -> np.ndarray:
    """How much of its speed the front left wheel loses in the hard stop, where it locks twice."""
    return np.interp(p, [66.3, 66.5, 66.7, 66.9, 67.1, 67.3], [0, 0.7, 0, 0, 0.7, 0])


def vehicle_wheels(
    t: np.ndarray, d: dict[str, np.ndarray], locks: bool = True
) -> dict[str, np.ndarray]:
    """How fast each wheel turns, in m/s. In the hard stop, the front left one locks twice."""
    p, turn = t % 100, d["yaw_rate"]
    found = {}
    for name, tyre in TYRES.items():
        v = d["speed"] - turn * (TRACK / 2 if name[1] == "L" else -TRACK / 2)
        if name[0] == "F":
            v = np.hypot(v, turn * WHEELBASE)
        found[name] = np.abs(v) * tyre
    if locks:
        found["FL"] *= 1 - _slips(p)
    return found


BUMPER = 3.65  # m from the rear axle to the front, where the radar and the camera measure from


def _road(p: np.ndarray, d: dict[str, np.ndarray]) -> tuple[np.ndarray, ...]:
    """Its length, position and direction: where the car drives forwards, and then straight on."""
    ahead = p <= 68
    way = np.cumsum(d["speed"][ahead] * 0.01)
    x, y, turn = d["x"][ahead], d["y"][ahead], d["heading"][ahead]
    more = np.arange(1, 301)
    return (
        np.append(way, way[-1] + more),
        np.append(x, x[-1] + more * np.cos(turn[-1])),
        np.append(y, y[-1] + more * np.sin(turn[-1])),
        np.append(turn, np.full(300, turn[-1])),
    )


def _line(
    i: int, start: float, d: dict, road: tuple, side: float, reach: float = 45
) -> dict[str, float]:
    """What a camera sends about a line of the road ahead: a curve of the third order."""
    way, xs, ys, turn = road
    at = np.linspace(0, reach, 24)
    h = np.interp(start + at, way, turn)
    at, h = (v[np.abs(h - h[0]) < 0.7] for v in (at, h))  # sees not further around a curve
    x = np.interp(start + at, way, xs) - side * np.sin(h) - d["x"][i]
    y = np.interp(start + at, way, ys) + side * np.cos(h) - d["y"][i]
    c, s = np.cos(d["heading"][i]), np.sin(d["heading"][i])
    ahead, left = x * c + y * s - BUMPER, y * c - x * s
    c3, c2, c1, c0 = np.polyfit(ahead, left, 3)
    return {
        "Offset": c0, "Angle": np.arctan(c1), "Curvature": 2 * c2, "CurvatureRate": 6 * c3,
        "Range": max(np.floor(ahead[-1]), 1),
    }  # fmt: skip


def vehicle_traffic(t: np.ndarray, d: dict[str, np.ndarray]) -> list[dict[str, np.ndarray]]:
    """Others on the same road: where they are, and what the radar says about them."""
    n = len(t)
    there = [
        {
            k: np.zeros(n)
            for k in (
                "class",
                "id",
                "x",
                "y",
                "heading",
                "length",
                "width",
                "active",
                "parked",
                "against",
                "side",
                "crosses",
            )
        }
        for _ in range(OBJECTS)
    ]
    for first in range(0, int(t[-1]) + 1, 100):
        now = (t >= first) & (t < first + 100)
        p = t[now] - first
        road, xs, ys, turn = _road(p, {k: v[now] for k, v in d.items()})
        way = np.cumsum(d["speed"][now] * 0.01)
        end = np.interp(min(68, p[-1]), p, way)

        def put(slot, active, along, side, kind, size, number, against=False, parked=False):
            h = np.interp(along, road, turn)  # noqa: B023
            one = there[slot]
            values = {
                "x": np.interp(along, road, xs) - side * np.sin(h),  # noqa: B023
                "y": np.interp(along, road, ys) + side * np.cos(h),  # noqa: B023
                "heading": h + (np.pi if against else 0),
                "class": kind, "length": size[0], "width": size[1], "id": number,
                "against": against, "parked": parked, "side": side,
            }  # fmt: skip
            for name, v in values.items():
                one[name][now] = np.where(active, v, one[name][now])  # noqa: B023
            one["active"][now] = np.where(active, 1, one["active"][now])  # noqa: B023

        def met(when, gap, speed):  # comes towards the car, and is `gap` ahead of it at `when`
            return np.interp(when, p, way) + gap - speed * (p - when)  # noqa: B023

        car, truck = (4.5, 1.8), (10.0, 2.5)
        # The car ahead drives on when the own car becomes slower for the traffic light
        along = way + 14 + d["speed"][now]
        along = np.where(p < 55, along, np.interp(55, p, along) + 15 * (p - 55))
        put(0, (p > 5) & (p < 66), along, 0, 1, car, 11)
        put(1, (p > 14) & (p < 30), met(14, 220, 9), 3.5, 1, (4.2, 1.75), 12, True)
        put(1, (p > 43) & (p < 55), met(43, 200, 8), 3.5, 2, truck, 13, True)
        put(2, (p > 58) & (p < 72), np.full(len(p), end - 4.0), -3.6, 1, car, 14, parked=True)
        put(1, (p > 58) & (p < 86), np.full(len(p), end + 16.0), 3.5, 1, car, 16, True)
        walked = np.clip((p - 64) * 1.2 - 4.5, -4.5, 6)
        put(3, (p > 60) & (p < 72), np.full(len(p), end + 9.0), walked, 3, (0.5, 0.5), 15)
        # Crosses behind the car while it drives backwards, from the right to the left
        behind = (p > 77) & (p < 86)
        put(0, behind, np.full(len(p), end - 19.0), 6 * (p - 82), 1, car, 17)
        there[0]["heading"][now] += np.where(behind, np.pi / 2, 0)
        there[0]["crosses"][now] = behind

    return _measured(t, d, there, 150)


def _vehicle_things(t: np.ndarray, d: dict[str, np.ndarray], traffic: list[dict]):
    """For each round of 100 s: when it is, the car, what is beside the road, and the main ones."""
    for first in range(0, int(t[-1]) + 1, 100):
        now = (t >= first) & (t < first + 100)
        p, own = t[now] - first, {name: v[now] for name, v in d.items()}
        way = np.cumsum(own["speed"] * 0.01)
        road = samples_traffic.Road(p, _road(p, own), way, own)
        things = samples_traffic.things(road, float(np.interp(min(68, p[-1]), p, way)))
        yield now, own, things, [{name: v[now] for name, v in one.items()} for one in traffic]


def vehicle_scenes(t: np.ndarray, d: dict[str, np.ndarray]) -> list[samples_video.Scene]:
    """What there is to see in the drive, for its video. One for each round of 100 s."""
    found, traffic = [], vehicle_traffic(t, d)
    for first in range(0, ceil(t[-1]), 100):
        now = (t >= first) & (t < first + 100)
        p, own = t[now] - first, {name: v[now] for name, v in d.items()}
        way, road = np.cumsum(own["speed"] * 0.01), _road(p, own)
        end = float(np.interp(min(68, p[-1]), p, way))
        beside = samples_traffic.things(samples_traffic.Road(p, road, way, own), end, blind=False)
        main = [{name: v[now] for name, v in one.items()} for one in traffic]
        signs, lights = samples_sensors.stands(p, way)
        lines, edges = samples_sensors.LINES, samples_sensors.EDGES
        found.append(samples_video.Scene(
            t=p, own=own, along=way, road=road, starts=first,
            others=[x for x in main + beside if np.any(x["active"])],
            signs=signs, lights=lights,
            lines=[(side, 2 if name == "Left" else 1) for name, side in lines.items()],
            edges={"Left": (edges["Left"], 3), "Right": (edges["Right"], 1)},
            camera=(CAMERA["x"], CAMERA["z"] + AXLE), place=(end - 16, end - 5, 2.4),
        ))  # fmt: skip
    return found


def vehicle_seen_by(
    t: np.ndarray, d: dict[str, np.ndarray], traffic: list[dict[str, np.ndarray]]
) -> dict[str, list[dict[str, np.ndarray]]]:
    """The short lists of the camera and the corner radars."""
    found = {x["name"]: [seen_by(x, one, t) for one in traffic] for x in MORE}
    for now, own, things, others in _vehicle_things(t, d, traffic):
        for sensor in MORE:
            told = sight([*others, *things], own, sensor)
            for one, x in zip(found[sensor["name"]], told, strict=False):
                one["Valid"][now] &= x["seen"]
    return found


def vehicle_radar(
    t: np.ndarray, d: dict[str, np.ndarray], traffic: list[dict[str, np.ndarray]]
) -> list[dict[str, np.ndarray]]:
    """The whole list of the radar: the others from above, and everything beside the road."""
    parts, told = [], []
    places = samples_sensors.OBJECTS - len(traffic)
    for k, (_, own, things, others) in enumerate(_vehicle_things(t, d, traffic)):
        parts.append(samples_traffic.into_places(things, own, places, k, others=others))
        told.append(sight([*others, *things], own)[: len(traffic)])
    traffic = [
        one | {k: np.concatenate([x[k] for x in about]) for k in ("seen", "guessed", "hidden")}
        for one, about in zip(traffic, zip(*told, strict=True), strict=True)
    ]
    traffic = [one | {"valid": one["valid"] & one["seen"]} for one in traffic]
    more = [
        {k: np.concatenate([x[k] for x in one]) for k in one[0]} for one in zip(*parts, strict=True)
    ]
    found = traffic + _measured(t, d, more, RANGE)
    p, edges = t % 100, samples_sensors.EDGES
    for x in found:
        side, first = x["side"], x["id"] == 11
        # The car ahead is hidden for a moment, and the radar only guesses where it is.
        guessed = np.where(first & (p > 30) & (p < 31.5), p - 30, x["guessed"])
        lane = np.select([p >= 77, np.abs(side) <= 1.75, (side > 0) & (side < edges["Left"]),
                          (side < 0) & (side > edges["Right"])], [0, 1, 2, 3], 4)  # fmt: skip
        x |= {"guessed": guessed, "lane": lane, "selected": first}
    return found


def _measured(t: np.ndarray, d: dict, there: list[dict], reach: float) -> list[dict]:
    """What the radar says about the things at these places."""
    seen = []
    c, s = np.cos(d["heading"]), np.sin(d["heading"])
    for one in there:
        dx, dy = one["x"] - d["x"], one["y"] - d["y"]
        ahead, left = dx * c + dy * s, dy * c - dx * s
        turned = np.angle(np.exp(1j * (one["heading"] - d["heading"])))
        # To the middle of its rear, or of its front when it comes towards the car
        half = one["length"] / 2 * np.where(one["against"] > 0, 1, -1)
        distance = ahead + half * np.cos(turned) - BUMPER
        vx = one["vx"] if "vx" in one else np.gradient(one["x"], t)
        vy = one["vy"] if "vy" in one else np.gradient(one["y"], t)
        valid = (one["active"] > 0) & (distance > 0) & (distance < reach) & (np.abs(left) < 60)
        seen.append(one | {
            "valid": valid, "distance_x": distance, "distance_y": left + half * np.sin(turned),
            "speed_x": np.clip(vx * c + vy * s - d["speed"], -100, 100),
            "ahead": ahead, "left": left, "own": d["speed"],
            "speed_y": np.clip(vy * c - vx * s, -50, 50),
            "turned": np.degrees(turned),
        })  # fmt: skip
    return seen


def seen_by(sensor: dict, one: dict[str, np.ndarray], t: np.ndarray) -> dict[str, np.ndarray]:
    """The same object from another place. In the coordinates of the sensor, to its middle."""
    a = np.radians(sensor["yaw"])
    dx, dy = one["ahead"] - sensor["x"], one["left"] - sensor["y"]
    x, y = dx * np.cos(a) + dy * np.sin(a), dy * np.cos(a) - dx * np.sin(a)
    inside = (np.hypot(x, y) < sensor["range"]) & (
        np.abs(np.degrees(np.arctan2(y, x))) < sensor["half"]
    )
    valid = (one["active"] > 0) & inside
    if sensor is CAMERA:  # loses the car ahead for a moment
        valid &= ~((one["id"] == 11) & (t % 100 > 20) & (t % 100 < 23))
    vx, vy = one["speed_x"], one["speed_y"]
    height = HEIGHTS[one["class"].astype(int)]
    found = {
        "PosX": x * sensor["scale"], "PosY": y,
        "VelX": vx * np.cos(a) + vy * np.sin(a), "VelY": vy * np.cos(a) - vx * np.sin(a),
        "Class": one["class"], "Valid": valid,
        "Height": height, "PosZ": height / 2 - AXLE - sensor["z"],
        "Heading": np.degrees(np.angle(np.exp(1j * (np.radians(one["turned"]) - a)))),
    }  # fmt: skip
    if sensor["x"] < 0:
        back, front, close, wide = BLIND_SPOT
        aside = one["left"] * np.sign(sensor["y"])
        beside = valid & (aside > close) & (aside < wide)
        beside &= one["against"] == 0  # only for those who go the same way
        inside = beside & (one["ahead"] > back) & (one["ahead"] < front)
        time = (back - one["ahead"]) / np.maximum(vx, 1e-3)
        comes = beside & (one["ahead"] <= back) & (time < 4)
        found["Zone"] = np.select([inside, comes], [1, 2], 0)
        found["TTM"] = np.where(comes, time, samples_sensors.NO_TIME)
        # From the car, for its functions. These are not sent.
        found |= {"ahead": one["ahead"], "left": one["left"], "across": vy, "closer": vx,
                  "length": one["length"], "same": one["against"] == 0}  # fmt: skip
    return found


def _seen_messages(i: int, more: dict) -> list[tuple]:
    """What the corner radars send every 50 ms, and the camera every 40 ms."""
    messages = []
    for name, objects in more.items():
        if i % (4 if name == "Cam" else 5) == 0:
            for n, one in enumerate(objects, 1):
                values = {
                    k: float(x[i]) if one["Valid"][i] else 0
                    for k, x in one.items()
                    if k[0].isupper()
                }
                messages.append((
                    0.003 + n * 2e-4, f"{name}_Obj{n}",
                    {f"{name}_Obj{n}_{k}": v for k, v in values.items()},
                ))  # fmt: skip
    return messages


@dataclass
class Moment:
    """What there is to see at one moment, and how the sensors are."""

    road: tuple[np.ndarray, ...]
    along: float  # where the front of the car is on it
    signs: dict[int, dict[str, float]]
    lights: dict[int, dict[str, float]]
    # Without them, the camera sees no road. How far to the left, its type, and how wide the lane is
    lines: dict[str, tuple[float, int, float]]
    edges: dict[str, tuple[float, int]]  # how far to the left, and its type
    limit: tuple[int, int]  # km/h, and where it comes from
    radar: dict[str, float]  # only what is not as usual
    camera: dict[str, float]
    weak: bool = False  # the camera is not as sure as usual
    reach: float = 45  # m, how far the camera sees the lines
    # Only for lines that the car comes close to: whether it is on it, to which side it leaves the
    # lane, and how long it takes
    leaves: dict[str, tuple[int, int, float]] = field(default_factory=dict)
    color: int = 1  # of the lines: white, or yellow


class VehicleWorld:
    """Around the car of the vehicle sample. The same road comes every 100 s."""

    def __init__(self, t: np.ndarray, d: dict, traffic: list[dict]) -> None:
        self.t, self.d, self.traffic = t, d, traffic
        self.parts: dict[int, tuple] = {}

    def _part(self, first: int) -> tuple:
        if first not in self.parts:
            now = slice(first, first + 10_000)
            part = {k: v[now] for k, v in self.d.items()}
            p, way = np.arange(len(part["x"])) * 0.01, np.cumsum(part["speed"] * 0.01)
            road = _road(p, part)
            signs, lights = samples_sensors.stands(p, way)
            camera = samples_sensors.Camera(CAMERA["x"], CAMERA["z"], road, signs, lights)
            camera.look([{k: v[now] for k, v in one.items()} for one in self.traffic], part)
            self.parts[first] = camera, road, way
        return self.parts[first]

    def at(self, i: int) -> Moment:
        p = self.t[i] % 100
        first = i - round(p * 100)
        camera, road, way = self._part(first)
        own = self.d["x"][i], self.d["y"][i], self.d["heading"][i]
        on_road, hot = p < 70, 50 < p < 54
        limit = [v for start, v in samples_sensors.LIMITS if start <= p][-1]
        state = 0 if p < 1 else 2 if hot else 1
        types, edges = {"Left": 2}, {"Left": 3, "Right": 1}
        return Moment(
            road=road,
            along=way[i - first] + BUMPER,
            signs=camera.signs(own, i - first) if on_road else {},
            lights=camera.lights(own, p, i - first) if p < 76 else {},
            lines={k: (v, types.get(k, 1), 3.1 if k == "NextRight" else 3.5)
                   for k, v in samples_sensors.LINES.items()} if on_road else {},
            edges={k: (v, edges[k]) for k, v in samples_sensors.EDGES.items()} if on_road else {},
            limit=(limit, 1 if limit else 0),
            radar={"Radar_Blind": int(86 < p < 92)},
            camera={"Cam_SensorState": state, "Cam_HighTemperature": int(hot),
                    "Cam_ObjectStatus": state, "Cam_Starting": int(p < 1),
                    "Cam_LaneStatus": 3 if p >= 70 else state},
            weak=hot,
        )  # fmt: skip


class Sensors:
    """Everything that the radar and the camera say, besides the objects of the camera."""

    def __init__(self, t: np.ndarray, d: dict, objects: list[dict], db, world) -> None:
        self.t, self.d, self.objects, self.db, self.world = t, d, objects, db, world
        self.count = sum((x["valid"] > 0).astype(int) for x in objects)
        self.frames = []
        for n, one in enumerate(objects, 1):
            now = slice(None, None, 5)
            about = samples_sensors.about(t, one)
            values = {f"Obj{n:02}_{k}": np.where(one["valid"], v, 0)[now] for k, v in about.items()}
            message = db.get_message_by_name(f"Object_{n:02}")
            self.frames.append((message.name, samples_traffic.packed(message, values)))

    def messages(self, i: int) -> list[tuple]:
        found = []
        if i % 5 == 0:  # the radar
            for n, (name, frames) in enumerate(self.frames):
                found.append((0.001 + n * 2e-4, name, frames[i // 5]))
        if i % 10 and i % 4:
            return found
        now = self.world.at(i)
        if i % 10 == 0:
            found.append((0.0027, "RadarHeader", {
                "Radar_ObjNum": int(self.count[i]),
                "Radar_Blind": 0, "Radar_Fail": 0,
                "Radar_AziOutOfSpec": 0, "Radar_OrientYaw": 0.35,
                "Radar_ElevOutOfSpec": 0, "Radar_OrientPitch": -0.15,
                "Radar_ObjListFull": int(self.count[i] == len(self.objects)),
                "Radar_Starting": 0,
            } | now.radar))  # fmt: skip
            usual = {"Cam_HighTemperature": 0, "Cam_Blocked": 0, "Cam_Fail": 0, "Cam_Starting": 0}
            found.append((0.0028, "CameraStatus", usual | now.camera))
            limit, source = now.limit
            found.append((0.0029, "CameraSpeedLimit", {
                "SpeedLimit_Value": limit, "SpeedLimit_Valid": int(limit > 0),
                "SpeedLimit_Source": source, "SpeedLimit_Confidence": 95 if limit else 0,
            }))  # fmt: skip
        if i % 4 == 0:
            found = self._lines(i, now) + found + self._seen_by_camera(i, now)
        return found

    def _lines(self, i: int, now: Moment) -> list[tuple]:
        found = []
        for n, side in enumerate(samples_sensors.LINES):
            line = "Offset Angle Curvature CurvatureRate Range".split()
            values = dict.fromkeys(line, 0) | {"Valid": 0}
            if side in now.lines:
                offset = now.lines[side][0]
                values = _line(i, now.along, self.d, now.road, offset, now.reach) | {"Valid": 1}
                values["CurvatureRate"] = np.clip(values["CurvatureRate"], -0.02, 0.02)
            found.append((
                0.002 + n * 5e-5, f"Lane_{side}",
                {f"Lane{side}_{k}": float(v) for k, v in values.items()},
            ))  # fmt: skip
        return found

    def _seen_by_camera(self, i: int, now: Moment) -> list[tuple]:
        found, edges, weak = [], {}, int(now.weak)
        for late, name, short, ids, seen in (
            (0.0024, "CameraSign", "Sign", samples_sensors.SIGN_IDS, now.signs),
            (0.0027, "CameraLight", "TrafficLight", samples_sensors.LIGHT_IDS, now.lights),
        ):
            for n in range(1, len(ids) + 1):
                one = seen.get(n, {})
                names = [x.name for x in self.db.get_message_by_name(f"{name}_{n}").signals]
                values = {k: float(one.get(k.removeprefix(f"{short}{n}_"), 0)) for k in names}
                found.append((late + n * 5e-5, f"{name}_{n}", values))
        for k, side in enumerate(samples_sensors.LINES, 1):
            names = "Type Color Confidence MarkingWidth Quality LaneWidth RangeStart ID".split()
            line = dict.fromkeys(names, 0)
            if side in now.lines:
                own_lane, (_, kind, width) = not side.startswith("Next"), now.lines[side]
                line = {
                    "Type": kind, "Color": now.color,
                    "Confidence": (96 if own_lane else 80) - 30 * weak, "MarkingWidth": 0.12,
                    "Quality": (3 if own_lane else 2) - weak, "ID": k, "LaneWidth": width,
                    "RangeStart": 1 if own_lane else 3,
                }  # fmt: skip
            nothing = 0, 0, samples_sensors.NO_TIME
            leaves = zip(
                ("Crossing", "DepartureSide", "TLC"), now.leaves.get(side, nothing), strict=True
            )
            values = {f"Lane{side}_{name}": v for name, v in (line | dict(leaves)).items()}
            found.append((0.0023 + k * 1e-5, f"LaneInfo_{side}", values))
        # The last number of the range means that there is no value.
        about = {"Road_Width": 25.5, "Road_Curvature": -0.32768, "Road_Heading": -1.024}
        if now.edges:
            at = now.along
            before, here, after = np.interp([at - 1, at, at + 1], now.road[0], now.road[3])
            about = {"Road_Width": now.edges["Left"][0] - now.edges["Right"][0],
                     "Road_Curvature": (after - before) / 2,
                     "Road_Heading": here - self.d["heading"][i]}  # fmt: skip
        found.append((0.0029, "RoadInfo", about))
        found.append((0.0034, "FreeSpaceStatus", {
            "FreeSpace_Valid": int(bool(now.edges)),
            "FreeSpace_Confidence": 0 if not now.edges else 60 if weak else 92,
        }))  # fmt: skip
        for side in samples_sensors.EDGES:
            c = dict.fromkeys(("C0", "C1", "C2", "C3", "ViewRange", "Valid", "Type"), 0)
            edges[side] = {}
            if side in now.edges:
                offset, kind = now.edges[side]
                one = _line(i, now.along, self.d, now.road, offset, now.reach)
                c = {"C0": one["Offset"], "C1": np.tan(one["Angle"]), "C2": one["Curvature"] / 2,
                     "C3": np.clip(one["CurvatureRate"] / 6, -0.004, 0.004),
                     "ViewRange": one["Range"], "Valid": 1, "Type": kind}  # fmt: skip
                edges[side] = c
            values = {f"RoadEdge{side}_{k}": float(v) for k, v in c.items()}
            found.append((0.00235, f"RoadEdge_{side}", values))
        boxes = [
            (one["ahead"][i] - CAMERA["x"], one["left"][i], one["length"][i], one["width"][i])
            for one in self.objects
            if one["active"][i] > 0 and abs(one["ahead"][i]) < 60
        ]
        ahead = BUMPER - CAMERA["x"]
        rays = samples_sensors.free_space(edges, boxes, ahead) if now.edges else {}
        for n in range(samples_sensors.RAYS // 4):
            values = {f"FreeSpace{n * 4 + k}_{axis}": rays.get(f"FreeSpace{n * 4 + k}_{axis}", 0)
                      for k in range(1, 5) for axis in "XY"}  # fmt: skip
            found.append((0.003 + n * 1e-4, f"FreeSpace_{n + 1}", values))
        return found


def write_vehicle_log(path: Path, seconds: float) -> None:
    """For the vehicle view. The position and all others on the road are invented."""
    t = np.arange(0, seconds, 0.01)
    d = vehicle_drive(t)
    traffic = vehicle_traffic(t, d)
    more = vehicle_seen_by(t, d, traffic)
    radar = vehicle_radar(t, d, traffic)
    lamps, blind = vehicle_lamps(t % 100, LAMPS), (t % 100 > 86) & (t % 100 < 92)
    does = samples_functions.functions(
        t, d, samples_functions.VEHICLE, lamps, radar, by_rear(more), faults={"blind": blind},
        near=closest(t, d, traffic),
    )  # fmt: skip
    world = VehicleWorld(t, d, traffic)
    plan = samples_functions.VEHICLE
    d["pedal"] = samples_functions.pedal(t, d, plan)
    d["emergency"] = samples_functions.emergency(t, plan)
    d |= samples_car.pressures(t, d, samples_functions.helped(t, plan), slip=_slips(t % 100))
    car = samples_car.messages(t, d, samples_car.VEHICLE)
    write_drive(path, t, d, vehicle_wheels(t, d), lamps, more, radar, world, does, car)


def closest(t: np.ndarray, d: dict, others: list[dict]) -> np.ndarray:
    """How far it is to what stands ahead of the car or behind it, as its parking sensors say."""
    found = np.full(len(t), np.inf)
    c, s = np.cos(d["heading"]), np.sin(d["heading"])
    for x in others:
        dx, dy = x["x"] - d["x"], x["y"] - d["y"]
        near = (x["active"] > 0) & (np.hypot(dx, dy) < 12) & (np.abs(d["speed"]) < 3)
        if not near.any():
            continue
        ahead, left = (dx * c + dy * s)[near], (dy * c - dx * s)[near]
        turned = (x["heading"] - d["heading"])[near]
        if "size" in x:
            length, width = x["size"]
        else:
            length, width = x["length"][near], x["width"][near]
        for a in np.linspace(-0.5, 0.5, 13):  # points on all four sides of it
            for u, v in ((a, 0.5), (a, -0.5), (0.5, a), (-0.5, a)):
                px = ahead + u * length * np.cos(turned) - v * width * np.sin(turned)
                py = left + u * length * np.sin(turned) + v * width * np.cos(turned)
                away = np.maximum(px - BUMPER, samples_functions.REAR - px)
                away = np.where((np.abs(py) < 0.95) & (away > 0), away, np.inf)
                found[near] = np.minimum(found[near], away)
    return found


def by_rear(more: dict[str, list[dict]]) -> dict[str, list[dict]]:
    """What the rear radars see, by their side."""
    return {side: more[sensor["name"]] for side, sensor in REARS.items()}


def write_drive(
    path: Path,
    t,
    d: dict,
    wheels: dict,
    lamps: dict,
    more: dict,
    radar: list[dict],
    world,
    does: dict[str, dict[str, np.ndarray]],
    car: dict[str, dict[str, np.ndarray]],
) -> None:
    """All messages of one drive: of the car itself, of its sensors, and of its functions."""
    db = cantools.database.load_string(VEHICLE_DBC, "dbc")
    sensors = Sensors(t, d, radar, db, world)
    rng = np.random.default_rng(3)
    yaw = np.degrees(d["yaw_rate"]) + YAW_OFFSET + rng.normal(0, 0.05, len(t))
    # On a small hill, and the car dives a bit while it brakes
    ahead = 1.03 * np.gradient(d["speed"], t) + 0.15 + rng.normal(0, 0.05, len(t))
    side = d["speed"] * d["yaw_rate"] - 0.1 + rng.normal(0, 0.05, len(t))
    turned = np.degrees(d["wheels"]) * RATIO
    turns = np.gradient(turned, t)
    lamps = lamps | {"BrakeLight": d["brake"] & ((d["gear"] != 15) | d["pedal"])}
    lat = 50 + np.degrees(d["y"] / 6_371_000)
    lon = 10 + np.degrees(d["x"] / 6_371_000 / np.cos(np.radians(50)))
    with can.Logger(path) as writer:
        for i, x in enumerate(t):
            messages = [
                (0.0002, "VehicleDynamics",
                 {"YawRate": yaw[i], "SteeringWheelAngle": turned[i],
                  "LongAccel": ahead[i], "LatAccel": side[i]}),
                (0.0003, "SteeringSensor", {"SteeringWheelSpeed": turns[i]}),
                (0.0005, "VehicleStatus",
                 {"VehicleSpeed": abs(d["speed"][i]) * 3.6, "BrakePressed": int(d["pedal"][i]),
                  "GearPosition": int(d["gear"][i]), "BrakePressure": d["BrakePressure"][i],
                  "BrakePedalPressure": d["BrakePedalPressure"][i]}),
                (0.0006, "WheelSpeeds",
                 {f"WheelSpeed{k}": v[i] * 3.6 for k, v in wheels.items()}),
            ]  # fmt: skip
            if i % 5 == 0:
                messages.append((0.0007, "VehicleLights", {k: int(v[i]) for k, v in lamps.items()}))
                for n, (name, values) in enumerate(does.items()):
                    messages.append((0.0038 + n * 1e-4, name,
                                     {k: float(v[i]) for k, v in values.items()}))  # fmt: skip
            for n, (name, values) in enumerate(car.items()):
                if i % samples_car.EVERY[name] == n:
                    messages.append((0.0046 + n * 1e-4, name,
                                     {k: float(v[i]) for k, v in values.items()}))  # fmt: skip
            if i % 20 == 0:
                position = {"Latitude": lat[i], "Longitude": lon[i]}
                messages.append((0.0008, "GPS_Position", position))
            messages += _seen_messages(i, more)
            messages += sensors.messages(i)
            messages.sort(key=lambda m: m[0])
            for late, name, values in messages:
                message = db.get_message_by_name(name)
                write_frame(
                    writer,
                    can.Message(
                        timestamp=START.timestamp() + x + late,
                        arbitration_id=message.frame_id,
                        is_extended_id=False,
                        data=values
                        if isinstance(values, bytes)
                        else message.encode(values, strict=False),
                        is_fd=message.length > 8,
                        bitrate_switch=message.length > 8,
                        channel=0,
                    ),
                )


def write_all(folder: Path, seconds: float = 120) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "sample.dbc").write_text(DBC)
    (folder / "sample_j1939.dbc").write_text(J1939_DBC)
    write_mf4(folder / "sample.mf4", seconds)
    write_mf4(folder / "sample_logger.mf4", seconds, frames=True)
    write_can_log(folder / "sample.blf", seconds)
    write_can_log(folder / "sample.asc", seconds)
    write_can_log(folder / "diagnostics.blf", 40, samples_uds.frames(driven))
    (folder / "diagnostics_names.csv").write_text(samples_uds.NAMES)
    (folder / "diagnostics_vehicle.pdx").write_bytes(samples_odx.vehicle())
    (folder / "diagnostics_gateway.cdd").write_bytes(samples_cdd.gateway())
    samples_doip.write_log(folder / "diagnostics_ethernet.blf", START.timestamp(), driven)
    (folder / "diagnostics_ethernet_names.csv").write_text(samples_doip.NAMES)
    (folder / "sample_network.arxml").write_text(samples_network.arxml())
    for name in ("sample_network.blf", "sample_network.asc"):
        samples_network.write_log(folder / name, seconds, START.timestamp())
    for name in ("sample_container.blf", "sample_container.asc"):
        samples_network.write_container_log(folder / name, seconds, START.timestamp())
    (folder / "vehicle.dbc").write_text(VEHICLE_DBC)
    write_vehicle_log(folder / "vehicle.blf", seconds)
    t = np.arange(0, seconds, 0.01)
    samples_video.write_video(folder / "vehicle.avi", *vehicle_scenes(t, vehicle_drive(t)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--seconds", type=float, default=120)
    args = parser.parse_args()
    write_all(args.folder, args.seconds)
    from app import samples_scenarios  # it needs this module

    samples_scenarios.write_all(args.folder)
    print(f"Sample files written to {args.folder}")
