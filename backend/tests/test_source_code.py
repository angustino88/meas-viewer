"""Source code: what is found in it, who may see it, and how the assistant debugs with it."""

import io
import json
import re
import zipfile
from pathlib import Path

import numpy as np
import pytest
from conftest import API, upload_ready
from sqlalchemy import select
from test_assistant import FINISH, action, ask, report, run, step, url
from test_auth import entra, sign_in  # noqa: F401
from test_workspaces import create, person, share

from app.agent import told
from app.core.config import AiProvider, get_settings
from app.core.db import session_scope
from app.domain.models import (
    AiWay,
    Analysis,
    CodeLink,
    CodeVersion,
    Measurement,
    User,
    Workspace,
    WorkspaceMember,
)
from app.processing import code_rule, code_scan, code_writes
from app.processing.formula import Series
from app.services import (
    cleanup,
    code_changes,
    code_in_answers,
    code_links,
    kept_analyses,
    source_code,
)
from app.services.code_files import Several
from app.services.errors import ServiceError
from app.services.workspaces import EXAMPLES
from app.storage.local import get_storage

EXAMPLE = Path(__file__).parents[2] / "docs" / "example"
SOFTWARE = EXAMPLE / "software" / "driver-assistance"

AUTOSAR = """#define BRK_LIMIT 100u /* km/h */
#define BRK_CALL(x) f(x)
static FUNC(void, BRK_CODE) Brk_Main(void)
{
  const float32 Factor = 1.5f;
#if (BRK_DEBUG == STD_ON)
  if (v > 1) { /* } */
#else
  if (v > BRK_LIMIT) {
#endif
    puts("}");
  }
}
static const T_Table Table[] = { f(1), g(2) };
typedef enum { OFF, ON = 0x10u, FAULT /* , NO */ } State;
int Next::get(P2VAR(uint8, AUTO, X) p) const { return '}'; }
"""


def test_functions_and_constants():
    found = {f.name: (f.start, f.end) for f in code_scan.functions(AUTOSAR)}
    assert found == {"Brk_Main": (3, 13), "Next::get": (16, 16)}
    values = {c.name: (c.value, c.line) for c in code_scan.constants(AUTOSAR)}
    assert values["BRK_LIMIT"] == ("100u", 1) and values["Factor"] == ("1.5f", 5)
    assert [values[x][0] for x in ("OFF", "ON", "FAULT")] == ["0", "16", "17"]
    assert "BRK_CALL" not in values and "NO" not in values
    for broken in ("", "}}}} (((", "/* never closed", "#endif\n#else\nint f() {", '"\n{'):
        list(code_scan.constants(broken))
        code_scan.functions(broken)
        assert len(code_scan.code_only(broken)) == len(broken)


def send(client, files, project="Assist", version="1.0", params=None, status=201):
    r = client.post(f"{API}/code", json={"project": project, "version": version}, params=params)
    assert r.status_code == status, r.text
    if status != 201:
        return r.json()
    where = f"{API}/code/{r.json()['id']}"
    r = client.post(f"{where}/files", files=[("files", x) for x in files])
    if r.status_code != 204:
        return r
    r = client.post(f"{where}/finish")
    return r.json() if r.status_code == 200 else r


def folder(root):
    return [(str(p.relative_to(root.parent)), p.read_bytes())
            for p in sorted(root.rglob("*")) if p.is_file()]  # fmt: skip


def packed(files):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, content in files:
            z.writestr(name, content)
    return [("code.zip", out.getvalue())]


@pytest.fixture(autouse=True)
def clean(client):
    yield
    for x in client.get(f"{API}/code").json():
        assert client.delete(f"{API}/code/{x['id']}").status_code == 204


@pytest.fixture
def code(client):
    return send(client, folder(SOFTWARE))


@pytest.fixture
def allowed(monkeypatch):
    monkeypatch.setattr(get_settings(), "ai_source_code", "server")


def search(client, x, text):
    r = client.get(f"{API}/code/{x['id']}/search", params={"text": text})
    assert r.status_code == 200, r.text
    return r.json()


def test_a_folder_and_a_zip_are_the_same(client, code):
    assert (code["files"], code["skipped"]) == (9, {}) and code["functions"] == 13
    zipped = send(client, packed(folder(SOFTWARE)), version="2.0")
    assert {k: zipped[k] for k in ("files", "lines", "functions", "size_bytes")} == {
        k: code[k] for k in ("files", "lines", "functions", "size_bytes")
    }
    listed = client.get(f"{API}/code").json()
    assert [x["version"] for x in listed] == ["2.0", "1.0"]
    paths = client.get(f"{API}/code/{code['id']}/paths").json()
    assert "Aeb/Aeb.c" in paths, "without the folder that was chosen"
    file = client.get(f"{API}/code/{code['id']}/file", params={"path": "Aeb/Aeb.c"}).json()
    assert file["text"].startswith('#include "Aeb.h"\n')
    assert "already exists" in send(client, [], status=409)["detail"]


def test_what_is_left_out(client):
    files = [
        ("p/a.c", b"int f(void) { return 1; }\r\n// Gr\xfc\xdfe\r\n"),
        ("p/.git/config.txt", b"x"), ("p/.env", b"KEY=1"), ("p/keys/secrets.json", b"{}"),
        ("p/a.o", b"x"), ("p/logo.png", b"x"), ("p/b.h", b"\0\0"), ("../../p/c.h", b"int g;"),
        ("p/table.c", b" " * (source_code.MOST_FILE + 1)),
    ]  # fmt: skip
    x = send(client, packed(files))
    assert x["files"] == 2 and x["functions"] == 1
    assert sum(x["skipped"].values()) == 7 and x["skipped"]["no source files"] == 2
    assert x["skipped"]["could have passwords or keys in them"] == 2
    text = client.get(f"{API}/code/{x['id']}/file", params={"path": "a.c"}).json()["text"]
    assert text == "int f(void) { return 1; }\n// Grüße\n"
    assert client.get(f"{API}/code/{x['id']}/paths").json() == ["a.c", "c.h"]
    assert send(client, [("a.bin", b"x")], version="2").status_code == 400
    assert send(client, [("code.zip", b"no zip")], version="3").status_code == 400
    assert len(client.get(f"{API}/code").json()) == 1, "only what is complete"


def test_too_much(client, monkeypatch):
    monkeypatch.setattr(source_code, "MOST_TEXT", 10)
    r = send(client, [("a.c", b"int a;"), ("b.c", b"int bbb;")])
    assert r.status_code == 413
    monkeypatch.setattr(source_code, "MOST_AT_ONCE", 5)
    assert send(client, [("a.c", b"int a;")], version="2").status_code == 413


def test_search(client, code):
    first = search(client, code, "AEB_Status")["places"][0]
    assert first["path"] == "Com/Assist_Com.c" and first["function"] == "Assist_SendStates"
    assert first["writes"] and "ComConf_ComSignal_AEB_Status" in first["lines"][0]["text"]
    assert search(client, code, "Aeb_State_en")["places"][0]["function"] == "Aeb_Decide"
    assert search(client, code, "Fcw_*Fault")["places"][0]["function"] == "Fcw_HasFault"
    # The ID of the message, however it is written
    assert search(client, code, "1281")["places"][0]["path"] == "Com/Assist_Com.c"
    assert search(client, code, "0x0501")["places"]
    similar = search(client, code, "AebStateEn")
    assert similar["similar"] == {"AebStateEn": ["Aeb_State_en"]} and similar["places"]
    nothing = search(client, code, "xylophone")
    assert nothing == {"places": [], "more": 0, "similar": {}}
    # Nothing that is typed is a regular expression.
    assert search(client, code, "xylo(a+)+$ [ \\")["places"] == []
    assert client.get(f"{API}/code/{code['id']}/search?text=%20").status_code == 400


def test_reading(code):
    path = get_storage().code_path(code["id"])
    x = source_code.read(path, "Aeb_Decide", 8000)
    assert (x.path, x.function, x.goes_on) == ("Aeb/Aeb.c", "Aeb_Decide", False)
    assert ("AEB_TTC_BRAKE", "(1.4f)", "Cfg/Assist_Cfg.h:4") in x.constants
    assert ("ASSIST_ACTIVE", "2", "Cfg/Assist_Types.h:12") in x.constants
    assert x.callers[0][0] == "Aeb_MainFunction"
    # The requirement is above the function.
    assert "Req FCW-12" in source_code.read(path, "Fcw_HasFault", 8000).lines[0]
    same = source_code.read(path, f"Aeb.c:{x.start + 5}", 8000)
    assert (same.start, same.end) == (x.start, x.end)
    short = source_code.read(path, "Aeb_Decide", 400)
    assert short.goes_on and sum(len(y) + 7 for y in short.lines) <= 400
    rest = source_code.read(path, f"Aeb/Aeb.c:{short.end + 1}", 400)
    assert rest.start == short.end + 1 and rest.function == "Aeb_Decide"
    outside = source_code.read(path, "Cfg/Assist_Cfg.h:4", 8000)
    assert outside.start == 1 and outside.function == ""
    for wrong in ("Nothing", "Nothing.c:3", "Aeb/Aeb.c:9999"):
        with pytest.raises(source_code.ServiceError):
            source_code.read(path, wrong, 8000)


