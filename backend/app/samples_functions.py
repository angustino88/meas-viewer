"""What the functions of the car in the sample drives do: ACC, FCW, AEB, EBA, AES, LDW, LKA, BSW,
LCA, RCTA, RCW, rear AEB, DOW and PDC.

Everything is invented, and so are the names of the signals. When the car brakes by itself or warns
of a collision is written down for each drive, so that it fits to what happens there. The rest comes
from the sensors: who is in the blind spot, whether the car leaves its lane, who crosses behind it,
who comes too fast from behind, who passes a door, and how far it is to what stands around the car.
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

BO_ 1284 MoreAssist: 5 ADAS
 SG_ AES_Status : 0|3@1+ (1,0) [0|7] "" ESP
 SG_ RCW_Status : 3|3@1+ (1,0) [0|7] "" ESP
 SG_ RCW_Warning : 6|2@1+ (1,0) [0|3] "" ESP
 SG_ RearAEB_Status : 8|3@1+ (1,0) [0|7] "" ESP
 SG_ RearAEB_DecelRequest : 11|10@1- (0.02,0) [-10|10] "m/s2" ESP
 SG_ DOW_Status : 21|3@1+ (1,0) [0|7] "" ESP
 SG_ DOW_WarnLeft : 24|2@1+ (1,0) [0|3] "" ESP
 SG_ DOW_WarnRight : 26|2@1+ (1,0) [0|3] "" ESP
 SG_ PDC_Status : 28|3@1+ (1,0) [0|7] "" ESP
 SG_ PDC_Warning : 32|2@1+ (1,0) [0|3] "" ESP

"""


def _table(message: int, name: str, texts: dict[int, str]) -> str:
    return f"VAL_ {message} {name} " + " ".join(f'{k} "{v}"' for k, v in texts.items()) + " ;\n"


TEXTS = "".join(
    [_table(message, f"{name}_Status", STATES)
     for message, names in ((1280, ["ACC"]), (1281, ["FCW", "AEB", "EBA"]), (1282, ["LDW", "LKA"]),
                            (1283, ["BSW", "RCTA"]),
                            (1284, ["AES", "RCW", "RearAEB", "DOW", "PDC"]))
     for name in names]
    + [_table(1280, "ACC_TargetDistance", {0: "No target"}),
       _table(1281, "AEB_TTC", {255: "No object"}),
       _table(1281, "FCW_Warning", {0: "No warning", 1: "Early warning", 2: "Acute warning"}),
       _table(1284, "RCW_Warning", {0: "No warning", 1: "Early warning", 2: "Acute warning"}),
       _table(1284, "PDC_Warning", {0: "No warning", 1: "Early warning", 2: "Acute warning"})]
    + [_table(1282, f"LDW_Warn{side}", {0: "No warning", 1: "Warning"})
       for side in ("Left", "Right")]
    + [_table(1283, f"{name}_Warn{side}", {0: "No warning", 1: "Lit", 2: "Flashing"})
       for name in ("BSW", "LCA", "RCTA") for side in ("Left", "Right")]
    + [_table(1284, f"DOW_Warn{side}", {0: "No warning", 1: "Lit", 2: "Flashing"})
       for side in ("Left", "Right")]
)  # fmt: skip

Time = tuple[float, float]  # from and to, in seconds
SLOWEST_LDW = 60 / 3.6  # m/s, below which it does not look at the lines
SLOWEST_BSW = 3.0  # m/s
SLOWEST_AES = 50 / 3.6
FASTEST_PDC = 10 / 3.6
CROSSES_IN = 3.5  # s, until another one is behind the car
PASSES_IN = 3.5  # s, until another one is beside the doors
DOOR, REAR = 1.2, -0.85  # m from the rear axle
HITS_IN = 2.2, 1.4  # s, until one from behind is there: the early and the acute warning
CLOSE = 1.2, 0.45  # m, the same for what stands around the car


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
    time_gap: list[tuple[float, float]] = field(default_factory=lambda: [(0, 1.8)])  # s
    aes: list[Time] = field(default_factory=list)  # helps the driver, who steers around something
    rear_aeb: list[Time] = field(default_factory=list)  # brakes by itself while it drives back
    against: list[Time] = field(default_factory=list)  # the driver steers against the LKA
    off: dict[str, list[Time]] = field(default_factory=dict)  # which, and from and to


