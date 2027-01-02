"""What radars and cameras say about the things around the car, and about themselves."""

import csv
import re
from itertools import islice
from pathlib import Path

import can
import cantools
import numpy as np
import pytest
from conftest import signals_by_name
from test_vehicle import (  # noqa: F401
    NS,
    SECONDS,
    TRUE,
    T,
    around,
    drive,
    log,
    nothing_chosen,
)

from app.processing import meanings, vocabulary
from app.processing.formula import Series
from app.processing.surroundings import Texts, flag, line, moments, share, without_these
from app.samples import (
    AXLE,
    CAMERA,
    VEHICLE_DBC,
    _road,
    vehicle_drive,
    vehicle_radar,
    vehicle_traffic,
)
from app.samples_sensors import SIGNS, about
from app.samples_traffic import packed

EXAMPLE = Path(__file__).parents[2] / "docs" / "vehicle_mapping_example.csv"


def rows():
    with EXAMPLE.open() as f:
        return [r for r in csv.DictReader(f) if not r["input"].startswith("#")]


def test_the_example_mapping_fits_to_the_sample():
    names = {x.split()[1] for x in VEHICLE_DBC.splitlines() if x.startswith(" SG_ ")}
    found = 0
    for row in rows():
        if "mounting_position" in row["input"] or ".option." in row["input"]:
            continue
        name = row["signal"]
        options = {name.replace("{n}", x) for n in range(1, 13) for x in (str(n), f"{n:02}")}
        assert options & names, name
        found += 1
        names -= options | {name.replace("{n}", f"{n:02}") for n in range(13, 33)}
    assert found > 140
    # Nothing in the sample is forgotten, except what the corner radar says about the kind.
    assert {x for x in names if not x.startswith("CrFL_")} == set()


def test_the_sample_in_the_repository_is_the_generated_one():
    """After a change of the sample: python -m app.samples, then copy both files to docs/example."""
    folder = EXAMPLE.parent / "example"
    assert (folder / "vehicle.dbc").read_text() == VEHICLE_DBC
    known = {int(x.split()[1]) for x in VEHICLE_DBC.splitlines() if x.startswith("BO_ ")}
    with can.BLFReader(folder / "vehicle.blf") as log_file:
        # This car has an engine, and nothing of the electric one.
        assert {m.arbitration_id for m in islice(log_file, 5000)} == known - {1289}