def test_only_who_can_edit(entra):  # noqa: F811
    (bob, _), (carla, carla_name) = person("Bob"), person("Carla")
    w = create(bob, "Brakes")
    share(bob, w, carla_name)
    x = send(bob, folder(SOFTWARE), params={"workspace": w})
    assert carla.get(f"{API}/code", params={"workspace": w}).status_code == 403
    for path in ("paths", "search?text=Aeb", "file?path=Aeb/Aeb.c"):
        assert bob.get(f"{API}/code/{x['id']}/{path}").status_code == 200
        assert carla.get(f"{API}/code/{x['id']}/{path}").status_code == 404
    assert carla.delete(f"{API}/code/{x['id']}").status_code == 404
    path = get_storage().code_path(x["id"])
    assert path.exists() and bob.delete(f"{API}/code/{x['id']}").status_code == 204
    assert not path.exists()


# ---------------------------------------------------------------- the assistant


@pytest.fixture(scope="module")
def drives(client):
    """Two sample drives with their DBC file"""
    dbc = client.post(
        f"{API}/databases", files={"file": ("vehicle.dbc", (EXAMPLE / "vehicle.dbc").read_bytes())}
    ).json()
    found = {}
    for name in ("roadworks", "country_road", "vehicle"):
        mid = found[name] = upload_ready(client, EXAMPLE / f"{name}.blf")["id"]
        files = f"{API}/measurements/{mid}/databases"
        for x in client.get(files).json():
            client.delete(f"{files}/{x['id']}")
        body = {"database_id": dbc["id"], "can_channel": 1}
        assert client.post(files, json=body).status_code == 201
    yield found
    for mid in found.values():
        client.delete(f"{API}/measurements/{mid}")


def line(name, text):
    lines = (SOFTWARE / name).read_text().split("\n")
    return f"{name}:{next(i for i, x in enumerate(lines, 1) if text in x)}"


NOT_AES = line("Aeb/Aeb.c", "AesState != ASSIST_ACTIVE")
LIMIT = line("Aeb/Aeb.c", "else if ((Level ==")


def why_no_aeb(at=58.3):
    return (
        action("find_signals", text="AEB_Status AES_Status FCW_Warning AEB_TTC"),
        action("find_in_code", text="AEB_Status"),
        action("read_code", text="Aeb_Decide"),
        action("read_code", text="Aeb_IsAllowed"),
        lambda: action("check_logic", start_s=at, checks=[
            {"place": NOT_AES, "formula": "AES_Status != 2"},
            {"place": LIMIT, "formula": "FCW_Warning == 2 and AEB_TTC < 1.4"},
            {"place": LIMIT, "formula": "", "missing": "Aeb_Inhibit_b"},
        ]),
        FINISH,
    )  # fmt: skip


def test_the_logic_is_calculated_on_the_recording(client, drives, code, endpoint, allowed):
    endpoint.says(*why_no_aeb(), report(
        logic="E5",
        causes=[
            {"title": "The AES blocks the AEB", "likelihood": "high", "evidence": ["E5"],
             "area": "design", "places": [NOT_AES, "Aeb/Aeb.c:1", "Other.c:3"]},
            {"title": "A fault that nobody can check", "likelihood": "high", "evidence": ["E5"],
             "area": "software", "places": ["Com/Assist_Com.c:3"]},
        ],
    ))  # fmt: skip
    a = run(client, drives["roadworks"], ask(client, drives["roadworks"], code=code["id"]))
    assert a["state"] == "done", a["error"]
    assert a["code"] == {"id": code["id"], "project": "Assist", "version": "1.0", "folder": "",
                         "others": [], "hidden": ""}  # fmt: skip
    found, read, _, checked = a["steps"][1:]
    assert "Com/Assist_Com.c, in Assist_SendStates (something is written here):" in found["text"]
    assert "AEB_TTC_BRAKE = (1.4f) (Cfg/Assist_Cfg.h:4)" in read["text"]
    assert "Called by Aeb_MainFunction" in read["text"]
    allowed_, limit, unknown = checked["logic"]
    assert allowed_["state"] == "false" and allowed_["code"].startswith("return (boolean)(AesState")
    assert allowed_["formula"] == "AES_Status != 2"
    assert [(x["name"], x["value"]) for x in allowed_["values"]] == [("AES_Status", "2 (Active)")]
    assert "as AES_Status != 2 (AES_Status is 2 (Active)): false." in checked["text"]
    # The AES is active from 58.1 to 60.3 s, the time to collision is short from 58.15 to 58.4 s.
    assert limit["state"] == "true"
    assert [round(x["start_ns"] / 1e9, 2) for x in limit["ranges"]] == [58.15]
    assert unknown["state"] == "unknown" and "Aeb_Inhibit_b" in checked["text"]
    assert "that can be calculated: false. It is never true" in checked["text"]
    r = a["result"]
    assert r["logic"] == checked["logic"]
    first, second = r["causes"]
    path, number = NOT_AES.split(":")
    assert first["places"] == [{"path": path, "line": int(number)}], "only what it has read"
    assert (first["area"], first["likelihood"]) == ("design", "high")
    assert (second["places"], second["likelihood"]) == ([], "low")
    # The AI knows the version, and gets the rules for code.
    assert "Source code: Assist, version 1.0." in endpoint.question(0)
    assert "check_logic" in json.dumps(endpoint.asked[0])


def test_a_fault_in_the_software(client, drives, code, endpoint, allowed):
    """Only the radar has failed, but the FCW reports a fault: the code has "or" for "and"."""
    fault = line("Fcw/Fcw.c", "Sensors->RadarFailed ||")
    endpoint.says(
        action("find_signals", text="Radar_Fail Cam_Fail FCW_Status"),
        action("read_code", text="Fcw_HasFault"),
        action("check_logic", start_s=61, match="any", checks=[
            {"place": fault, "formula": "Radar_Fail == 1"},
            {"place": fault, "formula": "Cam_Fail == 1"},
        ]),
        FINISH,
        report(causes=[{"title": "Wrong operator", "likelihood": "high", "evidence": ["E2", "E3"],
                        "area": "software", "places": [fault]}]),
    )  # fmt: skip
    mid = drives["country_road"]
    a = run(client, mid, ask(client, mid, code=code["id"]))
    assert "Req FCW-12" in a["steps"][1]["text"]
    assert [x["state"] for x in a["steps"][2]["logic"]] == ["true", "false"]
    assert (
        "At least one of the conditions: true. It is true: 60.003 s to 66" in a["steps"][2]["text"]
    )
    assert a["result"]["causes"][0]["likelihood"] == "high"
    assert a["result"]["logic"], "the last check, if the AI names none"


def test_what_the_ai_does_wrong(client, drives, code, endpoint, allowed):
    mid = drives["roadworks"]
    endpoint.says(
        action("find_signals", text="AES_Status"),
        action("check_logic", start_s=58, checks=[{"place": NOT_AES, "formula": "S1 != 2"}]),
        action("read_code", text="Aeb_IsAllowed"),
        action("check_logic", checks=[{"place": NOT_AES, "formula": "S1 != 2"}]),
        action("check_logic", start_s=58),
        action("check_logic", start_s=58.1, checks=[{"place": NOT_AES, "formula": "S1 != 2"}]),
        action("check_logic", start_s=58, checks=[{"place": NOT_AES, "formula": "S1 !="}]),
        action("read_code", text="Nothing"),
        FINISH, report(logic="E99"),
    )  # fmt: skip
    a = run(client, mid, ask(client, mid, code=code["id"]))
    _, early, _, no_time, nothing, edge, broken, missing = a["steps"]
    assert "Read the code at" in early["text"] and "`start_s`" in no_time["text"]
    assert "at least one entry" in nothing["text"] and "S1 !=" in broken["text"]
    # The ECU has decided with a value that is a bit older than the one on the bus.
    assert edge["logic"][0]["state"] == "unclear"
    assert "There is no function “Nothing”" in missing["text"]


def test_without_source_code_nothing_changes(client, blf, endpoint, code, allowed):
    endpoint.says(action("find_in_code", text="AEB"), FINISH, report())
    a = run(client, blf["id"], ask(client, blf["id"]))
    assert a["code"] is None and a["most_steps"] == 12 and "logic" not in a["result"]
    assert "No source code was chosen" in a["steps"][0]["text"]
    assert not any("find_in_code" in json.dumps(x) for x in endpoint.asked[:1])
    client.delete(url(blf["id"], a["id"]))  # other tests have the same recording


def test_the_server_can_forbid_it(client, blf, endpoint, code, monkeypatch):
    r = client.post(url(blf["id"]), json={"question": "Why?", "code": code["id"]})
    assert r.status_code == 403 and "Contact an administrator" in r.json()["detail"]
    monkeypatch.setattr(get_settings(), "ai_source_code", "server")
    with monkeypatch.context() as patch:
        patch.setattr(source_code.ai_tokens, "token_of", lambda _user: AiWay.OWN)
        patch.setattr(source_code.ai_tokens, "need_one", lambda _s, _user: None)  # there is one
        r = client.post(url(blf["id"]), json={"question": "Why?", "code": code["id"]})
        assert r.status_code == 403 and "with the Meadas token" in r.json()["detail"]
        # Without a Meadas token, there is nothing to choose.
        only = AiProvider(name="Other AI", url="https://ai.example.com/v1", model="m")
        patch.setattr(get_settings(), "ai_providers", [only])
        patch.setattr(source_code.ai_tokens, "of_server", lambda: None)
        r = client.post(url(blf["id"]), json={"question": "Why?", "code": code["id"]})
        assert r.status_code == 403 and "Contact an administrator" in r.json()["detail"]
    monkeypatch.setattr(get_settings(), "ai_source_code", "all")
    a = ask(client, blf["id"], code=code["id"])
    # It is checked with each step.
    monkeypatch.setattr(get_settings(), "ai_source_code", "off")
    assert step(client, blf["id"], a)["state"] == "failed" and endpoint.asked == []
    client.delete(url(blf["id"], a["id"]))
    r = client.post(url(blf["id"]), json={"question": "Why?", "code": "0" * 32})
    assert r.status_code == 403


