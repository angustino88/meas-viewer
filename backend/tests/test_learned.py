"""What people confirm about signals helps the others in the workspace, and the AI."""

import can
import pytest
from conftest import API, signals_by_name, wait_for
from sqlalchemy import func, select
from test_ai import DBC, SPEED, TARGETS, YAW, vehicle
from test_auth import entra, sign_in  # noqa: F401
from test_workspaces import create, person, share

from app.core.db import session_scope
from app.domain.models import Learned, utcnow
from app.services import ai_signals, learned, usage
from app.services.learned import Entry
from app.services.matching import Row
from app.services.vehicle import suggest

pytestmark = pytest.mark.usefixtures("entra")
SPEED_IS = {"name": "KBI_angez", "group": "FZ_01", "source": "CAN 1"}


def add_drive(b, workspace, tmp_path, text=DBC, name="a"):
    """The recording of test_ai.py, as a file of its own"""
    path = tmp_path / f"{name}.blf"
    with can.Logger(path) as writer:
        for i in range(100):
            for can_id in (100, *(200 + n for n in TARGETS)):
                data = bytes([i % 200, 1, 2, 0, 90, 3, 0, 0])
                writer(can.Message(1000 + i / 50, can_id, False, data=data, channel=0))
    data, url = path.read_bytes(), f"{API}/measurements/uploads"
    body = {"filename": path.name, "size_bytes": len(data), "workspace_id": workspace}
    mid = b.post(url, json=body).json()["id"]
    assert b.put(f"{url}/{mid}/chunks/0", content=data).status_code == 204
    assert b.post(f"{url}/{mid}/complete").status_code == 202
    wait_for(lambda: b.get(f"{API}/measurements/{mid}").json()["status"] == "READY")
    where = {"workspace": workspace}
    r = b.post(f"{API}/databases", files={"file": (f"{name}.dbc", text.encode())}, params=where)
    body = {"database_id": r.json()["id"], "can_channel": 1}
    assert b.post(f"{API}/measurements/{mid}/databases", json=body).status_code in (201, 409)
    wait_for(lambda: len(signals_by_name(b, mid)) == 5 + 3 * len(TARGETS))
    return mid


@pytest.fixture
def team(tmp_path):
    """Ann owns a workspace. Ed can edit it, Vic can view it, and Eve knows nothing of it."""
    people = {name: person(name) for name in ("Ann", "Ed", "Vic", "Eve")}
    ann = people["Ann"][0]
    project = create(ann)
    share(ann, project, people["Ed"][1], True)
    share(ann, project, people["Vic"][1])
    mid = add_drive(ann, project, tmp_path)
    return *(b for b, _ in people.values()), project, mid


def objects(value, end, numbers=TARGETS):
    return {
        f"object.{n}.{value}": {
            "name": f"Z{n:02}_{end}", "group": f"Ziel_{n:02}", "source": "CAN 1",
        }
        for n in numbers
    }  # fmt: skip


def keep(b, mid, signals, offered=(), options=(), status=204):
    body = {"measurement_id": mid, "signals": signals, "offered": dict(offered)}
    r = b.put(f"{API}/vehicle-setup", json=body | {"options": dict(options)})
    assert r.status_code == status, r.text


def setup(b, mid):
    return b.get(f"{API}/measurements/{mid}/vehicle-setup?suggest=true").json()


def memory(b, workspace, status=200):
    r = b.get(f"{API}/learned", params={"workspace": workspace})
    assert r.status_code == status
    return {(x["meaning"], x["name"]): x for x in r.json()} if status == 200 else None


