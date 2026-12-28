"""Source code: what is found in it, who may see it, and how the assistant debugs with it."""

import io
import json
import zipfile
from pathlib import Path

import pytest
from conftest import API, upload_ready
from test_assistant import FINISH, action, ask, report, run, step, url
from test_auth import entra, sign_in  # noqa: F401
from test_workspaces import create, person, share

from app.core.config import get_settings
from app.core.db import session_scope
from app.domain.models import Analysis, CodeVersion, Measurement
from app.processing import code_scan
from app.services import kept_analyses, source_code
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
    assert (code["files"], code["skipped"]) == (9, {}) and code["functions"] == 10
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
    assert "is there already" in send(client, [], status=409)["detail"]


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
    for name in ("roadworks", "country_road"):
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
    assert a["code"] == {"id": code["id"], "project": "Assist", "version": "1.0", "hidden": ""}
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
    assert r.status_code == 403 and "Ask an administrator" in r.json()["detail"]
    monkeypatch.setattr(get_settings(), "ai_source_code", "server")
    monkeypatch.setattr(source_code.ai_tokens, "in_use", lambda _cookie: object())
    r = client.post(url(blf["id"]), json={"question": "Why?", "code": code["id"]})
    assert r.status_code == 403 and "token of the server" in r.json()["detail"]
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
    assert a["code"]["hidden"] == source_code.DELETED
    assert a["steps"][2]["text"] == source_code.DELETED and a["steps"][2]["places"]
    assert a["result"]["logic"][0]["state"] == "false"
    with session_scope() as s:
        x = s.get_one(Analysis, a["id"])
        assert "AesState" not in json.dumps([x.steps, x.result]), "also not in the database"
        assert s.get(CodeVersion, code["id"]) is None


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
