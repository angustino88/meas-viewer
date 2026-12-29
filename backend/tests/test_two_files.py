"""A bus log and a measurement file from inside a control unit in one window: the assistant reads
both. No file is changed for it."""

import re
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
import test_assistant as assistant
from conftest import API, upload_ready
from test_assistant import action, report

from app.core.db import session_scope
from app.domain.models import Measurement, Signal
from app.processing import agreement
from app.processing.formula import Series
from app.services import agent_tools

S = 10**9
APART = -3_250_000_000  # the control unit was recorded before the log, see samples_ecu.py


@pytest.fixture(scope="module")
def city(client):
    folder = Path(__file__).parents[2] / "docs" / "example"
    log = upload_ready(client, folder / "city.blf")
    ecu = upload_ready(client, folder / "city.mf4")
    files = f"{API}/measurements/{log['id']}/databases"
    if not client.get(files).json():
        content = (folder / "vehicle.dbc").read_bytes()
        dbc = client.post(f"{API}/databases", files={"file": ("vehicle.dbc", content)}).json()
        client.post(files, json={"database_id": dbc["id"], "can_channel": 1})
    yield SimpleNamespace(log=log, ecu=ecu)
    for m in (log, ecu):
        client.delete(f"{API}/measurements/{m['id']}")


def beside(m, offset=APART, letter="B"):
    return [{"id": m["id"], "letter": letter, "offset_ns": offset}]


def asked(client, m, endpoint, *actions, **more):
    endpoint.says(*actions, action("finish"), report())
    return assistant.run(client, m["id"], assistant.ask(client, m["id"], **more))


def test_the_assistant_reads_both_files(client, city, endpoint):
    seen = len(endpoint.asked)
    a = asked(
        client,
        city.log,
        endpoint,
        action("find_signals", text="aeb fcw status state"),
        action("compare_files"),
        action("compare_files", signals=["FCW_Status", "Fcw_State_en"]),
        action("compare_files", signals=["FCW_Status", "AEB_Status"]),
        action("statistics", signals=["Aeb_DecelRequest_f32"]),
        action("find_events", conditions=[
            {"signal": "Aeb_DecelRequest_f32", "operator": "<", "value": "-8.9"}]),
        beside=beside(city.ecu),
    )  # fmt: skip
    assert a["beside"] == [{"letter": "B", "filename": "city.mf4"}]
    found, every, states, one_file, low, event = a["steps"]
    rules, question = (x["content"] for x in endpoint.asked[seen]["messages"][:2])
    assert "compare_files" in rules and "Also in the window, [B]: a measurement file" in question
    assert "begins 3.25 s before the start of A" in question and "city" not in question
    assert re.search(r"S\d+\|Fcw_State_en\|.* \[B\]", found["text"])
    assert re.search(r"S\d+\|FCW_Status\|(?!.*\[B\])", found["text"])

    lines = every["text"].splitlines()
    assert every["title"] == "Compare the files"
    assert "never clearly different" in next(x for x in lines if "VehicleSpeed" in x)
    brakes = next(x for x in lines if "AEB_DecelRequest" in x)
    # The software asks for -9 m/s2, and the bus says -8.5.
    assert "Aeb_DecelRequest_f32 [m/s2] [B]" in brakes and "difference 0.5 m/s2" in brakes
    assert every["ranges"][0]["start_ns"] == pytest.approx(59.9 * S, abs=S / 10)
    assert states["text"].startswith("S") and "FCW_Status" in states["text"]
    assert "each of another file" in one_file["text"]

    # In the time of the log, not in that of its own file
    at = float(re.search(r"min -9 at ([\d.]+) s", low["text"])[1])
    assert at == pytest.approx(59.9, abs=0.1)
    assert event["ranges"][0]["start_ns"] == pytest.approx(at * S, abs=S / 100)
    assert event["search"] is None  # the window can only search in the open recording

    with session_scope() as s:  # the samples of the other file were only copied
        files = [x.file for x in s.query(Signal).join(Signal.group).filter_by(
            measurement_id=city.ecu["id"]) if x.file]  # fmt: skip
        assert files and not any(x.startswith("/") for x in files)


