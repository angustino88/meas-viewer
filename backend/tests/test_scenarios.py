"""The drives on a motorway, in a city and on a country road: what happens in them, and when."""

from itertools import islice, pairwise
from pathlib import Path

import can
import numpy as np
import pytest
from conftest import signals_by_name, upload_ready
from test_vehicle import NS, around, attach, nothing_chosen  # noqa: F401

from app import samples_car
from app.samples import VEHICLE_DBC, vehicle_lamps
from app.samples_scenarios import SCENARIOS, Trip, scene, write_scenario
from app.samples_video import Film

FOLDER = Path(__file__).parents[2] / "docs" / "example"
SAME, ONCOMING, CROSSING = 1, 2, 3


@pytest.fixture(scope="module", params=SCENARIOS)
def any_trip(request):
    return Trip(SCENARIOS[request.param])


@pytest.fixture(scope="module")
def motorway():
    return Trip(SCENARIOS["motorway"])


@pytest.fixture(scope="module")
def city():
    return Trip(SCENARIOS["city"])


@pytest.fixture(scope="module")
def country():
    return Trip(SCENARIOS["country_road"])


def gap(a, b):
    """Between two boxes: x, y, heading, length, width. Less than 0 is a crash."""

    def corners(x, y, h, length, width):
        c, s = np.cos(h), np.sin(h)
        for i, k in ((1, 1), (1, -1), (-1, -1), (-1, 1)):
            along, side = i * length / 2, k * width / 2
            yield x + along * c - side * s, y + along * s + side * c

    found = -np.inf
    for h in (a[2], b[2]):
        for ax, ay in ((np.cos(h), np.sin(h)), (-np.sin(h), np.cos(h))):
            one, two = (np.array([x * ax + y * ay for x, y in corners(*v)]) for v in (a, b))
            found = np.maximum(found, np.maximum(one.min(0) - two.max(0), two.min(0) - one.max(0)))
    return found


def test_the_recordings_in_the_repository_are_the_generated_ones():
    """After a change: python -m app.samples, then copy the files to docs/example."""
    known = {int(x.split()[1]) for x in VEHICLE_DBC.splitlines() if x.startswith("BO_ ")}
    for name in SCENARIOS:
        with can.BLFReader(FOLDER / f"{name}.blf") as log_file:
            # The motor and the battery of the electric car, or the engine of the others
            other = 1288 if SCENARIOS[name].car.electric else 1289
            assert {m.arbitration_id for m in islice(log_file, 5000)} == known - {other}
            assert log_file.stop_timestamp - log_file.start_timestamp == pytest.approx(120, abs=0.1)


def test_nobody_crashes_and_the_car_drives_as_its_signals_say(any_trip):
    t, own = any_trip.t, any_trip.own
    c, s = np.cos(own["heading"]), np.sin(own["heading"])
    some = slice(None, None, 5)
    car = [v[some] for v in (own["x"] + 1.4 * c, own["y"] + 1.4 * s, own["heading"])] + [4.5, 1.8]
    for x in any_trip.others:
        other = [x[k][some] for k in ("x", "y", "heading")] + list(x["size"])
        assert np.where(x["active"][some], gap(car, other), 1).min() > 0.3
    dx, dy = np.gradient(own["x"], t), np.gradient(own["y"], t)
    assert np.abs(np.hypot(dx, dy) - np.abs(own["speed"]))[5:-5].max() < 0.1
    # It moves to where it looks, and turns as much as the yaw rate says.
    fast = own["speed"] > 2
    assert np.abs(dy * c - dx * s)[fast].max() < 0.1
    turned = own["heading"][0] + np.cumsum(own["yaw_rate"]) * 0.01
    assert np.abs(np.degrees(turned - own["heading"])).max() < 1
    # No sign takes the place of another one in the list of the camera.
    for i in range(0, len(t), 20):
        place = own["x"][i], own["y"][i], own["heading"][i]
        stands = any_trip.camera.stands
        seen = []
        for k, (at, side, *_) in enumerate(stands):
            x, y = any_trip.camera._place(at, side, place)
            if abs(y) < x < any_trip.plan.seen or (-8 < x < any_trip.plan.seen and abs(y) < 10):
                seen.append(k % 4)
        assert len(seen) == len(set(seen))


