"""The vehicle view: the path from the signals of the car, and which signals these are."""

import re
from collections import Counter
from functools import lru_cache

import can
import numpy as np
import pytest
from conftest import API, signals_by_name, upload_ready, wait_for
from sqlalchemy import delete, select
from test_auth import entra, sign_in  # noqa: F401

from app.core.db import session_scope
from app.domain.models import VehicleSetup
from app.processing import motion, names, surroundings, vocabulary
from app.processing.formula import Series
from app.samples import (
    AXLE,
    CORNER,
    TRACK,
    VEHICLE_DBC,
    WHEELBASE,
    seen_by,
    vehicle_drive,
    vehicle_radar,
    vehicle_traffic,
    vehicle_wheels,
    write_vehicle_log,
)
from app.services.around import suggest_around
from app.services.matching import Row
from app.services.vehicle import (
    ROLES,
    _lamp,
    _points,
    suggest,
    suggest_lamps,
    suggest_wheels,
)

NS = 1_000_000_000
SECONDS = 100
T = np.arange(0, SECONDS, 0.01)
TRUE = vehicle_drive(T)


def series(v, step=1, t=T):
    return Series((t[::step] * NS).round().astype("int64"), np.asarray(v, float)[::step])


def inputs(offset=0.0, **changes):
    lat = 50 + np.degrees(TRUE["y"] / motion.EARTH)
    lon = 10 + np.degrees(TRUE["x"] / motion.EARTH / np.cos(np.radians(50)))
    return motion.Inputs(
        **{
            "speed": series(abs(TRUE["speed"])),
            "yaw_rate": series(TRUE["yaw_rate"] + np.radians(offset)),
            "steering": series(TRUE["wheels"]),
            "reverse": series(TRUE["gear"] == 14),
            "latitude": series(lat, 20),
            "longitude": series(lon, 20),
            "wheelbase": WHEELBASE,
            **changes,
        }
    )


def errors(m):
    """Largest error of the position in metres, and of the direction in degrees."""
    x, y, heading = m.x, m.y, m.heading
    if m.method not in ("gps", "all"):  # nobody knows the direction at the start, so up is taken
        a = np.radians(60) - np.pi / 2
        x, y = x * np.cos(a) - y * np.sin(a), x * np.sin(a) + y * np.cos(a)
        heading = heading + a
    t = m.t_ns / NS
    way = np.hypot(x - np.interp(t, T, TRUE["x"]), y - np.interp(t, T, TRUE["y"]))
    true = np.radians(60) + np.cumsum(TRUE["yaw_rate"]) * 0.01
    turned = np.degrees(heading - np.interp(t, T, true) + np.pi) % 360 - 180
    return np.nanmax(way), np.abs(turned).max()


@pytest.mark.parametrize("method, metres, degrees", [
    ("gps", 0.1, 22), ("yaw_rate", 0.3, 0.5), ("steering", 0.3, 0.5),
])  # fmt: skip
def test_the_path_is_the_true_one(method, metres, degrees):
    # Positions of a parking car are too close together to tell its direction well.
    m = motion.calculate(inputs(), method)
    way, turned = errors(m)
    assert way < metres and turned < degrees and m.gaps == 0


ROLLED = vehicle_wheels(T, TRUE)


def rolled(only=("FL", "FR", "RL", "RR"), **changes):
    v = ROLLED | changes
    return {f"wheel_speed_{x.casefold()}": series(v[x]) for x in only}


def by_wheels(**changes):
    return inputs(**{"speed": None, "wheels": rolled(), "track": TRACK, **changes})


def true_speed(m):
    return np.interp(m.t_ns / NS, T, TRUE["speed"])


def test_the_speed_comes_from_the_wheels():
    m = motion.calculate(by_wheels(), "yaw_rate")
    wrong = np.abs(m.speed - true_speed(m))
    assert wrong.max() < 0.06  # in curves, while parking backwards, and with a wheel that locks
    assert errors(m)[0] < 1
    front = ("FL", "FR")
    # The front wheels turn faster in a curve. This is calculated back to the rear axle.
    healthy = vehicle_wheels(T % 60, vehicle_drive(T % 60))
    drive = motion.calculate(
        by_wheels(wheels=rolled(front, **{x: healthy[x] for x in front})), "yaw_rate"
    )
    curve = (drive.t_ns > 29 * NS) & (drive.t_ns < 35 * NS)
    assert np.abs(drive.speed - true_speed(drive))[curve].max() < 0.03
    assert healthy["FR"][3200] - 7 > 0.3
    # The signal for the speed is only used when there are no wheels, or when it is chosen.
    both = by_wheels(speed=series(abs(TRUE["speed"]) * 1.1))
    assert motion.calculate(both, "yaw_rate").speed[1000] == pytest.approx(14, abs=0.1)
    both.from_wheels = False
    m = motion.calculate(both, "yaw_rate")
    assert m.speed[1000] == pytest.approx(14 * 1.1, abs=0.1) and m.slips == {}


def test_wheels_that_slip():
    m = motion.calculate(by_wheels(), "yaw_rate")
    t = m.t_ns / NS
    slips = m.slips["wheel_speed_fl"]
    assert slips[np.searchsorted(t, 66.5)] and slips[np.searchsorted(t, 67.1)]
    assert not slips[(t < 66.2) | (t > 67.5)].any()
    assert not any(m.slips[f"wheel_speed_{x}"].any() for x in ("fr", "rl", "rr"))
    # Both rear wheels spin on ice while the car starts.
    spin = 1 + np.interp(T, [6, 7, 8, 9], [0, 0.5, 0.5, 0])
    m = motion.calculate(
        by_wheels(wheels=rolled(RL=ROLLED["RL"] * spin, RR=ROLLED["RR"] * spin)), "yaw_rate"
    )
    start = (m.t_ns > 5 * NS) & (m.t_ns < 10 * NS)
    assert np.abs(m.speed - true_speed(m))[start].max() < 0.3
    assert m.slips["wheel_speed_rl"][start].any() and not m.slips["wheel_speed_fr"][start].any()


HILLS = np.interp(T, [0, 40, 100], [0, 0.4, -0.3])
AHEAD = 1.04 * np.gradient(TRUE["speed"], T) + HILLS + 0.1  # the car dives while it brakes
SIDE = TRUE["speed"] * TRUE["yaw_rate"] - 0.2  # the road is lower on the right


def slides(most):
    """All four wheels in the hard stop."""
    healthy = vehicle_wheels(T, TRUE, locks=False)
    slip = 1 - np.interp(T, [66.1, 66.4, 67.6, 67.9], [0, most, most, 0])
    return rolled(**{k: v * slip for k, v in healthy.items()})


@pytest.mark.parametrize("most", [0.15, 0.4, 1])
@pytest.mark.parametrize("turned", [1, -1])
def test_the_acceleration_knows_the_speed_while_all_wheels_slip(most, turned):
    i = by_wheels(wheels=slides(most))
    alone = motion.calculate(i, "yaw_rate")
    assert np.abs(alone.speed - true_speed(alone)).max() > 0.9 and alone.helped is None
    i.acceleration_x = series(AHEAD * turned)
    m = motion.calculate(i, "yaw_rate")
    assert np.abs(m.speed - true_speed(m)).max() < 0.15
    assert 1 < m.helped < 5
    assert m.problems == ({} if turned == 1 else {"acceleration_x": "turned"})
    # Now it is seen that they slip, only then, and all of them.
    t = m.t_ns / NS
    for slips in m.slips.values():
        assert slips[(t > 66.6) & (t < 67.4)].all() and not slips[(t < 65.5) | (t > 69)].any()


def test_the_acceleration_changes_nothing_while_the_wheels_grip():
    i = by_wheels(wheels=slides(0))
    before = motion.calculate(i, "yaw_rate").speed
    i.acceleration_x = series(AHEAD)
    m = motion.calculate(i, "yaw_rate")
    assert m.helped == 0 and np.array_equal(m.speed, before)
    # A sensor that says something else, or whose unit is wrong, is not used.
    for wrong in (AHEAD / 9.81, np.sin(T)):
        i.wheels, i.acceleration_x = slides(0.4), series(wrong)
        m = motion.calculate(i, "yaw_rate")
        assert m.problems == {"acceleration_x": "wrong"} and m.helped is None
    # And neither is one that is missing in the moment that matters.
    some = (T < 66) | (T > 69)
    i.acceleration_x = Series(series(AHEAD).t[some], AHEAD[some])
    assert np.isfinite(motion.calculate(i, "yaw_rate").speed).all()


