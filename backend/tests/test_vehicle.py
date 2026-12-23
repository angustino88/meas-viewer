"""The vehicle view: the path from the signals of the car, and which signals these are."""

import can
import numpy as np
import pytest
from conftest import API, signals_by_name, upload_ready, wait_for
from sqlalchemy import delete
from test_auth import entra, sign_in  # noqa: F401

from app.core.db import session_scope
from app.domain.models import VehicleSetup
from app.processing import motion
from app.processing.formula import Series
from app.samples import VEHICLE_DBC, WHEELBASE, vehicle_drive, write_vehicle_log
from app.services.matching import Row
from app.services.vehicle import ROLES, _points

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
    if m.method != "gps":  # nobody knows the direction at the start, so up is taken
        a = np.radians(60) - np.pi / 2
        x, y = x * np.cos(a) - y * np.sin(a), x * np.sin(a) + y * np.cos(a)
        heading = heading + a
    t = m.t_ns / NS
    way = np.hypot(x - np.interp(t, T, TRUE["x"]), y - np.interp(t, T, TRUE["y"]))
    true = np.radians(60) + np.cumsum(TRUE["yaw_rate"]) * 0.01
    turned = np.degrees(heading - np.interp(t, T, true) + np.pi) % 360 - 180
    return np.nanmax(way), np.abs(turned).max()


@pytest.mark.parametrize("method, metres, degrees", [
    ("gps", 0.1, 16), ("yaw_rate", 0.3, 0.5), ("steering", 0.3, 0.5),
])  # fmt: skip
def test_the_path_is_the_true_one(method, metres, degrees):
    # Positions of a parking car are too close together to tell its direction well.
    m = motion.calculate(inputs(), method)
    way, turned = errors(m)
    assert way < metres and turned < degrees and m.gaps == 0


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
    assert client.post(f"{API}/measurements/{mid}/databases", json=body).status_code == 201


@pytest.fixture(autouse=True)
def nothing_chosen(client):
    with session_scope() as s:
        s.execute(delete(VehicleSetup))


def ask(client, mid, signals, status=200, **body):
    def ready():
        r = client.post(
            f"{API}/measurements/{mid}/vehicle",
            json={"signals": signals, "start_ns": 0, "end_ns": SECONDS * NS, **body},
        )
        if r.status_code == 202:
            return None
        assert r.status_code == status, r.text
        return r.json()

    return wait_for(ready)


def test_the_view_of_a_can_log(client, drive):
    setup = client.get(f"{API}/measurements/{drive}/vehicle-setup").json()
    names = {x["id"]: name for (_, name), x in signals_by_name(client, drive).items()}
    assert setup["known"] is False
    assert {role: names[i] for role, i in setup["signals"].items()} == {
        "speed": "VehicleSpeed", "yaw_rate": "YawRate", "steering": "SteeringWheelAngle",
        "brake": "BrakePressed", "gear": "GearPosition",
        "latitude": "Latitude", "longitude": "Longitude",
    }  # fmt: skip
    r = ask(client, drive, setup["signals"], max_points=500)
    assert r["method"] == "gps" and r["methods"] == ["gps", "yaw_rate", "steering"]
    assert len(r["t_ns"]) <= 502 and r["gaps"] == 0
    at = np.searchsorted(r["t_ns"], 80 * NS)
    assert r["backwards"][at] and not r["braking"][at] and r["wheel"][at] > 0.3
    assert r["braking"][np.searchsorted(r["t_ns"], 67 * NS)]
    assert r["value_tables"]["gear"]["14"] == "R"

    r = ask(client, drive, setup["signals"], options={"path": "yaw_rate"})
    assert r["stops"] == 3 and r["offset"] == pytest.approx(0.2, abs=0.02)
    # A part of the time has the same positions as the whole.
    part = ask(client, drive, setup["signals"], options={"path": "yaw_rate"},
               start_ns=40 * NS, end_ns=41 * NS)  # fmt: skip
    whole = np.interp(40.5 * NS, r["t_ns"], r["x"])
    assert np.interp(40.5 * NS, part["t_ns"], part["x"]) == pytest.approx(whole, abs=0.1)
    # The other sign gives the mirrored path.
    right = ask(client, drive, setup["signals"], options={"path": "yaw_rate", "yaw_right": True})
    assert right["x"][-1] == pytest.approx(-r["x"][-1], abs=1)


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
