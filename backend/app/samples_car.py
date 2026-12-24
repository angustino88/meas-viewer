"""What the dashboard of the car in the sample drives gets: engine speed, temperatures, fuel, range,
mileage and warning lamps. In the city, it is an electric car: with the power of its motor and its
battery, and without an engine speed.

Everything is invented, and so are the names of the signals.
"""

from dataclasses import dataclass, field

import numpy as np

LAMPS = {  # by the bit in the message
    "EngineWarningLamp": "Off|On", "OilPressureWarning": "OK|Low", "CoolantWarning": "OK|Hot",
    "ChargeWarningLamp": "Off|On", "BrakeWarningLamp": "Off|On",
    "ParkingBrake": "Released|Applied", "ABS_Warning": "OK|Fault", "ESC_Warning": "OK|Fault",
    "AirbagWarning": "OK|Fault", "SeatBeltWarning": "Fastened|Not fastened",
    "TyrePressureWarning": "OK|Low", "FuelLow": "No|Yes", "DoorOpen": "Closed|Open",
    "ReadyLamp": "Off|On", "PowerLimited": "No|Yes", "EV_SystemWarning": "OK|Fault",
}  # fmt: skip
DOORS = ("DoorFL_Open", "DoorFR_Open", "DoorRL_Open", "DoorRR_Open", "TrunkOpen", "HoodOpen")
MESSAGES = """BO_ 1288 EngineData: 4 ESP
 SG_ EngineSpeed : 0|16@1+ (0.25,0) [0|16383.75] "rpm" GPS
 SG_ CoolantTemp : 16|8@1+ (1,-40) [-40|215] "degC" GPS
 SG_ FuelLevel : 24|8@1+ (0.5,0) [0|100] "%" GPS

BO_ 1289 ElectricDrive: 5 ESP
 SG_ MotorPower : 0|16@1- (0.1,0) [-3276.8|3276.7] "kW" GPS
 SG_ BatterySoC : 16|12@1+ (0.05,0) [0|100] "%" GPS
 SG_ BatteryTemp : 32|8@1+ (0.5,-40) [-40|87.5] "degC" GPS

BO_ 1290 TripData: 6 ESP
 SG_ Odometer : 0|24@1+ (0.1,0) [0|1677721.5] "km" GPS
 SG_ DistanceToEmpty : 24|12@1+ (1,0) [0|4095] "km" GPS
 SG_ OutsideTemp : 40|8@1+ (0.5,-40) [-40|87.5] "degC" GPS

BO_ 1291 WarningLamps: 2 ESP
"""
MESSAGES += "".join(
    f' SG_ {name} : {bit}|1@1+ (1,0) [0|1] "" GPS\n' for bit, name in enumerate(LAMPS)
)
MESSAGES += "\nBO_ 1292 Doors: 1 ESP\n" + "".join(
    f' SG_ {name} : {bit}|1@1+ (1,0) [0|1] "" GPS\n' for bit, name in enumerate(DOORS)
)
MESSAGES += "\n"
TEXTS = "".join(
    f'VAL_ 1291 {name} 0 "{texts.split("|")[0]}" 1 "{texts.split("|")[1]}" ;\n'
    for name, texts in LAMPS.items()
)
TEXTS += "".join(f'VAL_ 1292 {name} 0 "Closed" 1 "Open" ;\n' for name in DOORS)
TEXTS += 'VAL_ 1290 DistanceToEmpty 4095 "Not available" ;\n'
EVERY = {  # x 10 ms
    "EngineData": 2, "ElectricDrive": 2, "TripData": 50, "WarningLamps": 10, "Doors": 10,
}  # fmt: skip
ONLY = {"EngineData": "engine", "ElectricDrive": "electric"}  # which cars send it

IDLE, PARK = 780, 15
CHECK = 3.0  # s, for which all warning lamps are lit after the start
MASS = 2100  # kg
Time = tuple[float, float]


@dataclass
class Car:
    electric: bool = False
    level: float = 60  # %, of the fuel or of the battery
    far: float = 7.5  # km for each %
    odometer: float = 24025  # km
    outside: float = 12  # degC
    engine: float = 90  # degC, of the coolant, when it starts
    starts: float | None = None  # s, when the engine starts. None: it is running
    ends: float = np.inf  # s, when the driver switches it off
    battery: float = 27  # degC, of the electric car
    lamps: dict[str, list[Time]] = field(default_factory=dict)
    doors: dict[str, list[Time]] = field(default_factory=dict)