def test_the_list_of_the_radar():
    """32 objects with one message each, and each one keeps its place and its ID."""
    t = np.arange(0, 120, 0.01)
    d = vehicle_drive(t)
    objects = vehicle_radar(t, d, vehicle_traffic(t, d))
    there = np.array([x["valid"] > 0 for x in objects])[:, ::5]
    ids = np.array([x["id"] for x in objects])[:, ::5]
    assert len(objects) == VEHICLE_DBC.count(" Object_") == 32
    assert 20 < there.sum(axis=0).max() < 32 and np.median(there.sum(axis=0)) > 10
    assert not there[:, 86 * 20 + 1 : 92 * 20].any()  # it is blind
    assert ids[there].min() > 0 and ids[there].max() <= 255
    for now, one in zip(there.T, ids.T, strict=True):
        assert len(set(one[now])) == now.sum()
    for x in objects:  # nothing jumps while it has the same ID
        same = (x["valid"][1:] > 0) & (x["valid"][:-1] > 0) & (np.diff(x["id"]) == 0)
        for name in ("distance_x", "distance_y"):
            assert np.abs(np.diff(x[name])[same]).max(initial=0) < 1

    # Half a length from the point to which it measures, in the direction of the car, is its middle
    for x in objects:
        now, a = x["valid"] > 0, np.radians(x["turned"])
        to = np.where(x["against"] > 0, -0.5, 0.5) * x["length"]
        assert (
            np.abs(x["distance_x"] + to * np.cos(a) + 3.65 - x["ahead"])[now].max(initial=0) < 0.01
        )
        assert np.abs(x["distance_y"] + to * np.sin(a) - x["left"])[now].max(initial=0) < 0.01

    # What is in the frames is what was calculated
    message = cantools.database.load_string(VEHICLE_DBC, "dbc").get_message_by_name("Object_07")
    limits = [(x.start // 64, (x.start + x.length - 1) // 64) for x in message.signals]
    assert message.length == 32 and all(a == b for a, b in limits)
    values = {k: v[::50] for k, v in about(t, objects[6]).items()}
    frames = packed(message, {f"Obj07_{k}": v for k, v in values.items()})
    for i, frame in enumerate(frames):
        if there[6][i * 10]:
            found = message.decode(frame, decode_choices=False)
            for x in message.signals:
                sent = values[x.name.removeprefix("Obj07_")][i]
                assert abs(found[x.name] - sent) <= x.scale / 2 + 1e-9, x.name


def test_what_the_radar_says_about_the_traffic():
    """The direction, the lane and what is hidden fit to where everything is."""
    t = np.arange(0, 100, 0.01)
    d = vehicle_drive(t)
    objects = vehicle_radar(t, d, vehicle_traffic(t, d))
    said = [about(t, x) for x in objects]
    at = 2000  # drives straight on, behind another car
    ahead = said[0]
    assert (ahead["Direction"][at], ahead["Lane"][at], ahead["Occlusion"][at]) == (1, 1, 0)
    came = said[1]  # towards the car
    assert (came["Direction"][at], came["Lane"][at]) == (2, 2)
    walker = said[3]
    crosses = (walker["Valid"] > 0) & (t > 65) & (t < 71.9)
    assert crosses.any() and (walker["Direction"][crosses] == 3).all()
    assert set(walker["Lane"][crosses]) == {1, 2, 3}  # from one side to the other
    for x, one in zip(objects, said, strict=True):
        assert (one["Direction"][x["parked"] > 0] == 0).all()
        assert np.isfinite(one["YawRate"]).all() and np.abs(one["YawRate"]).max() <= 100
    # The closest thing is hardly ever hidden: only when somebody walks beside a long car.
    there = np.array([x["valid"] > 0 for x in objects])
    far = np.array([np.hypot(x["ahead"] - 3.65, x["left"]) for x in objects])
    closest = np.where(there, far, np.inf).argmin(axis=0)
    hidden = np.array([x["Occlusion"] for x in said])
    seen = there.any(axis=0)
    assert (hidden[closest, np.arange(len(t))][seen] == 0).mean() > 0.98 and (hidden == 2).any()


def series(*values, step=0.05):
    t = (np.arange(len(values)) * step * NS).round().astype("int64")
    return Series(t, np.array(values, float))


@pytest.mark.parametrize("key, good", [
    ("object.3.existence", True), ("front_radar/object.3.ttc", True), ("light.1.color", True),
    ("sign.value", True), ("point.12.x", True), ("health.blind", True), ("limit.value", True),
    ("lane.road_edge_left.c3", True), ("space.valid", True), ("a/health.hot", True),
    ("function.aeb.state", True), ("function.bsw.warning_left", True),
    ("front_radar/function.aeb.state", False), ("function.state", False),
    ("function.aeb.set_speed", False), ("function.autopilot.state", False),
    ("point.x", False), ("health.1.blind", False), ("lane.middle.offset", False),
    ("light.1.colour", False), ("A/health.hot", False), ("object.3.existence\n", False),
])  # fmt: skip
def test_keys(key, good):
    assert bool(re.fullmatch(vocabulary.AROUND.strip("^$"), key)) == good
    if good:
        sensor, kind, _, value = vocabulary.split(key)
        assert value in vocabulary.VALUES[kind] and (sensor == "") == ("/" not in key)


@pytest.mark.parametrize("text, said", [
    ("Not blind", False), ("Blind", True), ("Blindness detected", True), ("No failure", False),
    ("Failure", True), ("OK", False), ("Normal", False), ("Too hot", True), ("Overheated", True),
    ("Constant light", False), ("Flashing", True), ("nicht aktiv", False), ("Aktiv", True),
    ("Level 3", None), ("Notice", None),
])  # fmt: skip
def test_yes_or_no(text, said):
    assert meanings.yes_or_no(text) is said


def test_flags_and_shares():
    assert flag(series(0, 1, 2), {}, "health.blind").v.tolist() == [0, 1, 1]
    # The texts win over the numbers.
    turned = flag(
        series(0, 1, 7), {"0": "Blind", "1": "Not blind", "7": "Not available"}, "health.blind"
    ).v
    assert turned[:2].tolist() == [1, 0] and np.isnan(turned[2])
    assert flag(series(0, 1), {"0": "Init", "1": "Running"}, "health.starting").v[0] == 1
    assert share(series(0.2, 1), "").v.tolist() == [0.2, 1]
    assert share(series(20, 100), "").v.tolist() == [0.2, 1]
    assert share(series(0.5, 1), "%").v.tolist() == [0.005, 0.01]
    assert np.isnan(without_these(series(0, 5), {"0": "invalid"}).v).tolist() == [True, False]


def test_texts():
    texts, key = Texts(), "light.color"
    table = {"1": "Red", "2": "Green", "7": "SNA"}
    assert texts.read(key, series(1, 2, 7, 9), table, 1, 0, "").v[[0, 1, 3]].tolist() == [0, 1, 2]
    assert texts.all == ["Red", "Green", "9"] and texts.means == ["red", "green", ""]
    assert texts.read(key, series(50, 80), {}, 1, 0, "km/h").v.tolist() == [3, 4]
    assert texts.all[3:] == ["50 km/h", "80 km/h"]
    with pytest.raises(ValueError, match="too many"):
        texts.read(key, series(*range(400)), {}, 1, 0, "")


def test_a_line_as_a_polynomial():
    """y = c0 + c1 x + c2 x² + c3 x³ is the same as offset, angle, curvature and its change."""
    c = {"c0": 1.75, "c1": 0.02, "c2": 0.001, "c3": 0.00001}
    seen = line({k: series(*[v] * 9) for k, v in c.items()}, moments(0, NS // 4)).values
    assert seen["offset"][2] == 1.75 and seen["angle"][2] == pytest.approx(np.arctan(0.02))
    assert seen["curvature"][2] == pytest.approx(0.002)
    assert seen["curvature_change"][2] == pytest.approx(0.00006)


DBC = """VERSION ""
BU_: R
BO_ 1301 Target: 8 R
 SG_ Tgt_ID : 0|4@1+ (1,0) [0|15] "" R
 SG_ Tgt_Prob : 4|8@1+ (1,0) [0|100] "%" R
 SG_ Tgt_X : 12|8@1+ (1,0) [0|255] "m" R
 SG_ Tgt_Y : 20|8@1- (1,0) [-128|127] "m" R
 SG_ Tgt_Ref : 28|3@1+ (1,0) [0|7] "" R
 SG_ Tgt_State : 31|1@1+ (1,0) [0|1] "" R
 SG_ Tgt_TTC : 32|8@1+ (0.1,0) [0|25.5] "s" R
 SG_ Tgt_Age : 40|8@1+ (1,0) [0|255] "-" R
 SG_ Tgt_Wrong : 48|8@1+ (1,0) [0|255] "bar" R
BO_ 1302 Health: 1 R
 SG_ Radar_Blind : 0|2@1+ (1,0) [0|3] "" R
 SG_ Speed_Sign : 2|6@1+ (5,0) [0|315] "km/h" R

VAL_ 1301 Tgt_TTC 255 "Not available" ;
VAL_ 1302 Radar_Blind 0 "Not blind" 1 "Blind" 3 "SNA" ;
"""


def test_one_radar(client, tmp_path):
    frames = []
    for i in range(100):
        ttc = 255 if i < 50 else 42
        prob = 0 if i >= 80 else 90
        word = (
            5 | prob << 4 | 30 << 12 | 2 << 20 | 3 << 28 | 1 << 31 | ttc << 32 | i << 40 | 9 << 48
        )
        frames.append((i * 0.05, 1301, word.to_bytes(8, "little")))
        frames.append((i * 0.05 + 0.001, 1301, (77 << 12 | 90 << 4).to_bytes(8, "little")))
    # Only sent when it changes, and once more after a while.
    frames += [(0.4, 1302, [0 | 10 << 2]), (3.0, 1302, [1 | 10 << 2])]
    mid = log(client, tmp_path / "radar.blf", DBC, sorted(frames))
    ids = {name: x["id"] for (_, name), x in signals_by_name(client, mid).items()}
    names = {"id": "Tgt_ID", "existence": "Tgt_Prob", "distance_x": "Tgt_X", "distance_y": "Tgt_Y",
             "point": "Tgt_Ref", "state": "Tgt_State", "ttc": "Tgt_TTC", "age": "Tgt_Age",
             "width": "Tgt_Wrong"}  # fmt: skip
    signals = {f"radar/object.{k}": ids[v] for k, v in names.items()}
    signals |= {"radar/health.blind": ids["Radar_Blind"], "limit.value": ids["Speed_Sign"]}
    zero = {"radar/object.id": {"values": {"0": "invalid"}}}
    r = around(client, mid, signals, end_ns=5 * NS, adjust=zero)
    (five,) = r["objects"]  # and nothing with the ID 0
    assert five["key"] == "radar/5"
    assert five["existence"][20] == 0.9 and five["distance_x"][20] == 30
    assert five["distance_x"][95] is None and five["existence"][95] is None  # the probability is 0
    # The number for "not available" is given before the scale in a DBC file.
    assert five["ttc"][20] is None and five["ttc"][60] == pytest.approx(4.2)
    assert five["cycles"][20] == pytest.approx(20, abs=1) and "age" not in five
    # Numbers that nobody explains are not used, and neither is a wrong unit.
    assert "point" not in five and "state" not in five and "width" not in five
    assert len(r["notes"]) == 3 and all(
        x in " ".join(r["notes"])
        for x in (
            "radar: Define the meaning of the numbers of Tgt_Ref",
            "Tgt_State",
            "Tgt_Wrong has the unit bar",
        )
    )
    blind = r["health"]["radar"]["blind"]
    assert blind[2] is None and blind[20] == 0 and blind[70] == 1
    limit = r["limit"][""]["value"]
    assert limit[2] is None and r["texts"][int(limit[20])] == "50 km/h"

    explained = zero | {
        "radar/object.point": {"values": {"3": "front left"}},
        "radar/object.state": {"values": {"0": "measured", "1": "predicted"}},
    }
    r = around(client, mid, signals, end_ns=5 * NS, adjust=explained)
    five = r["objects"][0]
    assert r["texts"][int(five["point"][20])] == "front left"
    assert r["texts"][int(five["state"][20])] == "predicted" and len(r["notes"]) == 1


def test_the_camera_of_the_sample(client, drive):  # noqa: F811
    ids = {name: x["id"] for (_, name), x in signals_by_name(client, drive).items()}
    signals = {}
    for kind, name, parts in (
        *((f"sign.{n}", f"Sign{n}", "id:ID valid:Valid type:Type value:Value distance_x:DistX"
           " distance_y:DistY distance_z:DistZ passed:Passed more:Supplement lane:Lane"
           " country:Country existence:ExistProb width:Width") for n in range(1, 5)),
        *((f"light.{n}", f"TrafficLight{n}", "id:ID valid:Valid color:Color distance_x:DistX"
           " distance_y:DistY flashing:Flashing arrow:Arrow type:Type lane:Lane height:Height"
           " relevant:Relevant") for n in range(1, 4)),
        ("lane.next_left", "LaneNextLeft", "offset:Offset valid:Valid type:Type quality:Quality"),
        ("lane.next_right", "LaneNextRight", "offset:Offset valid:Valid lane_width:LaneWidth"),
        ("road", "Road", "width:Width curvature:Curvature heading:Heading"),
        ("space", "FreeSpace", "valid:Valid confidence:Confidence"),
        ("lane.road_edge_left", "RoadEdgeLeft", "c0:C0 c1:C1 c2:C2 c3:C3 valid:Valid type:Type"),
        ("lane.road_edge_right", "RoadEdgeRight", "c0:C0 c1:C1 c2:C2 c3:C3 valid:Valid"),
        ("limit", "SpeedLimit", "value:Value valid:Valid source:Source confidence:Confidence"),
        ("health", "Cam", "hot:HighTemperature status:SensorState lanes:LaneStatus"),
        *((f"point.{n}", f"FreeSpace{n}", "x:X y:Y") for n in range(1, 13)),
    ):  # fmt: skip
        for part in parts.split():
            key, short = part.split(":")
            signals[f"camera/{kind}.{key}"] = ids[f"{name}_{short}"]
    r = around(client, drive, signals)
    t, texts = np.array(r["t_ns"]) / NS, r["texts"]
    assert r["notes"] == [] and [x["key"] for x in r["signs"]] == [
        f"camera/{n}" for n in range(1, 5)
    ]

    # Every sign stands where it was put up, when it is put next to the car on its path.
    way = np.cumsum(TRUE["speed"] * 0.01)
    road = _road(T, TRUE)
    x0, y0, heading = (np.interp(t, T, TRUE[k]) for k in ("x", "y", "heading"))
    seen = set()
    for one in r["signs"]:
        at, side, up = (np.array(one[f"distance_{k}"], float) for k in "xyz")
        number = np.array(one["id"], float)
        for i, (when, across, _, value, high, *_) in enumerate(SIGNS):
            here = np.flatnonzero(number == 20 + i)
            if not len(here):
                continue
            seen.add(i)
            here = here[1:-1]
            ahead = at[here] + CAMERA["x"]
            c, s = np.cos(heading[here]), np.sin(heading[here])
            x = x0[here] + ahead * c - side[here] * s
            y = y0[here] + ahead * s + side[here] * c
            place = np.interp(when, T, way) + 2
            px, py, turn = (np.interp(place, road[0], v) for v in road[1:])
            px, py = px - across * np.sin(turn), py + across * np.cos(turn)
            assert np.hypot(x - px, y - py).max() < 0.7
            assert np.abs(up[here] + CAMERA["z"] + AXLE - high).max() < 0.051
            shown = {texts[int(one["value"][k])] for k in here}
            assert shown == {f"{value} km/h"}
    assert len(seen) == len(SIGNS)

    def said(thing, name, when):
        value = thing[name][int(np.searchsorted(t, when))]
        return value if value is None else texts[int(value)]

    light, left, walkers = r["lights"]
    colors = [said(light, "color", x) for x in (64.8, 65.5, 67, 73.5, 75)]
    assert colors == ["Green", "Yellow", "Red", "Red and yellow", "Green"]
    assert [said(left, "color", x) for x in (65.5, 66.5, 68)] == ["Green", "Yellow", "Red"]
    assert [said(x, "arrow", 68) for x in (light, left)] == ["Straight on", "Left"]
    # Pedestrians never have green together with cars.
    green = [np.array([x is not None and texts[int(x)] == "Green" for x in one["color"]])
             for one in (light, left, walkers)]  # fmt: skip
    assert green[2].any() and not (green[2] & (green[0] | green[1])).any()
    assert (
        said(walkers, "type", 45) == "Warning light" and said(walkers, "type", 68) == "Pedestrians"
    )
    at = int(np.searchsorted(t, 45))
    assert walkers["flashing"][at] == 1 and light["relevant"][int(np.searchsorted(t, 68))] == 1

    # A sign that is behind the car has been passed.
    for one in r["signs"]:
        behind, ahead = np.array(one["passed"], float), np.array(one["distance_x"], float)
        assert (behind[ahead < -1] == 1).all() and (behind[ahead > 1] == 0).all()
    assert said(r["signs"][3], "more", 23) == "Children"
    kinds = {texts[int(x)] for one in r["signs"] for x in one["type"] if x is not None}
    assert len(kinds) == 7

    # The road, and the lines of the lanes beside the own one
    road, at = r["road"]["camera"], int(np.searchsorted(t, 20))
    assert road["width"][at] == pytest.approx(10.4) and road["curvature"][at] == 0
    bend = road["curvature"][int(np.searchsorted(t, 32))]
    assert bend == pytest.approx(np.tan(np.radians(8)) / 2.7, rel=0.01)
    assert road["width"][int(np.searchsorted(t, 80))] is None  # it parks
    lines = [r["lanes"][f"camera/next_{x}"] for x in ("left", "right")]
    assert [x["offset"][at] for x in lines] == pytest.approx([5.25, -4.85], abs=0.01)
    assert said(r["health"]["camera"], "lanes", 80) == "No lines"
    assert said(r["limit"]["camera"], "value", 20) == "50 km/h"
    assert said(r["limit"]["camera"], "value", 30) == "30 km/h"
    assert r["limit"]["camera"]["value"][int(np.searchsorted(t, 8))] is None
    hot = np.array(r["health"]["camera"]["hot"], float)
    assert hot[np.searchsorted(t, 52)] == 1 and hot[np.searchsorted(t, 20)] == 0
    edge = r["lanes"]["camera/road_edge_left"]
    assert edge["offset"][int(np.searchsorted(t, 12))] == pytest.approx(5.4, abs=0.02)
    assert said(edge, "type", 12) == "Grass"
    points = r["spaces"]["camera"]["points"]
    assert len(points) == 12
    at = int(np.searchsorted(t, 12))
    assert points[0]["y"][at] < 0 < points[-1]["y"][at]  # from the right to the left
    assert max(p["x"][at] for p in points) <= 40


def test_signs_in_one_message_and_without_a_place(client, tmp_path):
    dbc = """VERSION ""
BU_: R
BO_ 1311 SignList: 3 R
 SG_ Sign_ID : 0|8@1+ (1,0) [0|255] "" R
 SG_ Sign_Type : 8|8@1+ (1,0) [0|255] "" R
 SG_ Sign_Value : 16|8@1+ (1,0) [0|255] "-" R

VAL_ 1311 Sign_Type 1 "Speed limit" 2 "Stop" ;
"""
    frames = [(i * 0.05 + n / 1000, 1311, [n, n, 80 * (n == 1)]) for i in range(60) for n in (1, 2)]
    mid = log(client, tmp_path / "signs.blf", dbc, frames)
    ids = {name: x["id"] for (_, name), x in signals_by_name(client, mid).items()}
    signals = {f"sign.{k}": ids[f"Sign_{v}"]
               for k, v in (("id", "ID"), ("type", "Type"), ("value", "Value"))}  # fmt: skip
    r = around(client, mid, signals, end_ns=3 * NS)
    one, two = r["signs"]
    assert (one["key"], two["key"]) == ("1", "2") and "distance_x" not in one
    assert (
        r["texts"][int(one["type"][20])] == "Speed limit"
        and r["texts"][int(one["value"][20])] == "80"
    )
    assert r["texts"][int(two["type"][20])] == "Stop"


@pytest.mark.parametrize("late", [0, 0.013])
def test_lane_lines_do_not_tremble(late):
    """Also when the angle and the curvature come in their own messages."""
    rng, t = np.random.default_rng(0), np.arange(0, 20, 0.04)

    def sent(after, value, noise):
        at = t + after
        return Series((at * 1e9).astype("int64"), value(at) + rng.normal(0, noise, len(t)))

    def offset(at):  # at 10 s, the car changes the lane
        return 1.75 + 0.05 * at - 3.5 * (at >= 10)

    def angle(at):
        return 0.03 * np.sin(at / 2)

    parts = {"offset": sent(0, offset, 0.01), "angle": sent(late, angle, 0.0015),
             "curvature": sent(2 * late, lambda at: 0 * at, 0.00008)}  # fmt: skip
    m = moments(int(1e9), int(19e9))
    seen = line(parts, m).values

    def ahead(x):  # 40 m
        return x["offset"] + 40 * x["angle"] + 800 * x["curvature"]

    at = m / 1e9
    wrong = ahead(seen) - ahead({"offset": offset(at), "angle": angle(at), "curvature": 0})
    calm = np.abs(at - 10) > 0.05
    assert wrong[calm].std() < 0.045  # the camera itself: 0.09
    assert np.abs(np.diff(wrong[calm])).mean() < 0.02
    # The two lines are not mixed, and an even movement is not late.
    assert np.abs(seen["offset"] - offset(at))[calm].max() < 0.03


def test_lane_lines_only_from_what_is_sent_with_a_line():
    t = np.arange(0, 4, 0.04)
    there = (t < 2).astype("float64")
    sent = {"offset": 0.4 * there, "angle": 0.02 * there, "valid": there}
    s = {k: Series((t * 1e9).astype("int64"), v) for k, v in sent.items()}
    m = moments(0, int(3e9))
    seen = line(s, m).values
    on = m < 1.96e9
    assert seen["offset"][on] == pytest.approx(0.4) and seen["angle"][on] == pytest.approx(0.02)
    assert np.isnan(seen["offset"][m > 2.01e9]).all()
