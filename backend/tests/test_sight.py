"""The sensors of the samples only see what a radar or a camera can see from its place."""

import numpy as np
import pytest

from app.samples import CAMERA, CORNER
from app.samples_scenarios import SCENARIOS, Trip
from app.samples_sight import CYCLES, FRONT, GUESSES, STEP, in_picture, sight
from app.samples_traffic import BICYCLE, CAR, PEDESTRIAN, POST, SIZES, TRUCK

N = 300  # 3 s
OWN = {k: np.zeros(N) for k in ("x", "y", "heading")}
BOTH = pytest.mark.parametrize("sensor", [FRONT, CAMERA], ids=["radar", "camera"])


def thing(kind, x, y, drives=True, heading=0.0):
    """Ahead of the rear axle of the car, which stands and looks along x."""
    values = {"x": x, "y": y, "heading": heading, "active": 1}
    return {k: np.broadcast_to(np.asarray(v, float), N) for k, v in values.items()} | {
        "kind": kind, "size": SIZES[kind], "still": not drives,
    }  # fmt: skip


def seen(sensor, *things):
    return [bool(x["seen"][-1]) for x in sight(list(things), OWN, sensor)]


@BOTH
def test_a_car_hides_who_walks_behind_it(sensor):
    walker = thing(PEDESTRIAN, 21, 7.2)
    parked = thing(CAR, 17, 5.5, drives=False)
    assert seen(sensor, walker) == [True]
    assert seen(sensor, walker, parked)[0] is False
    assert seen(sensor, walker, thing(CAR, 30, 5.5))[0] is True  # behind the walker
    assert seen(sensor, thing(PEDESTRIAN, 21, 2), parked)[0] is True  # in front of the car
    assert seen(sensor, walker, thing(PEDESTRIAN, 17, 5.7), thing(POST, 16, 5.3))[0] is True


@BOTH
def test_a_row_of_parked_cars_hides_its_end(sensor):
    row = [thing(CAR, x, -4.7, drives=False) for x in np.arange(12, 110, 6.5)]
    found = seen(sensor, *row)
    assert found[:3] == [True] * 3 and not any(found[8:])
    assert found == sorted(found, reverse=True)


def test_past_the_car_ahead():
    first, second, third = (thing(CAR, x, 0) for x in (20, 35, 50))
    assert seen(CAMERA, first, second, third) == [True, False, False]
    # The waves of a radar go through below the first one, but not below two, or below a truck.
    assert seen(FRONT, first, second, third) == [True, True, False]
    assert sight([first, second], OWN)[1]["hidden"][-1] == 2
    assert seen(FRONT, thing(TRUCK, 20, 0), second) == [True, False]
    assert seen(FRONT, first, thing(PEDESTRIAN, 26, 0)) == [True, False]
    assert seen(FRONT, first, thing(CAR, 35, 0, drives=False)) == [True, False]
    for sensor in (FRONT, CAMERA):  # a truck is higher than a car
        assert seen(sensor, first, thing(TRUCK, 38, 0)) == [True, True]


def test_how_far():
    def farthest(sensor, kind, degrees):
        a = np.radians(degrees + sensor["yaw"])
        for r in np.arange(200, 1, -1):
            x, y = sensor["x"] + r * np.cos(a), sensor["y"] + r * np.sin(a)
            if seen(sensor, thing(kind, x, y)) == [True]:
                return r
        return 0

    assert farthest(FRONT, CAR, 0) == 119 and farthest(FRONT, CAR, 30) == 69
    assert 60 < farthest(FRONT, PEDESTRIAN, 0) < 80 and 30 < farthest(FRONT, PEDESTRIAN, 30) < 50
    assert farthest(FRONT, CAR, 58) < 30 and farthest(FRONT, CAR, 62) == 0
    assert farthest(CAMERA, PEDESTRIAN, 0) < 60 < farthest(CAMERA, CAR, 0)
    assert farthest(CORNER, BICYCLE, 0) < farthest(CORNER, CAR, 0) < CORNER["range"]


def test_the_sensor_needs_some_cycles_and_guesses_for_a_moment():
    y = np.where(np.arange(N) < 200, 3.0, 7.2)  # goes behind the parked car after 2 s
    walker = thing(PEDESTRIAN, 21, y) | {"active": np.arange(N) >= 50}
    about = sight([walker, thing(CAR, 17, 5.5, drives=False)], OWN)[0]
    there = np.flatnonzero(about["seen"])
    assert there[0] == 50 + (CYCLES - 1) * STEP
    assert there[-1] == pytest.approx(200 + GUESSES * 100, abs=STEP + 1)
    assert not about["guessed"][:200].any() and (about["guessed"][200 : there[-1]] > 0).all()
    assert about["guessed"].max() < GUESSES


def test_a_truck_can_be_in_front_of_a_sign():
    way = np.arange(0, 200, 0.25)
    road = way, way, np.zeros(len(way)), np.zeros(len(way))
    signs = [(40, -5, 2.2), (40, 5, 2.2), (40, 0, 5.6)]

    def free(*things):
        return [bool(x[-1]) for x in in_picture(signs, road, list(things), OWN, CAMERA)]

    assert free() == [True] * 3
    assert free(thing(TRUCK, 25, -2.8)) == [False, True, True]
    assert free(thing(CAR, 25, -2.8)) == [True] * 3


@pytest.mark.parametrize("name", SCENARIOS)
def test_nobody_is_seen_through_cars(name):
    """Checked in another way: the line to the middle of a person goes through no car."""
    trip = Trip(SCENARIOS[name])
    c, s = np.cos(trip.own["heading"]), np.sin(trip.own["heading"])
    from_x, from_y = trip.own["x"] + FRONT["x"] * c, trip.own["y"] + FRONT["x"] * s
    some = np.arange(0, len(trip.t), 50)
    cars = [x for x in trip.others if x["kind"] in (CAR, TRUCK)]
    middles, through = 0, 0
    for one in trip.radar():
        for i in some[(one["valid"][some] > 0) & (one["class"][some] == PEDESTRIAN)]:
            if one["guessed"][i]:
                continue
            middles += 1
            part = np.linspace(0, 0.98, 200)
            x = from_x[i] + part * (one["x"][i] - from_x[i])
            y = from_y[i] + part * (one["y"][i] - from_y[i])
            for car in cars:
                if car["active"][i] and np.hypot(car["x"][i] - x, car["y"][i] - y).min() < 1:
                    h, dx, dy = car["heading"][i], x - car["x"][i], y - car["y"][i]
                    along, side = dx * np.cos(h) + dy * np.sin(h), dy * np.cos(h) - dx * np.sin(h)
                    length, width = car["size"]
                    if ((abs(along) < length / 2) & (abs(side) < width / 2)).any():
                        through += 1  # a part of the person can still be beside the car
                        break
    assert through <= middles * 0.05
    assert middles > 20 or name != "city"