VEHICLE = Car(
    level=62, engine=38, starts=1.2, outside=3.5,
    lamps={"SeatBeltWarning": [(0, 3.4), (90, 102.8)]},
    # The driver gets in. Later, something is taken out of the trunk and from the seat behind.
    doors={"DoorFL_Open": [(0, 1), (90, 102)], "TrunkOpen": [(94, 99)], "DoorRL_Open": [(96, 98)]},
)  # fmt: skip
MOTORWAY = Car(level=48, odometer=61840.6, outside=17, lamps={"TyrePressureWarning": [(70, 200)]})
CITY = Car(electric=True, level=10.08, far=4.1, odometer=8307.2, outside=24,
           doors={"DoorRR_Open": [(0, 9)]})  # fmt: skip  # not closed, and the car drives
COUNTRY = Car(level=8.6, odometer=132611.9, outside=8, lamps={
    "FuelLow": [(0, 200)], "EngineWarningLamp": [(88, 200)],
})  # fmt: skip


ROADWORKS = Car(level=57, far=8.1, odometer=48213.4, outside=9)
PARKING = Car(  # an electric car on a cold morning, so its battery gives less power
    electric=True, level=71.3, far=2.9, odometer=15904.8, outside=-6, starts=1.5, ends=95,
    battery=-1.5, lamps={"PowerLimited": [(2.2, 95)], "SeatBeltWarning": [(0, 3.6), (57, 67)],
                         "EV_SystemWarning": [(40, 95)]},
    # Somebody puts bags into the trunk and gets in. Later the passenger gets out, then the driver,
    # who puts water in for the windscreen.
    doors={"TrunkOpen": [(0, 0.8)], "DoorFR_Open": [(0, 2.4), (61.3, 66)],
           "DoorFL_Open": [(100.2, 102.8)], "HoodOpen": [(107, 117.5)]},
)  # fmt: skip


RECOVERS = 75  # kW, the most with which the motor charges the battery


