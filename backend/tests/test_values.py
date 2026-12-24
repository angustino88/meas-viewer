"""Histogram, spectrum and table of samples."""

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from conftest import API, signals_by_name, upload_ready, wait_for

from app.processing.distribution import distribution
from app.processing.formula import Series
from app.processing.spectrum import POINTS, SpectrumError, spectrum
from app.query import series, table

S = 10**9


def make(t, v):
    return Series(np.array(t, "int64"), np.array(v, "float64"))


# Histogram


def test_a_state_counts_until_the_next_sample():
    s = make([0, 10, 20, 50, 60, 100], [1, 1, 2, 1, 1, 3])
    r = distribution(s, 0, 100, 40, states=True)
    assert r["kind"] == "states" and r["time_ns"] == 100
    one, two, three = r["bars"]
    assert (one["time_ns"], one["samples"], one["count"], one["longest_ns"]) == (70, 4, 2, 50)
    assert (two["time_ns"], two["count"], two["longest_ns"]) == (30, 1, 30)
    # Nobody knows how long the last sample holds.
    assert (three["time_ns"], three["samples"], three["count"]) == (0, 1, 1)


def test_the_range_cuts_the_time_of_its_neighbours():
    s = make([0, 100, 200], [5, 6, 7])  # one sample before, one after
    r = distribution(s, 40, 150, 40, states=True)
    assert [(b["low"], b["time_ns"], b["samples"]) for b in r["bars"]] == [(5, 60, 0), (6, 50, 1)]
    assert r["samples"] == 1 and r["max"] == 6


def test_invalid_samples_end_a_state_and_are_counted_apart():
    s = make([0, 10, 20, 30], [1, np.nan, 1, 1])
    r = distribution(s, 0, 30, 40, states=True)
    assert (r["time_ns"], r["invalid_ns"], r["samples"], r["invalid"]) == (20, 10, 3, 1)
    assert r["bars"][0]["count"] == 2 and r["bars"][0]["longest_ns"] == 10
    empty = distribution(make([0, 1], [np.nan, np.nan]), 0, 1, 40, states=False)
    assert empty["bars"] == [] and empty["mean"] is None
    assert distribution(make([], []), 0, 1, 40, states=False)["samples"] == 0


def test_bars_have_round_limits_and_hold_every_sample():
    v = np.random.default_rng(1).normal(3, 1.7, 5000)
    r = distribution(make(np.arange(5000) * 10, v), 0, 50_000, 40, states=False)
    lows = [b["low"] for b in r["bars"]]
    assert np.allclose(np.diff(lows), 0.5) and lows[0] <= v.min()
    assert sum(b["samples"] for b in r["bars"]) == 5000
    for b in r["bars"]:
        assert b["samples"] == np.count_nonzero((v >= b["low"]) & (v < b["high"]))
    assert r["median"] == pytest.approx(np.median(v), abs=0.01)


@pytest.mark.parametrize("values", [[0, 5, 10], [0.1, 0.2, 0.3], [-1e-7, 0, 3e-7], [1e12, 2e12]])
def test_the_largest_value_is_in_the_last_bar(values):
    r = distribution(make(range(len(values)), values), 0, 10, 10, states=False)
    assert sum(b["samples"] for b in r["bars"]) == len(values)
    assert r["bars"][0]["samples"] and r["bars"][-1]["samples"]


def test_one_value_is_one_bar():
    r = distribution(make([0, 10], [4, 4]), 0, 10, 40, states=False)
    assert len(r["bars"]) == 1 and r["bars"][0]["time_ns"] == 10


def test_many_whole_numbers_get_bars_of_whole_width():
    s = make(range(150), range(150))
    r = distribution(s, 0, 150, 200, states=True)
    assert r["kind"] == "values" and r["bars"][1]["low"] == 1


# Spectrum


def sine(hz, size, rate=1000, seconds=4, offset=0.0, jitter=0.0):
    n = int(rate * seconds)
    t = np.arange(n) / rate
    if jitter:
        t = t + np.random.default_rng(2).uniform(-jitter, jitter, n) / rate
    v = offset + sum(a * np.sin(2 * np.pi * f * t) for f, a in zip(hz, size, strict=True))
    return Series((t * 1e9).astype("int64") + S, v)


