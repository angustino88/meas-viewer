"""Two recordings of one drive whose clocks begin at different times: where the second one is."""

import time
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pytest
from asammdf import MDF
from asammdf import Signal as MdfSignal
from conftest import API, upload_ready

from app.processing import alignment
from app.processing.formula import Series

S = 10**9
DATE = 1_790_000_000  # s since 1970, as the time axis of a file


def drive(seconds: float, seed: int = 1):
    """Speeds as in town, at any time"""
    points = np.random.default_rng(seed).uniform(0, 50, int(seconds / 7) + 3)
    points[::3] = 0
    return lambda t: np.interp(t, np.arange(len(points)) * 7.0, points)


def series(f, start, end, every, clock=0.0, factor=1.0):
    """`f` from `start` to `end`, by a clock that shows `clock` when the drive begins"""
    t = np.arange(start, end, every)
    return Series(np.rint((t + clock) * 1e9).astype("int64"), f(t) * factor)


@pytest.mark.parametrize("clock", [0, 5000, -40, DATE])
@pytest.mark.parametrize("part", [(0, 200), (-3.25, 210), (50, 120), (150, 400)])
def test_the_place_is_found_wherever_the_clock_begins(clock, part):
    f = drive(500)
    speed = series(lambda t: f(t + 10), 0, 200, 0.02)
    inside = series(lambda t: f(t + 10), *part, 0.01, clock=clock, factor=1 / 3.6)
    found = alignment.align([(speed, inside)])
    assert abs(found.offset_ns + clock * S) <= 5_000_000
    assert found.fits[0] > 0.99


def test_a_long_drive_and_a_short_part_of_it():
    f = drive(8 * 3600)
    all_day, part = series(f, 0, 7 * 3600, 0.1), series(f, 9000, 9120, 0.01, clock=-9000)
    assert abs(alignment.align([(all_day, part)]).offset_ns - 9000 * S) <= 20_000_000
    assert abs(alignment.align([(part, all_day)]).offset_ns + 9000 * S) <= 20_000_000


def test_a_signal_that_does_not_belong_there_changes_nothing():
    f, g, h = drive(300), drive(300, 2), drive(300, 3)
    pairs = [(series(x, 0, 250, 0.02), series(x, 5, 260, 0.05, clock=70)) for x in (f, g)]
    pairs.append((series(h, 0, 250, 0.02), series(f, 5, 260, 0.05, clock=70)))
    pairs.append((series(f, 0, 250, 0.02), series(lambda t: t * 0, 5, 260, 0.05, clock=70)))
    found = alignment.align(pairs)
    assert abs(found.offset_ns + 70 * S) <= 5_000_000
    assert min(found.fits[:2]) > 0.99 and found.fits[2] < 0.8 and np.isnan(found.fits[3])


@pytest.mark.parametrize(
    "a, b, why",
    [
        (drive(200), drive(200, 2), "do not fit"),
        (drive(200), lambda t: t * 0 + 3, "do not change"),
        (lambda t: np.sin(t), lambda t: np.sin(t), "several times"),
    ],
)
def test_it_says_when_it_does_not_know(a, b, why):
    with pytest.raises(alignment.NothingFits, match=why):
        alignment.align([(series(a, 0, 150, 0.02), series(b, 0, 150, 0.02))])


def write(path: Path, signals: dict, start: datetime | None = None) -> Path:
    mdf = MDF(version="4.10")
    if start:
        mdf.start_time = start
    for name, x in signals.items():
        mdf.append(MdfSignal(x.v, x.t / 1e9, name=name, unit="km/h"), acq_name=name)
    mdf.save(path, overwrite=True)
    mdf.close()
    return path


def until_ready(ask):
    for _ in range(200):
        r = ask()
        if r.status_code != 202 and r.json().get("status") != "pending":
            return r
        time.sleep(0.1)
    raise AssertionError("still pending")


def begin_of(client, m):
    r = until_ready(lambda: client.get(f"{API}/measurements/{m['id']}/begin"))
    return r.json()["begin_ns"]