def _smooth(v: np.ndarray, samples: int) -> np.ndarray:
    kernel = np.ones(samples) / samples
    return np.convolve(np.pad(v, samples // 2, mode="edge"), kernel, "same")[
        samples // 2 : samples // 2 + len(v)
    ]


def engine_speed(speed: np.ndarray, accel: np.ndarray) -> np.ndarray:
    """In rpm, with an automatic transmission of 8 gears. It stays longer in a low gear while it
    accelerates."""
    kmh = np.abs(speed) * 3.6
    gear = np.digitize(kmh - 9 * np.clip(accel, 0, 3), [12, 25, 38, 52, 68, 88, 110])
    ratio = np.array([118, 74, 53, 41, 33, 26.5, 22, 18])[gear]
    return _smooth(np.maximum(IDLE, kmh * ratio), 31)


def motor_power(speed: np.ndarray, accel: np.ndarray) -> np.ndarray:
    """In kW, less than 0 while the motor charges the battery."""
    v = np.abs(speed)
    force = MASS * accel * np.sign(speed) + (v > 0.1) * (MASS * 0.11 + 0.4 * v**2)
    power = force * v / 1000
    return np.where(power > 0, power / 0.9, np.maximum(power * 0.8, -RECOVERS)) + 0.6


BAR = 10.5  # of pressure in the brakes, for each m/s² that they slow the car down
HOLDS = 16, 22  # bar while the car stands: by the foot of the driver, and by the car itself


def pressures(
    t: np.ndarray,
    d: dict[str, np.ndarray],
    helps: np.ndarray,
    electric: bool = False,
    slip: np.ndarray | None = None,
) -> dict[str, np.ndarray]:
    """In bar: what the brakes get, and what the foot of the driver wants.

    An electric car slows down with its motor first. The brakes only do the rest, but the pedal
    does not feel different. `helps`: when the EBA adds pressure to that of the foot. `slip`: how
    much of its speed a wheel has lost. Then the ABS lets some of the pressure out again.
    """
    speed = np.abs(d["speed"])
    slows = -_smooth(np.gradient(speed, t), 15)
    rolls = 0.11 + 0.4 * speed**2 / MASS + (0 if electric else 0.25) * (speed > 3)
    wanted = np.maximum(slows - rolls, 0)
    motor = np.zeros(len(t))
    if electric:
        most = RECOVERS * 1000 / 0.8 / MASS / np.maximum(speed, 1)
        motor = most * np.interp(speed, [1.5, 3], [0, 1]) * ~d["emergency"]
    rest = np.maximum(wanted - motor, 0)
    stands = speed < 0.02
    on = d["brake"] & ((d["gear"] != PARK) | d["pedal"])
    holds = np.where(d["pedal"], *HOLDS)
    foot = np.where(stands, holds, 2 + BAR * wanted)
    brakes = np.where(stands, holds, np.where(rest > 0.05, 2 + BAR * rest, 0))
    if slip is not None:  # the road is slippery, so more pressure does not help
        more = 30 * _smooth(slip > 0, 41)
        foot, brakes = foot + more, brakes + more - 45 * slip
    foot = foot * (1 - 0.4 * _smooth(helps, 21))
    rng = np.random.default_rng(5)
    return {
        name: np.maximum(_smooth(v * now, 9) + rng.normal(0.1, 0.12, len(t)), 0)
        for name, v, now in (("BrakePressure", brakes, on),
                             ("BrakePedalPressure", foot, d["pedal"]))
    }  # fmt: skip


def messages(t: np.ndarray, d: dict[str, np.ndarray], car: Car) -> dict[str, dict]:
    """With a value for every moment."""
    speed = d["speed"]
    accel = _smooth(np.gradient(speed, t), 31)
    way = np.cumsum(np.abs(speed)) * (t[1] - t[0]) / 1000  # km
    power = motor_power(speed, accel)
    # In an emergency only the brakes slow the car down, because they are quicker.
    power = np.where(power < 0, power * (1 - _smooth(d["emergency"], 21)), power)
    if car.electric:
        level = car.level - np.cumsum(power) * (t[1] - t[0]) / 3600 / 77 * 100  # of 77 kWh
    else:
        level = car.level - way / car.far
    rpm = engine_speed(speed, accel) + 6 * np.sin(2 * np.pi * 1.7 * t)
    since = t + 60 if car.starts is None else t - car.starts
    rpm = np.where(since < 0, 0, rpm * np.interp(since, [0, 0.25, 0.7], [0, 0.35, 1]))
    warm = 90 - (90 - car.engine) * np.exp(-np.maximum(since, 0) / 70)
    lit = {name: np.zeros(len(t), bool) for name in LAMPS}
    for name, windows in car.lamps.items():
        for start, end in windows:
            lit[name] |= (t >= start) & (t < end)
    doors = {name: np.zeros(len(t), bool) for name in DOORS}
    for name, windows in car.doors.items():
        for start, end in windows:
            doors[name] |= (t >= start) & (t < end)
    lit["DoorOpen"] |= np.any(list(doors.values()), axis=0)
    lit["ParkingBrake"] |= d["gear"] == PARK
    ready = (since > 0.7) & (t < car.ends)
    if car.starts is not None:  # as in each car, they show that they work
        ours = {"FuelLow"} if car.electric else {"PowerLimited", "EV_SystemWarning"}
        for name in LAMPS.keys() - ours - {"DoorOpen", "ParkingBrake", "ReadyLamp"}:
            lit[name] |= t < car.starts + CHECK - 1.2
        for name in ("OilPressureWarning", "ChargeWarningLamp"):
            lit[name] = ~ready & ~np.bool_(car.electric)
    lit["ReadyLamp"] = ready & car.electric
    reach = np.where((since < 0.7) & (car.starts is not None), 4095, level * car.far)
    found = {
        "EngineData": {"EngineSpeed": rpm, "CoolantTemp": warm, "FuelLevel": level},
        "ElectricDrive": {"MotorPower": power, "BatterySoC": level,
                          "BatteryTemp": car.battery + 2 * (1 - np.exp(-t / 90))},
        "TripData": {"Odometer": car.odometer + way, "DistanceToEmpty": reach,
                     "OutsideTemp": np.full(len(t), car.outside)},
        "WarningLamps": lit,
        "Doors": doors,
    }  # fmt: skip
    kind = "electric" if car.electric else "engine"
    return {name: x for name, x in found.items() if ONLY.get(name, kind) == kind}