@pytest.mark.parametrize("smooth", [False, True])
def test_a_sine_is_a_peak_of_its_amplitude(smooth):
    # Between two frequencies of the result, where the highest value alone is too small.
    r = spectrum(sine([50.13, 120.4], [3, 0.5], offset=400), smooth)
    first, second = r["peaks"][:2]
    assert first["hz"] == pytest.approx(50.13, abs=0.15 if smooth else 0.01)
    assert first["amplitude"] == pytest.approx(3, rel=0.03)
    assert second["hz"] == pytest.approx(120.4, abs=0.15 if smooth else 0.01)
    assert second["amplitude"] == pytest.approx(0.5, rel=0.05)
    assert r["highest_hz"] == pytest.approx(500, rel=0.01) and r["bridged"] == 0
    assert (r["parts"] > 1) == smooth


def test_uneven_samples_and_gaps():
    s = sine([10], [2], jitter=0.3)
    s.v[100] = np.nan
    assert spectrum(s, False)["peaks"][0]["amplitude"] == pytest.approx(2, rel=0.02)
    keep = np.r_[0:1000, 2000:4000]
    r = spectrum(Series(s.t[keep], s.v[keep]), False)
    assert r["bridged"] == pytest.approx(0.25, abs=0.01)


def test_a_long_spectrum_keeps_its_peaks_when_it_is_reduced():
    s = sine([33.3], [1], rate=1000, seconds=60)
    r = spectrum(s, False)
    assert len(r["hz"]) == POINTS and np.all(np.diff(r["hz"]) > 0)
    assert r["hz"][np.argmax(r["amplitude"])] == pytest.approx(33.3, abs=0.02)
    part = spectrum(s, False, 33, 34)
    assert part["hz"][0] >= 33 and part["hz"][-1] <= 34 and len(part["hz"]) == 61


@pytest.mark.parametrize("smooth", [False, True])
def test_noise_has_no_strongest_frequencies(smooth):
    s = sine([50], [0.0], rate=2000, seconds=60)
    noise = np.random.default_rng(3).normal(0, 1, len(s.v))
    assert spectrum(Series(s.t, noise), smooth)["peaks"] == []
    with_sine = spectrum(Series(s.t, sine([50], [1], rate=2000, seconds=60).v + noise), smooth)
    assert [round(p["hz"]) for p in with_sine["peaks"]] == [50]


def test_a_drift_does_not_hide_low_frequencies():
    s = sine([1], [1])
    s.v += np.arange(len(s.v)) * 0.1
    assert spectrum(s, False)["peaks"][0]["hz"] == pytest.approx(1, abs=0.05)


def test_too_few_samples_have_no_spectrum():
    with pytest.raises(SpectrumError, match="only 3 samples"):
        spectrum(make([0, 1, 1, 2], [1, 2, 3, 4]), False)
    flat = spectrum(make(range(100), [7] * 100), False)
    assert flat["peaks"] == [] and max(flat["amplitude"]) == 0


# Table


@pytest.fixture
def files(tmp_path):
    def write(name, t, **columns):
        file = tmp_path / f"{name}.parquet"
        data = {"t_ns": pa.array(t, pa.int64()), **{k: pa.array(v) for k, v in columns.items()}}
        # Tiny row groups, so that pages and times fall on their borders.
        pq.write_table(pa.table(data), file, row_group_size=3)
        return file

    fast = write("fast", range(0, 100, 10), a=[1, 1, 2, 2, 2, None, None, 3, 3, 1])
    slow = write("slow", [15, 40, 40, 75], b=[0.5, 1.5, 2.5, float("nan")])
    return fast, slow


def test_rows_are_the_samples_of_one_signal(files):
    fast, slow = files
    t, (a, b) = table.page(fast, "a", False, [(fast, "a"), (slow, "b")], 1, 7)
    assert list(t) == [10, 20, 30, 40, 50, 60, 70]
    assert a.values == [1, 2, 2, 2, None, None, 3] and a.fresh.all()
    # Before its first sample there is nothing. Of two at one time, the last one counts.
    assert b.values == [None, 0.5, 0.5, 2.5, 2.5, 2.5, 2.5]
    assert list(b.fresh) == [False, False, False, True, False, False, False]
    t, (b,) = table.page(fast, "a", False, [(slow, "b")], 8, 100)
    assert list(t) == [80, 90] and b.values == [None, None]  # after its last sample


def test_samples_at_the_same_time_have_their_own_rows(files):
    _, slow = files
    t, (b,) = table.page(slow, "b", False, [(slow, "b")], 0, 3)
    assert list(t) == [15, 40, 40] and b.values == [0.5, 1.5, 2.5]


