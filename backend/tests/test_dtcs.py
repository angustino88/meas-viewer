"""What a recording says about each DTC, and what it does not say."""

import random

import pytest

from app.decoders import isotp, uds
from app.processing import dtcs
from app.processing.diagnostics import Exchange

TESTER, ECU, OTHER = (1, 0x7E0, False), (1, 0x7E8, False), (1, 0x77C, False)


def talk(*messages, ecu=ECU, lost=0):
    """Requests with their responses, one each second. `lost`: missing bytes of the last one."""
    result = []
    for i, (request, response) in enumerate(messages):
        both = [m if m is None else bytes.fromhex(m) for m in (request, response)]
        asked, answered = (
            m and isotp.Message(i * 10 + n, i * 10 + n, m, len(m), 1, None)
            for n, m in enumerate(both)
        )
        result.append(Exchange(asked, asked and TESTER, answered, answered and ecu))
    if lost:
        last = result[-1].response
        last.data, last.problem = last.data[:-lost], isotp.SEQUENCE
    return result


def history(exchanges, text="P0301-00", memory=None):
    found, _ = dtcs.overview(exchanges)
    (dtc,) = [d for d in found if (d.text, d.memory) == (text, memory)]
    return dtc, [(e.kind, e.status if e.kind != "group" else e.group) for e in dtc.history]


ALL, CLEAR = "1902FF", ("14FFFFFF", "54")
SEEN, NONE = (ALL, "5902FF0301002F"), (ALL, "5902FF")


def test_only_what_is_new_is_in_the_history():
    dtc, all_of = history(talk(SEEN, SEEN, (ALL, "5902FF03010028"), SEEN, SEEN))
    assert all_of == [("read", 0x2F), ("read", 0x28), ("read", 0x2F)]
    assert (dtc.changes, dtc.first_status, dtc.clears, dtc.fault) == (2, 0x2F, 0, True)


def test_cleared_and_back():
    dtc, all_of = history(talk(SEEN, CLEAR, NONE, NONE))
    assert all_of == [("read", 0x2F), ("cleared", None), ("missing", 0xFF)]
    assert (dtc.changes, dtc.cleared_ns, dtc.back_ns) == (1, 11, None)
    # The bits that a test did not run are no fault.
    dtc, _ = history(talk(SEEN, CLEAR, (ALL, "5902FF03010050")))
    assert dtc.back_ns is None
    dtc, _ = history(talk(SEEN, CLEAR, NONE, (ALL, "5902FF03010004"), SEEN))
    assert dtc.back_ns == 31
    # Cleared once more: it is not back since then.
    dtc, _ = history(talk(SEEN, CLEAR, SEEN, CLEAR, NONE))
    assert (dtc.clears, dtc.cleared_ns, dtc.back_ns) == (2, 31, None)


def test_a_list_for_other_bits_says_nothing():
    confirmed, failing = (ALL, "5902FF03010028"), ("190201", "5902FF")
    dtc, all_of = history(talk(confirmed, failing, failing))
    assert all_of == [("read", 0x28)] and dtc.unasked == 2 and dtc.changes == 0
    # Read once more, so there is nothing open any longer.
    assert history(talk(confirmed, failing, confirmed))[0].unasked == 0
    # First one bit is gone, then all of them.
    dtc, all_of = history(talk(SEEN, failing, failing, NONE, NONE))
    assert all_of == [("read", 0x2F), ("missing", 0x01), ("missing", 0xFF)] and dtc.changes == 2


@pytest.mark.parametrize(
    "messages",
    [
        [("190201", "5902FE")],  # the ECU does not support this bit
        [("190A", "590AFF")],
        [("190B", "590BFF")],
        [("1915", "5915FF")],
        [("19080208", "5908FF")],  # it can have another severity
        [("1913FF", "5913FF")],  # it can be no emission DTC
        [("1917FF18", "591718FF")],  # another memory
        [(ALL, "7F1922")],
        [(ALL, None)],
        [(None, "5902FF")],  # what was asked is not known
        [("14FFFFFF", "7F1422")],
        [("14FFFFFF", None)],
        [("14010000", "54")],  # another DTC
        [("14FFFFFF18", "54")],  # another memory
    ],
)
def test_what_does_not_change_a_dtc(messages):
    dtc, all_of = history(talk(SEEN, *messages))
    assert all_of == [("read", 0x2F)] and not dtc.clears


def test_a_damaged_answer_only_counts_for_the_dtcs_in_it():
    both = (ALL, "5902FF" + "0301002F" + "0100002F")
    lists = talk(both, (ALL, "5902FF" + "03010028" + "0100002F"), lost=2)
    assert history(lists)[1] == [("read", 0x2F), ("read", 0x28)]
    assert history(lists, "P0100-00")[1] == [("read", 0x2F)]


def test_what_is_cleared():
    both = (ALL, "5902FF" + "0301002F" + "0100002F")
    one = talk(both, ("14030100", "54"))
    assert history(one)[1][-1] == ("cleared", None)
    assert history(one, "P0100-00")[1] == [("read", 0x2F)]
    # Nobody knows which DTCs belong to a group.
    for group, name in (("FFFF33", "emissions"), ("100000", "0x100000"), ("FFFF01", "0xFFFF01")):
        dtc, all_of = history(talk(SEEN, (f"14{group}", "54"), SEEN))
        assert all_of == [("read", 0x2F), ("group", name), ("read", 0x2F)]
        assert (dtc.clears, dtc.changes) == (0, 0)
    assert history(talk(SEEN, (None, "54")))[1][-1] == ("group", None)


