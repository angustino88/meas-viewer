"""The workspace “Examples”, which everyone can view and nobody can change."""

import shutil
from pathlib import Path

import pytest
from conftest import API, signals_by_name, wait_for
from fake_ai import endpoint  # noqa: F401
from sqlalchemy import func, select
from test_admin import root, team_of  # noqa: F401
from test_assistant import FINISH, action
from test_auth import entra  # noqa: F401
from test_workspaces import WS, add, me, person

from app.core.config import get_settings
from app.core.db import session_scope
from app.domain.models import Job, JobState, Measurement, Status, User, Workspace
from app.services import cleanup, examples, jobs, maintenance, usage
from app.services.workspaces import EXAMPLES
from app.storage.local import get_storage

pytestmark = pytest.mark.usefixtures("entra")

FILES = (
    *("vehicle.blf", "vehicle.avi", "vehicle.dbc"),
    *("diagnostics.blf", "diagnostics_names.csv", "diagnostics_gateway.cdd"),
    *("diagnostics_ethernet.blf", "diagnostics_ethernet_names.csv"),
)
SOFTWARE = Path(__file__).parents[2] / "docs" / "example" / "software" / "driver-assistance"
OLDER = SOFTWARE.with_name("driver-assistance-2.3")
RECORDINGS = {x for x in FILES if x.endswith(".blf")}


def busy():
    with session_scope() as s:
        waiting = Job.state.in_([JobState.QUEUED, JobState.RUNNING])
        ours = select(Measurement.id).where(Measurement.workspace_id == EXAMPLES)
        return s.scalar(select(func.count()).where(waiting, Job.measurement_id.in_(ours)))


def fill():
    examples.fill()
    wait_for(lambda: not busy(), timeout=90)


def remove():
    with session_scope() as s:
        if (w := s.get(Workspace, EXAMPLES)) is None:
            return
        running, files = cleanup.remove_all_of(s, w)
    for job in running:
        jobs.dispatch(job)
    for path in files:
        path.unlink(missing_ok=True)


@pytest.fixture(scope="module")
def folder(client, samples, tmp_path_factory):
    """As docs/example, but small. The other tests do not see the workspace."""
    folder = tmp_path_factory.mktemp("example")
    for name in FILES:
        shutil.copy(samples / name, folder)
    for x in (SOFTWARE, OLDER):
        shutil.copytree(x, folder / "software" / x.name)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(get_settings(), "examples", True)
        patch.setattr(examples, "FOLDER", folder)
        fill()
        yield folder
    remove()


@pytest.fixture
def ann(folder):
    return person("Ann")[0]


def listed(b):
    rows = b.get(f"{API}/measurements").json()
    return {m["filename"]: m for m in rows if m["workspace_id"] == EXAMPLES}


def test_everyone_sees_them(ann):
    first, *_, last = ann.get(WS).json()
    assert first["id"] == me(ann), "the page begins with the own recordings"
    assert not first["examples"]
    assert (last["id"], last["name"], last["role"]) == (EXAMPLES, "Examples", "view")
    assert last["examples"] and not last["mine"] and last["recordings"] == len(RECORDINGS)
    found = listed(ann)
    assert set(found) == RECORDINGS
    for m in found.values():
        assert m["status"] == "READY" and m["keep"] and not m["mine"]
        assert m["expires_at"] is None and m["uploaded_by"] == "Meadas"
    assert ann.get(f"{API}/storage/usage").json()["own_bytes"] == 0


def test_all_that_belongs_together_is_there(ann):
    found = listed(ann)
    vehicle = found["vehicle.blf"]
    assert vehicle["video"]["filename"] == "vehicle.avi"
    assert "VehicleSpeed" in {name for _, name in signals_by_name(ann, vehicle["id"])}
    names = {
        x: {y["filename"] for y in ann.get(f"{API}/measurements/{m['id']}/names").json()}
        for x, m in found.items()
    }
    assert names == {
        "vehicle.blf": set(),
        "diagnostics.blf": {"diagnostics_names.csv", "diagnostics_gateway.cdd"},
        "diagnostics_ethernet.blf": {"diagnostics_ethernet_names.csv"},
    }
    assert ann.post(f"{API}/measurements/{vehicle['id']}/open").status_code == 200