def on_the_line(trip, start, end):
    """The sides to which the car leaves its lane in this time."""
    found = set()
    for i in range(int(start * 100), int(end * 100), 4):
        found |= {side for _, side, _ in trip.at(i).leaves.values()} - {0}
    return found


def test_the_motorway(motorway):
    # Changes the lane to overtake, comes back, and leaves the lane for a moment without a reason
    assert on_the_line(motorway, 0, 14) == set()
    assert on_the_line(motorway, 49, 54) == {1}
    before, beside, back = (motorway.at(i * 100) for i in (10, 24, 35))
    assert set(before.lines) == {"Left", "Right", "NextLeft"}  # it is in the first lane
    assert set(beside.lines) == {"Left", "Right", "NextLeft", "NextRight"}
    assert before.lines == back.lines and beside.lines["Right"] == before.lines["Left"]
    times = [motorway.at(i).leaves["Left"][2] for i in range(1300, 1550, 10)]
    assert times[0] > 5 and 0 < times[-1] < 1
    # A car is in the blind spot before the first change. Later it is a motorcycle.
    rear = motorway.seen_by_others()["CrRL"]
    zones = np.array([x["Zone"] * x["Valid"] for x in rear])
    assert (zones[:, 1100] == 1).any() and (zones[:, 850] == 2).any()
    assert not zones[:, 1450:1900].any()  # nothing is there while it changes the lane
    k = int(np.argmax(zones[:, 7060]))
    assert zones[k, 7060] == 1 and rear[k]["Class"][7060] == 5
    # Another car changes into the lane just ahead, and becomes the one to follow.
    radar = motorway.radar()

    def follows(i):
        return min((x["distance_x"][i] for x in radar if x["selected"][i]), default=np.inf)

    assert follows(3700) > 50 and follows(4000) < 25
    assert motorway.own["speed"][7000] < 4 and motorway.at(6000).limit == (80, 1)

    # After the traffic jam, a truck changes the lane because of a car that has broken down.
    assert follows(10000) > 60 and 15 < follows(10500) < 55
    first = next(x for x in radar if x["selected"][10500])
    assert first["class"][10500] == 2 and first["side"][9900] == 0
    assert np.gradient(motorway.own["speed"], motorway.t)[10300] < -2
    stands = [x for x in motorway.others if x["kind"] == 1 and x["side"][0] == -3.15]
    assert len(stands) == 1 and np.ptp(stands[0]["along"]) == 0


def test_the_city(city):
    def walks(i):
        return [x for x in city.others if x["active"][i] and x["crosses"] and x["kind"] == 3]

    stands = city.own["speed"] < 0.01
    for start, end in ((0, 3.6), (13.4, 17.6), (28.4, 34.6), (61.4, 65.6), (77.4, 79.6)):
        assert stands[int(start * 100) : int(end * 100)].all()
    assert len(walks(1400)) == 2
    colors = [city.at(int(p * 100)).lights[1]["Color"] for p in (24, 25.5, 30, 34.5, 36)]
    assert colors == [3, 2, 1, 4, 3] and city.at(3000).lights[3]["Color"] == 3
    assert city.at(3000).lights[1]["Arrow"] == 1  # to the left, where it then goes
    turned = np.degrees(city.own["heading"][4500] - city.own["heading"][3000])
    assert turned == pytest.approx(90, abs=1)
    assert city.at(4000).lines == {} and "Left" in city.at(5000).lines  # none on the crossing
    # Passes a bicycle, over the line in the middle
    assert on_the_line(city, 45, 53) == {1}
    # A child runs in front of the car.
    (child,) = walks(6000)
    assert np.gradient(city.own["speed"], city.t)[6050] < -8
    # Drives around a truck that stands in its lane, then another car leaves its place just ahead.
    assert stands[9240:9410].all() and on_the_line(city, 95, 103) == {1, 2}
    ahead = [x for x in city.radar() if x["selected"][10500]]
    assert len(ahead) == 1 and ahead[0]["distance_x"][10500] < 12 and ahead[0]["class"][10500] == 1
    assert [city.at(int(p * 100)).lights[1]["Color"] for p in (108, 109.5, 114, 119)] == [
        3,
        2,
        1,
        3,
    ]
    types = {kind for _, _, kind, *_ in city.camera.stands}
    assert {7, 8, 9} <= types  # pedestrian crossing, stop, give way