def test_wheels_that_say_0_while_the_car_rolls_slowly():
    cut = {k: Series(s.t, np.where(s.v < 0.83, 0, s.v)) for k, s in slides(0).items()}
    rolls = (np.abs(TRUE["speed"]) > 0.1) & (np.abs(TRUE["speed"]) < 0.8)
    for signals, best, worst in (({}, 0.7, 0.9), ({"acceleration_x": series(AHEAD)}, 0, 0.2)):
        m = motion.calculate(by_wheels(wheels=cut, **signals), "yaw_rate")
        wrong = np.abs(np.interp(T, m.t_ns / NS, m.speed) - TRUE["speed"])[rolls]
        assert best <= wrong.max() < worst
    # It stands when the car stands.
    assert not m.speed[(m.t_ns > 72 * NS) & (m.t_ns < 76 * NS)].any()


def test_the_speed_signal_and_a_short_recording_of_one_stop():
    short = (T > 60) & (T < 72)
    slip = 1 - np.interp(T, [66.1, 66.4, 67.6, 67.9], [0, 0.3, 0.3, 0])
    t = (T[short] * NS).astype("int64")
    i = motion.Inputs(speed=Series(t, np.abs(TRUE["speed"] * slip)[short]),
                      acceleration_x=Series(t, AHEAD[short]))  # fmt: skip
    m = motion.calculate(i, "straight")
    assert np.abs(m.speed - true_speed(m)).max() < 0.15 and m.helped > 1


def test_curves_from_the_acceleration_to_the_side():
    i = by_wheels(yaw_rate=None, latitude=None, acceleration_y=series(SIDE))
    assert motion.methods(i) == ["wheels", "lateral", "steering", "straight"]
    way, turned = errors(motion.calculate(i, "lateral"))
    assert way < 1.5 and turned < 1  # parking is from the steering
    i = by_wheels(acceleration_y=series(-SIDE))
    assert motion.calculate(i, "yaw_rate").problems == {"acceleration_y": "turned"}
    i.acceleration_y = series(SIDE)
    assert motion.calculate(i, "yaw_rate").problems == {}


def test_a_wheel_without_samples_does_not_stop_the_car():
    fl = ROLLED["FL"].copy()
    fl[2000:4000] = 65535 * 0.01 / 3.6  # not available
    m = motion.calculate(by_wheels(wheels=rolled(FL=fl)), "yaw_rate")
    assert m.gaps == 0 and np.abs(m.speed - true_speed(m)).max() < 0.06


def test_turning_from_the_wheels():
    i = by_wheels(yaw_rate=None, steering=None, latitude=None)
    assert motion.methods(i) == ["wheels", "straight"]
    # Without a yaw rate it is rougher, but the curves are there, backwards too.
    way, turned = errors(motion.calculate(i, "wheels"))
    assert way < 10 and turned < 10
    one = motion.Inputs(wheels=rolled(("RL",)))
    assert motion.methods(one) == []


def noisy(rng, places=1.0):
    i = inputs()
    e = rng.normal(0, places, (2, len(i.latitude.t))) / motion.EARTH
    e = np.degrees(e)
    lon = e[1] / np.cos(np.radians(50))
    return {"latitude": Series(i.latitude.t, i.latitude.v + e[0]),
            "longitude": Series(i.longitude.t, i.longitude.v + lon)}  # fmt: skip


def far(m):
    t = m.t_ns / NS
    return np.hypot(m.x - np.interp(t, T, TRUE["x"]), m.y - np.interp(t, T, TRUE["y"]))


def test_everything_together_is_better_than_gps():
    i = by_wheels(offset=0.2, **noisy(np.random.default_rng(1)))
    assert motion.methods(i)[:2] == ["all", "gps"]
    # The first position is wrong too, and everything is drawn from there.
    alone, m = motion.calculate(i, "gps"), motion.calculate(i, "all")
    shift = np.hypot(np.median(m.x - np.interp(m.t_ns / NS, T, TRUE["x"])),
                     np.median(m.y - np.interp(m.t_ns / NS, T, TRUE["y"])))  # fmt: skip
    assert np.median(far(m)) < shift + 0.4
    assert errors(m)[1] < 1.5 and errors(alone)[1] > 20  # degrees
    steps = np.hypot(np.diff(m.x), np.diff(m.y)) / motion.STEP
    assert np.abs(steps - np.abs(true_speed(m)[1:])).max() < 0.8  # does not tremble
    assert not m.mirrored


def test_gps_corrects_the_speed():
    m = motion.calculate(
        by_wheels(wheels={k: Series(s.t, s.v * 1.02) for k, s in rolled().items()}), "all"
    )
    assert m.scale == pytest.approx(1 / 1.02, abs=0.004)
    assert np.abs(m.speed - true_speed(m)).max() < 0.1
    assert far(m).max() < 0.5


def test_a_tunnel_and_a_wrong_position():
    i = inputs()
    out = (i.latitude.t < 35 * NS) | (i.latitude.t > 60 * NS)
    lat = i.latitude.v.copy()
    lat[50:53] += 0.001  # 111 m away for 0.6 s
    m = motion.calculate(
        by_wheels(latitude=Series(i.latitude.t[out], lat[out]),
                  longitude=Series(i.longitude.t[out], i.longitude.v[out])), "all")  # fmt: skip
    assert m.gaps == 0 and far(m).max() < 2


def test_one_source_is_missing():
    # Nothing on the bus of the car for 10 s: GPS goes on alone.
    cut = {
        k: Series(s.t[(T < 40) | (T > 50)], s.v[(T < 40) | (T > 50)]) for k, s in rolled().items()
    }
    m = motion.calculate(by_wheels(wheels=cut), "all")
    assert m.gaps == 0 and far(m).max() < 1
    assert np.isnan(m.speed[np.searchsorted(m.t_ns, 45 * NS)])
    # The car only stands. GPS knows the place, and nobody the direction.
    still = {k: series(np.zeros(len(T))) for k in rolled()}
    i = inputs()
    here = {"latitude": Series(i.latitude.t, i.latitude.v * 0 + 50),
            "longitude": Series(i.longitude.t, i.longitude.v * 0 + 10)}  # fmt: skip
    m = motion.calculate(by_wheels(wheels=still, **here), "all")
    assert np.nanmax(np.abs(m.x)) == 0 and m.scale is None


def test_gps_finds_a_mirrored_yaw_rate():
    assert motion.calculate(by_wheels(yaw_rate=series(-TRUE["yaw_rate"])), "all").mirrored
    assert not motion.calculate(by_wheels(), "all").mirrored


@pytest.mark.parametrize("names, unit, count", [
    (["WheelSpeedFL", "WheelSpeedFR", "WheelSpeedRL", "WheelSpeedRR"], "km/h", 4),
    (["v_Rad_VL", "v_Rad_VR", "v_Rad_HL", "v_Rad_HR"], "km/h", 4),
    (["WhlSpdFrLe", "WhlSpdFrRi", "WhlSpdReLe", "WhlSpdReRi"], "rpm", 4),
    (["WhlSpdFrntLt", "WhlSpdFrntRt", "WhlSpdRrLt", "WhlSpdRrRt"], "km/h", 4),
    (["WheelSpeedFrontLeft", "WheelSpeedFrontRight"], "", 2),
    (["WheelSpeedFL", "WheelSpeedRL"], "km/h", 0),
    (["SteeringWheelSpeedRL", "SteeringWheelSpeedRR"], "deg/s", 0),
    (["WheelSpeedRL_Valid", "WheelSpeedRR_Valid"], "", 0),
    (["WheelTorqueRL", "WheelTorqueRR"], "Nm", 0),
])  # fmt: skip
def test_names_of_wheels(names, unit, count):
    rows = [Row(x, x, unit, "", "numeric", None, "ABS", "CAN 1", 9) for x in names]
    found = suggest_wheels(rows)
    assert list(found.values()) == names[:count] or sorted(found.values()) == sorted(names[:count])
    for key, name in found.items():
        assert (key[-1] == "l") == name.endswith(("L", "Le", "Lt", "Left"))
        assert (key[-2] == "f") == ("Fr" in name or name.endswith(("FL", "FR", "VL", "VR")))


def test_the_offset_of_the_yaw_rate_is_measured_while_standing():
    m = motion.calculate(inputs(offset=0.2), "yaw_rate")
    assert np.degrees(m.offsets) == pytest.approx([0.2] * 3, abs=0.01)
    assert errors(m)[0] < 0.3
    # Without any stop nobody knows it, so nothing is taken away.
    moving = inputs(offset=0.2, speed=series(np.full(len(T), 10.0)), reverse=None)
    assert motion.calculate(moving, "yaw_rate").offsets == []
    # A car on a turntable, or a speed that is stuck at 0, has no offset.
    turning = inputs(offset=20)
    assert motion.calculate(turning, "yaw_rate").offsets == []