def test_nobody_can_change_or_delete_them(ann, root, samples):  # noqa: F811
    m = f"{API}/measurements/{listed(ann)['vehicle.blf']['id']}"
    w = f"{WS}/{EXAMPLES}"
    mine, name = add(root, samples), person("Bob")[1]
    for b in (ann, root):
        # As an administrator who has chosen it, see deps.Listed
        assert b.get(WS, params={"also": EXAMPLES}).json()[-1]["role"] == "view"
        assert b.delete(m).status_code == 403
        for change in ({"keep": False}, {"shared": True}, {"workspace_id": me(b)}):
            assert b.patch(m, json=change).status_code == 403, change
        for what in ("delete", "move", "release", "check", "folder"):
            body = {"ids": [m.rsplit("/", 1)[-1]], "action": what, "workspace_id": me(b)}
            assert b.post(f"{API}/measurements/bulk", json=body).json()["done"] == [], what
        assert b.delete(f"{m}/video").status_code == 403
        assert b.delete(w).status_code == 403
        assert b.patch(w, json={"name": "Mine"}).status_code == 403
        assert b.put(f"{w}/link", json={"access": "edit"}).status_code == 403
        body = {"username": name, "can_edit": True}
        assert b.put(f"{w}/members", json=body).status_code == 403
        body = {"filename": "x.blf", "size_bytes": 10, "workspace_id": EXAMPLES}
        assert b.post(f"{API}/measurements/uploads", json=body).status_code == 403
        r = b.post(f"{API}/folders", params={"workspace": EXAMPLES}, json={"name": "x"})
        assert r.status_code == 403
        for x in b.get(f"{API}/databases", params={"workspace": EXAMPLES}).json():
            assert b.delete(f"{API}/databases/{x['id']}").status_code == 403
    r = root.put(f"{API}/admin/workspaces/{EXAMPLES}/team", json={"team_id": team_of(ann)})
    assert r.status_code == 403
    assert root.patch(mine, json={"workspace_id": EXAMPLES}).status_code == 403
    assert set(listed(ann)) == RECORDINGS


def test_they_are_not_people_or_work_of_anybody(ann, root):  # noqa: F811
    found = root.get(f"{API}/admin/report").json()
    assert EXAMPLES not in {x["id"] for x in found["workspaces"] + found["people"]}
    assert root.get(f"{API}/people", params={"q": "meadas"}).json() == []
    with session_scope() as s:
        assert EXAMPLES not in usage.uploads(s, 30)
        assert not s.get(User, EXAMPLES).active


def test_they_stay(ann):
    before = {k: m["id"] for k, m in listed(ann).items()}
    with session_scope() as s:
        for m in s.scalars(select(Measurement).where(Measurement.workspace_id == EXAMPLES)):
            m.last_opened_at = m.last_opened_at.replace(year=2000)
    maintenance.run()
    fill()
    assert {k: m["id"] for k, m in listed(ann).items()} == before, "links to them still work"


def test_what_is_missing_or_changed_comes_again(ann, folder, samples):
    before = {k: m["id"] for k, m in listed(ann).items()}
    with session_scope() as s:
        s.get(Measurement, before["diagnostics.blf"]).status = Status.FAILED
        s.delete(s.get(Measurement, before["vehicle.blf"]).video)
    fill()
    after = listed(ann)
    assert after["vehicle.blf"]["id"] == before["vehicle.blf"]
    assert after["vehicle.blf"]["video"]["filename"] == "vehicle.avi"
    assert after["diagnostics.blf"]["id"] != before["diagnostics.blf"]
    assert after["diagnostics.blf"]["status"] == "READY"

    # A new version of Meadas: one recording is gone, and a DBC file has changed
    (folder / "diagnostics_ethernet.blf").unlink()
    (folder / "diagnostics_ethernet_names.csv").unlink()
    path = folder / "vehicle.dbc"
    path.write_bytes(path.read_bytes().replace(b"VehicleSpeed", b"SpeedOfVehicle"))
    old = [x["id"] for x in ann.get(f"{API}/databases", params={"workspace": EXAMPLES}).json()]
    fill()
    now = listed(ann)
    assert set(now) == {"vehicle.blf", "diagnostics.blf"}
    names = {x for _, x in signals_by_name(ann, now["vehicle.blf"]["id"])}
    assert "SpeedOfVehicle" in names and "VehicleSpeed" not in names
    assert now["vehicle.blf"]["video"]["filename"] == "vehicle.avi"
    (new,) = ann.get(f"{API}/databases", params={"workspace": EXAMPLES}).json()
    assert [new["id"]] != old
    assert not any(get_storage().database_path(x).exists() for x in old)