def test_the_country_road(country):
    # It goes back behind the tractor, because another car comes. Then it overtakes.
    assert on_the_line(country, 18, 22) == on_the_line(country, 27.5, 30) == {1, 2}
    assert np.abs(country.side[2350:2750]).max() < 0.15
    assert country.side[3300] == pytest.approx(3.4, abs=0.15)
    comes = [x for x in country.others if x["against"] and x["active"][2100]]
    assert min(x["along"][2100] - country.along[2100] for x in comes) < 120

    # The sensors fail one after the other, and say so.
    radar = country.radar()
    count = sum((x["valid"] > 0).astype(int) for x in radar)
    assert not count[6000:6750].any() and count[5900] > 5 and count[7000] > 5
    assert country.at(6700).radar["Radar_Starting"]
    assert country.at(6100).radar["Radar_Fail"] and not country.at(5900).radar["Radar_Fail"]
    blocked = country.at(4200)
    assert blocked.camera["Cam_SensorState"] == 3 and not blocked.lines and not blocked.signs
    assert not any(x["Valid"][4200] for x in country.seen_by_others()["Cam"])
    assert country.at(50).camera["Cam_Starting"] and country.at(50).radar["Radar_Starting"]
    # The radar sees everything too far to the right while it is turned to the left.
    assert country.at(5000).radar["Radar_AziOutOfSpec"]
    for x in radar:
        if x["valid"][5000] and x["distance_x"][5000] > 30:
            here = x["distance_x"][5000], x["distance_y"][5000]
            half = x["length"][5000] / 2 * (1 if x["against"][5000] else -1)
            turned = np.arctan2(*reversed(here)) - np.arctan2(
                x["left"][5000] + half * np.sin(country_heading(x, country, 5000)),
                x["ahead"][5000] + half * np.cos(country_heading(x, country, 5000)) - 3.65,
            )
            assert np.degrees(turned) == pytest.approx(-2.6, abs=0.01)


def test_the_country_road_goes_on(country):
    # Gives way to a car that comes over the line in a curve, then overtakes three bicycles
    assert on_the_line(country, 77, 82) == {2}
    assert country.at(9000).camera["Cam_SensorState"] == 2  # the sun
    assert on_the_line(country, 98.5, 107) == {1, 2}
    bicycles = [x for x in country.others if x["kind"] == 4]
    assert len(bicycles) == 3
    for x in bicycles:
        assert x["along"][9700] > country.along[9700] and x["along"][10500] < country.along[10500]
    # Waits for a train. The lights flash until it has gone.
    assert (country.own["speed"][11440:11860] < 0.01).all()
    trains = [x for x in country.others if x["kind"] == 2 and x["crosses"]]
    assert any(abs(x["side"][11500]) < 9.25 for x in trains)
    assert not any(abs(x["side"][11900]) < 9.25 for x in trains)
    light = country.at(11000).lights[1]
    assert (light["Color"], light["Flashing"], light["Type"]) == (1, 1, 3)
    assert country.at(11900).lights[1]["Color"] == 0


def test_nothing_changes_at_once(any_trip):
    """The acceleration of a car needs a moment, and nobody steers like a machine."""
    t, own = any_trip.t, any_trip.own
    accel = np.gradient(own["speed"], t)
    assert np.abs(np.gradient(accel, t))[5:-5].max() < 35  # m/s³, for an emergency stop
    assert np.abs(accel).max() < 9 and np.abs(own["speed"] * own["yaw_rate"]).max() < 6.5
    assert np.abs(np.degrees(np.gradient(own["wheels"], t)) * 15).max() < 720  # deg/s, by hand


