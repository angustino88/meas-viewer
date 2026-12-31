"""Numbers that a tester has read, as signals."""

import time
from decimal import Decimal

import pytest
from conftest import API, upload_ready
from sqlalchemy import delete, select
from test_uds import listed
from test_uds_names import HEAD, NAMES, send, url

from app.core.db import session_scope
from app.decoders.uds import decode
from app.decoders.uds_catalog import Identifier, Names
from app.decoders.uds_values import Case, Choice, Group, Part, Scale, curves
from app.domain.models import ChannelGroup, Job, Measurement, NamesAttachment, NamesFile, Signal
from app.services import diagnostics, maintenance, uds_signals
from app.storage.local import get_storage

D = Decimal


def drawn(parts, data):
    """The values of a DID by the names of their signals."""
    names = Names(dids={0x1234: Identifier("Data", tuple(parts))})
    d = decode(bytes.fromhex("621234" + data), bytes.fromhex("221234"), True, names)
    found = {place: part.drawn(raw) for of in d.values for place, part, raw in of[1]}
    return {n: found.get(curve[0], "–") for n, curve in uds_signals._named(0x1234, names)}


# ---------------------------------------------------------------- which numbers


def test_numbers_of_one_identifier():
    temperature = Part("Temperature", 1, True, D("0.5"), D(-40), "°C")
    assert drawn([temperature], "64") == {"Data": D(10)}
    more = [temperature, Part("Number", 3), Part("Speed", 2, True, signed=True)]
    assert drawn(more, "64313233FFFE") == {"Data: Temperature": D(10), "Data: Speed": D(-2)}
    # They do not fit, so there is nothing at all.
    assert set(drawn(more, "6431323300FFFE").values()) == {"–"}


def test_what_is_no_curve():
    parts = [
        Part("Text", 2),
        Part("", 1, True),
        Part("Always", 1, True, fixed=7),
        Part("Code", 3, True, form="dtc"),
        Part("Last", 1, True),
    ]
    assert drawn(parts, "4142" + "00" + "07" + "030100" + "05") == {"Data: Last": D(5)}


def test_texts_and_numbers():
    states = Part(
        "State", 1, True, scales=(Scale(D(0), D(0), "off"), Scale(D(1), D(3), "on"), Scale(D(9)))
    )
    assert not states.is_state, "the last one is a number"
    states = Part("State", 1, True, scales=(*states.scales[:2], Scale(D(9), None, "wrong")))
    assert states.is_state and states.states() == {"0": "off", "1": "on", "2": "on", "3": "on"}
    assert drawn([states], "05") == {"Data": D(5)}
    mixed = Part(
        "Level",
        1,
        True,
        scales=(Scale(D(0), D(250), up=(D(1), D(2))), Scale(D(255), D(255), "n/a")),
    )
    assert mixed.states() == {}
    # A text, or a number that is not described: not one of the other numbers.
    assert [drawn([mixed], x)["Data"] for x in ("0A", "FF", "FC")] == [D(21), None, None]
    quotient = Part("Q", 1, True, scales=(Scale(up=(D(8),), down=(D(0), D(1))),))
    assert [drawn([quotient], x)["Data"] for x in ("04", "00")] == [D(2), None]
    number = Part("F", 4, True, form="float")
    assert [drawn([number], x)["Data"] for x in ("3F000000", "7FC00000", "7F800000")] == [
        D("0.5"), None, None,
    ]  # fmt: skip


def test_lists_and_choices():
    speed = Part("Speed", 1, True)
    wheels = Group("Wheel", (speed, speed), item=2, listed=True, count=2)
    assert drawn([wheels], "01020304") == {
        "Data: Wheel 1: Speed": 1, "Data: Wheel 1: Speed (2)": 2,
        "Data: Wheel 2: Speed": 3, "Data: Wheel 2: Speed (2)": 4,
    }  # fmt: skip
    # Which entry is which in the next message?
    assert drawn([Group("Wheel", (speed,), listed=True, count=None)], "0102") == {}
    choice = Choice(
        "Kind",
        Part("Page", 1, True),
        (Case("A", (speed,), only=(1,)), Case("B", (speed, speed), only=(2,))),
        begin=1,
    )
    assert drawn([choice], "0107") == {
        "Data: Kind: Page": 1, "Data: A: Speed": 7, "Data: B: Speed": "–", "Data: B: Speed (2)": "–"
    }  # fmt: skip
    assert drawn([choice], "020708")["Data: B: Speed (2)"] == 8


