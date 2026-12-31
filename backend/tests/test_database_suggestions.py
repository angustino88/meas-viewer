"""Files of the library that fit a new recording, by its identifiers."""

import can
import pytest
from conftest import API, upload_ready

from app import samples_network
from app.decoders.dbc import load
from app.services import database_index, database_suggestions
from app.services.workspaces import Access
from app.storage.local import get_storage

CAR, BODY = range(0x100, 0x10A), range(0x300, 0x306)


SPACE = {}


@pytest.fixture(autouse=True)
def own_library(client):
    """The files of other tests stay out of it, and these ones out of theirs."""
    SPACE["id"] = client.post(f"{API}/workspaces", json={"name": "Suggestions"}).json()["id"]
    yield
    assert client.delete(f"{API}/workspaces/{SPACE['id']}").status_code in (200, 202, 204)


def record(client, tmp_path, name, *channels, length=8, every=0.1):
    path = tmp_path / name
    with can.Logger(path) as writer:
        for i in range(10):
            for channel, ids in enumerate(channels):
                for n, x in enumerate(ids):
                    t = 1 + i * every + n / 10_000
                    writer(can.Message(t, x, False, data=bytes(length), channel=channel))
    return upload_ready(client, path, SPACE["id"])["id"]


def dbc(client, name, ids, length=8, cycle=0):
    text = f'VERSION "{name}"\n\nBU_: ECU\n\n'
    for x in ids:
        text += f'BO_ {x} M{x:X}: {length} ECU\n SG_ S{x:X} : 0|8@1+ (1,0) [0|255] "" ECU\n\n'
    text += 'BA_DEF_ BO_ "GenMsgCycleTime" INT 0 10000;\nBA_DEF_DEF_ "GenMsgCycleTime" 0;\n'
    text += "".join(f'BA_ "GenMsgCycleTime" BO_ {x} {cycle};\n' for x in ids if cycle)
    return add(client, name, text.encode())


def add(client, name, content):
    url = f"{API}/databases?workspace={SPACE['id']}"
    r = client.post(url, files={"file": (name, content)})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def attach(client, mid, database, channel):
    body = {"database_id": database, "can_channel": channel}
    r = client.post(f"{API}/measurements/{mid}/databases", json=body)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def fitting(client, mid, *files):
    r = client.get(f"{API}/measurements/{mid}/databases/fitting", params={"file": files})
    assert r.status_code == 200, r.text
    assert r.json()["complete"]
    return r.json()


def suggested(client, mid, *files):
    return [
        (x["channel_name"], x["filename"], x["known"], x["identifiers"])
        for x in fitting(client, mid, *files)["suggested"]
    ]


def test_each_channel_gets_the_file_that_knows_its_messages(client, tmp_path):
    dbc(client, "car.dbc", CAR)
    dbc(client, "body.dbc", BODY)
    dbc(client, "other.dbc", [0x100, 0x300, *range(0x500, 0x520)])  # one of each by chance
    mid = record(client, tmp_path, "swapped.blf", BODY, CAR)
    assert suggested(client, mid) == [("CAN 1", "body.dbc", 6, 6), ("CAN 2", "car.dbc", 10, 10)]
    fits = {(x["channel"], x["known"]) for x in fitting(client, mid)["fits"]}
    assert fits == {(1, 6), (2, 10), (1, 1), (2, 1)}


def test_nothing_is_suggested_for_another_car(client, tmp_path):
    dbc(client, "car.dbc", [*CAR, *range(0x600, 0x620)])
    mid = record(client, tmp_path, "x.blf", [0x100, 0x101, 0x102, *range(0x400, 0x410)])
    assert suggested(client, mid) == []


def test_a_second_file_for_the_other_messages(client, tmp_path):
    first = dbc(client, "car.dbc", CAR)
    dbc(client, "car_v2.dbc", [*CAR, 0x777])  # another version is no addition
    dbc(client, "body.dbc", BODY)
    mid = record(client, tmp_path, "x.blf", [*CAR, *BODY])
    attach(client, mid, first, 1)
    assert suggested(client, mid) == [("CAN 1", "body.dbc", 6, 16)]


@pytest.mark.parametrize("newer", [False, True])
def test_lengths_and_cycle_times_decide_between_versions(client, tmp_path, newer):
    versions = [("right.dbc", {"length": 8, "cycle": 100}), ("wrong.dbc", {"length": 6})]
    versions += [("slow.dbc", {"length": 8, "cycle": 500})]
    for name, more in versions if newer else versions[::-1]:
        dbc(client, name, CAR, **more)
    mid = record(client, tmp_path, "x.blf", CAR)
    (best,) = fitting(client, mid)["suggested"]
    assert best["filename"] == "right.dbc" and best["same"] == []


def test_when_versions_look_the_same(client, tmp_path):
    old = dbc(client, "v1.dbc", CAR)
    dbc(client, "v2.dbc", CAR)
    mid = record(client, tmp_path, "x.blf", BODY, CAR)
    (best,) = fitting(client, mid)["suggested"]
    assert best["filename"] == "v2.dbc" and best["same"] == ["v1.dbc"]  # the newer one
    # What people have used wins, also when it was on another channel.
    attach(client, record(client, tmp_path, "before.blf", CAR), old, 1)
    (best,) = fitting(client, mid)["suggested"]
    assert (best["filename"], best["used_in"]) == ("v1.dbc", "before.blf")