def test_what_it_proposes(client, city, endpoint):
    of_b = {"signal": "Aeb_DecelRequest_f32", "operator": "<", "value": "-8.9"}
    endpoint.says(
        action("find_signals", text="aeb decel request"),
        action("finish"),
        report(offers=[
            {"kind": "signals", "title": "Look", "signals": ["Aeb_DecelRequest_f32"]},
            {"kind": "events", "title": "Search", "conditions": [of_b]},
        ]),
    )  # fmt: skip
    a = assistant.ask(client, city.log["id"], beside=beside(city.ecu))
    a = assistant.run(client, city.log["id"], a)
    assert [x["kind"] for x in a["result"]["offers"]] == ["signals"]


def test_formulas_with_both(client, city, endpoint):
    names = "vehiclespeed"
    found, both = asked(
        client, city.log, endpoint, action("find_signals", text=names),
        action("statistics", signals=["S1 - S2"]), beside=beside(city.ecu),
        signals=[],
    )["steps"]  # fmt: skip
    assert "[B]" in found["text"] and "mean" in both["text"], both["text"]


def test_alone_there_is_nothing_to_compare(client, city, endpoint):
    seen = len(endpoint.asked)
    a = asked(client, city.ecu, endpoint, action("compare_files"), action("bus_findings"))
    rules, question = (x["content"] for x in endpoint.asked[seen]["messages"][:2])
    assert "compare_files" not in rules and "Also in the window" not in question
    assert a["beside"] == [] and a["steps"][0]["text"] == "Only one file is open in the window."


def test_the_bus_log_beside_the_other_file(client, city, endpoint):
    a = asked(client, city.ecu, endpoint, action("bus_findings"), action("compare_files"),
              beside=beside(city.log, -APART))  # fmt: skip
    assert "B has some" in a["steps"][0]["text"]
    assert "largest difference -0.5 m/s2" in a["steps"][1]["text"]
    assert "at 63.1" in a["steps"][1]["text"]


def test_look_only_in_counts_for_all_files(client, city, endpoint):
    (step,) = asked(client, city.log, endpoint, action("compare_files"), where="Assist*",
                    beside=beside(city.ecu))["steps"]  # fmt: skip
    assert "No signal of another file" in step["text"] and "VehicleSpeed" not in step["text"]


def test_a_file_that_is_gone_or_elsewhere_is_left_out(client, city, endpoint):
    a = assistant.ask(client, city.log["id"], beside=beside(city.ecu))
    with session_scope() as s:
        m = s.get_one(Measurement, city.ecu["id"])
        place, m.workspace_id = m.workspace_id, None
    try:
        now = client.get(assistant.url(city.log["id"], a["id"])).json()
        assert now["beside"] == [{"letter": "B", "filename": None}]
        other = assistant.ask(client, city.log["id"], beside=beside(city.ecu))
        assert other["beside"] == []
    finally:
        with session_scope() as s:
            s.get_one(Measurement, city.ecu["id"]).workspace_id = place
    for x in (a, other):
        client.delete(assistant.url(city.log["id"], x["id"]))


def speed(t):
    """Not the same shape at two places"""
    return 40 + 20 * np.sin(t / 2) + 15 * np.sin(t * t / 30)


def agree(a, b, state=False):
    a, b = (Series((np.asarray(t) * S).astype(np.int64), v) for t, v in (a, b))
    return agreement.compare(a, b, state)


def test_when_two_signals_agree():
    t = np.arange(0, 60, 0.01)
    x = agree((t, speed(t)), (t, speed(t + 0.2)))
    assert x.delay_ns == pytest.approx(0.2 * S, abs=0.02 * S) and x.differ == []
    faulty = np.where((t > 20) & (t < 21), 0, speed(t))
    x = agree((t, faulty), (t, speed(t)))
    assert x.delay_ns == 0 and len(x.differ) == 1
    assert x.differ[0][0] == pytest.approx(20 * S, abs=S / 20) and 20 * S < x.at_ns < 21 * S
    on = (t % 20 > 10).astype(float)
    slow = np.arange(0, 60, 0.1)
    x = agree((slow, (slow % 20 > 10).astype(float)), (t, on), True)
    assert x.differ == [] and x.differ_ns == 0
    x = agree((t, np.ones(len(t))), (t, np.zeros(len(t))), True)
    assert x.differ == [(0, 59_990_000_000)] and x.delay_ns == 0
    assert agree((t, on), (t + 100, on)) is None


@pytest.mark.parametrize(
    "name",
    ["AEB_DecelRequest", "Aeb_DecelRequest_f32", "Aeb.c:Aeb_DecelRequest_f32",
     "Task/AebDecelRequest"],
)  # fmt: skip
def test_names_of_one_thing(name):
    assert agent_tools._plain_name(name) == "aebdecelrequest"
