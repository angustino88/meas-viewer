"""Frames of the trace as a file."""

import csv
import io

import pytest
from conftest import API, upload_ready

from app.parsers.can_log import CanLogReader
from app.query import frames_export


def export(client, mid, status=200, params=None, **body):
    url = f"{API}/measurements/{mid}/frames/export"
    r = client.post(url, params=params or {}, json={"format": "csv", **body})
    assert r.status_code == status, r.text
    return r


def table(client, mid, params=None, **body):
    return list(csv.DictReader(io.StringIO(export(client, mid, params=params, **body).text)))


def listed(client, mid, **params):
    return client.get(f"{API}/measurements/{mid}/frames", params=params).json()


def read(path):
    reader = CanLogReader(path, path.suffix[1:])
    try:
        return [r for t in reader.batches(1000) for r in t.to_pylist()], reader.info
    finally:
        reader.close()


@pytest.mark.parametrize(
    "params",
    [{}, {"search": "vehiclemo"}, {"sort": "data", "descending": True}, {"data": "0000"}],
)
def test_selected_rows(client, blf, params):
    rows = listed(client, blf["id"], offset=10, limit=8, **params)
    wanted = sorted(rows[:3] + rows[6:], key=lambda r: r["frame"])
    found = table(client, blf["id"], params, rows=[(10, 12), (16, 17)])
    assert [(x["Time [s]"], x["Data"], x["Message"]) for x in found] == [
        (f"{r['t_ns'] // 10**9}.{r['t_ns'] % 10**9:09d}", r["data"], r["name"] or "")
        for r in wanted
    ]


def test_all_frames_of_the_filter_and_a_time(client, blf):
    mid = blf["id"]
    assert len(table(client, mid)) == blf["frame_count"]
    found = table(client, mid, {"channel": 2}, start_ns=10**9, end_ns=2 * 10**9)
    assert found and {x["Channel"] for x in found} == {"CAN 2"}
    assert all(1 <= float(x["Time [s]"]) <= 2 for x in found)
    assert {x["ID"] for x in table(client, mid, {"search": "0x200"})} == {"0x200"}
    assert any(len(x["ID"]) == 10 for x in found)  # J1939


@pytest.mark.parametrize("fmt", ["blf", "asc"])
def test_a_log_that_can_be_read_again(client, blf, tmp_path, fmt):
    rows = listed(client, blf["id"], offset=100, limit=50)
    r = export(client, blf["id"], format=fmt, rows=[(100, 149)])
    assert f"_frames.{fmt}" in r.headers["content-disposition"]
    path = tmp_path / f"x.{fmt}"
    path.write_bytes(r.content)
    found, info = read(path)
    exact = 1 if fmt == "blf" else 1000

    def key(r, data):
        t = (r["t_ns"] + exact // 2) // exact
        return t, r["channel"], r["can_id"], r["extended"], r["rx"], r["error"], data

    assert [key(r, r["data"]) for r in found] == [key(r, bytes.fromhex(r["data"])) for r in rows]
    assert info.start_time_ns // 10**6 == int(blf["start_time_ns"]) // 10**6


def test_other_buses(client, samples):
    mid = upload_ready(client, samples / "sample_network.blf")["id"]
    found = table(client, mid)
    assert {"LIN 1", "FlexRay 1", "Ethernet 1", "Ethernet PDU 1"} <= {x["Channel"] for x in found}
    assert "No response" in {x["Type"] for x in found}
    assert "CAN frame" in export(client, mid, 409, format="blf").json()["detail"]


def test_limits(client, blf, monkeypatch):
    mid = blf["id"]
    export(client, mid, 422, rows=[(5, 4)])
    export(client, mid, 422, rows=[])
    export(client, mid, 422, rows=[(-1, 4)])
    export(client, mid, 409, rows=[(10**7, 10**7 + 1)])
    monkeypatch.setattr(frames_export, "MOST_FRAMES", 100)
    export(client, mid, 413)
    export(client, mid, 413, rows=[(0, 100)])
    assert len(table(client, mid, rows=[(0, 99)])) == 100