def test_curves_to_the_left_go_to_the_left():
    ten = np.full(len(T), 10.0)
    m = motion.calculate(
        motion.Inputs(speed=series(ten), yaw_rate=series(np.full(len(T), 0.1))), "yaw_rate"
    )
    quarter = np.searchsorted(m.t_ns, int(np.pi / 2 / 0.1 * NS))
    # A quarter of a circle with a radius of 100 m, from the start upwards
    assert m.x[quarter] == pytest.approx(-100, abs=0.5)
    assert m.y[quarter] == pytest.approx(100, abs=0.5)
    straight = motion.calculate(motion.Inputs(speed=series(ten)), "straight")
    assert np.abs(straight.x).max() < 1e-6 and straight.y[-1] == pytest.approx(999.9, abs=0.3)


def test_nothing_is_invented_where_samples_are_missing():
    v = np.full(len(T), 10.0)
    v[2000:2050] = np.nan  # half a second
    v[5000:5300] = np.nan  # 3 s
    m = motion.calculate(motion.Inputs(speed=series(v)), "straight")
    assert m.gaps == 1 and np.isfinite(m.y[1010])
    lost = np.isnan(m.y)
    assert lost.sum() * motion.STEP == pytest.approx(3, abs=0.1)
    after = np.flatnonzero(lost)[-1] + 1
    assert m.y[after] == pytest.approx(500, abs=1)  # goes on where it was lost


def test_latitude_and_longitude_in_two_messages():
    i = inputs()
    later = Series(i.longitude.t + 2_000_000, i.longitude.v)
    assert errors(motion.calculate(inputs(longitude=later), "gps"))[0] < 0.1


def test_repeated_and_invalid_positions():
    """A receiver finds a new place once a second, but the bus sends it 100 times."""
    slow = np.arange(len(T)) // 100 * 100
    i = inputs()
    lat, lon = (np.interp(T, s.t / NS, s.v)[slow] for s in (i.latitude, i.longitude))
    lat[:300] = lon[:300] = 0  # no satellites yet
    m = motion.calculate(inputs(latitude=series(lat), longitude=series(lon)), "gps")
    assert m.t_ns[0] == 3 * NS
    steps = np.hypot(np.diff(m.x), np.diff(m.y))
    assert steps.max() < 0.4  # 15 m/s and 20 ms, and no jumps
    with pytest.raises(ValueError, match="no valid position"):
        motion.calculate(inputs(latitude=series(lat * 0), longitude=series(lon * 0)), "gps")


@pytest.mark.parametrize("role, name, unit, group, good", [
    ("speed", "VehSpd", "km/h", "", True),
    ("speed", "v_Fzg", "km/h", "", True),
    ("speed", "EngineSpeed", "rpm", "", False),
    ("speed", "WheelSpeedFL", "km/h", "", False),
    ("yaw_rate", "Gierrate", "°/s", "", True),
    ("yaw_rate", "YawRt_Cval", "rad/s", "", True),
    ("yaw_rate", "RollRate", "deg/s", "", False),
    ("steering", "StWhl_Ang", "deg", "", True),
    ("steering", "Lenkradwinkel", "deg", "", True),
    ("steering", "Angle", "deg", "SteeringAngle", True),
    ("steering", "CrankAngle", "deg", "", False),
    ("brake", "BrakePedalPressed", "", "", True),
    ("brake", "BrakeTemp", "degC", "", False),
    ("latitude", "GPS_Lat", "deg", "", True),
    ("latitude", "LateralAccel", "m/s2", "", False),
    ("latitude", "Lat", "", "", False),
    ("acceleration_x", "LongAccel", "m/s2", "", True),
    ("acceleration_x", "Laengsbeschleunigung", "m/s^2", "", True),
    ("acceleration_x", "ax", "g", "", True),
    ("acceleration_x", "LatAccel", "m/s2", "", False),
    ("acceleration_x", "ACC_LongAccelReq", "m/s2", "", False),
    ("acceleration_x", "AccelPedalPosition", "%", "", False),
    ("acceleration_y", "LateralAcceleration", "", "", True),
    ("acceleration_y", "AccelerationY", "m/s2", "", True),
    ("acceleration_y", "Querbeschleunigung", "m/s2", "", True),
    ("acceleration_y", "AccelerationX", "m/s2", "", False),
    ("longitude", "Longitude", "", "", True),
])  # fmt: skip
def test_suggestions(role, name, unit, group, good):
    row = Row("1", name, unit, "", "numeric", None, group, "CAN 1", 9)
    assert (_points(ROLES[role], row) >= 0.6) == good


@pytest.fixture(scope="module")
def drive(client, tmp_path_factory):
    path = tmp_path_factory.mktemp("vehicle") / "drive.blf"
    write_vehicle_log(path, SECONDS)
    mid = upload_ready(client, path)["id"]
    attach(client, mid, VEHICLE_DBC)
    return mid


def attach(client, mid, text):
    r = client.post(f"{API}/databases", files={"file": ("vehicle.dbc", text.encode())})
    body = {"database_id": r.json()["id"], "can_channel": 1}
    r = client.post(f"{API}/measurements/{mid}/databases", json=body)
    # Another test can have used the same file. Then it is attached already.
    assert r.status_code == 201 or (r.status_code == 409 and text == VEHICLE_DBC), r.text


@pytest.fixture(autouse=True)
def nothing_chosen(client):
    with session_scope() as s:
        s.execute(delete(VehicleSetup))


def ask(client, mid, signals, status=200, path="vehicle", **body):
    def ready():
        r = client.post(
            f"{API}/measurements/{mid}/{path}",
            json={"signals": signals, "start_ns": 0, "end_ns": SECONDS * NS, **body},
        )
        if r.status_code == 202:
            return None
        assert r.status_code == status, r.text
        return r.json()

    return wait_for(ready)


FORCES = {"brake_pressure": "BrakePressure", "pedal_pressure": "BrakePedalPressure",
          "steering_speed": "SteeringWheelSpeed"}  # fmt: skip
DASHBOARD = {  # without a motor and a battery, because this car has an engine
    "engine_speed": "EngineSpeed", "coolant_temperature": "CoolantTemp", "fuel_level": "FuelLevel",
    "range": "DistanceToEmpty", "odometer": "Odometer", "outside_temperature": "OutsideTemp",
    "check_engine": "EngineWarningLamp", "oil_pressure": "OilPressureWarning",
    "coolant_hot": "CoolantWarning", "charging": "ChargeWarningLamp",
    "brake_system": "BrakeWarningLamp", "parking_brake": "ParkingBrake", "abs": "ABS_Warning",
    "esc": "ESC_Warning", "airbag": "AirbagWarning", "seat_belt": "SeatBeltWarning",
    "tyre_pressure": "TyrePressureWarning", "fuel_low": "FuelLow", "door_open": "DoorOpen",
    "ready": "ReadyLamp", "power_limited": "PowerLimited", "ev_system": "EV_SystemWarning",
    "door_fl": "DoorFL_Open", "door_fr": "DoorFR_Open", "door_rl": "DoorRL_Open",
    "door_rr": "DoorRR_Open", "trunk": "TrunkOpen", "hood": "HoodOpen",
}  # fmt: skip


