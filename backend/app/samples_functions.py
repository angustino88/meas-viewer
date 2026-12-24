"""What the functions of the car in the sample drives do: ACC, FCW, AEB, EBA, LDW, LKA, BSW, LCA and
RCTA.

Everything is invented, and so are the names of the signals. When the car brakes by itself or warns
of a collision is written down for each drive, so that it fits to what happens there. The rest comes
from the sensors: who is in the blind spot, whether the car leaves its lane, and who crosses behind
it.
"""

from dataclasses import dataclass, field

import numpy as np

from app.samples_sensors import NO_TIME

# States of every function
OFF, STANDBY, ACTIVE, OVERRIDE, UNAVAILABLE, FAULT = range(6)
STATES = {OFF: "Off", STANDBY: "Standby", ACTIVE: "Active", OVERRIDE: "Driver override",
          UNAVAILABLE: "Not available", FAULT: "Fault"}  # fmt: skip
MESSAGES = """BO_ 1280 ACC_Info: 6 ADAS
 SG_ ACC_Status : 0|3@1+ (1,0) [0|7] "" ESP
 SG_ ACC_SetSpeed : 3|8@1+ (1,0) [0|255] "km/h" ESP
 SG_ ACC_TimeGap : 11|5@1+ (0.1,0) [0|3.1] "s" ESP
 SG_ ACC_TargetDistance : 16|12@1+ (0.05,0) [0|204] "m" ESP
 SG_ ACC_AccelRequest : 28|12@1- (0.01,0) [-20|20] "m/s2" ESP

BO_ 1281 BrakeAssist: 6 ADAS
 SG_ FCW_Status : 0|3@1+ (1,0) [0|7] "" ESP
 SG_ FCW_Warning : 3|2@1+ (1,0) [0|3] "" ESP
 SG_ AEB_Status : 5|3@1+ (1,0) [0|7] "" ESP
 SG_ AEB_DecelRequest : 8|10@1- (0.02,0) [-10|10] "m/s2" ESP
 SG_ AEB_TTC : 18|8@1+ (0.1,0) [0|25.5] "s" ESP
 SG_ EBA_Status : 26|3@1+ (1,0) [0|7] "" ESP

BO_ 1282 LaneAssist: 2 ADAS
 SG_ LDW_Status : 0|3@1+ (1,0) [0|7] "" ESP
 SG_ LDW_WarnLeft : 3|1@1+ (1,0) [0|1] "" ESP
 SG_ LDW_WarnRight : 4|1@1+ (1,0) [0|1] "" ESP
 SG_ LKA_Status : 5|3@1+ (1,0) [0|7] "" ESP

BO_ 1283 RearAssist: 3 ADAS
 SG_ BSW_Status : 0|3@1+ (1,0) [0|7] "" ESP
 SG_ BSW_WarnLeft : 3|2@1+ (1,0) [0|3] "" ESP
 SG_ BSW_WarnRight : 5|2@1+ (1,0) [0|3] "" ESP
 SG_ LCA_WarnLeft : 7|2@1+ (1,0) [0|3] "" ESP
 SG_ LCA_WarnRight : 9|2@1+ (1,0) [0|3] "" ESP
 SG_ RCTA_Status : 11|3@1+ (1,0) [0|7] "" ESP
 SG_ RCTA_WarnLeft : 14|2@1+ (1,0) [0|3] "" ESP
 SG_ RCTA_WarnRight : 16|2@1+ (1,0) [0|3] "" ESP

"""


def _table(message: int, name: str, texts: dict[int, str]) -> str:
    return f"VAL_ {message} {name} " + " ".join(f'{k} "{v}"' for k, v in texts.items()) + " ;\n"


TEXTS = "".join(
    [_table(message, f"{name}_Status", STATES)
     for message, names in ((1280, ["ACC"]), (1281, ["FCW", "AEB", "EBA"]), (1282, ["LDW", "LKA"]),
                            (1283, ["BSW", "RCTA"])) for name in names]
    + [_table(1280, "ACC_TargetDistance", {0: "No target"}),
       _table(1281, "AEB_TTC", {255: "No object"}),
       _table(1281, "FCW_Warning", {0: "No warning", 1: "Early warning", 2: "Acute warning"})]
    + [_table(1282, f"LDW_Warn{side}", {0: "No warning", 1: "Warning"})
       for side in ("Left", "Right")]
    + [_table(1283, f"{name}_Warn{side}", {0: "No warning", 1: "Lit", 2: "Flashing"})
       for name in ("BSW", "LCA", "RCTA") for side in ("Left", "Right")]
)  # fmt: skip

