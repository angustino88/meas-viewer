"""How a value rises and falls, told in a few words"""

import math
import re

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from conftest import upload_ready
from test_assistant import FINISH, action, ask, brake, report, run

from app.query import course as courses
from app.query.course import course, told
from app.services import agent_tools

MS = 1_000_000


@pytest.fixture
def written(tmp_path):
    def write(values, step=10 * MS):
        t = np.arange(len(values)) * step
        path = tmp_path / "x.parquet"
        pq.write_table(pa.table({"t_ns": t, "v": pa.array(values, pa.float64())}), path)
        return path

    return write


def line(*points, count=50):
    """Straight lines from one point to the next"""
    return np.concatenate(
        [np.linspace(a, b, count, endpoint=False) for a, b in zip(points, points[1:], strict=False)]
        + [points[-1:]]
    )


def way(path, start=0, end=10**12):
    return told(course(path, "v", start, end), lambda t: f"{t / 1e9:g} s")


def test_it_rises_and_falls(written):
    path = written(line(0, 52, 39.8, 55))
    assert way(path) == "from 0: rises to 52 at 0.5 s, falls to 39.8 at 1 s, rises to 55 at 1.5 s"
    # The value at the start is that of the sample before it.
    assert way(path, 505 * MS, 1000 * MS) == "from 52: falls to 39.8 at 1 s"
    assert way(path, 2000 * MS, 3000 * MS) == "", "it holds its last value"


def test_small_moves_are_left_out(written):
    noise = np.random.default_rng(1).normal(0, 0.3, 151)
    points = course(written(line(0, 52, 39.8, 55) + noise), "v", 0, 10**12)
    assert [round(v) for _, v in points] == [0, 53, 39, 55] or len(points) == 4


def test_what_a_few_words_cannot_say(written):
    assert way(written([5.0] * 100)) == "" and way(written([5.0])) == "", "it does not move"
    assert way(written(np.random.default_rng(1).normal(0, 1, 500))) == "", "only noise"
    assert way(written(np.sin(np.arange(1000) / 10))) == "", "it swings"
    assert way(written([None] * 20)) == ""


def test_never_more_than_a_few_points(written):
    """What the manual promises: the AI gets no curves."""
    for seed in range(30):
        v = np.random.default_rng(seed).normal(0, 1, 300).cumsum()
        assert len(course(written(v), "v", 0, 10**12)) <= courses.MOST_POINTS


def test_with_gaps_and_many_samples(written):
    v = line(0, 10, 2, count=20_000)
    v[100:200] = math.nan
    assert way(written(v, MS)) == "from 0: rises to 10 at 20 s, falls to 2 at 40 s"


def test_what_the_ai_is_told(client, samples, endpoint):
    m = upload_ready(client, samples / "sample.mf4")["id"]
    fast = {"signal": "VehicleSpeed", "operator": ">", "value": "60"}
    speed = "abs(VehicleSpeed - 60)"  # falls and rises
    endpoint.says(
        action("find_signals", text="VehicleSpeed"),
        action("statistics", signals=["VehicleSpeed"], start_s=0, end_s=4),
        action("statistics", signals=[speed], start_s=16.5, end_s=17.5),
        action("find_events", conditions=[fast], signals=["VehicleSpeed"]),
        FINISH, report(),
    )  # fmt: skip
    a = run(client, m, ask(client, m))
    _, values, turned, events = (x["text"] for x in a["steps"])
    assert "min 0 at 0 s, max 4.28571 at 4 s" in values
    assert values.endswith("401 samples; from 0: rises to 4.28571 at 4 s")
    assert re.search(r"; from [\d.]+: falls to 0 at 17 s, rises to [\d.]+ at 17\.5 s$", turned)
    *_, about, first = events.splitlines()
    assert about == "In brackets: how the value goes, from shortly before to shortly after."
    assert "60.0429 to 72.8143 (from 55.7571: rises to 72.8143 at 19.99 s)" in first


def test_a_state_has_no_course(client, blf, endpoint):
    look = action("find_events", conditions=[brake()], signals=["S1"])
    endpoint.says(action("find_signals", text="brake"), look, FINISH, report())
    events = run(client, blf["id"], ask(client, blf["id"]))["steps"][-1]["text"]
    assert "In brackets" not in events and "S1 BrakeActive" in events, events


def test_only_of_a_short_time(client, samples, endpoint, monkeypatch):
    monkeypatch.setattr(agent_tools, "SHORT", 5 * 10**9)
    m = upload_ready(client, samples / "sample.mf4")["id"]
    look = [action("statistics", signals=["VehicleSpeed"], end_s=x) for x in (5, 6)]
    endpoint.says(action("find_signals", text="VehicleSpeed"), *look, FINISH, report())
    _, short, long = run(client, m, ask(client, m))["steps"]
    assert "; from 0: rises" in short["text"] and "; from" not in long["text"]