def test_code_does_not_stay_in_answers(client, drives, code, endpoint, allowed):
    mid = drives["roadworks"]
    endpoint.says(*why_no_aeb(), report())
    a = run(client, mid, ask(client, mid, code=code["id"]))
    assert "AesState" in json.dumps([a["steps"], a["result"]])
    assert client.delete(f"{API}/code/{code['id']}").status_code == 204
    a = client.get(url(mid, a["id"])).json()
    assert a["code"]["hidden"] == code_in_answers.DELETED
    assert a["steps"][2]["text"] == code_in_answers.DELETED and a["steps"][2]["places"]
    assert a["result"]["logic"][0]["state"] == "false"
    with session_scope() as s:
        x = s.get_one(Analysis, a["id"])
        assert "AesState" not in json.dumps([x.steps, x.result]), "also not in the database"
        assert s.get(CodeVersion, code["id"]) is None


WRITES = """static T St = OFF;
#define SET_IT(x) \\
  do { St = (x); } while (0)
void A(const S *s)
{
  if (s->bad) { return; }
  ENTER_CRITICAL()
  if ((s->a > 1) /* limit */ && b)
  {
    St = ACTIVE; // St = NOTHING;
  }
  else if (c) St = WAIT;
  else
  {
    if (d) { if (e) return; }
    St = (T)(f ? ACTIVE : (g ? WAIT : OFF));
  }
  switch (scn)
  {
  case ONE:
  case TWO:
    if (h) break;
    St = ACTIVE;
    break;
  case THREE: { St = FAULT; return; }
  default:
    St++;
  }
  for (i = 0; i < 3; i++) { if (x[i]) { s->St[i].v = i; break; } }
#if NEW
  St = NEW1;
#else
  St = OLD1;
#endif
  Read(&St);
  Rte_Write_PP_St(Other);
  (void)Com_SendSignal(ComConf_ComSignal_St, &St);
  if (St == ACTIVE || St <= 3) { log(St, "St = 1"); }
}
void B(void) { if (q) A(p); }
"""


def test_where_something_is_set():
    code = code_writes.Code(WRITES)
    found = [(w.line, w.how, w.value) for w in code.writes("St")]
    assert found == [
        (1, "first", "OFF"), (3, "macro", "(x)"), (10, "set", "ACTIVE"), (12, "set", "WAIT"),
        (16, "set", "ACTIVE"), (16, "set", "WAIT"), (16, "set", "OFF"), (23, "set", "ACTIVE"),
        (25, "set", "FAULT"), (27, "set", "++"), (29, "set", "i"), (31, "set", "NEW1"),
        (33, "branch", "OLD1"), (35, "passed", "Read(…)"), (36, "sent", "Other"),
        (37, "sent", "&St"),
    ]  # fmt: skip
    told = {w.line: [g.told() for g in w.guards] for w in code.writes("St")}
    safe, first = "not (s->bad)", "(s->a > 1) && b"
    assert told[10] == [safe, first]
    assert told[12] == [safe, f"not ({first})", "c"]
    # The last of the three values of this line
    assert told[16] == [
        safe,
        f"not ({first})",
        "not (c)",
        "not ((d) and (e))",
        "not (f)",
        "not (g)",
    ]
    assert told[23][-2:] == ["scn is ONE or TWO", "not (h)"]
    assert told[25][-1] == "scn is THREE"
    assert told[27][-1] == "scn is none of the other cases"
    assert told[29][-2:] == ["for (i = 0; i < 3; i++)", "x[i]"]
    assert "not (scn is THREE)" in told[31], "this case has a return"
    assert told[33] == [] and {w.function for w in code.writes("St")} == {"", "A"}
    (call,) = code.calls(re.compile(r"\b(A)\s*\("))
    assert (call.function, call.line, call.guards[0].text) == ("B", 40, "q")


@pytest.mark.parametrize("text", ["", "}", "void f(void) {", "void f() { if (a St = 1; }",
                                  "void f() { switch (a) { case 1: St = 1", "St = ",
                                  "void f() " + "{ if (a) " * 3000 + "St = 1;"])  # fmt: skip
def test_broken_code_is_no_problem(text):
    assert all(w.line == 1 for w in code_writes.Code(text).writes("St"))


SCENARIOS = {  # the drive, the moment, and what each place says for the three scenarios
    "a": ("country_road", 92.6, ["can", "out", "out"]),  # cyclists ahead
    "b": ("vehicle", 65.1, ["out", "can", "out"]),  # turns right, and somebody crosses the road
    "c": ("country_road", 53.7, ["out", "out", "unknown"]),  # deer from the side
}


AHEAD = line("Fcw/Fcw.c", "Fcw_State_en = ASSIST_ACTIVE")


def conditions():
    ahead, turn, side = "P1", "P2", "P3"
    return [
        {"place": ahead, "formula": "AEB_TTC < 3"},
        {"place": turn, "formula": "TurnSignal != 0 and abs(SteeringWheelAngle) > 90"},
        {"place": turn, "formula": "AEB_TTC < 4"},
        {"place": side, "formula": "not (TurnSignal != 0 and abs(SteeringWheelAngle) > 90)"},
        {"place": side, "missing": "PathIsCrossed"},
        {"place": side, "formula": "VehicleSpeed < 75"},
    ]


NEEDED = action("find_signals",
                text="FCW_Status AEB_TTC TurnSignal SteeringWheelAngle VehicleSpeed")  # fmt: skip


@pytest.mark.parametrize("which", SCENARIOS)
def test_which_of_many_places_has_set_it(client, drives, code, endpoint, allowed, which):
    """The FCW gets active in three scenarios, each with its own place in the code."""
    drive, at, expected = SCENARIOS[which]
    of = {"text": "Fcw_State_en", "value": "ASSIST_ACTIVE"}
    endpoint.says(
        NEEDED,
        action("where_set", **of),
        action("who_set", **of, start_s=at, signals=["FCW_Status"], checks=conditions()[:1]),
        action("who_set", **of, start_s=at, signals=["FCW_Status"], checks=conditions()),
        FINISH,
        report(logic="E4", causes=[{"title": "This place", "likelihood": "high",
                                    "evidence": ["E4"], "area": "software",
                                    "places": [AHEAD]}]),
    )  # fmt: skip
    a = run(client, drives[drive], ask(client, drives[drive], code=code["id"]))
    assert a["state"] == "done", a["error"]
    _, listed, some, whole = a["steps"]
    assert "set at 5 places, 3 of them can give it ASSIST_ACTIVE" in listed["text"], listed["text"]
    for text in ("38: not ((Trip->TurnSignal != TURN_OFF)", "FCW_TTC_TURN = (4.0f)",
                 "Fcw_CheckSide is called at Fcw/Fcw.c:75 in Fcw_MainFunction: not (Fcw_HasFault",
                 "These give it another value: P4", "through a pointer"):  # fmt: skip
        assert text in listed["text"]
    # What the AI forgets is not lost.
    assert "2 places not checked" in some["text"] and "NOT CHECKED\n  38: (Trip" in some["text"]
    found = whole["setters"]
    assert (found["name"], found["value"]) == ("Fcw_State_en", "ASSIST_ACTIVE")
    states = {p["line"]: p["state"] for p in found["places"]}
    assert [states[n] for n in sorted(states)] == [*expected, "other", "other"]
    assert found["places"][0]["state"] in ("can", "unknown"), "the one that is left is the first"
    assert found["places"][0]["checks"][0]["values"]
    assert "Only P" in whole["text"] and ("has to be recorded" in whole["text"]) == (which == "c")
    r = a["result"]
    assert r["setters"] == found and r["logic"] == []
    assert r["causes"][0]["places"], "a place that where_set has shown counts as read"
    # Without the code, the verdicts stay.
    hidden = code_in_answers.without_logic(r)["setters"]
    assert "ASSIST" not in json.dumps(hidden["places"]) and "AEB_TTC" in json.dumps(hidden)


def test_where_set_and_who_set_say_what_is_wrong(client, drives, code, endpoint, allowed):
    mid = drives["roadworks"]
    of = {"text": "Fcw_State_en", "value": "ASSIST_ACTIVE"}
    endpoint.says(
        action("who_set", **of, start_s=57.4),
        action("where_set", text="two names"),
        action("where_set", text="FcwStateEn"),
        action("where_set", text="Fcw_State_en", value="Active"),
        action("where_set", text="Fcw_State_en in Acc/Acc.c"),
        action("where_set", text="FCW_Status"),
        action("where_set", **of),
        action("who_set", **of),
        action("who_set", **of, start_s=57.4, checks=[{"place": "P9", "formula": "1 == 1"}]),
        action("who_set", **of, start_s=57.4, checks=[
            {"place": f"P{n}", "missing": "Ttc"} for n in (1, 2, 3)]),
        action("find_signals", text="AEB_TTC"),
        action("who_set", **of, start_s=58, checks=[{"place": "P2", "formula": "AEB_TTC < 4"}]),
        FINISH, report(),
    )  # fmt: skip
    a = run(client, mid, ask(client, mid, code=code["id"]))
    text = [x["text"] for x in a["steps"]]
    assert "Use where_set" in text[0] and "is not one name" in text[1]
    assert "same words: Fcw_State_en" in text[2] and "no constant “Active”" in text[3]
    assert "Nothing in the source code sets" in text[4]
    assert "sends it on, with &State" in text[5], "the way back to the variable"
    assert "`start_s`" in text[7] and "“P9” is none of the places" in text[8]
    assert "More than one place is left" in text[9]
    assert "Only 1 of its 2 conditions in the code were checked" in text[11], text[11]
    assert [x["title"] for x in a["steps"][-4:-2]] == ["Origin of the value"] * 2
    client.delete(f"{API}/code/{code['id']}")
    with session_scope() as s:
        x = s.get_one(Analysis, a["id"])
        for y in [*x.steps, x.result]:
            left = [k for k, v in y.items() if "= ASSIST_ACTIVE;" in json.dumps(v)]
            assert not left, (y.get("action"), y.get("id"), left)