def test_a_large_list_has_a_limit():
    wheels = Group("Cell", (Part("U", 1, True),), listed=True, count=900)
    names = Names(dids={1: Identifier("", (wheels,))})
    assert len(list(curves((wheels,)))) == 900
    assert len(list(uds_signals._named(1, names))) == uds_signals.MOST


# ---------------------------------------------------------------- in a recording


@pytest.fixture(autouse=True)
def nothing_known(client):
    yield
    with session_scope() as s:
        s.execute(delete(NamesAttachment))
        s.execute(delete(NamesFile))


@pytest.fixture
def mid(client, samples):
    return upload_ready(client, samples / "diagnostics.blf")["id"]


def groups(client, mid):
    found = client.get(f"{API}/measurements/{mid}/channels").json()
    return {(g["name"], g["source"]): g for g in found if g["kind"] == "uds"}


def ready(client, mid):
    """Waits for the search, as the browser does."""
    for _ in range(300):
        state = client.get(f"{API}/measurements/{mid}/diagnostics/signals").json()["status"]
        if state != "pending":
            return state
        time.sleep(0.05)
    raise AssertionError("still pending")


def series(client, mid, *ids):
    for _ in range(300):
        r = client.post(
            f"{API}/measurements/{mid}/signals/query", json={"signal_ids": ids, "max_points": 2000}
        ).json()
        if all(x["status"] != "pending" for x in r["signals"]):
            return r["signals"]
        time.sleep(0.05)
    raise AssertionError("still pending")


ENGINE = ("0xF40C Engine speed", "CAN 1, 0x7E8")


def test_the_engine_speed_as_a_curve(client, mid):
    assert ready(client, mid) == "none" and groups(client, mid) == {}
    file = send(client)
    assert client.put(url(mid, file)).status_code == 204
    # Nobody has opened the diagnostics yet.
    assert ready(client, mid) == "ready"
    found = groups(client, mid)
    assert set(found) == {ENGINE, ("0xF40D Vehicle speed", "CAN 1, 0x7E8")}, "a text is no signal"
    group = found[ENGINE]
    signal = group["signals"][0]
    assert (signal["name"], signal["unit"], len(group["signals"])) == ("Engine speed", "rpm", 1)
    assert "0xF40C" in signal["comment"] and group["sample_count"] == 29
    (x,) = series(client, mid, signal["id"])
    assert x["status"] == "ready" and x["samples"] == 29
    assert x["values"][0] == 1726 and 2000 < min(x["values"][1:]) < max(x["values"]) < 3500
    # The time is the one of the response, not of the request.
    row = next(r for r in listed(client, mid)["rows"] if r["answered"] == "Engine speed = 1726 rpm")
    assert x["t_ns"][0] > row["start_ns"] and x["t_ns"][0] <= row["end_ns"]
    # The same search is not done again.
    with session_scope() as s:
        mine = select(Job).where(Job.measurement_id == mid, Job.kind == "diagnostics")
        assert len(s.scalars(mine).all()) == 1

    assert client.delete(url(mid, file)).status_code == 204
    assert groups(client, mid) == {} and ready(client, mid) == "none"
    assert not list((get_storage().processed_dir(mid) / "uds").rglob("*.parquet"))


def test_other_names_keep_the_signal(client, mid):
    client.put(url(mid, send(client)))
    listed(client, mid)
    ready(client, mid)
    before = groups(client, mid)
    engine, vehicle = (g["signals"][0]["id"] for g in before.values())
    body = {"name": "Double", "unit": "", "formula": "2 * a", "inputs": {"a": engine}}
    double = client.post(f"{API}/measurements/{mid}/computed", json=body).json()["id"]
    first = series(client, mid, engine, vehicle, double)
    with session_scope() as s:
        files = {x: s.get_one(Signal, x).file for x in (engine, vehicle)}

    other = NAMES.replace("Engine speed,2,0.25,0,rpm", "Engine speed,2,0.5,0,1/min")
    client.put(url(mid, send(client, other)))
    after = groups(client, mid)
    assert [g["signals"][0]["id"] for g in after.values()] == [engine, vehicle]
    assert after[ENGINE]["signals"][0]["unit"] == "1/min" and after[ENGINE]["state"] == "PENDING"
    with session_scope() as s:
        # They are always read together, so the length of one says where the other begins.
        assert s.get_one(Signal, vehicle).file is None and s.get_one(Signal, engine).file is None
    folder = get_storage().processed_dir(mid)
    assert not any((folder / x).exists() for x in files.values())
    second = series(client, mid, engine, vehicle, double)
    assert second[0]["values"] == [2 * x for x in first[0]["values"]]
    assert second[1]["values"] == first[1]["values"]
    assert second[2]["values"] == [2 * x for x in first[2]["values"]]

    # What has nothing to do with them does not change anything.
    with session_scope() as s:
        files = [s.get_one(Signal, x).file for x in (engine, vehicle)]
    client.put(url(mid, send(client, HEAD + "DID,0x0142,,Valve,1,1,0,,no", "other.csv")))
    assert set(groups(client, mid)) == set(after)
    with session_scope() as s:
        assert [s.get_one(Signal, x).file for x in (engine, vehicle)] == files


