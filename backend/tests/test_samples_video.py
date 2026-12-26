"""The videos of the samples show what the recordings say."""

from functools import cache
from pathlib import Path

import numpy as np
import pytest

from app.parsers import video
from app.samples import BUMPER, CAMERA, vehicle_drive, vehicle_scenes, vehicle_traffic
from app.samples_scenarios import SCENARIOS, Trip, scene
from app.samples_traffic import BICYCLE, CAR, PEDESTRIAN, POST, TRUCK
from app.samples_video import HORIZON, RATE, ZOOM, Film, H, W, write_video

FOLDER = Path(__file__).parents[2] / "docs" / "example"
t = np.arange(0, 100, 0.01)


@cache
def drive(name):
    """The film, and what the radar measures."""
    if name == "vehicle":
        d = vehicle_drive(t)
        return Film(vehicle_scenes(t, d)[0]), vehicle_traffic(t, d)
    trip = Trip(SCENARIOS[name])
    return Film(scene(name, trip)), trip.radar()


def points(film, i):
    return film.picture(i).points.reshape(H, W).copy()


@pytest.mark.parametrize(
    "name, when, kind",
    [
        ("vehicle", 40, CAR),  # the car ahead
        ("vehicle", 67, PEDESTRIAN),
        ("city", 32, PEDESTRIAN),
        ("city", 60.4, PEDESTRIAN),  # the child
        ("city", 48, BICYCLE),
        ("motorway", 38, CAR),  # cuts in
        ("motorway", 72, CAR),
        ("country_road", 20, TRUCK),
        ("country_road", 55.5, POST),  # a deer
        ("roadworks", 58.2, POST),  # the lost box
        ("parking", 105, PEDESTRIAN),
    ],
)
def test_what_the_radar_measures_is_at_this_place_in_the_picture(name, when, kind):
    film, radar = drive(name)
    i = round(when * 100)
    seen = [x for x in radar if x["valid"][i] and x["class"][i] == kind]
    seen = [x for x in seen if abs(x["distance_y"][i]) < 4 and x["distance_x"][i] > 0.3]
    one = min(seen, key=lambda x: x["distance_x"][i])
    # Without this one, only its place in the picture changes.
    others, ways = film.scene.others, film.ways
    far = [np.hypot(x["x"][i] - one["x"][i], x["y"][i] - one["y"][i])
           if way["active"][i] else 1e9 for x, way in zip(others, ways, strict=True)]  # fmt: skip
    k = int(np.argmin(far))
    assert far[k] < 0.01
    whole = points(film, i)
    active, ways[k]["active"] = ways[k]["active"], np.zeros(len(film.scene.t), bool)
    try:
        changed = np.flatnonzero((points(film, i) != whole).any(axis=0))
    finally:
        ways[k]["active"] = active
    ahead = one["distance_x"][i] + BUMPER - CAMERA["x"]
    middle = W / 2 - one["distance_y"][i] / ahead * ZOOM
    turned = np.radians(one["turned"][i])
    size = one["length"][i], one["width"][i]
    wide = abs(size[0] * np.sin(turned)) + abs(size[1] * np.cos(turned))
    half = (wide / 2 + 0.25) / ahead * ZOOM + 2
    assert abs(np.median(changed) - middle) < half
    assert changed[0] > middle - 2 * half and changed[-1] < middle + 2 * half


def color_at(film, i, light):
    """The strongest color where this light is."""
    picture = points(film, i)
    at, side, up = light[2]
    ahead, left, _ = map(float, film._on_road(at, side))
    x = W / 2 - left / ahead * ZOOM
    y = HORIZON + (film.eye - up) / ahead * ZOOM
    r = light[-1] / 2 / ahead * ZOOM
    part = picture[int(y - r) : int(y + r) + 1, int(x - r / 2) : int(x + r / 2) + 1]
    red, green = part >> 16 & 255, part >> 8 & 255
    lit = np.maximum(red, green) > 180
    return {
        name
        for name, now in {
            "red": lit & (green < 100),
            "yellow": lit & (red > 200) & (green > 140) & (green < 230),
            "green": lit & (red < 100),
        }.items()
        if now.sum() > 5
    }


def test_the_traffic_light_has_the_color_that_the_camera_says():
    film, _ = drive("city")
    light = film.scene.lights[0]
    names = {1: {"red"}, 2: {"yellow"}, 3: {"green"}, 4: {"red", "yellow"}}
    for when in (24.5, 25.5, 28, 33, 34.5, 35.2):
        said = int(light[3](np.array(when)))
        assert color_at(film, round(when * 100), light) == names[said], when


def test_the_camera_of_the_video_goes_on_when_the_radar_sees_nothing():
    d = vehicle_drive(t)
    shown = vehicle_scenes(t, d)[0].others
    now = 8900  # the radar is blind
    assert sum(np.broadcast_to(x["active"], len(t))[now] > 0 for x in shown) > 50


def test_brake_lamps_shine_while_the_car_ahead_becomes_slower():
    film, _ = drive("motorway")
    k = next(k for k, x in enumerate(film.scene.others) if "along" in x and x["kind"] == CAR
             and film.ways[k]["active"][6200] and abs(x["side"][6200]) < 0.1
             and 0 < x["along"][6200] - film.scene.along[6200] < 80)  # fmt: skip
    assert not film.ways[k]["brakes"][5000] and film.ways[k]["brakes"][6200]


@pytest.mark.parametrize("ending", ["avi", "mp4"])
def test_a_video_has_the_length_of_its_recording(tmp_path, ending):
    path = tmp_path / f"a.{ending}"
    short = np.arange(0, 103, 0.01)
    scenes = vehicle_scenes(short, vehicle_drive(short))
    assert [x.starts for x in scenes] == [0, 100]
    write_video(path, scenes[1])
    assert video.signature_ok(path.read_bytes()[:64], ending)
    assert length(path) == pytest.approx(3, abs=1 / RATE)


def length(path):
    return video._about(path, path.suffix[1:])[2] / 1e9


@pytest.mark.parametrize("name", ["vehicle.avi", *(f"{x}.mp4" for x in SCENARIOS)])
def test_the_videos_in_the_repository_fit_to_the_recordings(name):
    """After a change of a drive: docs/example/film/README.md says how to make them again."""
    assert (FOLDER / name).with_suffix(".blf").exists()
    assert length(FOLDER / name) == pytest.approx(120, abs=1 / RATE)
