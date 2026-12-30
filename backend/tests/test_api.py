import collections
import hashlib
import itertools
from datetime import timedelta
from urllib.parse import unquote

import numpy as np
import pytest
from asammdf import MDF
from conftest import API, query, signals_by_name, upload, upload_ready, wait_for

from app.core.db import session_scope
from app.domain.models import Job, JobState, Measurement, utcnow
from app.query import frames, trace_order
from app.services import jobs
from app.services.cleanup import cleanup
from app.storage.local import get_storage


def test_mf4_values_match_the_original(client, samples, mf4):
    signals = signals_by_name(client, mf4["id"])
    x = signals["Engine 10ms", "EngineSpeed"]
    result = query(client, mf4["id"], [x["id"]], max_points=4000)["signals"][0]
    with MDF(samples / "sample.mf4") as mdf:
        original = mdf.get("EngineSpeed")
    assert result["samples"] == len(original.samples) == 2000 and not result["reduced"]
    np.testing.assert_array_equal(np.float32(result["values"]), original.samples)
    np.testing.assert_array_equal(result["t_ns"], np.rint(original.timestamps * 1e9))


def test_mf4_gaps_enums_and_nanoseconds(client, mf4):
    signals = signals_by_name(client, mf4["id"])
    names = [("Engine 10ms", "EngineState"), ("Fast 0.5ms", "KnockSensor")]
    state, knock = query(client, mf4["id"], [signals[n]["id"] for n in names])["signals"]
    assert state["value_table"]["1"] == "Cranking" and state["discrete"]
    assert knock["reduced"] and knock["samples"] == 40_000 and len(knock["t_ns"]) <= 2000
    assert all(t % 1000 == 123 for t in knock["t_ns"])
    assert max(knock["values"]) > 1.3  # the short peak survives downsampling


def test_probes_and_statistics(client, mf4):
    mid, signals = mf4["id"], signals_by_name(client, mf4["id"])
    ids = [signals["Engine 10ms", n]["id"] for n in ("EngineSpeed", "EngineState")]
    query(client, mid, ids)
    body = {"signal_ids": ids, "p1_ns": 1_005_000_001, "p2_ns": 10_000_000_000, "method": "linear"}
    r = client.post(f"{API}/measurements/{mid}/probes", json=body).json()
    assert r["delta_ns"] == 8_994_999_999
    speed, state = r["signals"]
    assert speed["p1"]["quality"] == "interpolated" and speed["p2"]["quality"] == "exact"
    assert speed["delta"] == pytest.approx(speed["p2"]["value"] - speed["p1"]["value"])
    # A state is held, never interpolated, and has no meaningful difference.
    assert state["method"] == "previous" and state["p1"]["text"] == "Cranking"
    assert state["delta"] is None
    body = {"signal_ids": ids[:1], "start_ns": 0, "end_ns": 10_000_000_000}
    s = client.post(f"{API}/measurements/{mid}/statistics", json=body).json()["signals"][0]
    assert s["count"] == 1001 and s["min"] <= s["mean"] <= s["max"]


def test_sample_details(client, mf4):
    mid = mf4["id"]
    x = signals_by_name(client, mid)["Engine 10ms", "EngineSpeed"]
    window = {"start_ns": 5_000_000_000, "end_ns": 5_050_000_000}
    r = query(client, mid, [x["id"]], **window)["signals"][0]
    # One extra sample on each side of the window; index counts from the start of the file.
    assert r["index"] == [499, 500, 501, 502, 503, 504, 505, 506]
    body = {"signal_id": x["id"], "t_ns": 5_003_000_000, "forward": True}
    step = client.post(f"{API}/measurements/{mid}/samples/step", json=body)
    assert step.json() == {"t_ns": 5_010_000_000}


def test_blf_decoded_signal_matches_cantools(client, samples, blf):
    import can
    import cantools

    db = cantools.database.load_file(samples / "sample.dbc")
    with can.LogReader(samples / "sample.blf") as log:
        expected = [
            db.decode_message(m.arbitration_id, m.data, decode_choices=False)
            for m in log
            if m.arbitration_id == 0x200 and m.channel == 0
        ]
    signals = signals_by_name(client, blf["id"])
    for name in ("VehicleSpeed", "LongAccel", "Gear"):
        x = signals["VehicleMotion", name]
        result = query(client, blf["id"], [x["id"]])["signals"][0]
        assert result["values"] == pytest.approx([e[name] for e in expected])