def test_unfinished_ones_are_forgotten(client):
    x = client.post(f"{API}/code", json={"project": "P", "version": "1"}).json()
    assert client.get(f"{API}/code").json() == []
    assert client.get(f"{API}/code/{x['id']}/paths").status_code == 404
    again = client.post(f"{API}/code", json={"project": "P", "version": "1"}).json()
    assert again["id"] != x["id"] and not get_storage().code_path(x["id"]).exists()
    with session_scope() as s:
        s.get_one(CodeVersion, again["id"]).created_at -= source_code.UNFINISHED * 2
    with session_scope() as s:
        source_code.forget_unfinished(s)
        s.flush()
        assert s.get(CodeVersion, again["id"], populate_existing=True) is None


def test_the_archive_has_no_code(client, code, endpoint, allowed):
    mid = upload_ready(client, EXAMPLE / "parking.blf")["id"]
    endpoint.says(action("read_code", text="Fcw_HasFault"), FINISH, report())
    a = run(client, mid, ask(client, mid, code=code["id"]))
    assert "RadarFailed" in a["steps"][0]["text"]
    with session_scope() as s:
        kept_analyses.keep(s, s.get_one(Measurement, mid))
    kept = client.get(f"{API}/kept-analyses/{a['id']}").json()
    assert kept["code"]["version"] == "1.0" and kept["steps"][0]["places"]
    assert "RadarFailed" not in json.dumps(kept)
    client.delete(f"{API}/kept-analyses/{a['id']}")
    client.delete(f"{API}/measurements/{mid}")


# ---------------------------------------------------------------- the whole recording


def series(*values, cycle=100_000_000, start=0):
    t = start + np.arange(len(values), dtype=np.int64) * cycle
    return Series(t, np.array(values, float))


def test_code_and_recording_are_compared_over_the_time():
    code = code_rule.steps_of(series(0, 1, 1, 1, 1, 0, 0, 0, 0, 0))
    seen = code_rule.steps_of(series(0, 0, 1, 1, 1, 1, 0, 1, 1, 1))
    x = code_rule.compare(code, seen, 0, 10**9, 100_000_000)
    assert (list(x.starts), list(x.ends), list(x.more)) == ([7 * 10**8], [10**9], [True])
    assert x.short == 2, "the bus tells of both changes one cycle later"
    assert (x.same_ns, x.different_ns, x.unknown_ns) == (7 * 10**8, 3 * 10**8, 0)
    assert (x.expected, x.seen) == (1, 2)
    # Only a part, and what is after the last sample is not known.
    x = code_rule.compare(code, seen, 8 * 10**8, 2 * 10**9, 100_000_000)
    assert (x.different_ns, x.unknown_ns) == (2 * 10**8, 10**9)


def test_what_is_not_recorded_is_no_difference():
    yes, no = code_rule.steps_of(series(1, 1, 1)), code_rule.steps_of(series(0, 0, 0))
    unknown = code_rule.NOT_KNOWN

    def differs(conditions, match_all, seen):
        x = code_rule.compare(code_rule.joined(conditions, match_all), seen, 0, 3 * 10**8, 0)
        return len(x.starts), x.unknown_ns

    assert differs([yes, unknown], True, no) == (0, 3 * 10**8)
    assert differs([no, unknown], True, yes) == (1, 0), "one that is false decides"
    assert differs([yes, unknown], False, no) == (1, 0), "one that is true decides"
    assert differs([no, unknown], False, yes) == (0, 3 * 10**8)
    assert differs([code_rule.steps_of(series(np.nan, 1, 1))], True, no) == (1, 10**8)


def test_a_message_that_is_lost_is_no_difference():
    t = np.concatenate([np.arange(10), np.arange(50, 60)]) * 100_000_000
    there = code_rule.there(t)
    # Its last value counts for one second, and then nobody knows.
    assert list(there.t / 1e8) == [0, 19, 50, 60]
    always = code_rule.steps_of(series(*[1] * 60))
    x = code_rule.compare(
        code_rule.known_with(always, [there]),
        code_rule.steps_of(series(*[0] * 60)),
        0,
        6 * 10**9,
        0,
    )
    assert x.unknown_ns == 31 * 10**8 and len(x.starts) == 2
    for empty in (code_rule.steps_of(series()), code_rule.there(np.zeros(0, np.int64))):
        assert list(empty.state) == [code_rule.UNKNOWN]


FAULT = line("Fcw/Fcw.c", "Sensors->RadarFailed ||")


def sensors(match, text="FCW_Status == 5", **more):
    return action("check_rule", text=text, match=match, checks=[
        {"place": FAULT, "formula": "Radar_Fail == 1"},
        {"place": FAULT, "formula": "Cam_Fail == 1"},
    ], **more)  # fmt: skip


def test_a_fault_is_found_without_its_time(client, drives, code, endpoint, allowed):
    endpoint.says(
        action("find_signals", text="Radar_Fail Cam_Fail FCW_Status"),
        action("read_code", text="Fcw_HasFault"),
        sensors("any", value="code"),
        sensors("all", value="Requirement FCW-12"),
        FINISH,
        report(logic="E4", causes=[{"title": "Wrong operator", "likelihood": "high",
                                    "evidence": ["E4"], "area": "software", "places": [FAULT]}]),
    )  # fmt: skip
    a = run(client, drives["country_road"], ask(client, drives["country_road"], code=code["id"]))
    assert a["state"] == "done", a["error"]
    told = a["steps"][3]["text"]
    as_coded, as_wanted = (x["rule"] for x in a["steps"][2:])
    assert (as_coded["origin"], as_wanted["origin"]) == ("code", "requirement")
    assert told.startswith("The rule, as in the requirement: Radar_Fail == 1 and Cam_Fail == 1")
    assert as_coded["state"] == "fits" and as_coded["differences"] == []
    assert (as_coded["expected"], as_coded["recorded"]) == (1, 1)
    assert as_wanted["state"] == "differs"
    (x,) = as_wanted["differences"]
    assert (round(x["start_ns"] / 1e9), round(x["end_ns"] / 1e9), x["kind"]) == (60, 66, "more")
    values = {v["name"]: v["value"] for v in x["values"]}
    assert values == {"Radar_Fail": "1", "Cam_Fail": "0", "FCW_Status": "5 (Fault)"}
    assert "it was recorded, but the rule says no (Radar_Fail is 1, Cam_Fail is 0" in told
    assert "Unknown for" not in told
    assert a["steps"][3]["detail"] == "FCW_Status == 5, in the whole recording"
    assert a["result"]["rule"] == as_wanted and as_wanted["checks"][0]["code"]
    # Who may not see the code still sees what was recorded.
    (left,) = code_in_answers.without_code([a["steps"][3]], "Gone")
    assert left["text"] == "Gone" and left["rule"]["differences"] == [x]
    assert {c["code"] for c in left["rule"]["checks"]} == {""}


def test_a_rule_that_cannot_be_compared(client, drives, code, endpoint, allowed):
    endpoint.says(
        action("find_signals", text="Radar_Fail Cam_Fail FCW_Status"),
        sensors("any"),
        action("read_code", text="Fcw_HasFault"),
        sensors("any", text=""),
        sensors("any", text="FCW_Status =="),
        action("check_rule", text="FCW_Status == 5"),
        sensors("all", start_s=5, end_s=20),
        action("check_rule", text="FCW_Status == 5",
               checks=[{"place": FAULT, "missing": "Secret"}]),
        sensors("all", start_s=500),
        FINISH, report(),
    )  # fmt: skip
    a = run(client, drives["country_road"], ask(client, drives["country_road"], code=code["id"]))
    texts = [x["text"] for x in a["steps"][1:]]
    assert "Read the code at" in texts[0]
    assert "needs a formula" in texts[2] and "FCW_Status ==" in texts[3]
    assert "at least one entry" in texts[4]
    assert a["steps"][6]["rule"]["state"] == "untested" and "says nothing" in texts[5]
    assert a["steps"][7]["rule"]["state"] == "unknown" and "The rule: [Secret]" in texts[6]
    assert "not in the recording" in texts[7]


# ---------------------------------------------------------------- what a name is


def about(client, code, name, path, line_=1):
    r = client.get(
        f"{API}/code/{code['id']}/name", params={"name": name, "path": path, "line": line_}
    )
    assert r.status_code == 200, r.text
    x = r.json()
    return [f"{d['kind']} {d['path']}:{d['line']}" for d in x["definitions"]], x