def aligned(client, a, b, pairs=()):
    body = {"other_id": b["id"], "pairs": list(pairs)}
    return until_ready(lambda: client.post(f"{API}/measurements/{a['id']}/alignment", json=body))


def test_files_with_the_date_as_their_time(client, tmp_path):
    f, g = drive(300), drive(300, 5)
    first = {"VehicleSpeed": series(f, 0, 200, 0.02), "Rare": series(g, 90, 95, 1)}
    second = {
        "Ego.vehicle_speed_f32": series(f, 20, 220, 0.01, clock=DATE),
        "Other": series(g, 20, 220, 0.01, clock=DATE),
    }
    a = upload_ready(client, write(tmp_path / "a.mf4", first))
    b = upload_ready(client, write(tmp_path / "b.mf4", second, datetime(2026, 9, 21, tzinfo=UTC)))
    assert begin_of(client, a) == 0
    assert abs(begin_of(client, b) - (DATE + 20) * S) < 1000
    found = aligned(client, a, b).json()
    assert abs(found["offset_ns"] + DATE * S) <= 5_000_000
    assert [(x["a"], x["b"]) for x in found["signals"]] == [
        ("VehicleSpeed", "Ego.vehicle_speed_f32")
    ]
    back = aligned(client, b, a).json()
    assert abs(back["offset_ns"] - DATE * S) <= 5_000_000


def test_signals_with_other_names_have_to_be_drawn_together(client, tmp_path):
    f = drive(300)
    a = upload_ready(client, write(tmp_path / "x.mf4", {"v_car": series(f, 0, 200, 0.02)}))
    b = upload_ready(client, write(tmp_path / "y.mf4", {"Own": series(f, 9, 250, 0.02, clock=60)}))
    r = aligned(client, a, b)
    assert r.status_code == 409 and "same name" in r.json()["detail"]
    ids = [
        client.get(f"{API}/measurements/{m['id']}/channels").json()[0]["signals"][0]["id"]
        for m in (a, b)
    ]
    assert abs(aligned(client, a, b, [ids]).json()["offset_ns"] + 60 * S) <= 5_000_000
    assert aligned(client, a, b, [ids[::-1]]).status_code == 404, "each of its own file"
    assert aligned(client, a, a).status_code == 400
    assert aligned(client, a, {"id": "0" * 32}).status_code == 404


@pytest.fixture(scope="module")
def drives(client):
    """The sample files, of which only the first two are of the same drive"""
    folder = Path(__file__).parents[2] / "docs" / "example"
    content = (folder / "vehicle.dbc").read_bytes()
    dbc = client.post(f"{API}/databases", files={"file": ("vehicle.dbc", content)}).json()
    names = ("city.blf", "city.mf4", "country_road.blf", "motorway.blf", "vehicle.blf")
    found = {name: upload_ready(client, folder / name) for name in names}
    for name, m in found.items():
        files = f"{API}/measurements/{m['id']}/databases"
        if name.endswith("blf") and not client.get(files).json():
            client.post(files, json={"database_id": dbc["id"], "can_channel": 1})
    yield found
    for m in found.values():
        client.delete(f"{API}/measurements/{m['id']}")


def test_the_sample_files_fit(client, drives):
    log, ecu = drives["city.blf"], drives["city.mf4"]
    assert 0 <= begin_of(client, log) < S and begin_of(client, ecu) == 0
    found = aligned(client, log, ecu).json()
    # The bus is a bit later than the control unit
    assert 0 <= found["offset_ns"] + 3_250_000_000 <= 100_000_000, found
    assert "VehicleSpeed" in {x["a"] for x in found["signals"]}


@pytest.mark.parametrize("name", ["country_road.blf", "motorway.blf", "vehicle.blf"])
def test_other_drives_do_not_fit(client, drives, name):
    r = aligned(client, drives[name], drives["city.mf4"])
    assert r.status_code == 409, r.json()
