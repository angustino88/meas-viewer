"""What is different while something happens, usual values, frequencies and the status of DTCs"""

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from asammdf import MDF
from asammdf import Signal as MdfSignal
from conftest import API, upload_ready
from test_assistant import FINISH, action, ask, clean, report, run  # noqa: F401

from app.query import contrast
from app.query.contrast import Rule
from app.services import agent_tools

S = 1_000_000_000
STARTS, ENDS = np.array([50, 130, 260, 390, 520]) * S, np.array([54, 133, 266, 392, 525]) * S
LENGTH = 600 * S


@pytest.fixture(scope="module")
def table(tmp_path_factory):
    rng = np.random.default_rng(1)
    t = np.arange(0, LENGTH, S // 100)
    during = np.zeros(len(t), bool)
    for a, b in zip(STARTS, ENDS, strict=True):
        during |= (t >= a - S // 5) & (t < b)

    def noise(size=1.0):
        return rng.normal(0, size, len(t))

    columns = {
        "state": np.where(during, 1.0, 0),
        "pressure": np.where(during, 40 + noise(3), 1 + noise()),
        "band": np.where(during, 50 + noise(2), rng.uniform(0, 100, len(t))),
        "invalid": np.where(during, np.nan, 5 + noise()),
        "odometer": t / S * 10,
        "counter": np.arange(len(t)) % 16.0,
        "noise": noise(),
        "constant": np.zeros(len(t)),
        **{f"walk {i}": np.cumsum(noise()) for i in range(100)},
    }
    path = tmp_path_factory.mktemp("contrast") / "x.parquet"
    pq.write_table(
        pa.table({"t_ns": t} | {k: pa.array(v, mask=np.isnan(v)) for k, v in columns.items()}), path
    )
    return path, list(columns)


def test_what_goes_with_events_is_found_and_chance_is_not(table):
    path, columns = table
    at = contrast.moments(STARTS, ENDS, LENGTH)
    found = contrast.compare(path, columns, {"state"}, at)
    best = sorted(found, key=lambda k: -found[k].score)
    assert set(best[:4]) == {"state", "pressure", "band", "invalid"}
    assert len(best) <= 8, "of a hundred signals that only wander, few are left by chance"
    assert found["state"].rule == Rule(value=1) and found["invalid"].rule.invalid
    assert found["state"].inside == 1 and found["state"].outside < 0.01
    assert 5 < found["pressure"].rule.low < 30 and found["pressure"].rule.high == np.inf
    band = found["band"].rule
    assert 40 < band.low < 48 and 52 < band.high < 60
    low, high = found["pressure"].usually[0]
    assert 30 < low < 40 < high < 50

    order = contrast.order(path, "pressure", found["pressure"].rule, STARTS, ENDS, LENGTH)
    assert order.count == 5 and order.after == [-S // 5] * 5 and order.cycle == S // 100
    assert order.alone < 0.001, "what it does just before the events does not count"
    late = contrast.order(path, "pressure", found["pressure"].rule, STARTS, STARTS + S, LENGTH)
    assert late.alone == pytest.approx((20 - 5) / (600 - 5 - 1), abs=0.0005)


@pytest.mark.parametrize(
    ("after", "of_events", "own", "place"),
    [
        ((-200, -300, -400), 20, 20, "before"),
        ((-90, -300, -400), 20, 20, "mixed"),  # once, it is not clear
        ((-90, -50, -400), 20, 20, "together"),
        ((-200, -300, -400), 500, 20, "together"),  # the events are only told every 0.5 s
        ((-200, -300, -400), 20, 500, "before"),  # it was there even earlier
        ((60, 80, 90), 20, 20, "together"),
        ((200, 300, 250), 20, 20, "after"),
        ((200, 300, 250), 20, 500, "together"),  # it can have begun before it was told
        ((-300, 300), 20, 20, "together"),
        ((-900, 900, 800), 20, 20, "mixed"),
        ((), 20, 20, ""),
        ((*[-300] * 9, 100), 20, 20, "before"),  # one of many can be something else
    ],
)
def test_a_bus_tells_what_was_first_only_if_it_is_clear(after, of_events, own, place):
    ms = S // 1000
    assert contrast.place([x * ms for x in after], of_events * ms, own * ms) == place


def test_a_cycle_is_never_very_long():
    assert contrast.cycle(np.arange(5) * S // 10) == S // 10
    assert contrast.cycle(np.arange(5) * 60 * S) == contrast.MOST_BLUR, "it is sent on a change"
    assert contrast.cycle(np.zeros(1, np.int64)) == 0


def test_noise_at_the_limit_makes_no_more_events():
    starts, ends = np.array([10, 10.05, 10.1, 30]) * 1e9, np.array([10.03, 10.08, 12, 31]) * 1e9
    found = contrast.joined(starts.astype(np.int64), ends.astype(np.int64))
    assert [(x / 1e9).tolist() for x in found] == [[10, 30], [12, 31]]


def test_events_are_put_in_order():
    a, b = contrast.events(np.array([5, 1, 2, 9]) * S, np.array([6, 3, 4, 99]) * S, 10 * S)
    assert (a // S).tolist() == [1, 5, 9] and (b // S).tolist() == [4, 6, 10]
    a, b = contrast.events(np.array([12 * S]), np.array([13 * S]), 10 * S)
    assert len(a) == len(b) == 0
    # A single sample is an event too, and each has at least one moment.
    starts = np.arange(1, 900) * S
    a, b = contrast.events(starts, starts, 1000 * S)
    at = contrast.moments(a, b, 1000 * S)
    assert len(a) == 899
    assert (np.searchsorted(at.inside, b) > np.searchsorted(at.inside, a)).all()
    assert not contrast._during(at.outside, a, b).any()


# ---------------------------------------------------------------- as steps of the assistant


def drive(path, warm=90.0, shake=12.5):
    """A relay sticks three times. The pressure falls after it, and a pump does before."""
    t = np.arange(0, 120, 0.01)
    rng = np.random.default_rng(2)
    late, early = np.zeros(len(t), bool), np.zeros(len(t), bool)
    for at in (20, 55, 90):
        late |= (t >= at + 0.5) & (t < at + 4)
        early |= (t >= at - 1) & (t < at + 4)
    relay = np.zeros(len(t), "uint8")
    for at in (20, 55, 90):
        relay[(t >= at) & (t < at + 4)] = 1
    names = {"val_0": 0, "text_0": b"Free", "val_1": 1, "text_1": b"Stuck", "default": b"?"}
    mdf = MDF(version="4.10")
    mdf.append(
        [
            MdfSignal(relay, t, name="RelayState", conversion=names),
            MdfSignal(np.where(late, 2, 8) + rng.normal(0, 0.1, len(t)), t, name="OilFlow",
                      unit="bar"),
            MdfSignal(np.where(early, 30, 5) + rng.normal(0, 0.1, len(t)), t, name="PumpCurrent",
                      unit="A"),
            MdfSignal(np.sin(2 * np.pi * shake * t) * 3, t, name="Vibration", unit="g"),
            MdfSignal(warm + rng.normal(0, 1, len(t)), t, name="WaterTemp", unit="degC"),
        ],
        acq_name="Pump",
    )  # fmt: skip
    mdf.save(path, overwrite=True)
    return path


@pytest.fixture
def steps(client, tmp_path, endpoint):
    """Of the last one of three recordings, which is too warm"""
    for i in (1, 2):
        upload_ready(client, drive(tmp_path / f"usual{i}.mf4", 88 + i))
    mid = upload_ready(client, drive(tmp_path / "warm.mf4", 120))["id"]

    def do(*actions):
        endpoint.says(action("find_signals", text="relay oil pump vibration water"))
        endpoint.says(*actions, FINISH, report())
        a = run(client, mid, ask(client, mid))
        assert a["state"] == "done", a["error"]
        return a["steps"][1:]

    do.recording = mid
    yield do
    client.delete(f"{API}/measurements/{mid}")


STUCK = [{"signal": "RelayState", "operator": "=", "value": "Stuck"}]


def test_the_assistant_sees_what_goes_with_it(steps):
    events, once, whole, never, nothing = steps(
        action("what_goes_with", conditions=STUCK),
        action("what_goes_with", start_s=55, end_s=59),
        action("what_goes_with", start_s=0, end_s=119),
        action("what_goes_with", conditions=[{**STUCK[0], "value": "7"}]),
        action("what_goes_with"),
    )
    assert events["title"] == "What goes with it" and events["detail"] == "RelayState = Stuck"
    text = events["text"]
    lines = {n: next((x for x in text.splitlines() if n in x), "")
             for n in ("OilFlow", "PumpCurrent", "Vibration", "WaterTemp")}  # fmt: skip
    assert "3 events, 12 s in total" in text, text
    assert "above" in lines["PumpCurrent"] and "in 3 of 3 events" in lines["PumpCurrent"]
    assert "begins 1 s before it (median)" in lines["PumpCurrent"]
    assert "below" in lines["OilFlow"] and "begins 0.5 s after it" in lines["OilFlow"]
    assert not lines["Vibration"] and not lines["WaterTemp"]
    assert "RelayState" not in text.split("\n", 1)[1], "it is what was asked for"
    assert len(events["ranges"]) == 3 and len(events["signals"]) == 2
    before, later = (text.index(x) for x in ("Begins clearly before it", "Begins after it, "))
    assert before < text.index("PumpCurrent") < later < text.index("OilFlow")
    assert "at the same time" not in text and "The time was given" not in text
    assert "With only 1 event" in once["text"] and "RelayState" in once["text"]
    # Nobody knows when it has really begun.
    assert "The time was given and not measured: what begins shortly before 55 s" in once["text"]
    assert "nearly the whole recording" in whole["text"]
    assert "never true" in never["text"] and "needs `conditions`" in nothing["text"]


def test_a_list_of_objects_does_not_take_all_places(client, tmp_path, endpoint):
    t = np.arange(0, 60, 0.02)
    there = ((t >= 20) & (t < 24)) | ((t >= 40) & (t < 44))
    early = ((t >= 19.7) & (t < 24)) | ((t >= 39.7) & (t < 44))
    mdf = MDF(version="4.10")
    mdf.append(
        [MdfSignal(there.astype("uint8"), t, name="Warning"),
         MdfSignal(np.where(early, 7.0, 1.0), t, name="Valve")],
        acq_name="Body",
    )  # fmt: skip
    for i in range(1, 6):
        mdf.append([MdfSignal(np.where(early, 50.0 + i, 0.0), t, name=f"Object{i}_Distance")],
                   acq_name=f"Object{i}")  # fmt: skip
    mdf.save(tmp_path / "objects.mf4", overwrite=True)
    mid = upload_ready(client, tmp_path / "objects.mf4")["id"]
    warned = [{"signal": "Warning", "operator": "=", "value": "1"}]
    endpoint.says(action("find_signals", text="warning"),
                  action("what_goes_with", conditions=warned), FINISH, report())  # fmt: skip
    x = run(client, mid, ask(client, mid))["steps"][-1]
    before, numbered = x["text"].split("Of numbered signals, such as a list of objects:")
    assert "Valve" in before and "Object" not in before
    assert "Object" in numbered and "(and 4 that only differ in numbers)" in numbered
    client.delete(f"{API}/measurements/{mid}")


def test_too_many_samples_to_compare(steps, monkeypatch):
    monkeypatch.setattr(agent_tools, "MOST_READ", 1000)
    (x,) = steps(action("what_goes_with", conditions=STUCK))
    assert "too many samples to compare" in x["text"]


def test_usual_values(steps):
    x, formula = steps(
        action("usual_values", signals=["WaterTemp", "RelayState", "OilFlow"]),
        action("usual_values", signals=["OilFlow * 2"]),
    )
    warm, relay, _, about = x["text"].splitlines()
    assert "WaterTemp [degC]: here 11" in warm
    assert "the minimum is higher and the maximum is higher and the mean is higher" in warm
    assert "Stuck" in relay and "Only here" not in relay
    assert "newest other recordings" in about and len(x["recordings"]) >= 2
    assert "usual1" not in x["text"] and "not formulas" in formula["text"]


@pytest.fixture
def put(client):
    """Recordings into a new folder"""
    made = []

    def do(tags, *recordings):
        body = {"name": f"Customer {len(made)}", "tags": tags}
        made.append(client.post(f"{API}/folders", json=body).json()["id"])
        for x in recordings:
            r = client.patch(f"{API}/measurements/{x}", json={"folder_id": made[-1]})
            assert r.status_code == 200, r.text

    yield do
    for x in made:
        client.delete(f"{API}/folders/{x}")


WARM = action("usual_values", signals=["WaterTemp"])


def test_the_same_vehicle_says_what_is_usual(steps, put, client, tmp_path):
    """This one is only warm for the others, and not for its own vehicle."""
    same = [upload_ready(client, drive(tmp_path / f"same{i}.mf4", 119 + i)) for i in range(3)]
    ids = [x["id"] for x in same]
    # Newer, but of nobody knows which vehicle
    other = upload_ready(client, drive(tmp_path / "other.mf4", 60))["id"]
    put(["Model A", "2.4"], steps.recording, ids[0])
    put(["model a", "2.4", "Winter"], ids[1])
    (x,) = steps(WARM)
    warm, about = x["text"].splitlines()
    assert " others: minimum" in warm and "same folder" not in warm
    assert "2 of them are of the same folder or with all of its tags." in about
    assert "The others can be of other vehicles" in about
    assert [y["id"] for y in x["recordings"][:2]] == ids[:2] and len(x["recordings"]) > 3
    assert other in {y["id"] for y in x["recordings"]}

    put(["Model A", "2.4"], ids[2])
    (x,) = steps(WARM)
    warm, about = x["text"].splitlines()
    assert "In 3 others of the same folder or tags: minimum 11" in warm
    assert "than in all of them" not in warm
    assert about.endswith("Compared with 3 other recordings that have them, of the same folder or "
                          "with all of its tags.")  # fmt: skip
    # In the own folder first, and then the newest of the others
    assert [y["id"] for y in x["recordings"]] == [ids[0], ids[2], ids[1]]
    assert "Customer" not in x["text"] and "Model" not in x["text"]
    for i in [*ids, other]:
        client.delete(f"{API}/measurements/{i}")


def test_nothing_is_known_about_other_folders(steps, put):
    put(["Model B"], steps.recording)
    (x,) = steps(WARM)
    about = x["text"].splitlines()[-1]
    assert "None of them is of the same folder" in about and "can be of other vehicles" in about


def test_frequencies(steps):
    (x,) = steps(action("frequencies", signals=["Vibration", "RelayState"], start_s=10, end_s=30))
    vibration, relay = x["text"].splitlines()
    assert "12.5 Hz with the amplitude 3 [g]" in vibration and "Up to 49.98 Hz" in vibration
    assert "no frequencies" in relay and x["detail"] == "Vibration, RelayState; 10 s to 30 s"


@pytest.mark.parametrize(
    "status, told",
    [
        (0x2F, "the test fails now"),
        (0x09, "the test fails now"),
        (0x08, "only stored, the test does not fail now"),
        (0x04, "pending, not confirmed"),
        (0x50, "no fault now, not tested yet since the start"),
        (0x88, "warning lamp on"),
    ],
)
def test_the_status_of_a_dtc_in_words(status, told):
    assert told in agent_tools._dtc_status(status)


def test_a_status_that_changes():
    def read(status, at, kind="read"):
        return {"kind": kind, "status": status, "at_ns": at * S}

    history = [read(0x2F, 1), read(0x2F, 2), read(None, 3, "cleared"), read(0x28, 4)]
    assert agent_tools._later_status(history).startswith("0x28 (only stored")
    assert agent_tools._later_status(history).endswith("at 4 s")
    assert agent_tools._later_status(history[:2]) == ""


def test_a_code_was_set_before_it_was_read(client, endpoint):
    from pathlib import Path

    folder = Path(__file__).parents[2] / "docs" / "example"
    mid = upload_ready(client, folder / "diagnostics.blf")["id"]
    endpoint.says(action("trouble_codes"), FINISH, report())
    (codes,) = run(client, mid, ask(client, mid))["steps"]
    assert "The time of the reading is not the time of the fault" in codes["text"]
    assert "now" in codes["text"]