def test_a_job_with_old_names_does_not_win(client, mid, monkeypatch):
    client.put(url(mid, send(client)))
    listed(client, mid)
    ready(client, mid)
    group = groups(client, mid)[ENGINE]
    storage, write = get_storage(), uds_signals._write

    def meanwhile(*args):
        found = write(*args)
        with session_scope() as s:
            s.get_one(ChannelGroup, group["id"]).fingerprint = "other"
        return found

    monkeypatch.setattr(uds_signals, "_write", meanwhile)
    uds_signals.convert(mid, group["id"], storage, lambda _: None)
    with session_scope() as s:
        assert s.get_one(Signal, group["signals"][0]["id"]).file is None
    assert not list((storage.processed_dir(mid) / "uds").rglob("*.parquet"))
    uds_signals.convert(mid, "gone", storage, lambda _: None)


def test_data_that_do_not_fit(client, mid):
    text = HEAD + "DID,0xF40C,,Speed,3,1,0,,no\nDID,0xF189,,Version,4,1,0,,no\n"
    client.put(url(mid, send(client, text)))
    listed(client, mid)
    ready(client, mid)
    found = {name: g["signals"][0]["id"] for (name, _), g in groups(client, mid).items()}
    assert set(found) == {"0xF40C Speed", "0xF189 Version"}
    speed, version = series(client, mid, found["0xF40C Speed"], found["0xF189 Version"])
    # Alone in a response, and then together with another one whose data begin somewhere else.
    assert speed["status"] == "failed" and "has 3 bytes" in speed["error"]
    # Nothing says how long the part number before it is.
    assert version["status"] == "failed"


def test_later_recordings_have_them_too(client, mid, samples):
    client.put(url(mid, send(client)))
    second = upload_ready(client, samples / "diagnostics.blf")["id"]
    assert ready(client, second) == "ready" and ENGINE in groups(client, second)


def test_the_messages_were_deleted(client, mid, monkeypatch):
    client.put(url(mid, send(client)))
    listed(client, mid)
    ready(client, mid)
    path = diagnostics.messages_path(mid, get_storage())
    monkeypatch.setattr(diagnostics, "CHOICES", 1)
    listed(client, mid, "1-712.1-77C")
    assert not path.exists()
    engine = groups(client, mid)[ENGINE]["signals"][0]["id"]
    assert series(client, mid, engine)[0]["samples"] == 29 and path.exists()


def test_a_search_that_has_failed(client, mid):
    with session_scope() as s:
        s.add(
            Job(
                measurement_id=mid,
                kind="diagnostics",
                state="FAILED",
                payload={"links": "", "names": []},
            )
        )
    client.put(url(mid, send(client)))
    assert ready(client, mid) == "failed" and groups(client, mid) == {}
    r = client.get(f"{API}/measurements/{mid}/diagnostics", params={"retry": True})
    assert r.status_code == 202 and ready(client, mid) == "ready" and groups(client, mid)


def test_converted_signals_can_be_released(client, mid):
    client.put(url(mid, send(client)))
    listed(client, mid)
    ready(client, mid)
    engine = groups(client, mid)[ENGINE]["signals"][0]["id"]
    before = series(client, mid, engine)
    with session_scope() as s:
        m = s.get_one(Measurement, mid)
        m.last_opened_at = m.last_opened_at.replace(year=2020)
    assert maintenance._release_converted() == 1
    assert not list((get_storage().processed_dir(mid) / "uds").rglob("*.parquet"))
    assert series(client, mid, engine) == before