def test_where_a_name_comes_from(client, code):
    def number(name, text):
        return int(line(name, text).partition(":")[2])

    found, x = about(client, code, "Fcw_State_en", "Fcw/Fcw.c", 30)
    assert found == ["variable Fcw/Fcw.c:4"] and x["within"] == "Fcw/Fcw.c"
    assert [u["line"] for u in x["uses"]] == [30, 43, 49, 69, 73, 77]
    assert all(u["writes"] for u in x["uses"]) and x["uses"][0]["function"] == "Fcw_CheckAhead"
    # Each function has its own one.
    inside = number("Fcw/Fcw.c", "if (Ttc < FCW_TTC_ACUTE)")
    found, x = about(client, code, "Ttc", "Fcw/Fcw.c", inside)
    assert found == [f"variable {line('Fcw/Fcw.c', 'Fcw_LevelOf(float32 Ttc)')}"]
    assert x["within"] == "Fcw_LevelOf" and len(x["uses"]) == 2
    # In other files: a member, a state, a constant, a type and a function
    for name, path, text, at, kind in (
        ("RadarFailed", "Fcw/Fcw.c", "Sensors->RadarFailed ||", "boolean RadarFailed;", "variable"),
        ("ASSIST_ACTIVE", "Aeb/Aeb.c", "AesState != ASSIST", "ASSIST_ACTIVE,", "constant"),
        ("Assist_StateType", "Aeb/Aeb.c", "VAR(Assist_St", "} Assist_StateType;", "type"),
    ):
        found, x = about(client, code, name, path, number(path, text))
        assert found == [f"{kind} {line('Cfg/Assist_Types.h', at)}"], name
        assert x["within"] == "" and x["uses"]
    found, _ = about(client, code, "AEB_TTC_BRAKE", "Aeb/Aeb.c")
    assert found == [f"constant {line('Cfg/Assist_Cfg.h', 'AEB_TTC_BRAKE ')}"]
    found, x = about(client, code, "Fcw_MainFunction", "Fcw/Fcw.h")
    assert found == [f"function {line('Fcw/Fcw.c', 'void Fcw_MainFunction')}"]
    assert x["uses"][0]["text"] == "extern void Fcw_MainFunction(void);"
    # A name that is only in a comment is none, and what comes from elsewhere has no definition.
    assert about(client, code, "Rte_Read_RP_Object_Ttc", "Fcw/Fcw.c")[0] == []
    url_ = f"{API}/code/{code['id']}/name"
    for params, status in (
        ({"name": "a b", "path": "Fcw/Fcw.c", "line": 1}, 400),
        ({"name": "Ttc", "path": "Fcw/No.c", "line": 1}, 404),
        ({"name": "Ttc", "path": "Fcw/Fcw.c", "line": 99999}, 200),
    ):
        assert client.get(url_, params=params).status_code == status


def test_a_file_has_its_functions(client, code):
    x = client.get(f"{API}/code/{code['id']}/file", params={"path": "Aeb/Aeb.c"}).json()
    assert [f["name"] for f in x["functions"]] == [
        "Aeb_IsAllowed",
        "Aeb_Decide",
        "Aeb_MainFunction",
    ]
    assert x["functions"][0]["line"] <= int(NOT_AES.split(":")[1]) <= x["functions"][0]["end"]


@pytest.mark.parametrize("text, kind", [
    ("static const uint8 X[4] = {1};", "variable"),
    ("P2VAR(uint8, AUTO, V) X;", "variable"),
    ("unsigned int *X, y;", "variable"),
    ("std::vector<int> X;", "variable"),
    ("struct X {", "type"),
    ("enum class X : int {", "type"),
    ("} X;", "type"),
    ("#define X(a) a", "macro"),
    ("uint8 X : 3;", "variable"),
    ("return X;", None),
    ("#endif\n X = 3;", None),
    ("a = b * X;", "variable"),  # as in a header: `T * X;`. Nobody can tell them apart
    ("f(a, X);", None),
    ("extern X;", None),
    ("if (a) X = 3;", None),
    ("b.X = 3;", None),
])  # fmt: skip
def test_what_declares_a_name(text, kind):
    m = code_scan.declares("X").search(text)
    found = m and {"tag": "type"}.get(m.lastgroup, m.lastgroup)
    assert found == kind


# ---------------------------------------------------------------- which signal a variable is


def links(client, code, m):
    r = client.get(f"{API}/code/{code['id']}/links", params={"measurement_id": m})
    assert r.status_code == 200, r.text
    return {(x["name"], x["path"], x["function"]): x for x in r.json()}


@pytest.fixture
def fcw(client, code):
    """The same variable, as people say it"""
    where = f"{API}/code/{code['id']}/links"

    def say(name="Ttc", path="", signal="AEB_TTC", group="ACC_Object"):
        body = {"name": name, "path": path, "signal_name": signal, "group": group}
        return client.put(where, json=body)

    yield say
    with session_scope() as s:
        s.query(CodeLink).delete()


def test_the_code_says_which_signal_a_variable_is(client, drives, code):
    found = links(client, code, drives["country_road"])
    told = {k: x["signal_name"] for k, x in found.items()}
    assert told["RadarFailed", "", ""] == "Radar_Fail" and told["Speed", "", ""] == "VehicleSpeed"
    # Through the RTE: FCW_Status is sent from State, which is read from the port of the FCW.
    assert told["Fcw_State_en", "Fcw/Fcw.c", ""] == "FCW_Status"
    assert told["Aeb_State_en", "Aeb/Aeb.c", ""] == "AEB_Status"
    assert told["Angle", "Com/Assist_Com.c", "Assist_ReceiveTrip"] == "SteeringWheelAngle"
    # The same variable is used for four signals, so it is none of them.
    assert not any(name == "State" for name, _, _ in told)
    x = found["Fcw_State_en", "Fcw/Fcw.c", ""]
    assert (x["how"], x["by"], x["id"]) == ("code", "", None)
    assert x["place"] == line("Com/Assist_Com.c", "ComSignal_FCW_Status")


def test_people_say_which_signal_a_variable_is(client, drives, code, fcw):
    m = drives["country_road"]
    assert fcw().status_code == 204 and fcw(path="Fcw/Fcw.c", signal="Other").status_code == 204
    found = links(client, code, m)
    x = found["Ttc", "", ""]
    assert (x["signal_name"], x["how"], x["signal"] is not None) == ("AEB_TTC", "people", True)
    assert found["Ttc", "Fcw/Fcw.c", ""]["signal"] is None, "this recording does not have it"
    # It counts more than what the code says, and the last word counts.
    assert fcw("Fcw_State_en", "Fcw/Fcw.c", "AEB_Status").status_code == 204
    assert fcw("Fcw_State_en", "Fcw/Fcw.c", "ACC_Status").status_code == 204
    x = links(client, code, m)["Fcw_State_en", "Fcw/Fcw.c", ""]
    assert (x["signal_name"], x["how"]) == ("ACC_Status", "people")
    where = f"{API}/code/{code['id']}/links/{x['id']}"
    assert client.delete(where).status_code == 204 and client.delete(where).status_code == 404
    x = links(client, code, m)["Fcw_State_en", "Fcw/Fcw.c", ""]
    assert (x["signal_name"], x["how"]) == ("FCW_Status", "code")
    assert fcw("a b").status_code == 400 and fcw(signal=" ").status_code == 400


def test_who_can_say_it(client, drives, code, entra):  # noqa: F811
    (ann, _), (bob, name) = person("Ann"), person("Bob")
    w = create(ann)
    share(ann, w, name)
    x = send(ann, folder(SOFTWARE), params={"workspace": w})
    where = f"{API}/code/{x['id']}/links"
    body = {"name": "Ttc", "path": "", "signal_name": "AEB_TTC", "group": ""}
    assert ann.put(where, json=body).status_code == 204
    assert bob.put(where, json=body).status_code == 404
    assert bob.get(where, params={"measurement_id": drives["country_road"]}).status_code == 404
    # The next version of the same project knows it too, and another project does not.
    newer = send(ann, folder(SOFTWARE), version="1.1", params={"workspace": w})
    other = send(ann, folder(SOFTWARE), project="Other", params={"workspace": w})
    with session_scope() as s:
        (link,) = s.scalars(select(CodeLink).where(CodeLink.workspace_id == w))
        with pytest.raises(source_code.ServiceError):
            code_links.forget(s, s.get_one(CodeVersion, other["id"]), link.id)
        code_links.forget(s, s.get_one(CodeVersion, newer["id"]), link.id)
    assert ann.delete(f"{API}/workspaces/{w}").status_code < 300


def test_the_assistant_knows_the_signals_of_the_code(client, drives, code, endpoint, allowed, fcw):
    fcw()
    endpoint.says(
        action("find_in_code", text="Fcw_State_en"),
        action("read_code", text="Fcw_LevelOf"),
        action("where_set", text="Fcw_State_en", value="ASSIST_ACTIVE"),
        action("check_logic", start_s=61, checks=[
            {"place": line("Fcw/Fcw.c", "if (Ttc < FCW_TTC_ACUTE)"), "formula": "S2 < 3"}]),
        FINISH, report(),
    )  # fmt: skip
    a = run(client, drives["country_road"], ask(client, drives["country_road"], code=code["id"]))
    searched, read, places, checked = (x["text"] for x in a["steps"])
    assert "Fcw_State_en in Fcw/Fcw.c is S1 FCW_Status (the code says it)" in searched
    assert "Ttc is S2 AEB_TTC (people have confirmed it)" in read
    assert "Speed is S" in places and "Ttc is S2" in places
    assert "AEB_TTC < 3" in checked, "no search for signals was needed"