def test_the_time_gap_of_the_acc_fits(any_trip):
    """When it has followed for a while, the gap is about the one that is set."""
    t, plan = any_trip.t, any_trip.plan
    target = np.full(len(t), np.inf)
    for x in any_trip.radar():
        target = np.where(x["selected"] > 0, np.minimum(target, x["distance_x"]), target)
    follows = np.zeros(len(t), bool)
    for start, end in plan.does.acc:
        follows |= (t > start) & (t < end)
    for start, end in plan.does.override:
        follows &= (t < start) | (t > end + 10)  # needs time to fall back
    fast = follows & (any_trip.own["speed"] > 8) & np.isfinite(target)
    if fast.any():
        gaps = target[fast] / any_trip.own["speed"][fast]
        assert 1.2 < np.median(gaps) < 2.5 and (gaps > 0.5).all()


def test_the_pressure_fits_to_the_braking(any_trip):
    t, own = any_trip.t, any_trip.own | any_trip.brakes()
    speed, brakes, foot = np.abs(own["speed"]), own["BrakePressure"], own["BrakePedalPressure"]
    accel, electric = np.gradient(speed, t), any_trip.plan.car.electric

    def apart(now: np.ndarray) -> np.ndarray:
        """More than 0.3 s from it."""
        return np.convolve(now, np.ones(61), "same") == 0

    assert (brakes[apart(own["brake"])] < 1).all() and (foot[apart(own["pedal"])] < 1).all()
    assert 0 <= foot.min() and brakes.max() < 130 and np.abs(np.diff(brakes)).max() < 8
    # The harder it brakes, the higher is the pressure. The motor of an electric car helps.
    hard = (accel < -1.5) & (speed > 1) & apart(~own["brake"])
    if hard.any():
        each = brakes[hard] / -accel[hard]
        assert each.max() < 14 and (electric or each.min() > 6)
    assert (foot[own["emergency"] & (speed > 1)] < 12).all()
    # Nobody lifts the foot for a tenth of a second.
    edges = np.flatnonzero(np.diff(own["brake"].astype(int)))
    assert (np.diff(edges) > 30).all()


def test_the_electric_car_brakes_with_its_motor():
    trip = Trip(SCENARIOS["city"])
    own = trip.own | trip.brakes()
    slows = trip.between(103.2, 104.6)  # for the car that leaves its place
    assert (own["BrakePedalPressure"][slows] > 8).all() and (own["BrakePressure"][slows] < 1).all()
    # For the child it stops at once, and the motor would be too slow for that.
    child = own["emergency"] & (np.gradient(own["speed"], trip.t) < -7)
    assert child.sum() > 50
    assert own["BrakePressure"][child].min() > 70 and own["BrakePedalPressure"][child].max() < 1
    power = samples_car.messages(trip.t, own, trip.plan.car)["ElectricDrive"]["MotorPower"]
    assert power[slows].min() < -20 and power[child].min() > -2


def test_the_car_park(any_trip):
    if any_trip.plan is not SCENARIOS["parking"]:
        return
    gear, speed = any_trip.own["gear"], any_trip.own["speed"]
    assert {0, 1, 14, 15} == set(gear)
    assert (speed[gear == 14] <= 1e-6).all() and (speed[gear == 1] >= -1e-6).all()
    assert (np.abs(speed[(gear == 0) | (gear == 15)]) < 0.02).all()
    # It leaves its place, drives in its lane, and stands straight beside the street.
    turned = np.degrees(any_trip.own["heading"])
    assert turned[0] == -90 and abs(turned[2300]) < 2 and abs(turned[-1]) < 1
    assert np.abs(any_trip.side[4600:7800]).max() < 0.1
    assert any_trip.side[-1] == pytest.approx(-2.5, abs=0.1)


def country_heading(x, trip, i):
    return x["heading"][i] - trip.own["heading"][i]