def test_what_one_person_keeps_is_suggested_to_the_others(team):
    ann, ed, vic, eve, project, mid = team
    ids = {name: x["id"] for (_, name), x in signals_by_name(ann, mid).items()}
    assert "speed" not in setup(ed, mid)["signals"], "no rule knows KBI_angez"
    yaw = {"name": "PsiPunkt", "group": "FZ_01", "source": "CAN 1", "adjust": {"factor": -1}}
    chosen = {"speed": SPEED_IS, "yaw_rate": yaw} | objects("distance_x", "lx", range(1, 4))
    keep(ann, mid, chosen, options={"yaw_right": True, "wheelbase": 3.3, "objects_right": True})

    for b in (ed, vic):
        r = setup(b, mid)
        assert not r["known"], "it is a suggestion, not a choice of this person"
        assert r["signals"]["speed"] == ids["KBI_angez"]
        assert r["adjust"]["yaw_rate"]["factor"] == -1 and r["options"]["yaw_right"]
        assert r["options"]["wheelbase"] == 2.7, "belongs to the car, not to a signal"
        # Three objects were chosen, but the form of their names says it for all.
        assert {k for k in r["signals"] if k.endswith("distance_x")} == {
            f"object.{n}.distance_x" for n in TARGETS
        }
        assert r["options"]["objects_right"]
        assert r["learned"]["speed"] == r["learned"]["object.6.distance_x"] == 1
    known = memory(vic, project)
    assert known["object.{n}.distance_x", "Z{n}_lx"]["group"] == "Ziel_{n}"
    assert known["speed", "KBI_angez"]["unit"] == "km/h" and not known["speed", "KBI_angez"]["mine"]
    assert "Ann" not in str(known) and "blf" not in str(known)

    memory(eve, project, 404)
    keep(eve, mid, {"speed": SPEED_IS}, status=404)
    keep(vic, mid, {"speed": SPEED_IS})  # for herself, but she cannot change the workspace
    assert memory(ann, project)["speed", "KBI_angez"]["right"] == 1
    keep(ed, mid, {"speed": SPEED_IS})
    assert memory(ann, project)["speed", "KBI_angez"]["right"] == 2


def test_a_recording_for_everyone_does_not_open_the_memory(team):
    ann, _, _, eve, _, mid = team
    keep(ann, mid, {"speed": SPEED_IS})
    assert ann.patch(f"{API}/measurements/{mid}", json={"shared": True}).status_code == 200
    assert "speed" not in setup(eve, mid)["signals"] and setup(eve, mid)["learned"] == {}
    keep(eve, mid, {"yaw_rate": SPEED_IS})
    assert setup(ann, mid)["learned"] == {"speed": 1}


def test_what_was_wrong_is_not_suggested_again(team, endpoint):  # noqa: F811
    ann, ed, _, _, project, mid = team
    temperature = {"name": "tmot", "group": "FZ_01", "source": "CAN 1"}
    offered = {
        "speed": SPEED_IS | {"by": "ai"},
        "gear": temperature | {"by": "ai"},
        "yaw_rate": temperature | {"by": "name"},
    } | {k: x | {"by": "ai"} for k, x in objects("type", "ly").items()}
    # The gear was replaced, the yaw rate and the type were removed.
    gear = {"name": "Fahrstufe", "group": "FZ_01", "source": "CAN 1"}
    keep(ann, mid, {"speed": SPEED_IS, "gear": gear}, offered)
    known = memory(ann, project)
    assert {k: (x["right"], x["wrong"]) for k, x in known.items()} == {
        ("speed", "KBI_angez"): (1, 0), ("gear", "Fahrstufe"): (1, 0), ("gear", "tmot"): (0, 1),
        ("yaw_rate", "tmot"): (0, 1), ("object.{n}.type", "Z{n}_ly"): (0, 1),
    }  # fmt: skip
    with session_scope() as s:
        counted = usage.ai(s, 1)["suggestions"]
    assert counted["ai"]["kept"] >= 1 and counted["ai"]["changed"] >= 2
    assert counted["name"]["changed"] >= 1

    # The AI is told, and if it says so again, it is left out.
    def answer():
        speed, wrong = endpoint.line("KBI_angez"), endpoint.line("tmot")
        return {"found": [wrong | {"input": "gear"}, wrong | {"input": "yaw_rate"},
                          wrong | {"input": "brake"}, speed | {"input": "speed"}]}  # fmt: skip

    endpoint.says(answer)
    r = vehicle(ed, mid, "car")
    assert set(r["signals"]) == {"brake", "speed"}
    told = endpoint.question().split("Confirmed before:\n")[1].split("\n\n")[0].splitlines()
    assert "speed = KBI_angez|FZ_01|km/h" in told and "gear is not tmot|FZ_01|degC" in told
    assert not any("object" in x for x in told), "those are for the other question"
    assert "confirmed before" in endpoint.asked[-1]["messages"][0]["content"]
    endpoint.says(lambda: {"found": [endpoint.line("Z{n}_ly") | {"input": "object.{n}.type"}]})
    assert vehicle(ed, mid, "around")["signals"] == {}
    assert "object.{n}.type is not Z{n}_ly|Ziel_{n}" in endpoint.question()

    # Two people who do not agree: it is neither suggested nor left out.
    keep(ed, mid, {"speed": SPEED_IS, "yaw_rate": temperature})
    assert "yaw_rate" not in setup(ann, mid)["signals"]
    # Who changes the mind counts once.
    keep(ann, mid, {"speed": SPEED_IS, "yaw_rate": temperature})
    x = memory(ann, project)["yaw_rate", "tmot"]
    assert (x["right"], x["wrong"]) == (2, 0)