# ---------------------------------------------------------------- two versions

OLDER = SOFTWARE.with_name("driver-assistance-2.3")


def changes(client, old, new, status=200):
    r = client.get(f"{API}/code/{new['id']}/changes", params={"before": old["id"]})
    assert r.status_code == status, r.text
    return r.json().get("changes")


def difference(client, old, new, x, **more):
    where = {k: x[k] for k in ("path", "line", "old_path", "old_line")}
    r = client.get(
        f"{API}/code/{new['id']}/difference", params={"before": old["id"], **where, **more}
    )
    assert r.status_code == 200, r.text
    return [(x["mark"], x["old"], x["new"], x["text"].strip()) for x in r.json()]


@pytest.fixture
def older(client, code):
    x = send(client, folder(OLDER), version="0.9")
    yield x
    client.delete(f"{API}/code/{x['id']}")


def test_what_has_changed(client, code, older):
    found = {(x["what"], x["name"]): x for x in changes(client, older, code)}
    assert {k: x["kind"] for k, x in found.items()} == {
        ("constant", "FCW_TTC_EARLY"): "changed", ("constant", "FCW_SPEED_CROSSING"): "added",
        ("function", "Fcw_HasFault"): "changed", ("function", "Fcw_MainFunction"): "changed",
        ("function", "Fcw_CheckTurn"): "removed", ("function", "Fcw_CheckSide"): "added",
        ("function", "Acc_MainFunction"): "changed",
    }, "and not the comment in Aeb.c"  # fmt: skip
    x = found["constant", "FCW_TTC_EARLY"]
    assert (x["old_value"], x["value"]) == ("(2.7f)", "(3.0f)")
    x = found["function", "Fcw_HasFault"]
    assert (x["added"], x["removed"]) == (1, 5)
    assert {"RadarFailed", "CameraFailed"} <= set(x["names"])
    lines = difference(client, older, code, x)
    assert ("-", 10, None, "if (Sensors->RadarFailed && Sensors->CameraFailed)") in lines
    assert (
        "+",
        None,
        10,
        "return (boolean)(Sensors->RadarFailed || Sensors->CameraFailed);",
    ) in lines
    assert lines[0][0] == " " and lines[-1] == (" ", 15, 11, "}")
    gone = difference(client, older, code, found["function", "Fcw_CheckTurn"])
    assert {x[0] for x in gone} == {"-"} and gone[0][1] == 39
    # A constant is shown with the lines around it, and the numbers jump over what is the same.
    lines = difference(client, older, code, found["constant", "FCW_TTC_EARLY"])
    assert [x[0] for x in lines].count("-") == 1 and len(lines) < 14
    whole = difference(client, older, code, found["function", "Fcw_HasFault"], whole=True)
    assert len(whole) > len(lines) and any("Rte_Read_RP_Fusion" in x[3] for x in whole)
    # The other way round, and with itself
    back = {(x["what"], x["name"]): x["kind"] for x in changes(client, code, older)}
    assert back["function", "Fcw_CheckTurn"] == "added"
    assert changes(client, code, code) == []


def test_only_versions_of_the_same_project(client, code):
    other = send(client, folder(SOFTWARE), project="Other")
    changes(client, other, code, 400)
    changes(client, {"id": "nothing"}, code, 404)
    client.delete(f"{API}/code/{other['id']}")


def test_changes_in_moved_and_strange_files(client):
    big = "int F(void)\n{\n  return 1;\n}\n"
    old = {
        "a/Old/Moved.c": big + "int Goes(void)\n{\n  return 2;\n}\n",
        "a/To.c": "int x;\n", "a/Same.c": "// one\nint y = 3;\n", "a/Gone.c": "int g;\n",
        "a/notes.txt": "first\nsecond\n", 
        "a/T.h": "#define A 1\n#define A 2\nstruct { int a; } S;\n",
        "a/S.c": 'const char *Url = "http://a"; // x\n',
    }  # fmt: skip
    new = {
        "a/New/Moved.c": big.replace("1", "4"),
        "a/To.c": "int x;\nint Goes(void)\n{\n  return 5;\n}\n", "a/Came.c": "int c;\n",
        "a/Same.c": "/* two\n   lines */\nint  y = 3;\n",
        "a/notes.txt": "first\nthird\n", 
        "a/T.h": "#define A 1\n#define A 3\nstruct { int b; } S;\n",
        "a/S.c": 'const char *Url = "http://b"; // x\n',
    }  # fmt: skip
    a, b = (send(client, [(p, t.encode()) for p, t in x.items()], project="Moves", version=v)
            for x, v in ((old, "2.9"), (new, "2.10")))  # fmt: skip
    found = {(x["what"], x["name"]): x for x in changes(client, a, b)}
    told = {k: (x["kind"], x["old_path"], x["path"]) for k, x in found.items()}
    assert told["function", "F"] == ("changed", "Old/Moved.c", "New/Moved.c")
    assert told["function", "Goes"] == ("changed", "Old/Moved.c", "To.c")
    assert told["file", "Gone.c"] == ("removed", "Gone.c", "")
    assert told["file", "Came.c"] == ("added", "", "Came.c")
    assert told["file", "notes.txt"][0] == told["file", "T.h"][0] == "changed"
    assert ("file", "Same.c") not in told
    x = found["constant", "A"]
    assert (x["old_value"], x["value"]) == ("1 or 2", "1 or 3")
    assert any("http://b" in (x["value"] + " ".join(x["names"])) or x["name"] in ("Url", "S.c")
               for x in found.values()), "a text is no comment"  # fmt: skip
    with session_scope() as s:
        x = s.get_one(CodeVersion, b["id"])
        assert [o.version for o in code_changes.before(s, x)] == ["2.9"], "2.10 is after 2.9"
    for x in (a, b):
        client.delete(f"{API}/code/{x['id']}")


def test_the_assistant_compares_versions(client, drives, code, older, endpoint, allowed):
    m = drives["country_road"]
    rule = [{"place": line("Fcw/Fcw.c", "RadarFailed ||"), "formula": f"{x} == 1"}
            for x in ("Radar_Fail", "Cam_Fail")]  # fmt: skip
    endpoint.says(
        action("compare_code"),
        action("compare_code", text="RadarFailed", value="0.9"),
        action("compare_code", value="7"),
        action("check_rule", text="FCW_Status == 5", value="before", checks=rule),
        FINISH, report(),
    )  # fmt: skip
    a = run(client, m, ask(client, m, code=code["id"], question="It worked with 0.9"))
    every, some, wrong, checked = a["steps"]
    assert "7 changes from version 0.9 to" in every["text"]
    assert "constant FCW_TTC_EARLY changed: (2.7f) → (3.0f)" in every["text"]
    assert "- 10:   if (Sensors->RadarFailed && Sensors->CameraFailed)" in every["text"]
    assert "RadarFailed is S" in every["text"] and "Radar_Fail" in every["text"]
    assert every["compared"] == {"id": older["id"], "version": "0.9", "of": code["id"]}
    assert "FCW_TTC_EARLY" not in some["text"] and "Fcw_HasFault" in some["text"]
    assert some["detail"] == "since 0.9, RadarFailed"
    assert "There is no version “7”, only 0.9." in wrong["text"]
    # Its line was only seen in the comparison, and that is enough.
    assert checked["rule"]["origin"] == "before" and checked["rule"]["state"] == "differs"
    assert "Other versions of it, the one right before first: 0.9." in endpoint.question(0)
    assert client.delete(f"{API}/code/{older['id']}").status_code == 204
    a = client.get(f"{API}/measurements/{m}/ai/analyses/{a['id']}").json()
    assert a["steps"][0]["text"] == code_in_answers.DELETED and a["steps"][0]["compared"] is None
    assert a["steps"][3]["rule"]["checks"][0]["code"], "the version that is still there"


# ---------------------------------------------------------------- one import for several workspaces


def listed(b, w):
    r = b.get(f"{API}/code", params={"workspace": w})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture
def two(entra):  # noqa: F811
    """Ann can edit both. Bob can edit the second one, and Carla can only view it."""
    (ann, _), (bob, bob_name), (carla, carla_name) = (person(x) for x in ("Ann", "Bob", "Carla"))
    home, target = create(ann, "Software"), create(ann, "Drives")
    share(ann, target, bob_name, True)
    share(ann, target, carla_name)
    x = send(ann, folder(SOFTWARE), params={"workspace": home})
    yield ann, bob, carla, home, target, x
    for w in (home, target):
        ann.delete(f"{API}/workspaces/{w}")


