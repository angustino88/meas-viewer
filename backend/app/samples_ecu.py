"""What a control unit has inside during a drive, as a tool records it over XCP: an MF4 file for the
same drive as a bus log.

The names are the ones of the software in docs/example/software/driver-assistance. The recording
starts some seconds before the log, and its clock says the time zone, which a bus log does not know.
On the bus, the car asks for less braking than the software does.
"""

from datetime import timedelta, timezone
from pathlib import Path

import numpy as np
from asammdf import MDF
from asammdf import Signal as MdfSignal

from app import samples_functions
from app.samples import START

BEFORE = 3.25  # s before the log
AHEAD = 0.03  # s. A message shows what the software has decided at least this long ago
ZONE = timezone(timedelta(hours=1))
STATES = ("Off", "Standby", "Active", "Driver override", "Not available", "Fault")
LEVELS = ("No warning", "Early warning", "Acute warning")
DECEL_FULL = -9.0  # m/s2, AEB_DECEL_FULL in Assist_Cfg.h
CLASSES = 50, 10  # ms between two calls


def _texts(names: tuple[str, ...]) -> dict:
    texts = {f"val_{i}": i for i in range(len(names))}
    texts |= {f"text_{i}": name.encode() for i, name in enumerate(names)}
    return texts | {"default": b"Unknown"}


def write_ecu(path: Path, trip) -> None:
    """`trip` is a samples_scenarios.Trip."""
    t, own, plan = trip.t, trip.own, trip.plan.does
    ttc = samples_functions.time_to_collision(trip.radar())

    def during(windows) -> np.ndarray:
        return samples_functions._during(t, windows)

    acute, brakes = during(plan.acute), during(plan.aeb)
    warns = acute | during(plan.early)
    level = np.where(acute, 2, during(plan.early).astype(int))
    crossed = during([(start - 0.1, end) for start, end in plan.acute])
    slow = {
        "Object_Ttc": (np.minimum(ttc, samples_functions.NO_TIME).astype("float32"), "s", None),
        "Fusion_PathIsCrossed": (crossed.astype("uint8"), "", None),
        "Fcw_State_en": (np.where(warns, 2, 1).astype("uint8"), "", STATES),
        "Fcw_Level_en": (level.astype("uint8"), "", LEVELS),
        "Aeb_State_en": (np.where(brakes, 2, 1).astype("uint8"), "", STATES),
        "Aeb_DecelRequest_f32": (np.where(brakes, DECEL_FULL, 0).astype("float32"), "m/s2", None),
    }
    fast = {
        "VehicleSpeed": ((np.abs(own["speed"]) * 3.6).astype("float32"), "km/h", None),
        "YawRate_Corrected": (np.degrees(own["yaw_rate"]).astype("float32"), "deg/s", None),
    }
    mdf = MDF(version="4.10")
    mdf.start_time = (START - timedelta(seconds=BEFORE)).replace(tzinfo=ZONE)
    for every, signals in zip(CLASSES, (slow, fast), strict=True):
        at = np.arange(0, BEFORE + t[-1], every / 1000)
        # Before the log begins, the car is as in its first moment.
        now = np.clip(np.searchsorted(t, at - BEFORE + AHEAD), 0, len(t) - 1)
        mdf.append(
            [
                MdfSignal(v[now], at, name=name, unit=unit, conversion=texts and _texts(texts))
                for name, (v, unit, texts) in signals.items()
            ],
            acq_name=f"Assist {every} ms",
        )
    mdf.save(path, overwrite=True, compression=2)
    mdf.close()