def test_messages_that_the_ai_may_not_see(team, endpoint):  # noqa: F811
    ann, _, _, _, _, mid = team
    keep(ann, mid, {"speed": SPEED_IS} | objects("distance_x", "lx"))
    endpoint.says({"found": []}, {"found": []})
    vehicle(ann, mid, "car", where="Ziel*")
    assert "KBI_angez" not in endpoint.question() and "Confirmed" not in endpoint.question()
    vehicle(ann, mid, "around", where="Ziel*")
    assert "object.{n}.distance_x = Z{n}_lx|Ziel_{n}|m" in endpoint.question()


def test_the_same_signal_in_other_recordings(team, endpoint):  # noqa: F811
    ann, ed, _, _, project, mid = team

    def match(b, *wanted):
        r = b.post(f"{API}/measurements/{mid}/match", json={"signals": list(wanted)})
        return r.json()["signals"]

    ((before),) = match(ed, SPEED)
    assert "KBI_angez" not in [x["name"] for x in before["suggestions"]]
    link = {
        "name": SPEED["name"], "group": SPEED["group"], "source": "CAN 1", "states": {},
        "other_name": "KBI_angez", "other_group": "FZ_01", "other_source": "CAN 1",
        "measurement_id": mid, "unit": "mph", "by": "ai",
    }  # fmt: skip
    assert ann.put(f"{API}/signal-links", json=link).status_code == 200
    assert match(ann, SPEED)[0]["status"] == "found", "the own answer is final"
    ((asked),) = match(ed, SPEED)
    first = asked["suggestions"][0]
    assert asked["status"] == "question" and asked["likely"]
    assert (first["name"], first["people"]) == ("KBI_angez", 1)
    assert first["factor"] == pytest.approx(0.621371)
    assert len({x["id"] for x in asked["suggestions"]}) == len(asked["suggestions"])
    x = memory(ed, project)["VehicleSpeed", "KBI_angez"]
    assert (x["kind"], x["meaning_group"], x["unit"]) == ("same", "Motion", "km/h")

    # The AI gets it as an example, and what is known from the vehicle view too.
    keep(ann, mid, {"yaw_rate": {"name": "PsiPunkt", "group": "FZ_01", "source": "CAN 1"}})
    endpoint.says({"answers": []}, {"found": []})
    r = ed.post(f"{API}/measurements/{mid}/ai/signals", json={"signals": [SPEED, YAW]})
    assert r.status_code == 200
    assert "VehicleSpeed|Motion|mph = KBI_angez|FZ_01|km/h" in endpoint.question()
    assert "yaw_rate = PsiPunkt|FZ_01|deg/s" in endpoint.question()
    ed.post(f"{API}/measurements/{mid}/ai/find", json={"text": "how fast the car turns"})
    assert "yaw_rate = PsiPunkt|FZ_01|deg/s" in endpoint.question()


def test_states_in_the_other_recording(team):
    """What a text is called there is shared too, in both directions."""
    ann, ed, _, _, _, mid = team
    link = {
        "name": "Gear", "group": "Trans", "states": {"Drive": "D"}, "measurement_id": mid,
        "other_name": "Fahrstufe", "other_group": "FZ_01", "other_source": "CAN 1",
    }  # fmt: skip
    ann.put(f"{API}/signal-links", json=link)
    wanted = {"name": "Gear", "group": "Trans", "states": {"Drive": 4}}
    r = ed.post(f"{API}/measurements/{mid}/match", json={"signals": [wanted]}).json()
    first = r["signals"][0]["suggestions"][0]
    assert first["states"]["Drive"]["text"] == "D" and first["states"]["Drive"]["value"] == 3


