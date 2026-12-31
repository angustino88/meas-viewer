"""Whether a sensor for the movement of the car can be right: physics, and the other sensors."""

from dataclasses import replace

import numpy as np
import pytest
from conftest import API, upload_ready
from fake_ai import endpoint  # noqa: F401
from test_assistant import FINISH, action, ask, report, run
from test_kept_analyses import removed

from app import benchmark_faults
from app.agent.tools import sensors
from app.core.config import get_settings
from app.processing import sensor_check
from app.processing.formula import Series
from app.processing.sensor_check import G
from app.services import examples

S = 1_000_000_000
WHEELS = ("wheel_speed_fl", "wheel_speed_fr", "wheel_speed_rl", "wheel_speed_rr")


def drive(step=0.01, length=100, **changed):
    """100 s with bends, and a stop. In m/s, m/s2 and rad, as the sensors of a real car say it:
    with some noise, a hill and an offset. `changed`: what a function makes out of the values"""
    t = np.arange(0, length, step)
    v = np.interp(t, [0, 10, 40, 50, 70, 80, 90, 100], [2, 20, 20, 8, 25, 25, 0, 0])
    v = v + np.sin(t / 2) * (v > 5)
    turn = 0.12 * np.sin(t / 4) * (v > 3)
    rng = np.random.default_rng(1)

    def noise(size):
        return rng.normal(0, size, len(t))

    found = {
        "speed": v * 1.03, "yaw_rate": turn + 0.005 + noise(0.002),
        "acceleration_x": np.gradient(v, t) + 0.4 * np.sin(t / 20) + noise(0.05),
        "acceleration_y": v * turn - 0.1 + noise(0.05),
        "steering": 16 * 2.7 * turn / np.maximum(v, 3),
    }  # fmt: skip
    found |= {x: np.round(v * (1 + 0.002 * i), 2) for i, x in enumerate(WHEELS)}
    ns = (t * S).round().astype("int64")
    return {k: Series(ns, changed[k](t, x.copy()) if k in changed else x)
            for k, x in found.items()}  # fmt: skip


def during(value, start=20, end=26):
    return lambda t, v: np.where((t >= start) & (t < end), value, v)


def states(there, braked=None):
    return {x.role: x for x in sensor_check.check(there, braked)}


def test_sensors_that_are_right():
    found = states(drive())
    assert {x.state for x in found.values()} == {"fits"} and len(found) == 9
    assert not any(x.parts for x in found.values())
    assert found["speed"].scale == pytest.approx(1.03, abs=0.01)
    assert sensor_check.check({}) == []


def test_a_wheel_cannot_stop_between_two_samples():
    found = states(drive(wheel_speed_rl=during(0)))
    wheel = found.pop("wheel_speed_rl")
    assert wheel.state == "impossible" and wheel.jump > 50 * G and wheel.braked is None
    assert [(p.start_ns / S, p.end_ns / S) for p in wheel.parts] == [
        pytest.approx((20, 26), abs=0.05)]  # fmt: skip
    assert {x.state for x in found.values()} == {"fits"}, "the others are not blamed for it"


@pytest.mark.parametrize("braked, state", [(1, "differs"), (0, "impossible"), (None, "differs")])
def test_a_brake_can_stop_a_wheel_fast(braked, state):
    """From 20 m/s to 0 in 0.07 s, which is 30 g"""
    locks = {"wheel_speed_fl": lambda t, v: v * np.interp(t, [30, 30.07, 30.4, 30.5], [1, 0, 0, 1])}
    there = drive(**locks)
    t = there["speed"].t
    pedal = None if braked is None else Series(t, np.where(t > 29 * S, float(braked), 0.0))
    wheel = states(there, pedal)["wheel_speed_fl"]
    assert wheel.state == state and 20 * G < wheel.jump < 40 * G
    assert wheel.braked == (None if braked is None else bool(braked))


