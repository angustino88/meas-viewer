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

from app.processing import vocabulary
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
    assert found > 80


def test_the_sample_in_the_repository_is_the_generated_one():
    """After a change of the sample: python -m app.samples, then copy both files to docs/example."""
    folder = EXAMPLE.parent / "example"
    assert (folder / "vehicle.dbc").read_text() == VEHICLE_DBC
    known = {int(x.split()[1]) for x in VEHICLE_DBC.splitlines() if x.startswith("BO_ ")}
    with can.BLFReader(folder / "vehicle.blf") as log_file:
        assert {m.arbitration_id for m in islice(log_file, 5000)} == known


def test_the_list_of_the_radar():
    """32 objects with one message each, and each one keeps its place and its ID."""
    t = np.arange(0, 120, 0.01)
    d = vehicle_drive(t)
    objects = vehicle_radar(t, d, vehicle_traffic(t, d))
    there = np.array([x["valid"] > 0 for x in objects])[:, ::5]
    ids = np.array([x["id"] for x in objects])[:, ::5]
    assert len(objects) == VEHICLE_DBC.count(" Object_") == 32
    assert there.sum(axis=0).max() == 32 and np.median(there.sum(axis=0)) > 25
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
    assert message.length == 20 and all(a == b for a, b in limits)
    values = {k: v[::50] for k, v in about(t, objects[6]).items()}
    frames = packed(message, {f"Obj07_{k}": v for k, v in values.items()})
    for i, frame in enumerate(frames):
        if there[6][i * 10]:
            found = message.decode(frame, decode_choices=False)
            for x in message.signals:
                sent = values[x.name.removeprefix("Obj07_")][i]
                assert abs(found[x.name] - sent) <= x.scale / 2 + 1e-9, x.name


def series(*values, step=0.05):
    t = (np.arange(len(values)) * step * NS).round().astype("int64")
    return Series(t, np.array(values, float))


@pytest.mark.parametrize("key, good", [
    ("object.3.existence", True), ("front_radar/object.3.ttc", True), ("light.1.color", True),
    ("sign.value", True), ("point.12.x", True), ("health.blind", True), ("limit.value", True),
    ("lane.road_edge_left.c3", True), ("space.valid", True), ("a/health.hot", True),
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
    assert vocabulary.yes_or_no(text) is said


def test_flags_and_shares():
    assert flag(series(0, 1, 2), {}).v.tolist() == [0, 1, 1]
    # The texts win over the numbers.
    turned = flag(series(0, 1, 7), {"0": "Blind", "1": "Not blind", "7": "Not available"}).v
    assert turned[:2].tolist() == [1, 0] and np.isnan(turned[2])
    assert flag(series(0, 1), {"0": "Init", "1": "Running"}, starting=True).v[0] == 1
    assert share(series(0.2, 1), "").v.tolist() == [0.2, 1]
    assert share(series(20, 100), "").v.tolist() == [0.2, 1]
    assert share(series(0.5, 1), "%").v.tolist() == [0.005, 0.01]
    assert np.isnan(without_these(series(0, 5), {"0": "invalid"}).v).tolist() == [True, False]


def test_texts():
    texts = Texts()
    table = {"1": "Red", "2": "Green", "7": "SNA"}
    assert texts.read(series(1, 2, 7, 9), table, 1, 0, "").v[[0, 1, 3]].tolist() == [0, 1, 2]
    assert texts.all == ["Red", "Green", "9"]
    assert texts.read(series(50, 80), {}, 1, 0, "km/h").v.tolist() == [3, 4]
    assert texts.all[3:] == ["50 km/h", "80 km/h"]
    with pytest.raises(ValueError, match="too many"):
        texts.read(series(*range(400)), {}, 1, 0, "")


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
            "radar: Say what the numbers of Tgt_Ref mean",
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
        ("sign.1", "Sign1", "id:ID valid:Valid type:Type value:Value distance_x:DistX"
         " distance_y:DistY distance_z:DistZ"),
        ("sign.2", "Sign2", "id:ID valid:Valid type:Type value:Value distance_x:DistX"
         " distance_y:DistY distance_z:DistZ"),
        ("light.1", "TrafficLight1", "id:ID valid:Valid color:Color distance_x:DistX"
         " distance_y:DistY flashing:Flashing"),
        ("lane.road_edge_left", "RoadEdgeLeft", "c0:C0 c1:C1 c2:C2 c3:C3 valid:Valid type:Type"),
        ("lane.road_edge_right", "RoadEdgeRight", "c0:C0 c1:C1 c2:C2 c3:C3 valid:Valid"),
        ("limit", "SpeedLimit", "value:Value valid:Valid source:Source"),
        ("health", "Cam", "hot:HighTemperature status:SensorState"),
        *((f"point.{n}", f"FreeSpace{n}", "x:X y:Y") for n in range(1, 13)),
    ):  # fmt: skip
        for part in parts.split():
            key, short = part.split(":")
            signals[f"camera/{kind}.{key}"] = ids[f"{name}_{short}"]
    r = around(client, drive, signals)
    t, texts = np.array(r["t_ns"]) / NS, r["texts"]
    assert r["notes"] == [] and [x["key"] for x in r["signs"]] == ["camera/1", "camera/2"]

    # Every sign stands where it was put up, when it is put next to the car on its path.
    way = np.cumsum(TRUE["speed"] * 0.01)
    road = _road(T, TRUE)
    x0, y0, heading = (np.interp(t, T, TRUE[k]) for k in ("x", "y", "heading"))
    seen = set()
    for one in r["signs"]:
        at, side, up = (np.array(one[f"distance_{k}"], float) for k in "xyz")
        number = np.array(one["id"], float)
        for i, (when, across, _, value, high) in enumerate(SIGNS):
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

    (light,) = r["lights"]
    colors = [said(light, "color", x) for x in (64.8, 65.5, 67)]
    assert colors == ["Green", "Yellow", "Red"]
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