def test_deleting_and_files(team):
    ann, ed, vic, _, project, mid = team
    keep(ann, mid, {"speed": SPEED_IS})
    keep(ed, mid, {"speed": SPEED_IS})
    where = {"workspace": project}
    key = memory(ann, project)["speed", "KBI_angez"]["key"]
    url = f"{API}/learned"
    assert vic.delete(f"{url}/{key}", params=where).status_code == 403
    assert ed.delete(f"{url}/{key}", params=where | {"mine": True}).status_code == 204
    assert ed.delete(f"{url}/{key}", params=where | {"mine": True}).status_code == 404
    assert memory(ed, project)["speed", "KBI_angez"]["right"] == 1
    assert ed.delete(f"{url}/{key}", params=where).status_code == 204
    assert memory(ann, project) == {} and "speed" not in setup(ed, mid)["signals"]

    good = {
        "kind": "input", "meaning": "object.{n}.distance_y", "name": "Z{n}_ly", "unit": "m",
        "group": "Ziel_{n}", "details": {"options": {"objects_right": True}},
    }  # fmt: skip
    r = ed.post(url, params=where, json={"signals": [good]})
    assert r.status_code == 204, r.text
    assert vic.post(url, params=where, json={"signals": [good]}).status_code == 403
    r = setup(ann, mid)
    assert len(r["learned"]) == len(TARGETS) and r["options"]["objects_right"]
    for bad in (
        {"meaning": "horn"}, {"meaning": "object.{n}.horn"}, {"name": "Zn_ly", "group": ""},
        {"meaning": "radar/object.{n}.distance_y"}, {"name": ""}, {"kind": "other"},
        {"details": {"options": {"sensors": 1}}}, {"details": {"options": {"horn": 1}}},
        {"details": {"options": {"ratio": 900}}}, {"details": {"adjust": {"factor": "x"}}},
    ):  # fmt: skip
        r = ed.post(url, params=where, json={"signals": [good | bad]})
        assert r.status_code == 422, bad

    # Deleted for good with the workspace
    with session_scope() as s:
        count = select(func.count()).select_from(Learned).where(Learned.workspace_id == project)
        assert s.scalar(count) == 1
        assert not learned.entries(s, None)


def test_what_was_learned_in_my_workspace_goes_to_a_team(tmp_path):
    from test_workspaces import WS, listed, me

    (ann, _), (ben, _) = person("Ann"), person("Ben")
    mid = add_drive(ann, me(ann), tmp_path)
    keep(ann, mid, {"speed": SPEED_IS})
    with session_scope() as s:
        from app.domain.models import User, Workspace
        from app.services import workspaces

        w, team = s.get_one(Workspace, me(ann)), s.get_one(User, me(ben)).in_team.team
        workspaces.give_to(s, w, team, s.get_one(User, me(ann)))
        s.commit()
    new = next(w for w in listed(ben).values() if "of Ann" in w["name"])
    assert ("speed", "KBI_angez") in memory(ben, new["id"]) and memory(ann, me(ann)) == {}
    assert ben.delete(f"{WS}/{new['id']}").status_code == 202


# ---------------------------------------------------------------- without a server


def row(name, group="M", source="CAN 1", unit=""):
    return Row(f"{source}/{group}/{name}", name, unit, "", "numeric", None, group, source, 9)


def entry(meaning, name, group="M", right=1, wrong=0, unit="", source="CAN 1", **more):
    fields = {"kind": "input", "meaning_group": "", "meaning_unit": "", "details": {}} | more
    return Entry(
        key=f"{meaning}{name}{group}", meaning=meaning, name=name, group=group, right=right,
        wrong=wrong, unit=unit, source=source, updated_at=utcnow(), **fields,
    )  # fmt: skip


def names(rows, *known):
    order = sorted(known, key=Entry.order)
    return {k: x.name for k, (x, _) in learned.recall(rows, order).items()}


def test_the_signals_that_are_known():
    rows = [row("v"), row("w"), row("v", "Other")]
    assert names(rows, entry("speed", "v")) == {"speed": "v"}
    assert names([row("v", "New")], entry("speed", "v")) == {"speed": "v"}, "as the own choice"
    assert names([row("v", "A"), row("v", "B")], entry("speed", "v")) == {}, "which one?"
    more = entry("speed", "w", right=2)
    assert names(rows, entry("speed", "v"), more) == {"speed": "w"}, "more people say so"
    assert names(rows, entry("speed", "v", right=1, wrong=1)) == {}
    assert names([row("v", unit="km/h")], entry("speed", "v", unit="degC")) == {}
    # A signal is only used once.
    assert len(names(rows[1:2], entry("speed", "w"), entry("yaw_rate", "w"))) == 1


