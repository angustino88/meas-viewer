import numpy as np
from test_bus import MS, S, by_id, every, log

from app.decoders.dbc import MessageMatcher, parse_dbc
from app.processing.bus import analyze
from app.query import expected

DBC = """VERSION ""

BU_: ECM TCM

BO_ 1 Fast: 8 ECM
 SG_ A : 0|8@1+ (1,0) [0|0] "" TCM

BO_ 2 Event: 4 ECM
 SG_ B : 0|8@1+ (1,0) [0|0] "" TCM

BO_ 3 Gone: 27 TCM
 SG_ C : 0|8@1+ (1,0) [0|0] "" ECM

BO_ 4 Plain: 8 TCM
 SG_ D : 0|8@1+ (1,0) [0|0] "" ECM

BA_DEF_ BO_ "GenMsgCycleTime" INT 0 65535;
BA_DEF_ BO_ "GenMsgCycleTimeFast" INT 0 65535;
BA_DEF_ BO_ "GenMsgSendType" ENUM "Cyclic","IfActive","NoMsgSendType";
BA_DEF_DEF_ "GenMsgCycleTime" 0;
BA_DEF_DEF_ "GenMsgCycleTimeFast" 0;
BA_DEF_DEF_ "GenMsgSendType" "Cyclic";
BA_ "GenMsgCycleTime" BO_ 1 100;
BA_ "GenMsgCycleTimeFast" BO_ 1 20;
BA_ "GenMsgCycleTime" BO_ 2 50;
BA_ "GenMsgSendType" BO_ 2 1;
BA_ "GenMsgCycleTime" BO_ 3 500;
"""


def matcher(text=DBC, use_j1939=False):
    return MessageMatcher("a", parse_dbc(text.encode()), use_j1939)


def test_what_a_dbc_says_about_a_message():
    m = matcher()
    assert [expected.of(m.find(i, False)) for i in (1, 2, 4)] == [
        {"length": 8, "cycle_ns": 100 * MS, "fast_ns": 20 * MS, "fixed": True},
        {"length": 4, "cycle_ns": 50 * MS, "fast_ns": None, "fixed": False},  # it can pause
        {"length": 8, "cycle_ns": None, "fast_ns": None, "fixed": False},
    ]


def test_messages_that_were_never_sent():
    m = matcher()
    found = expected.never_sent([m], [(1, False), (4, True)])  # another kind of identifier
    assert [(x["name"], x["cycle_ns"]) for x in found] == [
        ("Event", 50 * MS),
        ("Gone", 500 * MS),
        ("Plain", None),
    ]
    assert expected.never_sent([m], [(i, False) for i in (1, 2, 3, 4)]) == []
    assert expected.never_sent([], [(1, False)]) is None
    # Another DBC on the same channel has the same message: it is there once, or not at all.
    assert expected.never_sent([m, matcher()], [(1, False)]) == expected.never_sent(
        [m], [(1, False)]
    )


def test_j1939_messages_have_several_identifiers_and_can_be_long(samples):
    text = (samples / "sample_j1939.dbc").read_text()
    m = matcher(text)
    assert expected.of(m.find(0x0CF00403, True))["length"] == 8
    assert expected.never_sent([m], [(0x0CF00403, True)]) == []
    assert [x["name"] for x in expected.never_sent([m], [])] == ["EEC1"]
    long = matcher(text.replace("EEC1: 8", "EEC1: 20"))
    assert expected.of(long.find(0x0CF00403, True))["length"] is None
    assert expected.never_sent([long], []) == []


def test_lengths_of_the_frames(tmp_path):
    t = every(10 * MS, 2 * S)
    path = log(tmp_path / "f", (1, 1, t[:150]), (1, 1, t[150:], {"dlc": 6}), (1, 2, t + 1))
    m = by_id(analyze(path))
    assert m[1]["lengths"] == [
        {"bytes": 6, "count": 50, "first_ns": 1500 * MS},
        {"bytes": 8, "count": 150, "first_ns": 0},
    ]
    assert m[2]["lengths"] == [{"bytes": 8, "count": len(np.unique(t)), "first_ns": 1}]