def test_the_view_of_a_can_log(client, drive):
    setup = client.get(f"{API}/measurements/{drive}/vehicle-setup").json()
    names = {x["id"]: name for (_, name), x in signals_by_name(client, drive).items()}
    assert setup["known"] is False
    assert {k: names[i] for k, i in setup["signals"].items() if "." not in k} == {
        "speed": "VehicleSpeed", "yaw_rate": "YawRate", "steering": "SteeringWheelAngle",
        "acceleration_x": "LongAccel", "acceleration_y": "LatAccel",
        "brake": "BrakePressed", "gear": "GearPosition",
        "latitude": "Latitude", "longitude": "Longitude",
        "turn_signal": "TurnSignal", "turn_left": "TurnLampLeft", "turn_right": "TurnLampRight",
        "hazard": "HazardLights", "low_beam": "LowBeam", "high_beam": "HighBeam",
        "fog_front": "FogLightFront", "fog_rear": "FogLightRear", "brake_light": "BrakeLight",
        **FORCES, **DASHBOARD,
        **{f"wheel_speed_{x.casefold()}": f"WheelSpeed{x}" for x in ("FL", "FR", "RL", "RR")},
    }  # fmt: skip
    setup["signals"] = {k: i for k, i in setup["signals"].items() if "." not in k}
    r = ask(client, drive, setup["signals"], max_points=500)
    assert r["method"] == "all" and r["notes"] == [] and r["from_wheels"]
    assert r["methods"] == ["all", "gps", "yaw_rate", "wheels", "lateral", "steering"]
    assert r["scale"] == pytest.approx(1 / 1.001, abs=0.002)
    whole = ask(client, drive, setup["signals"], max_points=10_000)
    slips = {role: np.array(v) for role, v in whole["slips"].items()}
    assert slips["wheel_speed_fl"].any() and not slips["wheel_speed_rl"].any()
    gps = ask(client, drive, setup["signals"], options={"path": "gps"}, max_points=500)
    assert gps["method"] == "gps" and len(gps["speed"]) == len(gps["t_ns"])
    assert len(r["t_ns"]) <= 502 and r["gaps"] == 0
    at = np.searchsorted(r["t_ns"], 80 * NS)
    assert r["backwards"][at] and not r["braking"][at] and r["wheel"][at] > 0.3
    assert r["braking"][np.searchsorted(r["t_ns"], 67 * NS)]
    assert r["value_tables"]["gear"]["14"] == "R"
    assert r["speed"][at] == pytest.approx(-1.5, abs=0.01)

    assert r["helped"] is not None and gps["helped"] is not None
    lateral = ask(client, drive, setup["signals"], options={"path": "lateral"})
    assert lateral["method"] == "lateral" and lateral["notes"] == []
    mirrored = ask(client, drive, setup["signals"],
                   options={"path": "yaw_rate", "acceleration_right": True})  # fmt: skip
    assert "LatAccel and the yaw rate have different sides" in mirrored["notes"][0]
    adjust = {"acceleration_x": {"factor": 0.1}, "acceleration_y": {"unit": "g"}}
    wrong = ask(client, drive, setup["signals"], adjust=adjust)
    assert "LongAccel does not fit" in wrong["notes"][0] and wrong["helped"] is None

    r = ask(client, drive, setup["signals"], options={"path": "yaw_rate"})
    assert r["stops"] == 3 and r["offset"] == pytest.approx(0.2, abs=0.02)
    # A part of the time has the same positions as the whole.
    part = ask(client, drive, setup["signals"], options={"path": "yaw_rate"},
               start_ns=40 * NS, end_ns=41 * NS)  # fmt: skip
    whole = np.interp(40.5 * NS, r["t_ns"], r["x"])
    assert np.interp(40.5 * NS, part["t_ns"], part["x"]) == pytest.approx(whole, abs=0.1)
    # The other sign gives the mirrored path.
    right = ask(client, drive, setup["signals"], options={"path": "yaw_rate", "yaw_right": True})
    assert right["x"][-1] == pytest.approx(-r["x"][-1], abs=3)


def test_what_the_view_needs(client, drive):
    signals = {name: x["id"] for (_, name), x in signals_by_name(client, drive).items()}
    r = ask(client, drive, {"speed": signals["VehicleSpeed"]})
    assert r["method"] == "straight" and r["methods"] == [] and r["wheel"] is None
    r = ask(client, drive, {"yaw_rate": signals["YawRate"]}, 400)
    assert "Choose a signal for the speed" in r["detail"]
    r = ask(client, drive, {"speed": signals["YawRate"]}, 400)
    assert "which is no speed" in r["detail"]
    r = ask(client, drive, {"speed": signals["VehicleSpeed"]}, options={"path": "gps"})
    assert r["method"] == "straight" and "cannot be taken from the gps" in r["notes"][0]
    rear = {f"wheel_speed_r{x}": signals[f"WheelSpeedR{x.upper()}"] for x in "lr"}
    r = ask(client, drive, rear)
    assert r["method"] == "wheels" and r["from_wheels"]
    ask(client, drive, {"wheel_speed_rl": rear["wheel_speed_rl"]}, 400)
    # In turns per minute, the radius is needed.
    turns = {role: {"unit": "rpm", "factor": 10} for role in rear}
    r = ask(client, drive, rear, adjust=turns, options={"wheel_radius": 0.3})
    at = np.searchsorted(r["t_ns"], 20 * NS)
    assert r["speed"][at] == pytest.approx(14 * 3.6 * 10 / 60 * 2 * np.pi * 0.3, rel=0.01)
    both = rear | {"speed": signals["VehicleSpeed"]}
    assert not ask(client, drive, both, options={"speed_signal": True})["from_wheels"]
    # The view asks for everything while it does not know the length, and learns it from this.
    r = ask(client, drive, {"speed": signals["VehicleSpeed"]}, start_ns=0, end_ns=2**53)
    assert r["duration_ns"] == pytest.approx(100 * NS, rel=0.01)
    assert r["t_ns"][-1] == pytest.approx(r["duration_ns"], rel=0.01)
    assert r["method"] == "straight" and r["speed"] is not None
    ask(client, drive, {"speed": "x"}, 404)
    ask(client, drive, {"horn": signals["YawRate"]}, 422)


def test_the_choice_is_remembered(client, drive, tmp_path):
    url = f"{API}/vehicle-setup"
    motion_group = {"group": "VehicleStatus", "source": "CAN 1"}
    body = {"signals": {"speed": {"name": "VehicleSpeed", **motion_group}},
            "options": {"wheelbase": 3.1, "yaw_right": True}}  # fmt: skip
    for wheelbase in (3.1, 2.9):  # the same signals replace the earlier options
        body["options"]["wheelbase"] = wheelbase
        assert client.put(url, json=body).status_code == 204
    setup = client.get(f"{API}/measurements/{drive}/vehicle-setup").json()
    assert setup["known"] and list(setup["signals"]) == ["speed"]
    assert setup["options"]["wheelbase"] == 2.9 and setup["options"]["yaw_right"]
    with session_scope() as s:
        assert s.query(VehicleSetup).count() == 1
    # Another one that this recording does not have is not used.
    body["signals"] = {"speed": {"name": "Other", **motion_group}}
    assert client.put(url, json=body).status_code == 204
    setup = client.get(f"{API}/measurements/{drive}/vehicle-setup").json()
    assert setup["known"] and setup["options"]["wheelbase"] == 2.9
    body["options"]["wheelbase"] = 0
    assert client.put(url, json=body).status_code == 422


@pytest.mark.parametrize("role, names", [
    ("turn_signal", "TurnSignal|TurnSigLvr_Stat|TurnIndicator|DirectionIndicator|Blinker_St"
                    "|TurnIndLeftRight"),
    ("turn_left", "TurnLampLeft|LeftTurnSignal|TurnSigLeft_On|BlinkerLinks|IndicatorLeft"),
    ("turn_right", "TurnLampRight|RightTurnIndicator|TurnLightRi|BlinkerRechts"),
    ("hazard", "HazardLights|HazardWarning_Active|Hazard_Sw|Warnblinker"),
    ("low_beam", "LowBeam|LoBeam_On|DippedBeam|HeadLampLow|HeadlightState|Abblendlicht"),
    ("high_beam", "HighBeam|HiBeam_Stat|MainBeamOn|BeamHigh|HeadLightHigh|Fernlicht"),
    ("fog_front", "FogLightFront|FrontFog|FogLmpFrnt|Nebelscheinwerfer"),
    ("fog_rear", "FogLightRear|RearFogLamp|Nebelschlussleuchte"),
    ("brake_light", "BrakeLight|BrakeLampStatus|StopLamp|StopLight_On|Bremslicht"),
    (None, "TurnRadius|TurnRate|HighBeamAssist|HighBeamRequest|LowBeam_Fault|TurnSignal_Valid"
           "|Cam_Obj1_TurnIndicator|TrafficLight1_Color|LocalHazardWarning|HighBattery|FuelIndicator"
           "|AmbientLight|BrakeLampSwitch|RainLightSensor|TurboSpeed|FlashMode|InteriorLight"),
])  # fmt: skip
def test_suggested_lamps(role, names):
    names = names.split("|")
    rows = [Row(x, x, "", "", "numeric", None, "", "CAN 1", 9) for x in names]
    assert {x.name: _lamp(x) for x in rows} == dict.fromkeys(names, role)
    if role:
        ((found, name),) = suggest_lamps(rows).items()
        assert found == role and len(name) == min(map(len, names))
    assert _lamp(Row("1", "LowBeam", "V", "", "numeric", None, "", "CAN 1", 9)) is None