Time = tuple[float, float]  # from and to, in seconds
SLOWEST_LDW = 60 / 3.6  # m/s, below which it does not look at the lines
SLOWEST_BSW = 3.0  # m/s
CROSSES_IN = 3.5  # s, until another one is behind the car


@dataclass
class Plan:
    """What happens in one drive."""

    acc: list[Time] = field(default_factory=list)  # when it drives
    override: list[Time] = field(default_factory=list)  # the driver accelerates
    set_speed: list[tuple[float, int]] = field(default_factory=list)  # km/h, from this second on
    early: list[Time] = field(default_factory=list)  # warns of a collision
    acute: list[Time] = field(default_factory=list)
    aeb: list[Time] = field(default_factory=list)  # brakes by itself
    eba: list[Time] = field(default_factory=list)  # helps the driver, who brakes hard


VEHICLE = Plan(
    acc=[(14, 24.3), (43, 57.5)], set_speed=[(14, 50), (43, 55)],
    # For the pedestrian. The driver brakes in time, so the car does not have to.
    acute=[(65.1, 67)], eba=[(66.1, 68)],
)  # fmt: skip
MOTORWAY = Plan(
    acc=[(2, 120)], override=[(13.5, 20)], set_speed=[(2, 125), (50, 105), (59, 80), (92, 125)],
)  # fmt: skip
CITY = Plan(  # a child runs onto the road
    acute=[(59.2, 61.2)], aeb=[(60, 61.8)],
)  # fmt: skip
COUNTRY = Plan(
    acc=[(3, 47)], override=[(18, 20.5), (27.5, 36)], set_speed=[(3, 80)],
    # Two deer, and then cyclists behind a curve
    acute=[(53.7, 55.8)], eba=[(54.3, 56.5)], early=[(92.6, 94.4)],
)  # fmt: skip


def _during(t: np.ndarray, windows: list[Time]) -> np.ndarray:
    return np.any([np.zeros(len(t), bool), *((t >= a) & (t < b) for a, b in windows)], axis=0)


def time_to_collision(radar: list[dict]) -> np.ndarray:
    """The shortest one, for what will be in front of the car when it is there."""
    found = np.full(len(radar[0]["valid"]), NO_TIME)
    for x in radar:
        closer = np.maximum(-x["speed_x"], 1e-3)
        time = np.maximum(x["distance_x"], 0) / closer
        side = np.abs(x["distance_y"] + x["speed_y"] * np.minimum(time, 5))
        found = np.where((x["valid"] > 0) & (side < 1.5), np.minimum(found, time), found)
    return found


def _behind(gear: np.ndarray, rear: dict[str, list[dict]], own: np.ndarray) -> dict[str, dict]:
    """Who crosses behind the car while it drives backwards. The strong warning is while it moves"""
    level = {side: np.zeros(len(gear)) for side in ("Left", "Right")}
    for objects in rear.values():
        for x in objects:
            away = np.abs(x["left"])
            closer = -np.sign(x["left"]) * x["across"]  # m/s to the line on which the car drives
            soon = (closer > 1) & (closer < 30) & (away / np.maximum(closer, 1) < CROSSES_IN)
            now = (gear == 14) & (x["Valid"] > 0) & (x["ahead"] < -1) & soon
            for side, there in (("Left", x["left"] > 0), ("Right", x["left"] <= 0)):
                level[side] = np.maximum(level[side], (now & there) * (1 + (np.abs(own) > 0.2)))
    return level