def test_multiplexed_signal_only_has_its_own_samples(client, blf):
    x = signals_by_name(client, blf["id"])["Diagnostics", "BatteryVoltage"]
    result = query(client, blf["id"], [x["id"]])["signals"][0]
    # Only its own 100 of 200 frames: the others are not gaps in this signal.
    assert result["values"] == pytest.approx([13.8] * 100, abs=0.11)
    assert result["index"] == list(range(100))
    assert {round((b - a) / 1e6) for a, b in itertools.pairwise(result["t_ns"])} == {200}


def test_j1939_sources_are_separate(client, blf):
    signals = signals_by_name(client, blf["id"])
    ids = [signals[f"EEC1 (SA 0x0{sa})", "EngineSpeed"]["id"] for sa in (0, 3)]
    a, b = query(client, blf["id"], ids)["signals"]
    np.testing.assert_allclose(np.array(b["values"]) * 2, a["values"], atol=0.3)


def get(client, mid, path="", **params):
    r = client.get(f"{API}/measurements/{mid}/frames{path}", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def test_trace_paging_filter_and_seek(client, blf):
    mid, total = blf["id"], blf["frame_count"]
    assert get(client, mid, "/count")["count"] == total
    rows = get(client, mid, offset=1000, limit=5)
    assert [r["frame"] for r in rows] == [1000, 1001, 1002, 1003, 1004]

    first = get(client, mid, limit=6)
    assert first[0]["name"] == "EngineStatus" and first[0]["data"].startswith("00 00")
    assert first[3]["j1939"] == {"pgn": 61444, "source": 0, "destination": None}
    assert first[5]["name"] is None and first[5]["can_id"] == 0x3A1  # unknown frames stay visible

    by_name = get(client, mid, "/count", search="vehiclemo")["count"]
    by_id = get(client, mid, "/count", search="0x200")["count"]
    assert by_name == by_id == 1000
    assert get(client, mid, "/count", search="nothing")["count"] == 0
    assert get(client, mid, "/count", direction="tx")["count"] == 40
    assert get(client, mid, "/count", channel=2)["count"] == 2040

    at = 5_000_000_000
    offset = get(client, mid, "/seek", t_ns=at, search="0x200")["offset"]
    before, after = get(client, mid, offset=offset - 1, limit=2, search="0x200")
    assert before["t_ns"] < at <= after["t_ns"]


def test_trace_has_the_time_since_the_same_identifier(client, blf):
    mid = blf["id"]
    everything = get(client, mid, limit=1000)
    seen, above = {}, None
    for r in everything:
        key = (r["channel"], r["can_id"], r["extended"], r["rx"], r["error"])
        assert r["cycle_ns"] == (r["t_ns"] - seen[key] if key in seen else None)
        assert r["gap_ns"] == (None if above is None else r["t_ns"] - above)
        seen[key] = above = r["t_ns"]
    # A page on its own finds the frames before it, near or far.
    assert get(client, mid, offset=990, limit=10) == everything[990:]
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(frames, "NEAR", 3)
        assert get(client, mid, offset=990, limit=10) == everything[990:]
    # With a filter, the row above is the one that is shown. The other time stays.
    one = get(client, mid, offset=5, limit=2, search="0x200")
    assert one[1]["gap_ns"] == one[1]["cycle_ns"] == one[1]["t_ns"] - one[0]["t_ns"]


SORTED_BY = {
    "time": lambda r: r["frame"],
    "gap": lambda r: r["gap_ns"],
    "cycle": lambda r: r["cycle_ns"],
    "channel": lambda r: r["channel"],
    "id": lambda r: None if r["error"] and not r["can_id"] else (r["can_id"], r["extended"]),
    "name": lambda r: r["name"] and r["name"].lower(),
    "direction": lambda r: r["rx"],
    "dlc": lambda r: r["dlc"],
    "length": lambda r: len(r["data"]),
    "data": lambda r: bytes.fromhex(r["data"]),
}


@pytest.mark.parametrize("filtered", [{}, {"channel": 2}, {"search": "vehiclemo"}])
def test_trace_sorted_by_every_column(client, blf, filtered):
    mid = blf["id"]
    total = get(client, mid, "/count", **filtered)["count"]
    pages = range(0, total, 1000)
    recorded = [r for o in pages for r in get(client, mid, offset=o, limit=1000, **filtered)]
    for column, value in SORTED_BY.items():
        for descending in (False, True):
            # Python's sort is stable, so equal rows stay in the order of the recording.
            expected = sorted(
                (r for r in recorded if value(r) is not None), key=value, reverse=descending
            )
            expected += [r for r in recorded if value(r) is None]
            by = {"sort": column, "descending": descending, **filtered}
            middle = total // 2
            for offset in (0, middle, total - 5):
                assert get(client, mid, offset=offset, limit=20, **by) == expected[offset:][:20]
            at = get(client, mid, "/seek", t_ns=5_000_000_000, **by)["offset"]
            unsorted = get(client, mid, "/seek", t_ns=5_000_000_000, **filtered)["offset"]
            assert expected[at] == recorded[unsorted]
    assert get(client, mid, offset=total, sort="id", **filtered) == []


def test_trace_sorted_by_type_and_without_a_result(client, blf):
    mid = blf["id"]
    rows = get(client, mid, limit=1000, sort="type", descending=True)
    kinds = [(r["error"], r["remote"], r["fd"]) for r in rows]
    assert kinds == sorted(kinds, reverse=True) and kinds[0] > kinds[-1]
    assert get(client, mid, sort="id", search="nothing") == []
    assert get(client, mid, "/seek", t_ns=0, sort="id", search="nothing") == {"offset": 0}
    late = get(client, mid, "/seek", t_ns=10**15, sort="time", descending=True)
    assert late == {"offset": 0}
    r = client.get(f"{API}/measurements/{mid}/frames", params={"sort": "frame; DROP"})
    assert r.status_code == 422


def test_very_long_recordings_are_not_sorted(client, blf, monkeypatch):
    monkeypatch.setattr(trace_order, "MOST_FRAMES", 100)
    r = client.get(f"{API}/measurements/{blf['id']}/frames", params={"sort": "id"})
    assert r.status_code == 409


def test_orders_in_memory_are_limited(client, blf, monkeypatch):
    monkeypatch.setattr(trace_order, "MOST_BYTES", 1)
    trace_order._known.clear()
    for column in ("id", "gap", "id"):
        get(client, blf["id"], sort=column)
        assert len(trace_order._known) == 1


def every(client, mid, **params):
    total = get(client, mid, "/count", **params)["count"]
    pages = range(0, total, 1000)
    return [r for o in pages for r in get(client, mid, offset=o, limit=1000, **params)]


def test_trace_with_several_messages(client, blf):
    mid = blf["id"]
    rows = every(client, mid)
    listed = get(client, mid, "/identifiers")
    counts = collections.Counter(
        (r["channel"], r["can_id"], r["extended"]) for r in rows if not r["error"]
    )
    assert {(i["channel"], i["can_id"], i["extended"]): i["frame_count"] for i in listed} == counts
    assert {i["key"]: i["name"] for i in listed}["1-200"] == "VehicleMotion"
    assert {i["key"]: i["source_address"] for i in listed}["2-CF00403x"] == 3

    chosen = {(1, 0x200, False), (2, 0x0CF00403, True)}

    def numbers(rows):
        return [r["frame"] for r in rows]

    def one_of(r, wanted):
        named = not r["error"] or r["can_id"]
        return bool(named) and (r["channel"], r["can_id"], r["extended"]) in wanted

    keys = "1-200.2-CF00403x"
    assert numbers(every(client, mid, only=keys)) == [r["frame"] for r in rows if one_of(r, chosen)]
    shown = every(client, mid, hide=keys)
    assert numbers(shown) == [r["frame"] for r in rows if not one_of(r, chosen)]
    # Together with the other filters
    assert every(client, mid, only=keys, search="vehicle") == every(client, mid, only="1-200")
    assert every(client, mid, only=keys, search="nothing") == []
    assert every(client, mid, only=keys, channel=2) == every(client, mid, only="2-CF00403x")
    for bad in ("1-200,1-300", "200", "1-xyz", "1-200."):
        r = client.get(f"{API}/measurements/{mid}/frames", params={"only": bad})
        assert r.status_code == 422, bad


def test_trace_search_for_several_words(client, blf):
    def names(search):
        return {r["name"] or hex(r["can_id"]) for r in every(client, blf["id"], search=search)}

    assert names("vehiclemo, 0x400") == {"VehicleMotion", "SteeringAngle"}
    assert names("0x100;0x200 0x3a1") == {"EngineStatus", "VehicleMotion", "0x3a1"}
    assert names("*status") == {"EngineStatus", "BatteryStatus"}
    assert names("eng*") == {"EngineStatus"}
    assert names("status*") == set()
    assert names("0x?00") >= {"EngineStatus", "VehicleMotion", "SteeringAngle", "BatteryStatus"}
    assert names("0xCF004*") == {"EEC1"}
    assert names(" , ") == set() and names("[, (*") == set()


@pytest.mark.parametrize(
    ("pattern", "sort"),
    [("7D7D", None), ("7D7D", "cycle"), ("2:7D", None), ("0?5?", "id"), ("??", None)],
)
def test_finding_bytes_in_the_trace(client, blf, pattern, sort):
    mid = blf["id"]
    order = {"sort": sort, "descending": True} if sort else {}
    place, _, digits = pattern.rpartition(":")
    wanted = [digits[i : i + 2] for i in range(0, len(digits), 2)]

    def fits(r):
        data = r["data"].split()
        starts = [int(place)] if place else range(len(data))
        return any(
            len(data) >= at + len(wanted)
            and all(
                w in ("??", d) or (w[0] in ("?", d[0]) and w[1] in ("?", d[1]))
                for w, d in zip(wanted, data[at:], strict=False)
            )
            for at in starts
        )

    for filtered in ({}, {"channel": 2}):
        rows = every(client, mid, **filtered, **order)
        hits = [i for i, r in enumerate(rows) if fits(r)]
        assert hits

        def find(filtered=filtered, **params):
            return get(client, mid, "/find", bytes=pattern, **params, **filtered, **order)

        assert find() == {"number": 1, "count": len(hits), "offset": hits[0]}
        assert find(back=True)["offset"] == hits[-1]
        for n in (0, len(hits) // 2, len(hits) - 1):
            here = rows[hits[n]]["frame"]
            after, before = (n + 1) % len(hits), (n - 1) % len(hits)
            assert find(after=here) == {
                "number": after + 1,
                "count": len(hits),
                "offset": hits[after],
            }
            assert find(after=here, back=True)["offset"] == hits[before]

        # Only these rows: the time since the same ID stays the real one.
        only = every(client, mid, data=pattern, **filtered, **order)
        assert [r["frame"] for r in only] == [rows[i]["frame"] for i in hits]
        assert [r["cycle_ns"] for r in only] == [rows[i]["cycle_ns"] for i in hits]


def test_rows_with_bytes_are_the_same_in_very_long_recordings(client, blf, monkeypatch):
    rows = every(client, blf["id"], data="7D7D")
    monkeypatch.setattr(trace_order, "MOST_FRAMES", 100)
    assert every(client, blf["id"], data="7D7D") == rows and len(rows) > 100
    r = client.get(f"{API}/measurements/{blf['id']}/frames/find", params={"bytes": "7D7D"})
    assert r.status_code == 409


def same_kind(r):
    """What a row in fixed position stands for. Diagnostics has a multiplexer in its first byte."""
    page = r["data"][:2] if r["can_id"] == 0x300 and not r["error"] else None
    return (*(r[k] for k in ("channel", "can_id", "extended", "rx", "error")), page)


def test_every_row_knows_the_data_of_the_frame_before(client, blf):
    mid = blf["id"]
    rows, last = every(client, mid), {}
    for r in rows:
        assert r["previous"] == last.get(same_kind(r))
        last[same_kind(r)] = r["data"]
    # A page on its own finds the frames before it, near or far.
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(frames, "NEAR", 3)
        assert get(client, mid, offset=990, limit=10) == rows[990:1000]
    by_frame = {r["frame"]: r["previous"] for r in rows}
    # From the middle, and in every other way to ask for rows
    for r in get(client, mid, offset=3000, limit=50) + every(client, mid, data="7D7D"):
        assert r["previous"] == by_frame[r["frame"]]


@pytest.mark.parametrize("order", [{}, {"sort": "data"}])
def test_going_to_the_next_frame_of_a_message(client, blf, order):
    mid = blf["id"]
    for filtered in ({}, {"channel": 1}, {"data": "0?"}):
        rows = every(client, mid, **filtered, **order)
        same = [i for i, r in enumerate(rows) if r["can_id"] == 0x200 and not r["error"]]
        at = len(same) // 2
        params = {"like": "1-200", "after": rows[same[at]]["frame"], **filtered, **order}
        found = get(client, mid, "/find", **params)
        assert found == {"number": at + 2, "count": len(same), "offset": same[at + 1]}
        assert get(client, mid, "/find", back=True, **params)["offset"] == same[at - 1]
    for bad in ({}, {"like": "200"}):
        r = client.get(f"{API}/measurements/{mid}/frames/find", params=bad)
        assert r.status_code == 422


def test_only_changed_frames(client, blf, request):
    mid = blf["id"]
    rows, last, changed, values = every(client, mid), {}, [], []

    def without_checks(r):
        data = bytearray.fromhex(r["data"])
        if r["name"] == "SteeringAngle":  # a CRC, and four bits of a counter
            data[0], data[1] = 0, data[1] & 0xF0
        if r["name"] == "BatteryStatus":
            data[:3] = bytes(3)
        return data

    # "BatteryCounter" could also count something else, so it needs the setting of Bus health.
    url, empty = (
        f"{API}/check-names",
        {x: [] for x in ("counters", "checksums", "algorithms", "uses")},
    )
    assert client.put(url, json={**empty, "counters": ["BatteryC*er"]}).is_success
    request.addfinalizer(lambda: client.put(url, json=empty))

    for r in rows:
        if r["error"] or r["remote"]:
            changed.append(r)
            values.append(r)
            continue
        before = last.get(same_kind(r))
        if not before or before["data"] != r["data"]:
            changed.append(r)
        if not before or without_checks(before) != without_checks(r):
            values.append(r)
        last[same_kind(r)] = r
    assert 0 < len(values) < len(changed) < len(rows)

    by_frame = {r["frame"]: r for r in rows}
    for kind, expected in (("data", changed), ("values", values)):
        found = every(client, mid, changed=kind)
        assert [r["frame"] for r in found] == [r["frame"] for r in expected]
        for r, above in zip(found[1:], found, strict=False):
            assert r["gap_ns"] == r["t_ns"] - above["t_ns"]
            assert r["cycle_ns"] == by_frame[r["frame"]]["cycle_ns"]
        # Together with everything else
        some = every(client, mid, changed=kind, search="0x200", sort="data")
        wanted = sorted((r for r in expected if r["can_id"] == 0x200), key=SORTED_BY["data"])
        assert [r["frame"] for r in some] == [r["frame"] for r in wanted]
        at = get(client, mid, "/seek", t_ns=5_000_000_000, changed=kind)["offset"]
        assert found[at - 1]["t_ns"] < 5_000_000_000 <= found[at]["t_ns"]
        next_one = get(client, mid, "/find", like="1-200", after=found[at]["frame"], changed=kind)
        after = [i for i, r in enumerate(found) if r["can_id"] == 0x200 and i > at]
        assert next_one["offset"] == after[0]


def test_very_long_recordings_are_not_compared(client, blf, monkeypatch):
    monkeypatch.setattr(trace_order, "MOST_FRAMES", 100)
    r = client.get(f"{API}/measurements/{blf['id']}/frames", params={"changed": "data"})
    assert r.status_code == 409


def test_a_row_has_what_the_dbc_says_about_its_message(client, blf):
    engine = get(client, blf["id"], "", search="EngineStatus", limit=1)[0]
    assert engine["sender"] == "ECM" and engine["comment"].startswith("Speed, load")
    unknown = get(client, blf["id"], "", search="0x3A1", limit=1)[0]
    assert (unknown["name"], unknown["sender"], unknown["comment"]) == (None, None, None)
    # Byte, lowest bit and number of bits, from the least significant part upwards.
    signals = get(client, blf["id"], f"/{engine['frame']}/signals")
    places = {x["name"]: x["place"] for x in signals}
    assert places["EngineSpeed"] == [[0, 0, 8], [1, 0, 8]]
    assert places["EngineTorque"] == [[3, 0, 8], [4, 0, 4]]
    motion = get(client, blf["id"], "", search="VehicleMotion", limit=1)[0]
    signals = get(client, blf["id"], f"/{motion['frame']}/signals")
    places = {x["name"]: x["place"] for x in signals}
    assert places["VehicleSpeed"] == [[1, 0, 8], [0, 0, 8]]  # Motorola
    assert places["Gear"] == [[4, 3, 4]]


def test_fixed_position_has_a_row_for_every_multiplexer_value(client, blf):
    mid, at = blf["id"], 5_000_000_000
    rows = [r for r in every(client, mid, search="0x300") if not r["error"] and not r["remote"]]
    assert {r["multiplexer"] for r in rows} == {"Page 0", "Page 1"}
    latest = [r for r in get(client, mid, "/latest", t_ns=at) if r["can_id"] == 0x300]
    assert [r["multiplexer"] for r in latest] == ["Page 0", "Page 1"]
    for r in latest:
        same = [x for x in rows if x["multiplexer"] == r["multiplexer"]]
        before, last = [x for x in same if x["t_ns"] <= at][-2:]
        assert (r["frame"], r["previous"]) == (last["frame"], before["data"])
        assert r["cycle_ns"] == last["t_ns"] - before["t_ns"]
        # The next frame of this row has the same value.
        params = {"like": "1-300", "page": r["page"], "after": r["frame"], "search": "0x300"}
        found = get(client, mid, "/find", **params)
        assert found["count"] == len(same)
        assert rows[found["offset"]] == next(x for x in same if x["frame"] > r["frame"])


def test_finding_bytes_between_rows_with_other_bytes(client, blf):
    mid = blf["id"]
    both = [r for r in every(client, mid, data="7D7D") if "FF FF" in r["data"]]
    found = get(client, mid, "/find", bytes="FFFF", data="7D7D")
    assert found["count"] == len(both) > 0
    assert get(client, mid, "/find", bytes="123456789ABCDE") is None
    for bad in ("7", "7D 7D", "GG", ":7D", "1:", "(..)", "7D" * 65):
        for name, path in (("bytes", "/find"), ("data", "")):
            r = client.get(f"{API}/measurements/{mid}/frames{path}", params={name: bad})
            assert r.status_code == 422, bad


def test_latest_frames_with_bytes_are_compared_with_the_frame_before(client, blf):
    mid = blf["id"]
    rows = every(client, mid)
    latest = get(client, mid, "/latest", data="7D7D")
    assert latest
    for r in latest:
        same = [
            x
            for x in rows[: r["frame"]]
            if all(x[k] == r[k] for k in ("channel", "can_id", "extended", "rx", "error"))
        ]
        assert r["previous"] == same[-1]["data"]
        assert r["cycle_ns"] == r["t_ns"] - same[-1]["t_ns"]


def test_latest_frame_of_every_identifier(client, blf):
    mid, at = blf["id"], 5_000_000_000
    rows = get(client, mid, "/latest", t_ns=at)
    keys = [(r["channel"], r["can_id"], r["multiplexer"] or "") for r in rows]
    assert keys == sorted(keys) and len(set(keys)) == len(keys)

    # The same as the last two rows of the filtered trace before this time.
    for row in rows:
        if row["multiplexer"]:
            continue
        only = {"search": hex(row["can_id"]), "channel": row["channel"]}
        offset = get(client, mid, "/seek", t_ns=at + 1, **only)["offset"]
        before, last = get(client, mid, offset=offset - 2, limit=2, **only)
        assert row["frame"] == last["frame"] and row["t_ns"] <= at
        assert row["previous"] == before["data"]
        assert row["cycle_ns"] == last["t_ns"] - before["t_ns"]
    motion = next(r for r in rows if r["can_id"] == 0x200)
    assert motion["name"] == "VehicleMotion"

    first = get(client, mid, limit=1)[0]
    (alone,) = get(client, mid, "/latest", t_ns=first["t_ns"])
    assert alone["frame"] == first["frame"]
    assert alone["previous"] is None and alone["cycle_ns"] is None
    assert get(client, mid, "/latest", t_ns=first["t_ns"] - 1) == []
    assert get(client, mid, "/latest", search="nothing") == []
    assert [r["can_id"] for r in get(client, mid, "/latest", search="0x200")] == [0x200]
    # Without a time: as at the end of the recording.
    assert max(r["frame"] for r in get(client, mid, "/latest")) == blf["frame_count"] - 1


def test_expanded_frame(client, blf):
    values = {x["name"]: x for x in get(client, blf["id"], "/0/signals")}
    assert values["EngineState"]["text"] == "Off"
    assert values["CoolantTemp"]["unit"] == "degC" and values["CoolantTemp"]["value"] == 25


def test_expanding_an_unusual_frame_never_fails(samples):
    from app.decoders.dbc import MessageMatcher, parse_dbc
    from app.query.frames import decode_row

    class Decoder:
        def find(self, _channel, can_id, extended):
            return MessageMatcher(
                "a", parse_dbc((samples / "sample.dbc").read_bytes()), False
            ).find(can_id, extended)

    row = {"channel": 1, "can_id": 0x300, "extended": False, "error": False, "remote": False}
    names = [
        [x["name"] for x in decode_row({**row, "data": d}, Decoder())]
        for d in (b"\x09" * 8, b"\x00\x50", b"")
    ]
    assert names == [["Page"], ["Page", "OilTemp"], []]


def test_detach_and_conflict(client, samples):
    m = upload_ready(client, samples / "sample.asc")
    dbc = (samples / "sample.dbc").read_bytes()
    url = f"{API}/measurements/{m['id']}/databases"
    for a in client.get(url).json():  # attached by itself, see test_auto_dbc.py
        client.delete(f"{url}/{a['id']}")
    ids = [
        client.post(f"{API}/databases", files={"file": ("x.dbc", c)}).json()["id"]
        for c in (dbc, dbc + b"\n\n")
    ]
    first = client.post(url, json={"database_id": ids[0], "can_channel": 1}).json()
    assert first["matched_messages"] == 5 and not first["warnings"]
    assert client.post(url, json={"database_id": ids[0], "can_channel": 1}).status_code == 409
    second = client.post(url, json={"database_id": ids[1], "can_channel": 1}).json()
    assert second["matched_messages"] == 0 and "attached earlier" in second["warnings"][0]
    assert client.delete(f"{API}/databases/{ids[0]}").status_code == 409
    assert client.delete(f"{url}/{first['id']}").status_code == 204
    assert client.get(f"{API}/measurements/{m['id']}/channels").json() == []


def test_upload_rejects_bad_input(client, samples):
    start = f"{API}/measurements/uploads"
    assert client.post(start, json={"filename": "a.exe", "size_bytes": 5}).status_code == 400
    assert client.post(start, json={"filename": "a.blf", "size_bytes": 10**11}).status_code == 413
    r = client.post(start, json={"filename": "../../etc/x.blf", "size_bytes": 150_000})
    mid = r.json()["id"]
    assert client.get(f"{API}/measurements/{mid}").json()["filename"] == "x.blf"
    chunk = f"{start}/{mid}/chunks"
    assert client.put(f"{chunk}/0", content=b"x" * 100_001).status_code == 400
    assert client.put(f"{chunk}/0", content=b"x" * 99).status_code == 400
    assert client.put(f"{chunk}/2", content=b"x").status_code == 400
    assert client.post(f"{start}/{mid}/complete").status_code == 409
    assert client.put(f"{chunk}/1", content=b"x" * 50_000).status_code == 204
    received = client.get(f"{start}/{mid}").json()["received"]  # resume information
    assert received == [{"index": 1, "sha256": hashlib.sha256(b"x" * 50_000).hexdigest()}]


def test_damaged_file_fails_with_a_message_and_can_be_retried(client):
    mid, r = upload(client, None, "bad.blf", b"LOGG" + b"\0" * 500)
    assert r.status_code == 202
    m = wait_for(
        lambda: (x := client.get(f"{API}/measurements/{mid}").json())["status"] == "FAILED" and x
    )
    assert m["error"]
    assert client.post(f"{API}/measurements/{mid}/retry").status_code == 202


def test_the_original_file_can_be_downloaded(client, samples):
    data = (samples / "sample.mf4").read_bytes()
    mid, _ = upload(client, samples / "sample.mf4", name='Prüfstand 1; "a".mf4', content=data)
    url = f"{API}/measurements/{mid}/original"
    r = client.get(url)
    assert r.status_code == 200 and r.content == data
    kind, _, name = r.headers["content-disposition"].partition("; filename*=utf-8''")
    assert (kind, unquote(name)) == ("attachment", 'Prüfstand 1; "a".mf4')
    assert r.headers["content-type"] == "application/octet-stream"

    # A browser goes on where the connection was lost.
    r = client.get(url, headers={"Range": f"bytes={len(data) - 10}-"})
    assert r.status_code == 206 and r.content == data[-10:]

    wait_for(lambda: client.get(f"{API}/measurements/{mid}").json()["status"] == "READY")
    client.delete(f"{API}/measurements/{mid}")
    assert client.get(url).status_code == 404


def test_a_file_that_cannot_be_read_can_be_downloaded(client):
    mid, _ = upload(client, None, name="broken.blf", content=b"LOGG" + bytes(500))
    m = f"{API}/measurements/{mid}"
    wait_for(lambda: client.get(m).json()["status"] == "FAILED")
    assert client.get(f"{m}/original").content == b"LOGG" + bytes(500)


def test_half_an_upload_cannot_be_downloaded(client):
    body = {"filename": "half.blf", "size_bytes": 1000}
    mid = client.post(f"{API}/measurements/uploads", json=body).json()["id"]
    r = client.get(f"{API}/measurements/{mid}/original")
    assert r.status_code == 409 and "not arrived" in r.json()["detail"]
    client.delete(f"{API}/measurements/{mid}")


def test_delete_removes_files(client, samples):
    m = upload_ready(client, samples / "sample.blf")
    path = get_storage().original_path(m["id"], "blf")
    assert path.exists()
    assert client.delete(f"{API}/measurements/{m['id']}").status_code == 202
    assert client.get(f"{API}/measurements/{m['id']}").status_code == 404
    assert path.exists()  # it can still be restored
    body = {"ids": [m["id"]], "action": "remove"}
    assert client.post(f"{API}/measurements/bulk", json=body).json()["done"] == [m["id"]]
    wait_for(lambda: not path.exists() and not get_storage().frames_path(m["id"]).exists())


def test_cleanup_removes_expired_files_but_not_kept_ones(client, samples):
    old, kept = (upload_ready(client, samples / "sample.asc")["id"] for _ in range(2))
    client.patch(f"{API}/measurements/{kept}", json={"keep": True})
    with session_scope() as s:
        for mid in (old, kept):
            s.get(Measurement, mid).last_opened_at = utcnow() - timedelta(days=15)
    assert cleanup()["expired"] == 1
    assert client.get(f"{API}/measurements/{old}").status_code == 404
    assert client.get(f"{API}/measurements/{kept}").json()["expires_at"] is None
    # Other tests count what was not opened for long.
    assert client.delete(f"{API}/measurements/{kept}").status_code == 202


def test_lost_jobs_run_again_but_only_once(client, samples, monkeypatch):
    monkeypatch.setattr(jobs, "dispatch", lambda job: None)  # the broker is down
    mid, r = upload(client, samples / "sample.asc")
    assert r.status_code == 202
    monkeypatch.undo()
    with session_scope() as s:
        job = s.query(Job).filter_by(measurement_id=mid).one()
        job.created_at = utcnow() - timedelta(minutes=2)
        job_id = job.id
    assert jobs.reconcile() == 1
    wait_for(lambda: client.get(f"{API}/measurements/{mid}").json()["status"] == "READY")
    with session_scope() as s:
        assert jobs.claim(s, job_id) is None
        assert s.get(Job, job_id).state == JobState.DONE


def test_job_of_a_vanished_worker_is_recovered(client, samples):
    m = upload_ready(client, samples / "sample.asc")
    with session_scope() as s:
        job = s.query(Job).filter_by(measurement_id=m["id"], kind="ingest").one()
        job.state, job.heartbeat_at = JobState.RUNNING, utcnow() - timedelta(minutes=10)
        job.created_at = utcnow() - timedelta(minutes=11)
        s.get(Measurement, m["id"]).status = "INDEXING"
    assert jobs.reconcile() == 1
    wait_for(lambda: client.get(f"{API}/measurements/{m['id']}").json()["status"] == "READY")