def test_only_changes(files):
    fast, _ = files
    t, (a,) = table.page(fast, "a", True, [(fast, "a")], 0, 100)
    assert list(t) == [0, 20, 50, 70, 90] and a.values == [1, 2, None, 3, 1]
    assert table.count(fast, "a", True) == 5 and table.count(fast, "a", False) == 10


@pytest.mark.parametrize(("t", "row", "change"), [(-5, 0, 0), (0, 0, 0), (55, 5, 2), (999, 9, 4)])
def test_the_row_at_a_time(files, t, row, change):
    fast, _ = files
    assert table.seek(fast, "a", False, t) == row and table.seek(fast, "a", True, t) == change


def test_large_numbers_are_not_rounded(tmp_path):
    file = tmp_path / "x.parquet"
    pq.write_table(pa.table({"t_ns": [0, 1], "v": [2**60 + 1, 5]}), file)
    assert table.page(file, "v", False, [(file, "v")], 0, 9)[1][0].values == [str(2**60 + 1), 5]


def test_statistics_have_the_standard_deviation(tmp_path):
    file = tmp_path / "x.parquet"
    v = [1.0, 4.0, None, 7.0]
    pq.write_table(pa.table({"t_ns": [0, 1, 2, 3], "v": v, "w": [1e300, -1e300, 0, 0]}), file)
    first, large = series.statistics(file, ["v", "w"], 0, 3)
    assert first["deviation"] == pytest.approx(np.std([1, 4, 7]))
    assert large["max"] == 1e300  # such values must not take the others with them


# Over HTTP


@pytest.fixture(scope="module")
def drive(client, samples):
    m = upload_ready(client, samples / "sample.mf4")
    return f"{API}/measurements/{m['id']}/signals", signals_by_name(client, m["id"])


def ask(client, url, body):
    def ready():
        r = client.post(url, json=body)
        assert r.status_code in (200, 202), r.text
        return r.status_code == 200 and r.json()

    return wait_for(ready)


def test_histogram_of_a_recording(client, drive):
    url, signals = drive
    whole = {"start_ns": 20 * S, "end_ns": 0}  # P2 can be before P1
    r = ask(client, f"{url}/{signals['Engine 10ms', 'EngineState']['id']}/histogram", whole)
    assert r["kind"] == "states" and sum(b["time_ns"] for b in r["bars"]) == r["time_ns"]
    r = ask(client, f"{url}/{signals['Engine 10ms', 'EngineSpeed']['id']}/histogram", whole)
    assert r["kind"] == "values" and 10 <= len(r["bars"]) <= 60 and r["samples"] == 2000


def test_spectrum_of_a_recording(client, drive):
    url, signals = drive
    body = {"start_ns": 0, "end_ns": 20 * S}
    r = ask(client, f"{url}/{signals['Fast 0.5ms', 'KnockSensor']['id']}/spectrum", body)
    assert r["highest_hz"] == pytest.approx(1000, rel=0.01) and len(r["hz"]) == 2000
    state = f"{url}/{signals['Engine 10ms', 'EngineState']['id']}/spectrum"
    r = client.post(state, json=body)
    assert r.status_code == 409 and "states" in r.json()["detail"]
    slow = f"{url}/{signals['Slow 1s', 'CoolantTemp']['id']}/spectrum"
    wait_for(lambda: client.post(slow, json=body).status_code != 202)
    r = client.post(slow, json={"start_ns": 0, "end_ns": 5 * S})
    assert r.status_code == 409 and "samples" in r.json()["detail"]


def test_table_of_a_recording(client, drive):
    url, signals = drive
    slow, fast = (
        signals["Slow 1s", "CoolantTemp"]["id"],
        signals["Engine 10ms", "EngineSpeed"]["id"],
    )
    body = {"rows_of": slow, "signal_ids": [slow, fast], "offset": 2, "limit": 3}
    r = ask(client, f"{url}/table", body)
    assert r["total"] == 20 and len(r["t_ns"]) == 3
    assert [c["id"] for c in r["columns"]] == [slow, fast]
    assert all(r["columns"][0]["fresh"]) and None not in r["columns"][1]["values"]
    at = ask(client, f"{url}/table/seek", {"rows_of": slow, "t_ns": r["t_ns"][1]})
    assert at["offset"] == 3
    assert client.post(f"{url}/table", json=body | {"rows_of": "x"}).status_code == 404