def functions(
    t: np.ndarray,
    d: dict[str, np.ndarray],
    plan: Plan,
    lamps: dict[str, np.ndarray],
    radar: list[dict],
    rear: dict[str, list[dict]],
    leaves: dict[str, np.ndarray] | None = None,
    faults: dict[str, np.ndarray] | None = None,
) -> dict[str, dict[str, np.ndarray]]:
    """The messages, with a value for every moment.

    `rear`: what the left and the right rear radar see. `leaves`: whether the car leaves its lane to
    the left and to the right. `faults`: when the radar is "blind" or "failed", or the camera is.
    """
    never = np.zeros(len(t), bool)
    faults = {"blind": never, "failed": never, "camera": never} | (faults or {})
    speed, signal = d["speed"], {"Left": 1, "Right": 2}

    def state(active: np.ndarray, *others: tuple[np.ndarray, int]) -> np.ndarray:
        """The first one that is true counts, and otherwise it waits."""
        return np.select([x for x, _ in others] + [active], [x for _, x in others] + [ACTIVE],
                         STANDBY)  # fmt: skip

    radar_off = (faults["failed"], FAULT), (faults["blind"], UNAVAILABLE)
    on = _during(t, plan.acc) & ~faults["failed"] & ~faults["blind"]
    override = on & _during(t, plan.override)
    set_ = np.zeros(len(t))
    for start, value in plan.set_speed:
        set_[t >= start] = value
    target = np.full(len(t), np.inf)
    for x in radar:
        target = np.where((x["valid"] > 0) & (x["selected"] > 0),
                          np.minimum(target, x["distance_x"]), target)  # fmt: skip
    follows = np.isfinite(target) & on
    strong, early = _during(t, plan.acute), _during(t, plan.early)
    brakes, helps = _during(t, plan.aeb), _during(t, plan.eba)

    slow = speed < SLOWEST_LDW
    camera_off = (faults["camera"], UNAVAILABLE), (slow, UNAVAILABLE)
    turns = lamps["TurnSignal"] * ~lamps["HazardLights"].astype(bool)
    departs = {
        side: (leaves[side] if leaves else never)
        & (turns != signal[side]) & ~slow & ~faults["camera"]
        for side in signal
    }  # fmt: skip
    zones = {side: np.max([x["Zone"] for x in rear[side]], axis=0) for side in signal}
    inside = {
        side: np.any([x["Zone"] == 1 for x in rear[side]], axis=0) & (speed > SLOWEST_BSW)
        for side in signal
    }
    comes = {side: (zones[side] == 2) & (speed > SLOWEST_BSW) for side in signal}
    wants = {side: 1 + (turns == signal[side]) for side in signal}  # it flashes with the signal
    crosses = _behind(d["gear"], rear, speed)
    leaves_now = departs["Left"] | departs["Right"]
    return {
        "ACC_Info": {
            "ACC_Status": state(on, *radar_off, (override, OVERRIDE)),
            "ACC_SetSpeed": np.where(on, set_, 0),
            "ACC_TimeGap": np.where(on, 1.8, 0),
            "ACC_TargetDistance": np.where(follows, target, 0),
            "ACC_AccelRequest": np.where(on & ~override, np.gradient(speed, t), 0),
        },
        "BrakeAssist": {
            "FCW_Status": state(strong | early, *radar_off),
            "FCW_Warning": np.select([strong, early], [2, 1], 0),
            "AEB_Status": state(brakes, *radar_off),
            "AEB_DecelRequest": np.where(brakes, -8.5, 0),
            "AEB_TTC": np.where(strong | early | brakes, time_to_collision(radar), NO_TIME),
            "EBA_Status": state(helps, *radar_off),
        },
        "LaneAssist": {
            "LDW_Status": state(leaves_now, *camera_off),
            "LKA_Status": state(leaves_now, *camera_off),
            **{f"LDW_Warn{side}": departs[side] for side in signal},
        },
        "RearAssist": {
            "BSW_Status": state(inside["Left"] | inside["Right"],
                                (speed <= SLOWEST_BSW, UNAVAILABLE)),
            **{f"BSW_Warn{side}": inside[side] * wants[side] for side in signal},
            **{f"LCA_Warn{side}": comes[side] * wants[side] for side in signal},
            "RCTA_Status": state((crosses["Left"] + crosses["Right"]) > 0,
                                 (d["gear"] != 14, UNAVAILABLE)),
            **{f"RCTA_Warn{side}": crosses[side] for side in signal},
        },
    }  # fmt: skip