def test_the_view_shows_a_change_of_the_lane(client, tmp_path):
    path = tmp_path / "motorway.blf"
    write_scenario(path, SCENARIOS["motorway"])
    mid = upload_ready(client, path)["id"]
    attach(client, mid, VEHICLE_DBC)
    ids = {name: x["id"] for (_, name), x in signals_by_name(client, mid).items()}
    signals = {f"camera/lane.{side}.{key}": ids[f"Lane{side.title()}_{name}"]
               for side in ("left", "right") for key, name in (
                   ("offset", "Offset"), ("valid", "Valid"), ("crossing", "Crossing"),
                   ("departure", "DepartureSide"), ("tlc", "TLC"))}  # fmt: skip
    signals |= {f"rear/object.{n}.{key}": ids[f"CrRL_Obj{n}_{name}"]
                for n in range(1, 5) for key, name in (
                    ("distance_x", "PosX"), ("distance_y", "PosY"), ("valid", "Valid"),
                    ("type", "Class"), ("zone", "Zone"), ("ttm", "TTM"))}  # fmt: skip
    r = around(client, mid, signals, end_ns=75 * NS)
    assert r["notes"] == []
    t = np.array(r["t_ns"]) / NS

    def at(values, when):
        return values[int(np.searchsorted(t, when))]

    left, right = r["lanes"]["camera/left"], r["lanes"]["camera/right"]
    assert [at(x["offset"], 10) for x in (left, right)] == pytest.approx([1.875, -1.875], abs=0.01)
    assert at(left["tlc"], 10) is None and at(left["tlc"], 15) < 2
    assert (
        at(left["crossing"], 15.8) == 1 and r["texts"][int(at(left["departure"], 15.8))] == "Left"
    )
    zones = {r["texts"][int(v)] for o in r["objects"] if (v := at(o["zone"], 11)) is not None}
    assert "Blind spot" in zones


def test_the_turn_signals_fit_to_the_drive(any_trip):
    """On before each lane change, except when the car leaves its lane without a reason."""
    t, plan = any_trip.t, any_trip.plan
    lamps = vehicle_lamps(t, plan.lamps)
    for (start, a), (end, b) in pairwise(plan.side):
        swerves = any(x < end and y > start for x, y in plan.does.aes)
        if abs(b - a) < 1.8 or swerves:
            continue
        now = (t > start) & (t < end - 0.8)
        assert (lamps["TurnSignal"][now] == (1 if b > a else 2)).all(), start
    lit = lamps["TurnLampLeft"] | lamps["TurnLampRight"]
    assert not lit[(lamps["TurnSignal"] == 0) & ~lamps["HazardLights"]].any()
    if plan is SCENARIOS["motorway"]:
        assert not lit[(t > 48) & (t < 54)].any()
    if plan is SCENARIOS["country_road"]:  # nobody is dazzled
        for x in any_trip.radar():
            other = (x["valid"] > 0) & (x["class"] != 0)
            assert not (other & lamps["HighBeam"]).any()


@pytest.mark.parametrize("name", ["city", "parking"])
def test_parked_cars_are_in_a_lane_for_parking_and_people_walk_beside_it(name):
    """Nobody parks on the pavement, and nobody walks or drives through a parked car."""
    trip = Trip(SCENARIOS[name])
    film = Film(scene(name, trip))
    assert film.lanes
    for a, b, right, left in film.lanes:
        assert 1.9 < left - right < 2.6 and b > a
        for one in trip.others:
            if one["kind"] == 3 and not one["crosses"]:
                along, side, active = (np.broadcast_to(one[k], len(trip.t))
                                       for k in ("along", "side", "active"))  # fmt: skip
                there = active & (along > a) & (along < b) & (np.abs(np.gradient(side)) < 1e-4)
                assert not (there & (side > right) & (side < left)).any()
    still = [x for x in trip.others if x["still"] and x["kind"] in (1, 2)]
    boxes = [(x["x"][0], x["y"][0], x["heading"][0], *x["size"]) for x in still]
    for k, one in enumerate(boxes):
        for other in boxes[k + 1 :]:
            if np.hypot(one[0] - other[0], one[1] - other[1]) < 7:
                assert gap(one, other) > 0.2


def test_the_street_in_the_city_has_free_places():
    trip = Trip(SCENARIOS["city"])
    parked = [x for x in trip.others if x["still"] and x["kind"] in (1, 2) and x["side"][0] < -4]
    at = np.sort([x["along"][0] for x in parked])
    assert np.diff(at).max() > 15 and np.median(np.diff(at)) > 7
    assert len({x["size"] for x in parked}) > 3