def test_each_ecu_and_memory_has_its_own():
    user = ("1917FF18", "591718FF" + "03010008")
    lists = talk(SEEN, user, ("190FFF", "590FFF" + "0301000C"), CLEAR)
    assert history(lists)[1][-1][0] == "cleared"
    assert history(lists, memory="0x18")[1] == [("read", 0x08)]
    assert history(lists, memory="mirror")[1] == [("read", 0x0C)]
    assert history([*lists, *talk(("14FFFFFF18", "54"))][::-1], memory="0x18")
    found, _ = dtcs.overview([*talk(SEEN, CLEAR), *talk(SEEN, ecu=OTHER)])
    assert {d.key: d.clears for d in found} == {ECU: 1, OTHER: 0}


def test_snapshots_and_extended_data():
    snapshot = ("190403010001", "5904030100" + "2F" + "0101F40C1AF8")
    extended = ("190603010001", "5906030100" + "2F" + "01030A0C")
    empty = ("190603010002", "5906030100" + "2F")
    dtc, all_of = history(talk(snapshot, extended, empty, snapshot))
    assert all_of == [("read", 0x2F)] and dtc.records == [1, 3]


@pytest.mark.parametrize(
    ("message", "states", "memory"),
    [
        ("5902FF" + "03010028" + "01000050", {0x030100: 0x28, 0x010000: 0x50}, None),
        ("5908FF" + "4010" + "03010028", {0x030100: 0x28}, None),
        ("591A7F05" + "03010028", {0x030100: 0x28}, None),
        ("594233FF3F04" + "40" + "03010028", {0x030100: 0x28}, None),
        ("595533FF04" + "03010028", {0x030100: 0x28}, None),
        ("5905" + "01" + "03010028" + "01F40C1AF8", {0x030100: 0x28}, None),
        ("590501", {}, None),
        ("591810" + "03010028" + "0101F40C1AF8", {0x030100: 0x28}, "0x10"),
        ("5901FF010005", None, None),
        ("5914" + "03010005", None, None),
        ("62F190", None, None),
        ("59", None, None),
    ],
)
def test_dtcs_in_a_response(message, states, memory):
    found = uds.reported(bytes.fromhex(message))
    assert (found and found.states) == states
    if found:
        assert found.memory == memory


def test_the_result_has_an_end(monkeypatch):
    monkeypatch.setattr(dtcs, "MOST", 1)
    monkeypatch.setattr(dtcs, "ENTRIES", 5)
    monkeypatch.setattr(dtcs, "RECORDS", 2)
    many = [(ALL, f"5902FF030100{0x20 + i % 2:02X}01000028") for i in range(20)]
    records = [("190603010001", f"59060301002F01{i:02X}") for i in range(5)]
    found, more = dtcs.overview(talk(*many, *records))
    assert more and [d.text for d in found] == ["P0301-00"]
    (dtc,) = found
    assert len(dtc.history) == 5 and dtc.left_out == 16 and dtc.changes == 20
    assert dtc.history[0].at_ns == 1 and dtc.records == [23, 24]
    monkeypatch.setattr(dtcs, "TOGETHER", 3)
    dtc = dtcs.overview(talk(*many))[0][0]
    assert [e.at_ns for e in dtc.history] == [1, 181, 191] and dtc.left_out == 17


@pytest.mark.parametrize("seed", range(40))
def test_the_history_is_never_wrong(seed):
    """An ECU whose real status is known at every time, and a tester that asks for anything."""
    r = random.Random(seed)
    numbers = [0x030100, 0x010000, 0xC10000]
    supported = r.choice([0xFF, 0x2F, 0x09])
    real: dict[int, int] = {}
    messages, truth, clears = [], [], []
    for i in range(60):
        for number in numbers:
            if r.random() < 0.2:
                real[number] = r.randrange(256) & supported
        what = r.random()
        if what < 0.1:
            group = r.choice([0xFFFFFF, *numbers])
            meant = [n for n in numbers if group in (n, 0xFFFFFF)]
            real = {n: s for n, s in real.items() if n not in meant}
            messages.append((f"14{group:06X}", "54"))
            clears += [(i * 10 + 1, n) for n in meant]
        elif what < 0.25 and real:
            number, status = r.choice(list(real.items()))
            messages.append((f"1906{number:06X}01", f"5906{number:06X}{status:02X}"))
        else:
            mask = r.choice([0xFF, 0x01, 0x08, 0x50, r.randrange(256)])
            listed = "".join(f"{n:06X}{s:02X}" for n, s in real.items() if s & mask)
            messages.append((f"1902{mask:02X}", f"5902{supported:02X}{listed}"))
        truth.append(dict(real))
    for dtc in dtcs.overview(talk(*messages))[0]:
        for e in dtc.history:
            status = truth[e.row].get(dtc.number)
            if e.kind == "read":
                assert status == e.status
            elif e.kind == "missing":
                assert not (status or 0) & e.status
            else:
                assert e.kind == "cleared" and (e.at_ns, dtc.number) in clears
        first = dtc.history[0].at_ns
        assert dtc.clears == sum(n == dtc.number and at > first for at, n in clears)
        assert not dtc.back_ns or truth[dtc.back_ns // 10][dtc.number] & dtcs.FAULT