def software(b):
    return b.get(f"{API}/code", params={"workspace": EXAMPLES}).json()


def test_everyone_can_read_the_source_code(ann, root):  # noqa: F811
    x, older = software(ann)
    assert (x["project"], x["version"], x["by"]) == ("Driver assistance", "2.4.1", "Meadas")
    code = f"{API}/code/{x['id']}"
    assert "Fcw/Fcw.c" in ann.get(f"{code}/paths").json()
    assert ann.get(f"{code}/search", params={"text": "Fcw_State_en"}).json()["places"]
    assert "Fcw_HasFault" in ann.get(f"{code}/file", params={"path": "Fcw/Fcw.c"}).json()["text"]
    for b in (ann, root):
        assert b.delete(code).status_code == 403
        about = {"project": "Mine", "version": "1"}
        r = b.post(f"{API}/code", params={"workspace": EXAMPLES}, json=about)
        assert r.status_code == 403
    fill()
    assert software(ann) == [x, older], "links to it still work"


def test_everyone_can_ask_about_the_source_code(ann, endpoint, monkeypatch):  # noqa: F811
    (x, _), m = software(ann), listed(ann)["vehicle.blf"]["id"]
    all_of_them, body = f"{API}/measurements/{m}/ai/analyses", {"question": "Why?", "code": x["id"]}
    r = ann.post(all_of_them, json=body)
    assert r.status_code == 403 and "Contact an administrator" in r.json()["detail"]
    monkeypatch.setattr(get_settings(), "ai_source_code", "server")
    endpoint.says(action("read_code", text="Fcw_HasFault"), FINISH, {"summary": "So"})
    a = ann.post(all_of_them, json=body).json()
    while a["state"] == "running":
        a = ann.post(f"{all_of_them}/{a['id']}/next").json()
    assert a["state"] == "done" and a["code"]["hidden"] == "", a["error"]
    assert "RadarFailed" in a["steps"][0]["text"]
    other = person("Dora")[0].get(f"{all_of_them}/{a['id']}").json()
    assert "RadarFailed" in other["steps"][0]["text"], "it is for everybody"
    assert ann.delete(f"{all_of_them}/{a['id']}").status_code == 204


def test_source_code_that_has_changed_comes_again(ann, folder):
    before, older = software(ann)
    assert (before["version"], older["version"]) == ("2.4.1", "2.3")
    path = folder / "software" / SOFTWARE.name / "Fcw" / "Fcw.c"
    path.write_text(path.read_text().replace("||", "&&"))
    fill()
    now, same = software(ann)
    assert same["id"] == older["id"] and now["id"] != before["id"]
    assert not get_storage().code_path(before["id"]).exists()
    get_storage().code_path(now["id"]).unlink()  # such as an old backup without it
    fill()
    again, _ = software(ann)
    assert again["id"] != now["id"] and get_storage().code_path(again["id"]).exists()
    shutil.rmtree(folder / "software")
    fill()
    assert software(ann) == [] and listed(ann)


def test_a_server_without_them(ann, monkeypatch, tmp_path):
    monkeypatch.setattr(get_settings(), "examples", False)
    monkeypatch.setattr(examples, "_fill", lambda *_: pytest.fail("It is switched off"))
    examples.fill()
    monkeypatch.setattr(get_settings(), "examples", True)
    monkeypatch.setattr(examples, "FOLDER", tmp_path / "nothing")
    examples.fill()  # only says it in the log