VEHICLE = Plan(
    acc=[(14, 24.3), (43, 57.5)], set_speed=[(14, 50), (43, 55)], time_gap=[(0, 1.6)],
    # For the pedestrian. The driver brakes in time, so the car does not have to.
    acute=[(65.1, 67)], eba=[(66.1, 68)],
)  # fmt: skip
MOTORWAY = Plan(
    acc=[(2, 120)], override=[(13.5, 20)], set_speed=[(2, 125), (49, 105), (57.5, 80), (92, 125)],
)  # fmt: skip
CITY = Plan(  # a child runs onto the road
    acute=[(59.1, 61.2)], aeb=[(59.9, 61.8)],
)  # fmt: skip
COUNTRY = Plan(
    acc=[(3, 47)], override=[(18, 20.5), (27.5, 36)], set_speed=[(3, 80)],
    # Two deer, and then cyclists behind a curve
    acute=[(53.7, 55.8)], eba=[(54.3, 56.5)], early=[(92.6, 94.4)],
)  # fmt: skip
ROADWORKS = Plan(  # a box lies on the road, and the driver steers around it
    acc=[(10, 57.4), (67, 120)], set_speed=[(10, 110), (22, 120), (33.5, 80)],
    time_gap=[(0, 2.2), (13, 1.8), (22, 1.4), (67, 1.8)],
    acute=[(57.4, 60)], aes=[(58.1, 60.3)], against=[(47.1, 48.6)],
    off={"ACC": [(0, 5)], "LKA": [(0, 6)], "LDW": [(0, 6)], "BSW": [(0, 1.5)], "FCW": [(0, 7)]},
)  # fmt: skip
PARKING = Plan(
    rear_aeb=[(7.9, 9.4)], off={"PDC": [(35, 44)]},  # it would only disturb at the barrier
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


def emergency(t: np.ndarray, plan: Plan) -> np.ndarray:
    """When the car brakes by itself for something that it would hit."""
    return _during(t, [(start - 0.3, end) for start, end in plan.aeb + plan.rear_aeb])


def helped(t: np.ndarray, plan: Plan) -> np.ndarray:
    """When the car brakes harder than the driver wants."""
    return _during(t, [(start, end + 0.4) for start, end in plan.eba])  # until the foot is away


def pedal(t: np.ndarray, d: dict[str, np.ndarray], plan: Plan) -> np.ndarray:
    """When the driver brakes, and not one of the functions."""
    by_itself = _during(t, plan.acc) & ~_during(t, plan.override) | emergency(t, plan)
    # In P, the foot goes away after a moment, and comes back before it drives on.
    parks = d["gear"] == 15
    since = np.arange(len(t)) - np.maximum.accumulate(np.where(parks, 0, np.arange(len(t))))
    left = np.arange(len(t))[::-1]
    until = left - np.maximum.accumulate(np.where(parks, 0, left)[::-1])[::-1]
    stays = np.logical_and.accumulate(parks[::-1])[::-1]
    away = parks & (since > 120) & ((until > 80) | stays)
    return d["brake"] & ~by_itself & ~away


def _from_behind(rear: dict[str, list[dict]], n: int) -> np.ndarray:
    """How dangerous it is that somebody comes from behind in the same lane."""
    level = np.zeros(n)
    for x in (one for objects in rear.values() for one in objects):
        away = REAR - x["ahead"] - x["length"] / 2
        hits = away / np.maximum(x["closer"], 1e-3)
        now = (x["Valid"] > 0) & (np.abs(x["left"]) < 1.2) & (away > 0) & (x["closer"] > 4)
        level = np.maximum(level, now * np.select([hits < HITS_IN[1], hits < HITS_IN[0]], [2, 1]))
    return level


def _beside_the_doors(speed, rear: dict[str, list[dict]], opens: dict) -> dict[str, np.ndarray]:
    """Who passes the car while it stands. The strong warning is for a door that opens."""
    level = {}
    for side, sign in (("Left", 1), ("Right", -1)):
        there = np.zeros(len(speed), bool)
        for x in rear[side]:
            aside, to = x["left"] * sign, DOOR - x["ahead"]
            soon = (to > -1) & (to < PASSES_IN * x["closer"]) & (x["closer"] > 1.5)
            there |= (x["Valid"] > 0) & x["same"] & (aside > 0.9) & (aside < 3.2) & soon
        level[side] = (there & (np.abs(speed) < 0.05)) * (1 + opens[side])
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
    near: np.ndarray | None = None,
    opens: dict[str, np.ndarray] | None = None,
) -> dict[str, dict[str, np.ndarray]]:
    """The messages, with a value for every moment.

    `rear`: what the left and the right rear radar see. `leaves`: whether the car leaves its lane to
    the left and to the right. `faults`: when the radar is "blind" or "failed", when the "camera"
    sees nothing or has "camera failed", and when the "rear" radars have failed. `near`: how far it
    is to what stands ahead of the car or behind it. `opens`: when a door is open.
    """
    never = np.zeros(len(t), bool)
    names = "blind", "failed", "camera", "camera failed", "rear"
    faults = dict.fromkeys(names, never) | (faults or {})
    speed, signal = d["speed"], {"Left": 1, "Right": 2}
    near = np.full(len(t), np.inf) if near is None else near
    opens = opens or {"Left": never, "Right": never}
    off = {name: _during(t, plan.off.get(name, [])) for name in ("ACC", "FCW", "LDW", "LKA", "BSW",
                                                                 "PDC")}  # fmt: skip

    def state(active: np.ndarray, *others: tuple[np.ndarray, int], name="") -> np.ndarray:
        """The first one that is true counts, and otherwise it waits."""
        others = ((off.get(name, never), OFF), *others)
        return np.select([x for x, _ in others] + [active], [x for _, x in others] + [ACTIVE],
                         STANDBY)  # fmt: skip

    radar_off = (faults["failed"], FAULT), (faults["blind"], UNAVAILABLE)
    rear_off = (faults["rear"], FAULT)
    on = _during(t, plan.acc) & ~faults["failed"] & ~faults["blind"]
    override = on & _during(t, plan.override)
    gap = np.zeros(len(t))
    for start, value in plan.time_gap:
        gap[t >= start] = value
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
    steers, back = _during(t, plan.aes), _during(t, plan.rear_aeb)
    # The car needs a moment until it does what is wanted.
    later = np.minimum(np.arange(len(t)) + 20, len(t) - 1)
    wanted = np.gradient(speed, t)[later]

    slow = speed < SLOWEST_LDW
    failed = faults["camera failed"]
    camera_off = (failed, FAULT), (faults["camera"], UNAVAILABLE), (slow, UNAVAILABLE)
    turns = lamps["TurnSignal"] * ~lamps["HazardLights"].astype(bool)
    departs = {
        side: (leaves[side] if leaves else never)
        & (turns != signal[side]) & ~slow & ~faults["camera"] & ~failed & ~steers
        for side in signal
    }  # fmt: skip
    zones = {side: np.max([x["Zone"] for x in rear[side]], axis=0) for side in signal}
    inside = {
        side: np.any([x["Zone"] == 1 for x in rear[side]], axis=0) & (speed > SLOWEST_BSW)
        & ~off["BSW"] & ~faults["rear"]
        for side in signal
    }  # fmt: skip
    comes = {side: (zones[side] == 2) & (speed > SLOWEST_BSW) & ~off["BSW"] & ~faults["rear"]
             for side in signal}  # fmt: skip
    wants = {side: 1 + (turns == signal[side]) for side in signal}  # it flashes with the signal
    crosses = _behind(d["gear"], rear, speed)
    leaves_now = departs["Left"] | departs["Right"]
    warns = {side: departs[side] & ~off["LDW"] for side in signal}
    hits = _from_behind(rear, len(t))
    doors = _beside_the_doors(speed, rear, opens)
    parks = (np.abs(speed) < FASTEST_PDC) & (d["gear"] != 15) & ~off["PDC"]
    around = np.select([near < CLOSE[1], near < CLOSE[0]], [2, 1], 0) * parks
    return {
        "ACC_Info": {
            "ACC_Status": state(on, *radar_off, (override, OVERRIDE), name="ACC"),
            "ACC_SetSpeed": np.where(on, set_, 0),
            "ACC_TimeGap": np.where(on, gap, 0),
            "ACC_TargetDistance": np.where(follows, target, 0),
            "ACC_AccelRequest": np.where(on & ~override, wanted, 0),
        },
        "BrakeAssist": {
            "FCW_Status": state(strong | early, *radar_off, name="FCW"),
            "FCW_Warning": np.select([strong, early], [2, 1], 0),
            "AEB_Status": state(brakes, *radar_off, (steers, OVERRIDE)),
            "AEB_DecelRequest": np.where(brakes, -8.5, 0),
            "AEB_TTC": np.where(strong | early | brakes, time_to_collision(radar), NO_TIME),
            "EBA_Status": state(helps, *radar_off),
        },
        "LaneAssist": {
            "LDW_Status": state(leaves_now, *camera_off, name="LDW"),
            "LKA_Status": state(leaves_now, *camera_off, (_during(t, plan.against), OVERRIDE),
                                (steers, OVERRIDE), name="LKA"),
            **{f"LDW_Warn{side}": warns[side] for side in signal},
        },
        "RearAssist": {
            "BSW_Status": state(inside["Left"] | inside["Right"], rear_off,
                                (speed <= SLOWEST_BSW, UNAVAILABLE), name="BSW"),
            **{f"BSW_Warn{side}": inside[side] * wants[side] for side in signal},
            **{f"LCA_Warn{side}": comes[side] * wants[side] for side in signal},
            "RCTA_Status": state((crosses["Left"] + crosses["Right"]) > 0, rear_off,
                                 (d["gear"] != 14, UNAVAILABLE)),
            **{f"RCTA_Warn{side}": crosses[side] for side in signal},
        },
        "MoreAssist": {
            "AES_Status": state(steers, *radar_off, *camera_off[:2],
                                (speed < SLOWEST_AES, UNAVAILABLE)),
            "RCW_Status": state(hits > 0, rear_off),
            "RCW_Warning": hits,
            "RearAEB_Status": state(back, rear_off, (d["gear"] != 14, UNAVAILABLE)),
            "RearAEB_DecelRequest": np.where(back, 6, 0),
            "DOW_Status": state(doors["Left"] + doors["Right"] > 0, rear_off,
                                (np.abs(speed) >= 0.05, UNAVAILABLE)),
            **{f"DOW_Warn{side}": doors[side] for side in signal},
            "PDC_Status": state(around > 0, (~parks, UNAVAILABLE), name="PDC"),
            "PDC_Warning": around,
        },
    }  # fmt: skip