def test_a_file_that_somebody_brings_goes_where_it_fits(client, tmp_path):
    car, body = dbc(client, "car.dbc", CAR), dbc(client, "body.dbc", [0x300, *range(0x500, 0x520)])
    other = dbc(client, "other.dbc", [0x7])
    mid = record(client, tmp_path, "x.blf", BODY, CAR)
    # One message is enough here, because a person has chosen the file.
    assert suggested(client, mid, body, car, other) == [
        ("CAN 1", "body.dbc", 1, 6),
        ("CAN 2", "car.dbc", 10, 10),
    ]
    assert suggested(client, mid, other) == []
    attach(client, mid, car, 2)
    assert [x["attached"] for x in fitting(client, mid, car)["suggested"]] == [True]


def test_an_arxml_file_for_all_buses(client, tmp_path):
    samples_network.write_log(tmp_path / "network.blf", 3, 1_700_000_000)
    mid = upload_ready(client, tmp_path / "network.blf", SPACE["id"])["id"]
    file = add(client, "network.arxml", samples_network.arxml().encode())
    found = suggested(client, mid, file)
    assert found == suggested(client, mid)
    buses = {name.rsplit(" ", 1)[0] for name, *_ in found}
    channels = client.get(f"{API}/measurements/{mid}/can-channels").json()
    assert buses == {c["name"].rsplit(" ", 1)[0] for c in channels} - {"Ethernet"}
    assert buses == {"LIN", "FlexRay", "Ethernet PDU"}
    for x in fitting(client, mid)["suggested"]:
        body = {"database_id": file, "can_channel": x["channel"], "cluster": x["cluster"]}
        r = client.post(f"{API}/measurements/{mid}/databases", json=body)
        assert r.status_code == 201 and r.json()["matched_messages"]
    assert suggested(client, mid) == []


def test_files_from_before_there_was_an_index(client, tmp_path, monkeypatch):
    ids = [dbc(client, "car.dbc", CAR), dbc(client, "body.dbc", BODY)]
    mid = record(client, tmp_path, "x.blf", CAR, BODY)
    paths = [get_storage().database_index_path(x) for x in ids]
    paths[0].unlink()
    paths[1].write_text('{"version":0}')
    url = f"{API}/measurements/{mid}/databases/fitting"
    with monkeypatch.context() as patch:
        patch.setattr(database_suggestions, "LONGEST", -1)
        r = client.get(url).json()
        assert (r["complete"], r["suggested"]) == (False, [])
    assert len(suggested(client, mid)) == 2
    assert all(database_index.read(x, get_storage()) for x in ids)
    # A damaged file does not stop the others.
    paths[0].unlink()
    get_storage().database_path(ids[0]).write_bytes(b"no DBC")
    load.cache_clear()
    assert suggested(client, mid) == [("CAN 2", "body.dbc", 6, 6)]
    for x in ids:
        assert client.delete(f"{API}/databases/{x}").status_code == 204
    assert not any(p.exists() for p in paths)


def test_j1939(client, tmp_path):
    text = 'VERSION ""\n\nBU_: ECU\n\n'
    for pgn in (0xF004, 0xFEF1, 0xFEEE):
        can_id = 0x80000000 | 0x18000000 | pgn << 8 | 0xFE
        text += f'BO_ {can_id} P{pgn:X}: 8 ECU\n SG_ S{pgn:X} : 0|8@1+ (1,0) [0|255] "" ECU\n\n'
    text += 'BA_DEF_ BO_ "VFrameFormat" ENUM "StandardCAN","ExtendedCAN","reserved","J1939PG";\n'
    text += 'BA_DEF_DEF_ "VFrameFormat" "J1939PG";\n'
    add(client, "truck.dbc", text.encode())
    path = tmp_path / "truck.blf"
    with can.Logger(path) as writer:
        for i, pgn in enumerate((0xF004, 0xFEF1, 0xFEEE)):
            writer(can.Message(1 + i, 0x0C000000 | pgn << 8, True, data=bytes(8), channel=0))
        # Two ECUs with the same message, and a short identifier: fewer than LEAST, but long ones
        for i, x in enumerate((0x0CF00400, 0x0CF00403, 0x3A1)):
            writer(can.Message(5 + i, x, x > 0x7FF, data=bytes(8), channel=1))
    mid = upload_ready(client, path, SPACE["id"])["id"]
    assert suggested(client, mid) == [("CAN 1", "truck.dbc", 3, 3), ("CAN 2", "truck.dbc", 2, 3)]


def test_only_who_can_attach_sees_the_library(client, tmp_path, monkeypatch):
    dbc(client, "car.dbc", CAR)
    mid = record(client, tmp_path, "x.blf", CAR)
    monkeypatch.setattr(Access, "can_edit", lambda *_: False)
    r = client.get(f"{API}/measurements/{mid}/databases/fitting")
    assert r.status_code == 403 and "car.dbc" not in r.text