def test_a_project_for_two_workspaces(two):
    ann, bob, carla, home, target, x = two
    where = f"{API}/code/{x['id']}"
    assert listed(bob, target) == [] and bob.get(f"{where}/paths").status_code == 404
    assert bob.put(f"{where}/shares/{target}").status_code == 404, "not even that it exists"
    assert ann.put(f"{where}/shares/{home}").status_code == 400
    for _ in range(2):  # a second time changes nothing
        assert ann.put(f"{where}/shares/{target}").status_code == 204
    (own,) = listed(ann, home)
    assert own["can_edit"] and own["shared_with"] == [{"id": target, "name": "Drives"}]

    (seen,) = listed(bob, target)
    assert (seen["id"], seen["home"]["name"]) == (x["id"], "Software")
    assert not seen["can_edit"] and seen["shared_with"] == []
    assert "Fcw/Fcw.c" in bob.get(f"{where}/paths").json()
    # He can read it, but not change it.
    body = {"name": "Ttc", "path": "", "signal_name": "AEB_TTC", "group": ""}
    assert bob.put(f"{where}/links", json=body).status_code == 403
    assert bob.delete(where).status_code == 403
    assert bob.get(f"{API}/code", params={"workspace": home}).status_code == 404
    # Who can only view the second one sees nothing.
    assert carla.get(f"{API}/code", params={"workspace": target}).status_code == 403
    assert carla.get(f"{where}/paths").status_code == 404
    assert carla.delete(f"{where}/shares/{target}").status_code == 404

    # Later versions come by themselves, and another project does not.
    newer = send(ann, folder(OLDER), version="1.1", params={"workspace": home})
    other = send(ann, folder(OLDER), project="Secret", params={"workspace": home})
    assert {v["version"] for v in listed(bob, target)} == {"1.0", "1.1"}
    assert bob.get(f"{API}/code/{other['id']}/paths").status_code == 404
    assert changes(bob, x, newer)

    # Bob can stop it for his workspace.
    assert bob.delete(f"{where}/shares/{target}").status_code == 204
    assert listed(bob, target) == [] and bob.get(f"{where}/paths").status_code == 404
    assert len(listed(ann, home)) == 3


def renamed(client, x, project, version, status=200):
    body = {"project": project, "version": version}
    r = client.put(f"{API}/code/{x['id']}/name", json=body)
    assert r.status_code == status, r.text
    return r.json()


def test_a_project_and_a_version_can_be_renamed(client, code):
    newer = send(client, [("Assist/a.c", b"int a;")], version="2.0")
    other = send(client, [("Other/a.c", b"int a;")], project="Other")
    x = renamed(client, code, "  Assist   ECU ", code["version"])
    assert (x["project"], x["version"], x["files"]) == ("Assist ECU", "1.0", code["files"])
    names = {(v["project"], v["version"]) for v in client.get(f"{API}/code").json()}
    assert names == {("Assist ECU", "1.0"), ("Assist ECU", "2.0"), ("Other", "1.0")}
    assert renamed(client, newer, "Assist ECU", "2.1")["version"] == "2.1"
    assert client.get(f"{API}/code/{newer['id']}/paths").json() == ["a.c"]
    assert "already" in renamed(client, newer, "Assist ECU", "1.0", 409)["detail"]
    assert "already" in renamed(client, other, "Assist ECU", "3.0", 409)["detail"]
    renamed(client, other, " ", "1.0", 400)
    assert renamed(client, other, "other", "1.0")["project"] == "other"


def test_a_stopped_import_does_not_block_a_name(client, code):
    for project, version in (("Brake", "1.0"), ("Brake", "9"), ("Assist", "3"), ("Assist", "4")):
        client.post(f"{API}/code", json={"project": project, "version": version})
    assert renamed(client, code, "Assist", "3")["version"] == "3"
    with session_scope() as s:
        here = CodeVersion.workspace_id == code["home"]["id"], CodeVersion.project == "Assist"
        left = s.scalars(select(CodeVersion.version).where(*here))
        assert sorted(left) == ["3", "4"], "another import can still run"
    assert renamed(client, code, "Brake", "1.0")["project"] == "Brake"
    with session_scope() as s:
        here = select(CodeVersion).where(CodeVersion.workspace_id == code["home"]["id"])
        found = {(v.project, v.version, v.ready) for v in s.scalars(here)}
    assert found >= {("Brake", "1.0", True), ("Brake", "9", False)}
    assert ("Brake", "1.0", False) not in found


def test_what_belongs_to_a_project_gets_its_new_name(two):
    a, b, _, home, target, x = two
    assert a.put(f"{API}/code/{x['id']}/shares/{target}").status_code == 204
    say = {"name": "Fcw_State_en", "path": "", "signal_name": "FCW_Status", "group": ""}
    assert a.put(f"{API}/code/{x['id']}/links", json=say).status_code == 204
    with session_scope() as s:  # of a project with the new name that was deleted
        link = s.scalars(select(CodeLink).where(CodeLink.workspace_id == home)).one()
        same = {"workspace_id": home, "project": "New", "path": "", "group_name": "",
                "by_id": link.by_id}  # fmt: skip
        s.add(CodeLink(**same, name="Fcw_State_en", signal_name="Wrong"))
        s.add(CodeLink(**same, name="Other", signal_name="Kept"))
    renamed(b, x, "New", x["version"], 403)
    renamed(a, x, "New", x["version"])
    (seen,) = [v for v in listed(b, target) if v["id"] == x["id"]]
    assert seen["project"] == "New"
    with session_scope() as s:
        there = s.scalars(select(CodeLink).where(CodeLink.workspace_id == home)).all()
        assert {(k.project, k.name, k.signal_name) for k in there} == {
            ("New", "Fcw_State_en", "FCW_Status"), ("New", "Other", "Kept"),
        }  # fmt: skip


def test_what_other_workspaces_have(two):
    ann, bob, carla, home, target, x = two

    def elsewhere(b, w):
        r = b.get(f"{API}/code/elsewhere", params={"workspace": w})
        return [v["id"] for v in r.json()] if r.status_code == 200 else r.status_code

    assert elsewhere(ann, target) == [x["id"]] and elsewhere(ann, home) == []
    assert elsewhere(bob, target) == [], "he cannot edit where it is"
    assert (elsewhere(carla, target), elsewhere(bob, home)) == (403, 404)
    ann.put(f"{API}/code/{x['id']}/shares/{target}")
    assert elsewhere(ann, target) == [], "it is there now"
    own = create(bob, "Of Bob")
    assert elsewhere(bob, own) == [], "he cannot pass on what is shared with him"
    ann.delete(f"{API}/code/{x['id']}/shares/{target}")
    ann.delete(f"{API}/workspaces/{home}")
    assert elsewhere(ann, target) == [], "it is among the deleted ones"
    bob.delete(f"{API}/workspaces/{own}")


def test_only_who_can_edit_both_can_share(two):
    ann, bob, _, home, target, x = two
    own = create(bob, "Of Bob")
    theirs = send(bob, folder(SOFTWARE), project="Theirs", params={"workspace": own})
    where = f"{API}/code/{theirs['id']}/shares"
    assert bob.put(f"{where}/{home}").status_code == 404
    assert bob.put(f"{where}/{target}").status_code == 204
    # Ann can edit where it is used, and that does not let her pass it on.
    assert ann.put(f"{where}/{home}").status_code == 403
    # Nobody but the server changes the examples.
    assert bob.put(f"{where}/{EXAMPLES}").status_code in (403, 404)
    bob.delete(f"{API}/workspaces/{own}")
    assert [v["project"] for v in listed(ann, target)] == [], "it is among the deleted ones"


def test_a_deleted_project_is_not_shared_any_more(two):
    ann, bob, _, home, target, x = two
    assert ann.put(f"{API}/code/{x['id']}/shares/{target}").status_code == 204
    assert ann.delete(f"{API}/code/{x['id']}").status_code == 204
    send(ann, folder(SOFTWARE), params={"workspace": home})
    assert listed(bob, target) == [], "another one with the same name is not"


def test_questions_with_shared_code(client, drives, entra, endpoint, allowed):  # noqa: F811
    (ann, _), m = person("Ann"), drives["country_road"]
    with session_scope() as s:
        before = s.get_one(Measurement, m).workspace_id
        home, target = create(ann, "Software"), create(ann, "Drives")
        s.get_one(Measurement, m).workspace_id = target
    try:
        x = send(ann, folder(SOFTWARE), params={"workspace": home})
        body = {"question": "Why?", "code": x["id"]}
        where = f"{API}/measurements/{m}/ai/analyses"
        assert ann.post(where, json=body).status_code == 400
        ann.put(f"{API}/code/{x['id']}/shares/{target}")
        endpoint.says(action("read_code", text="Fcw_HasFault"), FINISH, report())
        a = ann.post(where, json=body).json()
        while a["state"] == "running":
            a = ann.post(f"{where}/{a['id']}/next").json()
        assert "RadarFailed" in a["steps"][0]["text"], a
        # Ann can edit both, so she still sees it. The people of the second workspace do not.
        ann.delete(f"{API}/code/{x['id']}/shares/{target}")
        with session_scope() as s:
            kept, version = s.get_one(Analysis, a["id"]), s.get_one(CodeVersion, x["id"])
            bob = User(id="b" * 32, display_name="B", tenant_id="", object_id="b", username="b")
            s.add(bob)
            s.flush()
            assert source_code.hidden(s, bob, kept) == source_code.NOT_YOURS
            s.add(WorkspaceMember(workspace_id=target, user_id=bob.id, can_edit=True))
            s.flush()
            assert source_code.hidden(s, bob, kept) == source_code.NOT_SHARED
            editor = s.get_one(User, s.get_one(Workspace, home).created_by_id)
            source_code.share(s, editor, version, target)
            assert source_code.hidden(s, bob, kept) == ""
            # The code goes for good with its workspace, also in the answers of the other one.
            cleanup.remove_all_of(s, s.get_one(Workspace, home))
            assert kept.steps[0]["text"] == code_in_answers.DELETED
            s.rollback()
    finally:
        with session_scope() as s:
            s.get_one(Measurement, m).workspace_id = before


# ---------------------------------------------------------------- several projects in one question