@pytest.mark.parametrize(
    "role, change, state",
    [
        ("yaw_rate", during(0.0, 12, 40), "differs"),  # it is stuck
        ("yaw_rate", during(0.4), "differs"),
        ("yaw_rate", lambda _, v: -v, "turned"),
        ("acceleration_y", during(5.0), "differs"),
        ("yaw_rate", lambda _, v: np.degrees(v), "size"),
        ("steering", during(3.0), "differs"),
        ("acceleration_x", during(4.0), "differs"),
        ("acceleration_x", lambda _, v: v * 2.2, "size"),
        ("acceleration_x", lambda _, v: -v, "turned"),
        ("speed", during(0.0), "differs"),
        ("speed", lambda _, v: v * 1.609, "size"),  # mph
    ],
)
def test_the_sensor_that_stands_alone_is_the_wrong_one(role, change, state):
    found = states(drive(**{role: change}))
    assert found.pop(role).state == state
    assert {x.state for x in found.values()} <= {"fits"}, {k: x.state for k, x in found.items()}


def test_with_two_nobody_knows_which_one_is_wrong():
    there = drive(yaw_rate=during(0.4))
    del there["steering"]
    found = states(there)
    assert found["yaw_rate"].state == found["acceleration_y"].state == "one_of"


def test_a_car_that_stands_says_nothing():
    still = {k: Series(x.t, x.v * 0) for k, x in drive().items()}
    assert {x.state for x in states(still).values()} == {"unknown"}
    some = {k: x for k, x in drive().items() if k in ("speed", "yaw_rate")}
    assert states(some) == {}, "there is nothing to compare"
    invalid = {k: replace(x, v=np.full(len(x.t), np.nan)) for k, x in drive().items()}
    assert {x.state for x in states(invalid).values()} == {"unknown"}


@pytest.fixture(scope="module")
def broken(tmp_path_factory):
    folder = tmp_path_factory.mktemp("made")
    made = next(x for x in benchmark_faults.plan(12, seed=1) if x.fault == "wheel")
    benchmark_faults.write([made], examples.FOLDER / "vehicle.dbc", examples.FOLDER, folder)
    return folder / made.name


def test_the_assistant_checks_sensors(client, broken, endpoint, monkeypatch):  # noqa: F811
    monkeypatch.setattr(get_settings(), "ai_first_look", True)
    mid = upload_ready(client, broken)["id"]
    dbc = (examples.FOLDER / "vehicle.dbc").read_bytes()
    r = client.post(f"{API}/databases", files={"file": ("sensors.dbc", dbc)})
    assert r.status_code == 201, r.text
    database = r.json()["id"]
    file = {"database_id": database, "can_channel": 1}
    r = client.post(f"{API}/measurements/{mid}/databases", json=file)
    assert r.status_code in (201, 409), r.text  # 409: after other tests, it is found by itself
    endpoint.says(
        action("find_signals", text="wheel speed rear left"),
        action("find_signals", text="outside temperature"),
        action("check_sensor", signals=["WheelSpeedRL"], start_s=0, end_s=119),
        action("check_sensor", signals=["OutsideTemp"]),
        FINISH, report(),
    )  # fmt: skip
    a = run(client, mid, ask(client, mid))
    assert a["state"] == "done", a["error"]
    first = next(x for x in a["steps"] if x["title"] == "Check a sensor")
    assert first["given"], "nobody has asked for it, but this sensor cannot be right"
    one, other = [x for x in a["steps"] if x["title"] == "Check a sensor"][1:]
    assert "WheelSpeedRL [km/h]: IMPOSSIBLE for a real wheel." in one["text"]
    assert "Different from the other wheels: " in one["text"] and "WheelSpeedFR" not in one["text"]
    assert one["ranges"] and one["detail"] == "WheelSpeedRL; 0 s to 119 s"
    assert "Only the speeds of the wheels" in other["text"] and not other["ranges"]
    assert "fits to the other wheels" in first["text"] and len(first["ranges"]) == 3
    # Else it is attached by itself in the recordings of other tests. 409: they have it already
    removed(client, f"{API}/measurements/{mid}")
    assert client.delete(f"{API}/databases/{database}").status_code in (204, 409)


def test_the_first_look_leaves_out_what_is_right():
    assert not sensors.wrong_sensor("S1 Wheel: DIFFERENT from the other wheels: 1 time")
    assert sensors.wrong_sensor("S1 Wheel: IMPOSSIBLE for a real wheel.")