def test_the_lamps_of_the_car(client, drive):
    signals = {name: x["id"] for (_, name), x in signals_by_name(client, drive).items()}
    speed = {"speed": signals["VehicleSpeed"]}

    def lamps(adjust=None, **chosen):
        chosen = {role: signals[name] for role, name in chosen.items()}
        r = ask(client, drive, speed | chosen, adjust=adjust or {}, max_points=10_000)
        t = np.array(r["t_ns"]) / NS
        return {k: np.array(v) for k, v in r["lamps"].items()}, t, r["notes"]

    assert lamps()[0] == {}
    # The lever says it all the time, and the lamp flashes. The hazard lights are both sides.
    lever, t, notes = lamps(turn_signal="TurnSignal", hazard="HazardLights", low_beam="LowBeam",
                            high_beam="HighBeam")  # fmt: skip
    turns, parks = (t > 24.6) & (t < 34.9), (t > 75.1) & (t < 87.9)
    assert set(lever) == {"left", "right", "low_beam", "high_beam"} and notes == []
    assert lever["left"][turns].all() and not lever["right"][turns].any()
    assert lever["left"][parks].all() and lever["right"][parks].all()
    assert not lever["left"][(t > 36) & (t < 74)].any()
    assert lever["right"][(t > 58.6) & (t < 65.9)].all()
    assert lever["low_beam"][(t > 3) & (t < 89)].all() and not lever["low_beam"][t < 1.9].any()
    assert lever["high_beam"].any() and lever["high_beam"].mean() < 0.02
    both, t, _ = lamps(turn_signal="TurnSignal", turn_left="TurnLampLeft")
    assert 0.4 < both["left"][turns].mean() < 0.6
    assert np.diff(both["left"][turns].astype(int)).clip(0).sum() == pytest.approx(14, abs=1)
    assert not both["right"][turns].any()

    # One signal for all headlights. A number that is not clear is off, and not guessed.
    switch = {"0": "Off", "1": "Low beam", "2": "High beam", "15": "Auto"}
    one, t, _ = lamps({x: {"values": switch} for x in ("low_beam", "high_beam")},
                      low_beam="GearPosition", high_beam="GearPosition")  # fmt: skip
    drives, parked = (t > 10) & (t < 70), t < 3.9
    assert one["low_beam"][drives].all() and not one["high_beam"].any()
    assert not one["low_beam"][parked].any()
    # Without texts, nobody knows which number is left.
    unknown, _, notes = lamps(turn_signal="YawRate")
    assert not unknown["left"].any() and "which number is left or right" in notes[0]


def test_a_car_without_fog_lights_is_known_too(client, drive):
    names = {"speed": ("VehicleSpeed", "VehicleStatus"), "low_beam": ("LowBeam", "VehicleLights"),
             "fog_rear": ("OtherFogLight", "VehicleLights")}  # fmt: skip
    body = {"signals": {role: {"name": name, "group": group, "source": "CAN 1"}
                        for role, (name, group) in names.items()}}  # fmt: skip
    assert client.put(f"{API}/vehicle-setup", json=body).status_code == 204
    setup = client.get(f"{API}/measurements/{drive}/vehicle-setup").json()
    assert setup["known"] and set(setup["signals"]) == {"speed", "low_beam"}


def test_the_dashboard(client, drive):
    signals = {name: x["id"] for (_, name), x in signals_by_name(client, drive).items()}
    chosen = {"speed": "VehicleSpeed"} | DASHBOARD
    r = ask(client, drive, {role: signals[name] for role, name in chosen.items()})
    t = np.array(r["t_ns"]) / NS
    shown = {k: np.array(v, float) for k, v in r["instruments"].items()}
    assert set(shown) == set(DASHBOARD) & set(vocabulary.INSTRUMENTS) and r["notes"] == []
    assert np.nanmax(shown["engine_speed"][t < 1]) == 0
    assert 700 < np.nanmin(shown["engine_speed"][t > 3]) < 800
    assert np.nanmax(shown["odometer"]) > 24025 and np.nanmin(shown["odometer"]) == 24025
    assert np.nanmedian(shown["outside_temperature"]) == 3.5
    lit = {k: np.array(v) for k, v in r["telltales"].items()}
    assert set(lit) == set(DASHBOARD) & set(vocabulary.TELLTALES)
    checks, drives, parks = (t > 0.3) & (t < 1), (t > 6) & (t < 85), (t > 90) & (t < 99)
    assert all(lit[x][checks].all() for x in ("abs", "airbag", "check_engine", "seat_belt"))
    assert not any(x[drives].any() for x in lit.values()) and lit["parking_brake"][parks].all()
    opened = {x for x in vocabulary.DOORS if lit[x][parks].any()}
    assert opened == {"door_fl", "door_rl", "trunk"} and lit["door_open"][(t > 91) & (t < 99)].all()

    # Other units, and one that is wrong: the car still drives.
    adjust = {"odometer": {"unit": "mi"}, "range": {"unit": "V"},
              "outside_temperature": {"unit": "degF"},
              "fuel_low": {"values": {"0": "on"}}}  # fmt: skip
    some = ["speed", "odometer", "range", "outside_temperature", "fuel_low"]
    r = ask(client, drive, {role: signals[chosen[role]] for role in some}, adjust=adjust)
    assert set(r["instruments"]) == {"odometer", "outside_temperature"} and r["speed"]
    assert r["instruments"]["odometer"][100] == pytest.approx(24025 * 1.609344, rel=1e-5)
    assert r["instruments"]["outside_temperature"][100] == pytest.approx(-15.833, abs=1e-3)
    assert "DistanceToEmpty has the unit V" in r["notes"][0]
    assert all(r["telltales"]["fuel_low"][1:9])


def test_the_pressure_of_the_brakes(client, drive):
    signals = {name: x["id"] for (_, name), x in signals_by_name(client, drive).items()}
    some = {"speed": "VehicleSpeed", "steering": "SteeringWheelAngle", "brake": "BrakePressed"}
    chosen = {role: signals[name] for role, name in (some | FORCES).items()}
    r = ask(client, drive, chosen, start_ns=60 * NS, end_ns=70 * NS)
    t, x = np.array(r["t_ns"]) / NS, {k: np.array(v) for k, v in r["instruments"].items()}
    assert set(x) == set(FORCES)
    # The brake assist adds something to the foot, and the ABS lets it out when the wheel locks.
    helps = (t > 66.4) & (t < 67.8)
    assert (x["brake_pressure"][helps] > x["pedal_pressure"][helps]).mean() > 0.8
    assert x["brake_pressure"][np.abs(t - 66.9) < 0.05].min() > 45
    assert x["brake_pressure"][np.abs(t - 67.1) < 0.05].max() < 45
    assert np.abs(x["steering_speed"]).max() > 60
    # Another unit, and one that is none
    r = ask(client, drive, chosen, adjust={"brake_pressure": {"unit": "MPa", "factor": 0.1},
                                           "steering_speed": {"unit": "km/h"}})  # fmt: skip
    assert max(r["instruments"]["brake_pressure"]) == pytest.approx(56, abs=3)
    assert "steering_speed" not in r["instruments"] and "km/h" in r["notes"][0]


def test_the_dashboard_of_another_car_is_suggested(client, drive):
    def keep(**names):
        body = {"signals": {role: {"name": name, "group": group, "source": "CAN 1"}
                            for role, (name, group) in names.items()}}  # fmt: skip
        assert client.put(f"{API}/vehicle-setup", json=body).status_code == 204
        return client.get(f"{API}/measurements/{drive}/vehicle-setup").json()

    speed = ("VehicleSpeed", "VehicleStatus")
    # Who has taken it away does not get it back.
    setup = keep(speed=speed, odometer=("Odometer", "TripData"))
    assert setup["known"] and set(setup["signals"]) == {"speed", "odometer"}
    # These were chosen for an electric car, and this one has an engine.
    setup = keep(speed=speed, power=("MotorPower", "ElectricDrive"))
    assert setup["known"] and set(setup["signals"]) == {"speed", *FORCES, *DASHBOARD}
    # Chosen before the single doors could be shown
    keep(speed=speed, odometer=("Odometer", "TripData"))
    with session_scope() as s:
        for x in s.scalars(select(VehicleSetup)):
            if set(x.signals) == {"speed", "odometer"}:
                x.options = x.options | {"had_dashboard": True}
    setup = client.get(f"{API}/measurements/{drive}/vehicle-setup").json()
    assert set(setup["signals"]) == {"speed", "odometer", *vocabulary.DOORS, *FORCES}
    # Chosen before the brake light could be shown
    chosen = {"speed": speed, "brake": ("BrakePressed", "VehicleStatus")}
    assert set(keep(**chosen)["signals"]) == {"speed", "brake"}
    with session_scope() as s:
        for x in s.scalars(select(VehicleSetup)):
            if "brake" in x.signals:
                x.options = x.options | {"had_dashboard": 2}
    setup = client.get(f"{API}/measurements/{drive}/vehicle-setup").json()
    assert set(setup["signals"]) == {"speed", "brake", "brake_light", *FORCES}
    # Chosen before there was a dashboard
    keep(speed=speed)
    with session_scope() as s:
        for x in s.scalars(select(VehicleSetup)):
            x.options = {k: v for k, v in x.options.items() if k != "had_dashboard"}
    setup = client.get(f"{API}/measurements/{drive}/vehicle-setup").json()
    assert setup["known"] and "engine_speed" in setup["signals"]