def test_numbers_in_names():
    form = entry("object.{n}.distance_x", "R1_Obj{n}_X", "Obj_{n}")
    rows = [row(f"R1_Obj{n:02}_X", f"Obj_{n}") for n in range(12)]
    rows += [row("R2_Obj01_X", "Obj_1"), row("R1_Obj03_X", "Obj_4"), row("R1_Objx_X", "Obj_1")]
    found = names(rows, form)
    assert found == {f"object.{n}.distance_x": f"R1_Obj{n:02}_X" for n in range(12)}
    # Two radars that have the same names on two buses: only the one that is known.
    twice = [row("Obj1_X", "O", s) for s in ("CAN 1", "CAN 2")]
    x = entry("object.{n}.distance_x", "Obj{n}_X", "O", source="CAN 2")
    ((found, _),) = learned.recall(twice, [x]).values()
    assert found.source == "CAN 2"
    x.source = "CAN 7"
    assert learned.recall(twice, [x]) == {}
    # The number only in the message, and none at all
    assert names([row("X", "Obj7")], entry("object.{n}.speed_x", "X", "Obj{n}")) == {
        "object.7.speed_x": "X"
    }
    assert names([row("X", "Obj")], entry("object.speed_x", "X", "Obj")) == {"object.speed_x": "X"}


@pytest.mark.parametrize("signals, forms", [
    ({"object.1.type": ("ACC1_Obj01_T", "M1"), "object.2.type": ("ACC1_Obj02_T", "M1")},
     {("object.{n}.type", "ACC1_Obj{n}_T", "M1")}),
    ({"object.1.type": ("ACC1_Obj01_T", "M1")}, {("object.{n}.type", "ACC1_Obj{n}_T", "M{n}")}),
    ({"object.7.type": ("FrontObject", "M")}, {("object.7.type", "FrontObject", "M")}),
    ({"lane.left.c0": ("Lane1_c0", "L"), "speed": ("v2", "M")},
     {("lane.left.c0", "Lane1_c0", "L"), ("speed", "v2", "M")}),
    ({"front_radar/object.1.type": ("Obj1_T", "M")}, set()),
])  # fmt: skip
def test_forms(signals, forms):
    from app.api.schemas import SignalName

    given = {k: SignalName(name=name, group=group) for k, (name, group) in signals.items()}
    assert set(learned._forms(given)) == forms


def test_names_and_memory_together(monkeypatch):
    rows = [
        row("VehicleSpeed", unit="km/h"), row("tacho", unit="km/h"), row("YawRate", unit="deg/s"),
        *(row(f"WheelSpeed_{x}", unit="km/h") for x in ("FL", "FR", "RL", "RR")),
        *(row(f"Obj{n}_DistX", f"Obj{n}", unit="m") for n in range(1, 7)),
        *(row(f"Obj{n}_DistY", f"Obj{n}", unit="m") for n in range(1, 7)),
        *(row(f"T{n}q", f"Trg{n}", "CAN 2", "m") for n in range(1, 7)),
    ]  # fmt: skip
    monkeypatch.setattr("app.services.vehicle.rows_of", lambda s, measurement_id: rows)

    def found(*known):
        monkeypatch.setattr(learned, "inputs", lambda s, w: sorted(known, key=Entry.order))
        r = suggest(None, "m", "w")
        return {k: i.rpartition("/")[2] for k, i in r.signals.items()}, r.learned

    names, people = found()
    assert names["speed"] == "VehicleSpeed" and names["object.3.distance_y"] == "Obj3_DistY"
    assert "wheel_speed_fl" in names and people == {}
    wrong = [("yaw_rate", "YawRate"), ("wheel_speed_fl", "WheelSpeed_FL")]
    names, people = found(
        entry("speed", "tacho", right=3), *(entry(*x, right=0, wrong=1) for x in wrong)
    )
    assert names["speed"] == "tacho" and people == {"speed": 3}
    assert "yaw_rate" not in names and "wheel_speed_fl" not in names
    # Another radar is known: the names of this one do not fit to it.
    names, _ = found(entry("object.{n}.distance_x", "T{n}q", "Trg{n}", source="CAN 2"))
    assert names["object.3.distance_x"] == "T3q" and "object.3.distance_y" not in names
    names, _ = found(entry("object.{n}.distance_x", "Obj{n}_DistX", "Obj{n}"))
    assert names["object.3.distance_y"] == "Obj3_DistY"