BODY = {
    "Fcw/Fcw.c": """#include "Lamp.h"
static uint8 Fcw_State_en = LAMP_OFF;
void Lamp_Main(void)
{
  if (Aeb_IsAllowed(Level_en)) { Fcw_State_en = LAMP_ON; }
}
""",
    "Lamp.h": "#define LAMP_OFF 0\n#define LAMP_ON 1\n#define FCW_TTC_EARLY (9.9f)\n",
}


@pytest.fixture
def lamps(client, code):
    """Another control unit, with a file and a variable that have the same names as in the first"""
    x = send(client, [(f"body/{p}", t.encode()) for p, t in BODY.items()], "Body control", "7")
    yield x
    client.delete(f"{API}/code/{x['id']}")


def test_several_projects_are_like_folders(client, code, lamps):
    one, two = (get_storage().code_path(x["id"]) for x in (code, lamps))
    both = Several((("Assist", one), ("Body", two)))
    found = source_code.search(both, "Fcw_State_en")
    assert {x.path.partition("/")[0] for x in found.places} == {"Assist", "Body"}
    assert ("Body/Fcw/Fcw.c", "Lamp_Main") in {(x.path, x.function) for x in found.places}
    # Who calls a function can be in the other repository.
    x = source_code.read(both, "Aeb_IsAllowed", 5000)
    assert x.path == "Assist/Aeb/Aeb.c" and "ASSIST_ACTIVE" in {n for n, *_ in x.constants}
    assert ("Lamp_Main", "Body/Fcw/Fcw.c:5") in x.callers
    x = source_code.read(both, "Body/Fcw/Fcw.c:5", 5000)
    assert x.function == "Lamp_Main" and ("LAMP_ON", "1", "Body/Lamp.h:2") in x.constants
    assert source_code.read(both, "Lamp.h:1", 5000).path == "Body/Lamp.h", "only one has it"
    with pytest.raises(ServiceError, match="Which one: Assist/Fcw/Fcw.c, Body/Fcw/Fcw.c"):
        source_code.read(both, "Fcw.c:1", 5000)
    every = source_code.setters(both, "Fcw_State_en").rows
    own = source_code.setters(both, "Fcw_State_en in Body/Fcw/Fcw.c").rows
    alone = source_code.setters(one, "Fcw_State_en").rows
    assert len(every) == len(alone) + 1 and [x.write.value for x in own] == ["LAMP_ON"]
    assert [x.number for x in every] == list(range(1, len(every) + 1))
    assert source_code.line_of(both, "Body/Lamp.h", 1) == "#define LAMP_OFF 0"
    similar = source_code.search(both, "FCW_Early_TTC").similar
    assert similar["FCW_Early_TTC"].count("FCW_TTC_EARLY") == 1, "each name once"


def test_one_question_about_several_projects(client, drives, code, older, lamps, endpoint, allowed):
    m = drives["country_road"]
    radar = line("Fcw/Fcw.c", "RadarFailed ||")
    endpoint.says(
        action("read_code", text="Fcw_HasFault"),
        action("find_in_code", text="Fcw_State_en"),
        action("compare_code"),
        action("compare_code", value="Assist 0.9", text="RadarFailed"),
        action("compare_code", value="Body_control 3"),
        lambda: action("check_logic", start_s=62, checks=[
            {"place": f"Assist/{radar}", "formula": "Radar_Fail == 1"}]),
        FINISH,
        report(causes=[{"title": "The radar", "likelihood": "high", "evidence": ["E6"],
                        "area": "software", "places": [f"Assist/{radar}"]}]),
    )  # fmt: skip
    more = [lamps["id"]]
    a = run(client, m, ask(client, m, code=code["id"], more_code=more, question="Why?"))
    assert a["state"] == "done", a["error"]
    assert [a["code"]["folder"], *(x["folder"] for x in a["code"]["others"])] == [
        "Assist", "Body_control"]  # fmt: skip
    first = endpoint.question(0)
    assert "Source code: Body control, version 7, in the folder Body_control/." in first
    assert "the one right before first: Assist 0.9." in first
    read, found, only, some, wrong, checked = a["steps"]
    assert read["places"][0]["path"] == "Assist/Fcw/Fcw.c"
    # The code of Assist says which signal it is. That says nothing about the other project.
    assert "RadarFailed is S" in read["text"].replace(" in Assist/", "")
    assert "Body_control/Fcw/Fcw.c, in Lamp_Main" in found["text"]
    assert "Fcw_State_en in Assist/" in found["text"]
    assert only["compared"]["of"] == code["id"], "only one of them has another version"
    assert some["places"][0]["path"] == "Assist/Fcw/Fcw.c"
    assert "in Assist from version 0.9 to 1.0" in some["text"]
    assert "There is no version “Body_control 3”, only Assist 0.9." in wrong["text"]
    assert checked["logic"][0]["code"].startswith("return (boolean)(Sensors->RadarFailed")
    path, number = radar.split(":")
    place = {"path": f"Assist/{path}", "line": int(number)}
    assert a["result"]["causes"][0]["places"] == [place]

    # Nothing of it stays when one of them is deleted, also not when it is the second one.
    assert client.delete(f"{API}/code/{lamps['id']}").status_code == 204
    a = client.get(url(m, a["id"])).json()
    assert a["code"]["hidden"] == code_in_answers.DELETED
    with session_scope() as s:
        x = s.get_one(Analysis, a["id"])
        assert "Sensors->RadarFailed" not in json.dumps([x.steps, x.result])


def test_which_projects_go_together(
    client, drives, code, older, lamps, endpoint, allowed, monkeypatch
):
    m = drives["country_road"]

    def refused(*ids):
        body = {"question": "Why?", "code": ids[0], "more_code": ids[1:]}
        r = client.post(f"{API}/measurements/{m}/ai/analyses", json=body)
        assert r.status_code in (400, 404), r.text
        return r.json()["detail"]

    assert "one version of each project" in refused(code["id"], older["id"])
    assert refused(code["id"], "c" * 32)
    same = send(client, [("x/a.c", b"int a;")], "Body-control!", "1")
    monkeypatch.setattr(source_code, "MOST_TOGETHER", 2)
    assert "can use 2 projects" in refused(code["id"], lamps["id"], same["id"])
    monkeypatch.undo()
    monkeypatch.setattr(get_settings(), "ai_source_code", "all")
    third = send(client, [("x/a.c", b"int a;")], "Body(control", "1")
    with session_scope() as s:
        user = s.get_one(CodeVersion, code["id"]).added_by
        ids, where = [lamps["id"], third["id"], lamps["id"]], code["home"]["id"]
        kept = source_code.for_question(s, user, ids, where)
        folders = [x["folder"] for x in code_in_answers.chosen({"code": kept})]
        assert folders == ["Body_control", "Body_control_2"], "each one once, with its own folder"
    for x in (same, third):
        client.delete(f"{API}/code/{x['id']}")


def test_links_count_in_their_project(client, drives, code, lamps):
    with session_scope() as s:
        x = s.get_one(CodeVersion, code["id"])
        found = code_links.of_recording(
            s, x, get_storage().code_path(x.id), [drives["country_road"]]
        )
        every = code_links.within("Assist", found)
    everywhere = next(x for x in found if not x.path)
    where = everywhere.name, "Assist/any/File.c", everywhere.function
    assert code_links.of(every, *where).signal == everywhere.signal
    assert code_links.of(every, everywhere.name, "Body/any/File.c", everywhere.function) is None
    assert all(x.place.startswith("Assist/") for x in every if x.place)


def test_a_conversation_has_the_code_only_as_long_as_it_is_there(
    client, drives, code, endpoint, allowed
):
    m = drives["country_road"]
    endpoint.says(action("read_code", text="Fcw_HasFault"), FINISH, report())
    a = run(client, m, ask(client, m, code=code["id"]))
    asked = len(endpoint.asked)
    cause = {"title": "Radar", "likelihood": "high", "evidence": ["E1"], "area": "software"}
    path = a["steps"][0]["places"][0]
    endpoint.says(FINISH, report(causes=[cause | {"places": [f"{path['path']}:{path['line']}"]}]))
    b = run(client, m, ask(client, m, question="Which line?", after=a["id"]))
    assert "Sensors->RadarFailed" in endpoint.question(asked) and b["code"]["id"] == code["id"]
    assert b["result"]["causes"][0]["places"], "the lines were read before"
    assert "Sensors->RadarFailed" in b["steps"][0]["text"]
    with session_scope() as s:
        # With other code, the lines are not told.
        one, two = s.get_one(Analysis, a["id"]), s.get_one(Analysis, b["id"])
        assert "Sensors->" in told.steps_of(s, one.user, two, [one])[0]["text"]
        two.context = {k: x for k, x in two.context.items() if k != "code"}
        steps = told.steps_of(s, one.user, two, [one])
        assert "cannot use" in steps[0]["text"] and steps[0]["places"] == []
        s.rollback()
    with session_scope() as s:
        code_in_answers.forget(s, s.get_one(CodeVersion, code["id"]))
        s.flush()
        for x in (a, b):
            assert "Sensors->" not in str(s.get_one(Analysis, x["id"]).steps)
        s.rollback()
    # When it was deleted, the conversation can still go on.
    assert client.delete(f"{API}/code/{code['id']}").status_code == 204
    endpoint.says(FINISH, report())
    c = run(client, m, ask(client, m, after=b["id"]))
    assert c["state"] == "done" and c["code"] is None
    client.delete(url(m, a["id"]), params={"conversation": True})