def test_brake_and_gear_with_other_texts(client, tmp_path):
    path = tmp_path / "german.blf"
    with can.Logger(path) as writer:
        for i in range(300):
            # Speed 36 km/h, brake pressed from 1 s to 2 s, then backwards
            data = bytes([36, 2 if 100 <= i < 200 else 1, 7 if i >= 200 else 1])
            writer(can.Message(i / 100, 1201, False, data=data, channel=0))
    mid = upload_ready(client, path)["id"]
    attach(client, mid, """VERSION ""
BU_: ECU
BO_ 1201 Fahrt: 3 ECU
 SG_ v_Fzg : 0|8@1+ (1,0) [0|255] "km/h" ECU
 SG_ Bremse_St : 8|2@1+ (1,0) [0|3] "" ECU
 SG_ Gang : 16|4@1+ (1,0) [0|15] "" ECU

VAL_ 1201 Bremse_St 1 "Nicht betaetigt" 2 "Betaetigt" ;
VAL_ 1201 Gang 1 "Vorwaerts" 7 "Rueckwaerts" ;
""")  # fmt: skip
    signals = client.get(f"{API}/measurements/{mid}/vehicle-setup").json()["signals"]
    assert set(signals) == {"speed", "brake", "gear"}
    r = ask(client, mid, signals)
    seconds = np.array(r["t_ns"]) / NS
    on, back = np.array(r["braking"]), np.array(r["backwards"])
    assert on[(seconds > 1.05) & (seconds < 1.95)].all()
    assert not on[(seconds < 0.95) | (seconds > 2.05)].any()
    assert back[seconds > 2.05].all() and not back[seconds < 1.95].any()
    assert max(r["y"]) == pytest.approx(20, abs=0.5) and r["y"][-1] == pytest.approx(10, abs=0.5)


def around(client, mid, signals, status=200, **body):
    signals = {k: i for k, i in signals.items() if "." in k}
    return ask(client, mid, signals, status, "surroundings", **body)


def test_others_are_where_they_really_are(client, drive):
    setup = client.get(f"{API}/measurements/{drive}/vehicle-setup").json()
    assert len([k for k in setup["signals"] if k.startswith("object.")]) == 32 * 32
    r = around(client, drive, setup["signals"])
    truth = vehicle_radar(T, TRUE, vehicle_traffic(T, TRUE))
    t = np.array(r["t_ns"]) / NS
    used = [n for n, x in enumerate(truth, 1) if x["valid"].any()]
    assert [o["key"] for o in r["objects"]] == [str(n) for n in used] and r["notes"] == []
    assert len(used) > 20
    for o in r["objects"]:
        true = truth[int(o["key"]) - 1]
        x = np.array(o["distance_x"], float)
        there = np.isfinite(x)
        valid = np.interp(t, T, true["valid"])
        begins = (np.diff(true["valid"].astype(int), prepend=0) > 0).sum()
        # Only the first moment of something new can be missing.
        assert (~there[valid == 1]).sum() <= begins and not there[valid == 0][5:].all()
        # When the next thing takes this place in the list, the frame arrives a bit later.
        changes = T[1:][np.diff(true["id"]) != 0]
        kept = np.abs(t[:, None] - changes[None]).min(axis=1, initial=1) > 0.06
        sure = there & (valid == 1) & kept
        assert sure.sum() >= 0.9 * (valid == 1).sum() - 2 * begins
        middle = x[sure] - 3.65  # from the bumper, as it was sent
        assert np.abs(middle - np.interp(t[sure], T, true["distance_x"])).max() < 0.4
        side = np.array(o["distance_y"], float)[sure]
        assert np.abs(side - np.interp(t[sure], T, true["distance_y"])).max() < 0.4
    kinds = {surroundings.TYPES[int(k)] for o in r["objects"] for k in o["type"] if k is not None}
    assert kinds == {"car", "truck", "pedestrian", "bicycle", "unknown"}
    left, right = r["lanes"]["left"], r["lanes"]["right"]
    at = np.searchsorted(t, 20)
    assert left["offset"][at] == pytest.approx(1.75, abs=0.01)
    assert right["offset"][at] == pytest.approx(-1.75, abs=0.01)
    assert left["offset"][np.searchsorted(t, 80)] is None  # parks, without any lines
    # Seen from the other side, it is the mirrored picture.
    r = around(client, drive, setup["signals"], options={"lanes_right": True})
    assert "The left line is on the right" in r["notes"][0]
    around(client, drive, {"object.1.colour": "x"}, 422)
    around(client, drive, {"object.1.distance_x": "x"}, 404)
    around(client, drive, setup["signals"], 413, end_ns=500 * NS)


def test_several_sensors(client, drive):
    by_name = {name: x["id"] for (_, name), x in signals_by_name(client, drive).items()}
    parts = {"distance_x": "PosX", "distance_y": "PosY", "speed_x": "VelX", "speed_y": "VelY",
             "type": "Class", "valid": "Valid", "height": "Height",
             "distance_z": "PosZ"}  # fmt: skip
    signals = {f"object.{n}.{x}": by_name[f"Obj0{n}_Dist{x[-1].upper()}"]
               for n in (1, 2, 3, 4) for x in ("distance_x", "distance_y")}  # fmt: skip
    for sensor, name in (("front_camera", "Cam"), ("left_radar", "CrFL")):
        for n in (1, 2, 3, 4):
            for key, x in parts.items():
                signals[f"{sensor}/object.{n}.{key}"] = by_name[f"{name}_Obj{n}_{x}"]
    for value, x in (("offset", "Offset"), ("valid", "Valid")):
        for side in ("left", "right"):
            signals[f"front_camera/lane.{side}.{value}"] = by_name[f"Lane{side.title()}_{x}"]
    r = around(client, drive, signals)
    t = np.array(r["t_ns"]) / NS
    assert [o["key"] for o in r["objects"]] == [
        *"1234", *(f"front_camera/{n}" for n in "1234"), *(f"left_radar/{n}" for n in "124")
    ]  # fmt: skip
    assert list(r["lanes"]) == ["front_camera/left", "front_camera/right"] and r["notes"] == []
    # What a sensor with a name sees is given from its own place, without any change.
    truth = seen_by(CORNER, vehicle_traffic(T, TRUE)[1], T)
    one = next(o for o in r["objects"] if o["key"] == "left_radar/2")
    x, y = (np.array(one[k], float) for k in ("distance_x", "distance_y"))
    sure = np.isfinite(x) & (np.interp(t, T, truth["Valid"]) == 1)
    assert sure.sum() > 10
    assert np.abs(x[sure] - np.interp(t[sure], T, truth["PosX"])).max() < 1.2
    assert np.abs(y[sure] - np.interp(t[sure], T, truth["PosY"])).max() < 1.2
    high, up = (np.array(one[k], float)[sure] for k in ("height", "distance_z"))
    assert set(high) == {1.5, 3.6}  # a car, and later a truck
    assert np.abs(up - (high / 2 - AXLE - CORNER["z"])).max() < 0.051
    # Each sensor has its own signs.
    sensors = {"left_radar": {"objects_right": True}, "front_camera": {"lanes_right": True}}
    turned = around(client, drive, signals, options={"sensors": sensors})
    other = next(o for o in turned["objects"] if o["key"] == "left_radar/2")
    at = int(np.flatnonzero(sure)[5])
    assert other["distance_y"][at] == -one["distance_y"][at] != 0
    assert other["distance_x"][at] == one["distance_x"][at]
    assert other["distance_z"] == one["distance_z"]  # up is always up
    assert turned["objects"][1]["distance_y"] == r["objects"][1]["distance_y"]
    assert turned["notes"] == [
        "front_camera: The left line is on the right. Change the positive side of the lanes."
    ]
    around(client, drive, {"Front/object.1.distance_x": "x"}, 422)
    around(client, drive, signals, 422, options={"sensors": {"front_camera": {"yaw": 500}}})
    # It is remembered with everything.
    names = {x["id"]: (g, name) for (g, name), x in signals_by_name(client, drive).items()}
    body = {"signals": {k: {"name": names[i][1], "group": names[i][0], "source": "CAN 1"}
                        for k, i in signals.items()},
            "options": {"sensors": {"left_radar": {"x": 3.4, "y": 0.8, "z": 0.4, "yaw": 50}}},
            }  # fmt: skip
    body["signals"]["speed"] = {"name": "VehicleSpeed", "group": "VehicleStatus", "source": "CAN 1"}
    assert client.put(f"{API}/vehicle-setup", json=body).status_code == 204
    setup = client.get(f"{API}/measurements/{drive}/vehicle-setup").json()
    assert setup["known"] and setup["signals"].items() >= signals.items()
    assert setup["options"]["sensors"]["left_radar"]["yaw"] == 50
    assert setup["options"]["sensors"]["left_radar"]["z"] == 0.4
    assert setup["options"]["objects_from_z"] == 0.2  # as before there was one