def test_memory_and_the_dashboard(monkeypatch):
    rows = [
        row("BrakePressure", unit="bar"), row("SteeringWheelSpeed", unit="deg/s"),
        row("KBI_Bremse", unit="bar"), row("ACC_State", "ACC"), row("Q7", "ACC"),
    ]  # fmt: skip
    monkeypatch.setattr("app.services.vehicle.rows_of", lambda *_: rows)
    known: list[Entry] = []
    monkeypatch.setattr(learned, "inputs", lambda *_: known)
    before = suggest(None, "m").signals
    ids = {x.name: x.id for x in rows}
    assert before["brake_pressure"] == ids["BrakePressure"]
    assert before["steering_speed"] == ids["SteeringWheelSpeed"]
    assert before["function.acc.state"] == ids["ACC_State"]

    known += [
        entry("brake_pressure", "KBI_Bremse", unit="bar"),
        entry("steering_speed", "SteeringWheelSpeed", right=0, wrong=1, unit="deg/s"),
        entry("function.acc.state", "Q7", "ACC"),
    ]
    after = suggest(None, "m")
    assert after.signals["brake_pressure"] == ids["KBI_Bremse"], "what is confirmed comes first"
    assert "steering_speed" not in after.signals, "it was wrong"
    assert after.signals["function.acc.state"] == ids["Q7"]
    assert {"brake_pressure", "function.acc.state"} <= set(after.learned)


def test_the_examples_for_the_ai():
    where = ai_signals._Where("")
    many = [entry("speed", f"v{i}" * 40) for i in range(9)]
    text = ai_signals._examples([many, [entry("gear", "g")]], where)
    lines = text.split("Confirmed before:\n")[1].splitlines()
    assert len(lines) == 1 + ai_signals.MOST_OF_ONE and lines[1].startswith("gear = g")
    text = ai_signals._examples([[entry(f"x{i}", "y" * 190)] for i in range(99)], where)
    assert len(text) < ai_signals.MOST_EXAMPLES + 100
    assert ai_signals._examples([[entry("speed", "v", wrong=1)]], where) == ""
    same = entry("V", "W", kind="same", meaning_group="Secret")
    assert ai_signals._examples([[same]], ai_signals._Where("-Secret")) == ""
    # A line of a file cannot become a line of the question.
    assert "\n" not in ai_signals._said(entry("speed", "a\nspeed = b|c"))
    # New cars often have parts of the known names.
    assert ai_signals._name_pieces([entry("speed", "KBI_angez_Fzg1")]) == {"kbi", "angez"}


def test_only_examples_that_fit_the_recording():
    """Names of another maker only lead the AI to wrong signals."""
    lines = [
        ai_signals.Line(x.name, x.group, {"": x})
        for x in (
            row("Falke2_VFus", "M1", unit="km/h"), row("Dachs2_P1c", "M2"),
            row("Zi{n}_dx", "Ziel_{n}", unit="m"), row("ACC_VObj", "M3", unit="km/h"),
        )
    ]  # fmt: skip

    def fits(name, group="Other", unit=""):
        return bool(ai_signals._fitting([[entry("speed", name, group, unit=unit)]], lines))

    assert fits("Falke_V", unit="km/h") and fits("Falke_V", unit="mph") and fits("Falke_V")
    assert not fits("Falke_Gz", unit="deg/s"), "the name fits, but not to a signal of this unit"
    assert fits("Dachs_P1", unit="bar"), "this recording does not say the unit"
    assert not fits("VITESSE_VEHICULE", unit="km/h") and not fits("V1", unit="km/h")
    # The message can fit too, or the whole name when it is short.
    assert fits("Z{n}_lx", "Ziel_{n}", "m") and fits("Zi{n}_dx", unit="m")
    # One of many that fits is only by chance.
    one, others = [entry("speed", "Falke_V")], [[entry(f"x{i}", "Uhu")] for i in range(5)]
    assert ai_signals._fitting([one, *others], lines) == []
    assert ai_signals._fitting([one, one, one, *others], lines) == [one, one, one]


def test_a_memory_that_is_full(team, monkeypatch):
    ann, _, _, _, project, mid = team
    monkeypatch.setattr(learned, "MOST", 3)
    keep(ann, mid, {"speed": SPEED_IS})
    more = [{"kind": "same", "meaning": f"M{i}", "name": "N"} for i in range(3)]
    url, where = f"{API}/learned", {"workspace": project}
    assert ann.post(url, params=where, json={"signals": more}).status_code == 204
    assert {k for k, _ in memory(ann, project)} == {"M0", "M1", "M2"}