def log(client, path, dbc, frames):
    with can.Logger(path) as writer:
        for t, can_id, data in frames:
            writer(can.Message(t, can_id, False, data=data, channel=0))
    mid = upload_ready(client, path)["id"]
    attach(client, mid, dbc)
    return mid


def test_one_message_for_each_object(client, tmp_path):
    """Many radars send the same message again and again, with the number of the object in it."""
    dbc = """VERSION ""
BU_: R
BO_ 1211 Obj_1_General: 5 R
 SG_ Obj_ID : 0|8@1+ (1,0) [0|255] "" R
 SG_ Obj_DistLong : 8|8@1+ (1,0) [0|255] "m" R
 SG_ Obj_DistLat : 16|8@1- (1,0) [-128|127] "m" R
 SG_ Obj_VrelLong : 24|8@1- (1,0) [-128|127] "m/s" R
BO_ 1212 Obj_3_Extended: 3 R
 SG_ Obj_ID : 0|8@1+ (1,0) [0|255] "" R
 SG_ Obj_Length : 8|8@1+ (0.1,0) [0|25] "m" R
 SG_ Obj_Class : 16|8@1+ (1,0) [0|7] "" R

VAL_ 1212 Obj_Class 1 "Pkw" 2 "Lkw" ;
"""
    frames = []
    for i in range(100):
        t = i * 0.05
        frames.append((t, 1211, [3, 50 + i // 10, 2, 1, 0]))
        frames.append((t + 0.001, 1212, [3, 45, 1]))
        if i < 50:  # is gone after 2.5 s
            frames.append((t + 0.002, 1211, [7, 20, 253, 0, 0]))
            frames.append((t + 0.003, 1212, [7, 120, 2]))
    mid = log(client, tmp_path / "list.blf", dbc, frames)
    signals = client.get(f"{API}/measurements/{mid}/vehicle-setup").json()["signals"]
    assert set(signals) == {f"object.{x}" for x in (
        "id", "distance_x", "distance_y", "speed_x", "length", "type")}  # fmt: skip
    r = around(client, mid, signals, end_ns=5 * NS, options={"objects_from": 0})
    three, seven = r["objects"]
    assert (three["key"], seven["key"]) == ("3", "7")
    assert set(three["length"][2:99]) == {4.5} and set(seven["length"][2:50]) == {12.0}
    assert (three["type"][10], seven["type"][10]) == (1, 2)
    assert three["distance_x"][20] == pytest.approx(52, abs=0.6) and seven["distance_y"][20] == -3
    assert seven["distance_x"][-1] is None and three["distance_x"][-2] is not None
    # The same for a sensor with a name, next to one without.
    named = {f"rear_radar/{k}": i for k, i in signals.items()}
    both = around(client, mid, signals | named, end_ns=5 * NS)["objects"]
    assert [o["key"] for o in both] == ["3", "7", "rear_radar/3", "rear_radar/7"]
    assert both[3]["distance_x"][20] == both[1]["distance_x"][20] - 3.65


def test_objects_without_a_valid_signal(client, tmp_path):
    dbc = """VERSION ""
BU_: R
BO_ 1221 Target_A: 4 R
 SG_ Tgt1_PosX : 0|8@1+ (1,0) [0|255] "ft" R
 SG_ Tgt1_PosY : 8|8@1- (1,0) [-128|127] "ft" R
 SG_ Tgt2_PosX : 16|8@1+ (1,0) [0|255] "" R
 SG_ Tgt2_PosY : 24|8@1- (1,0) [-128|127] "V" R

VAL_ 1221 Tgt1_PosX 255 "SNA" ;
"""
    frames = []
    for i in range(100):
        first = [0, 0] if i < 30 else [255, 9] if i < 40 else [100, 10] if i < 70 else [20, 246]
        frames.append((i * 0.05, 1221, [*first, 30, 5]))
    mid = log(client, tmp_path / "targets.blf", dbc, frames)
    setup = client.get(f"{API}/measurements/{mid}/vehicle-setup").json()
    assert set(setup["signals"]) == {f"object.{n}.distance_{d}" for n in (1, 2) for d in "xy"}
    options = {"objects_from": 0, "objects_right": True}
    r = around(client, mid, setup["signals"], end_ns=5 * NS, options=options)
    assert [o["key"] for o in r["objects"]] == ["1"]
    assert "Tgt2_PosY has the unit V, which is no length. It is not used." in r["notes"]
    x, y = r["objects"][0]["distance_x"], r["objects"][0]["distance_y"]
    assert x[:40] == [None] * 40  # empty, then "not available"
    assert x[50] == pytest.approx(30.48) and y[50] == pytest.approx(-3.048)
    # Another object took the place. Nothing flew from one to the other.
    assert {round(v, 1) for v in x if v is not None} == {30.5, 6.1}

    # The mapping file can say what the DBC file does not.
    adjust = {
        "object.2.distance_y": {"unit": "m", "factor": -0.5, "offset": 1},
        "object.2.distance_x": {"unit": "km", "factor": 0.001},
    }
    r = around(client, mid, setup["signals"], end_ns=5 * NS, adjust=adjust,
               options={"objects_from": 2})  # fmt: skip
    second = next(o for o in r["objects"] if o["key"] == "2")
    assert second["distance_x"][50] == pytest.approx(32)
    assert second["distance_y"][50] == pytest.approx(-1.5)


def test_the_mapping_of_the_own_car(client, drive):
    signals = {name: x["id"] for (_, name), x in signals_by_name(client, drive).items()}
    chosen = {"speed": signals["VehicleSpeed"], "brake": signals["BrakePressed"],
              "gear": signals["GearPosition"]}  # fmt: skip
    plain = ask(client, drive, chosen)
    adjust = {"speed": {"factor": 2, "unit": "mph"},
              "brake": {"values": {"0": "Pressed", "1.0": "Off"}},
              "gear": {"values": {"14": "forwards", "1": "reverse"}}}  # fmt: skip
    r = ask(client, drive, chosen, adjust=adjust)
    at = np.searchsorted(r["t_ns"], 20 * NS)
    assert plain["speed"][at] == pytest.approx(14, abs=0.01)
    assert r["speed"][at] == pytest.approx(-14 * 3.6 * 2 * 0.44704, abs=0.02)
    assert r["braking"][at] and not plain["braking"][at] and r["backwards"][at]
    ask(client, drive, chosen, 422, adjust={"gear": {"values": {"x": "reverse"}}})


@pytest.mark.parametrize("name, group, others, key", [
    ("Obj01_DistX", "", ["Obj01_DistY"], "object.1.distance_x"),
    ("DistY", "FusionObject_07", ["DistX"], "object.7.distance_y"),
    ("Target3_RelVelX", "", ["Target3_X_Dist", "Target3_Y_Dist"], "object.3.speed_x"),
    ("ObjVrelLong", "Obj12", ["ObjDistLong", "ObjDistLat"], "object.12.speed_x"),
    ("Track_02_dx", "", ["Track_02_dy"], "object.2.distance_x"),
    ("Objekt4_Breite", "", ["Objekt4_PosX", "Objekt4_PosY"], "object.4.width"),
    ("Obj01_AccelX", "", ["Obj01_DistX", "Obj01_DistY"], "object.1.acceleration_x"),
    ("Obj01_DistXStd", "", ["Obj01_DistX", "Obj01_DistY"], "object.1.distance_x_error"),
    ("Obj01_ExistProb", "", ["Obj01_DistX", "Obj01_DistY"], "object.1.existence"),
    ("Obj01_DistX_Error", "", ["Obj01_DistX", "Obj01_DistY"], None),
    ("Obj01_DistX", "", [], None),  # nobody knows on which side it is
    ("LaneLeft_C0", "", [], "lane.left.offset"),
    ("C2", "Lane_Right", ["C0"], "lane.right.curvature"),
    ("NextLaneLeft_Offset", "", [], "lane.next_left.offset"),
    ("VFC_LaneHdr_AliveCtr", "", [], None),
    ("LaneLeft_LaneWidth", "", ["LaneLeft_C0"], "lane.left.lane_width"),
    ("LaneLeft_MarkingType", "", ["LaneLeft_C0"], "lane.left.type"),
    ("LaneLeft_Classification", "", ["LaneLeft_C0"], "lane.left.type"),
    ("LeftLinePattern", "", ["LaneLeft_C0"], "lane.left.type"),
    ("LaneChangeLeft_Active", "", ["LaneLeft_C0"], None),
    ("RoadEdgeRight_C0", "", [], "lane.road_edge_right.offset"),
    ("TrafficLight2_Color", "", [], "light.2.color"),
    ("TL_1_State", "", ["TL_1_DistX"], "light.1.color"),
    ("DistX", "CameraTrafficLight_03", ["Color"], "light.3.distance_x"),
    ("Ampel1_Farbe", "", [], "light.1.color"),
    ("TrafficLight_Colour", "", [], "light.1.color"),
    ("TrafficLight_Valid", "", [], None),  # without a color it says nothing
    ("HeadLight1_State", "", ["HeadLight1_Color"], None),
    ("TrafficSign04_Type", "", [], "sign.4.type"),
    ("TrafficSign_Type_2", "", ["TrafficSign_Type_1"], "sign.2.type"),
    ("TrafficSignSpeedLimit", "", [], "sign.1.value"),
    ("Sign_Type", "SignList", ["Sign_ID"], "sign.type"),
    ("Value", "CameraSign_1", ["Type"], "sign.1.value"),
    ("SteeringAngleSign", "", ["YawRate_Sign_Valid"], None),
    ("TurnSignal1_Type", "", [], None),
    ("FreeSpace_2_X", "", ["FreeSpace_2_Y", "FreeSpace_1_X", "FreeSpace_1_Y"], "point.2.x"),
    ("ISA_SpeedLimit", "", [], "limit.value"),
    ("EngineSpeedLimit", "", [], None),
    ("SpeedLimiterActive", "", [], None),
    ("Radar_Blind", "", ["Obj1_DistX", "Obj1_DistY"], "health.blind"),
    ("Radar_Blind", "", [], None),  # and nothing that it sees
    ("Road_Curvature", "", ["LaneLeft_C0"], "road.curvature"),
    ("RoadWheelAngle", "", ["LaneLeft_C0"], None),
])  # fmt: skip
def test_names_of_things_around(name, group, others, key):
    rows = [Row(x, x, "", "", "numeric", None, group, "CAN 1", 9) for x in (name, *others)]
    found, adjust = suggest_around(rows)
    assert [k for k, i in found.items() if i == name] == ([key] if key else [])
    if name == "C2":  # half of the curvature
        assert adjust[key].factor == 2


def test_the_state_of_a_light_is_only_a_color_when_its_texts_say_so():
    def state(texts):
        return Row("1", "TrafficLight1_State", "", "", "numeric", texts, "", "CAN 1", 9)

    assert suggest_around([state({"1": "Red", "2": "Green"})])[0] == {"light.1.color": "1"}
    assert suggest_around([state({"0": "Init", "1": "Tracked"})])[0] == {}


def test_suggestions_for_more_names_than_are_remembered(monkeypatch):
    """Each role once split all names again, which took minutes with 500,000 signals."""
    small = lru_cache(maxsize=50)(names.words.__wrapped__)
    monkeypatch.setattr("app.services.vehicle.words", small)
    monkeypatch.setattr("app.services.around.words", small)
    rows = [
        Row(str(i), f"BrakeValue{i}", "", "", "numeric", None, f"Msg{i}", "CAN 1", 9)
        for i in range(1000)
    ]
    rows.append(Row("v", "VehicleSpeed", "km/h", "", "numeric", None, "Motion", "CAN 1", 9))
    monkeypatch.setattr("app.services.vehicle.rows_of", lambda s, measurement_id: rows)
    assert suggest(None, "m").signals["speed"] == "v"
    assert small.cache_info().misses < 8 * len(rows)


def test_everything_around_the_sample_is_suggested(client, drive):
    setup = client.get(f"{API}/measurements/{drive}/vehicle-setup?suggest=true").json()
    count = Counter(re.sub(r"\..*", "", k) for k in setup["signals"] if "." in k)
    assert count == {"object": 32 * 32, "lane": 4 * 17 + 2 * 7, "sign": 4 * 16, "light": 3 * 14,
                     "point": 12 * 2, "space": 2, "limit": 4, "road": 3, "health": 9,
                     "function": 33}  # fmt: skip
    r = around(client, drive, setup["signals"], adjust=setup["adjust"])
    assert r["notes"] == []
    at = int(np.searchsorted(np.array(r["t_ns"]) / NS, 67))
    assert r["texts"][int(r["lights"][0]["color"][at])] == "Red"
    assert len(r["signs"]) == 4 and len(r["spaces"][""]["points"]) == 12
    edge = r["lanes"]["road_edge_left"]["offset"][int(np.searchsorted(r["t_ns"], 12 * NS))]
    assert edge == pytest.approx(5.4, abs=0.02)


def test_objects_can_be_missing_in_a_remembered_choice(client, drive):
    setup = client.get(f"{API}/measurements/{drive}/vehicle-setup").json()
    source = {"source": "CAN 1"}
    signals = {
        "speed": {"name": "VehicleSpeed", "group": "VehicleStatus", **source},
        "object.1.distance_x": {"name": "Obj01_DistX", "group": "Object_01", **source,
                                "adjust": {"factor": 2}},
        "object.40.distance_x": {"name": "Obj40_DistX", "group": "Object_40", **source},
        "object.8.distance_x": {"name": "Obj01_DistX", "group": "Object_08", **source},
    }  # fmt: skip
    assert client.put(f"{API}/vehicle-setup", json={"signals": signals}).status_code == 204
    kept = client.get(f"{API}/measurements/{drive}/vehicle-setup").json()
    assert kept["known"] and set(kept["signals"]) == {"speed", "object.1.distance_x"}
    assert kept["adjust"]["object.1.distance_x"]["factor"] == 2 and len(kept["adjust"]) == 1
    # The suggestions are still there for those who ask.
    again = client.get(f"{API}/measurements/{drive}/vehicle-setup?suggest=true").json()
    assert not again["known"] and again["signals"] == setup["signals"]
    # The same signals of the car replace the earlier choice.
    del signals["object.1.distance_x"]
    assert client.put(f"{API}/vehicle-setup", json={"signals": signals}).status_code == 204
    kept = client.get(f"{API}/measurements/{drive}/vehicle-setup").json()
    assert set(kept["signals"]) == {"speed"}


def test_setups_belong_to_a_user(entra, drive):  # noqa: F811
    ann, bob = sign_in("Ann"), sign_in("Bob")
    speed = {"name": "VehicleSpeed", "group": "VehicleStatus", "source": "CAN 1"}
    assert ann.put(f"{API}/vehicle-setup", json={"signals": {"speed": speed}}).status_code == 204
    with session_scope() as s:
        assert [x.owner for x in s.query(VehicleSetup)] == [
            ann.get(f"{API}/auth/me").json()["user"]["id"]
        ]
    assert bob.get(f"{API}/measurements/{drive}/vehicle-setup").status_code == 404
    body = {"signals": {"speed": "x"}, "start_ns": 0, "end_ns": 1}
    assert bob.post(f"{API}/measurements/{drive}/vehicle", json=body).status_code == 404


def test_the_car_in_3d_comes_from_a_file_of_the_server(client):
    from app.storage.local import get_storage

    path = get_storage().car_model
    assert client.get(f"{API}/car-model").status_code == 204  # the browser draws a simple one
    path.write_bytes(b"glTF one")
    try:
        first = client.get(f"{API}/car-model")
        assert (first.status_code, first.content) == (200, b"glTF one")
        same = client.get(f"{API}/car-model", headers={"If-None-Match": first.headers["ETag"]})
        assert (same.status_code, same.content) == (304, b"")
        path.write_bytes(b"glTF another")
        other = client.get(f"{API}/car-model", headers={"If-None-Match": first.headers["ETag"]})
        assert (other.status_code, other.content) == (200, b"glTF another")
    finally:
        path.unlink()
