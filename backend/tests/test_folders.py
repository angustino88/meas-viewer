"""Folders in a workspace, with a color and tags."""

import pytest
from conftest import API, wait_for
from test_auth import entra  # noqa: F401
from test_workspaces import WS, add, create, person, share

from app.core.db import session_scope
from app.domain.models import Folder, Measurement
from app.services import folders

pytestmark = pytest.mark.usefixtures("entra")

URL = f"{API}/folders"


def folder(b, workspace, name="Winter", status=201, **more):
    r = b.post(URL, params={"workspace": workspace}, json={"name": name, **more})
    assert r.status_code == status, r.text
    return r.json()


def names(b, workspace):
    return [x["name"] for x in b.get(URL, params={"workspace": workspace}).json()]


@pytest.fixture
def team(entra):  # noqa: F811
    """The owner, somebody who can edit, somebody who can only look, and a stranger"""
    (ann, _), (ed, ed_name), (vic, vic_name), (eve, _) = map(person, ("Ann", "Ed", "Vic", "Eve"))
    project = create(ann)
    share(ann, project, ed_name, True)
    share(ann, project, vic_name)
    return ann, ed, vic, eve, project


def test_a_folder_has_a_color_and_tags(team):
    ann, ed, vic, eve, project = team
    x = folder(ed, project, " Winter  tests ", color="blue", tags=[" Sweden", "ABS ", "abs", " "])
    assert (x["name"], x["color"], x["tags"]) == ("Winter tests", "blue", ["Sweden", "ABS"])
    assert folder(ann, project, "alpine")["color"] == "grey"
    assert names(vic, project) == ["alpine", "Winter tests"], "everybody there sees them"

    url = f"{URL}/{x['id']}"
    changed = ann.patch(url, json={"color": "red"}).json()
    assert changed == {**x, "color": "red"}, "the others stay as they are"
    assert ann.patch(url, json={"tags": []}).json()["tags"] == []
    assert ann.patch(url, json={"name": "WINTER tests"}).json()["name"] == "WINTER tests"
    assert ann.patch(url, json={"name": "Alpine"}).status_code == 409
    assert ann.patch(url, json={"color": "beige"}).status_code == 422
    folder(ann, project, "winter TESTS", status=409)
    folder(ann, project, "  ", status=400)
    folder(ann, project, "Long tag", status=400, tags=["x" * 31])
    folder(ann, project, "Many tags", status=400, tags=[str(i) for i in range(11)])

    folder(vic, project, "Mine", status=403)
    assert vic.patch(url, json={"color": "red"}).status_code == 403
    assert vic.delete(url).status_code == 403
    assert eve.get(URL, params={"workspace": project}).status_code == 404
    assert eve.patch(url, json={"color": "red"}).status_code == 404
    assert eve.delete(url).status_code == 404
    # In another workspace there can be one with the same name.
    folder(ann, create(ann, "Other"), "alpine")


def test_a_recording_gets_a_new_name(team, samples):
    ann, ed, vic, eve, project = team
    m = add(ann, samples, project)
    before = ann.get(m).json()["filename"]
    end = "." + before.rsplit(".", 1)[-1]

    def named(name, b=ed):
        r = b.patch(m, json={"name": name})
        return r.json()["filename"] if r.status_code == 200 else r.status_code

    assert named("  Brake test,  wet road (2) ") == f"Brake test, wet road (2){end}"
    assert vic.get(m).json()["filename"] == f"Brake test, wet road (2){end}"
    assert named(f"Straße 1.5{end.upper()}") == f"Straße 1.5{end}", "the extension only once"
    assert named("drive.blf") == f"drive.blf{end}", "it stays what it is"
    wrong = ["", "  ", end, "a/b", "..\\a", "a:b", "a\0b", "a\u202eb", "a" * 252]
    assert [named(x) for x in wrong] == [400] * len(wrong)
    assert named("a" * 300) == 422
    assert (named("x", vic), named("x", eve)) == (403, 404)
    assert ann.get(m).json()["filename"] == f"drive.blf{end}"
    ann.patch(m, json={"keep": False})
    assert ann.get(m).json()["filename"] == f"drive.blf{end}", "other changes leave it"
    assert named(before) == before


def test_recordings_in_folders(team, samples):
    ann, ed, vic, _, project = team
    m, x = add(ann, samples, project), folder(ann, project)
    key = m.rsplit("/", 1)[-1]

    def where(b=vic):
        return b.get(m).json()["folder_id"]

    assert where() is None
    assert ed.patch(m, json={"folder_id": x["id"]}).json()["folder_id"] == x["id"]
    assert where() == x["id"]
    ann.patch(m, json={"keep": True})
    assert where() == x["id"], "other changes leave it there"
    assert vic.patch(m, json={"folder_id": ""}).status_code == 403
    assert ed.patch(m, json={"folder_id": ""}).json()["folder_id"] is None

    def bulk(**body):
        r = ed.post(f"{API}/measurements/bulk", json={"ids": [key], **body})
        assert r.status_code == 200, r.text
        return r.json()

    assert bulk(action="folder", folder_id=x["id"])["done"] == [key]
    assert where() == x["id"]
    assert bulk(action="folder", folder_id="gone")["problems"][0]["detail"].startswith(
        "This folder no longer exists"
    )

    # Not one of another workspace, and it does not go along to one.
    other = create(ed, "Of Ed")
    far = folder(ed, other)
    assert ed.patch(m, json={"folder_id": far["id"]}).status_code == 404
    bulk(action="move", workspace_id=project)
    assert where() == x["id"], "it is there already"
    bulk(action="move", workspace_id=other)
    assert where(ed) is None
    bulk(action="move", workspace_id=project, folder_id=x["id"])
    assert where() == x["id"]

    # A recording for everyone does not tell strangers about the folder.
    ann.patch(m, json={"shared": True})
    eve = team[3]
    assert eve.get(m).json()["folder_id"] is None

    assert ed.delete(f"{URL}/{x['id']}").status_code == 204
    assert where() is None and names(ann, project) == []


def test_an_upload_into_a_folder(team, samples):
    ann, _, _, _, project = team
    x = folder(ann, project)
    data = (samples / "sample.asc").read_bytes()
    body = {"filename": "a.asc", "size_bytes": len(data), "workspace_id": project}
    url = f"{API}/measurements/uploads"
    r = ann.post(url, json={**body, "folder_id": x["id"], "fingerprint": "a" * 64})
    key = r.json()["id"]
    m = f"{API}/measurements/{key}"
    assert ann.get(m).json()["folder_id"] == x["id"]
    assert ann.post(url, json={**body, "folder_id": "gone"}).status_code == 404
    # An interrupted one goes on in the folder in which it was started again.
    y = folder(ann, project, "Other")
    r = ann.post(url, json={**body, "folder_id": y["id"], "fingerprint": "a" * 64})
    assert r.json()["id"] == key and ann.get(m).json()["folder_id"] == y["id"]


def test_they_go_with_the_workspace(team):
    ann, ed, _, _, _ = team
    project = create(ann, "Short")
    folder(ann, project)

    def left():
        with session_scope() as s:
            return s.query(Folder).filter_by(workspace_id=project).count()

    assert left() == 1
    assert ann.delete(f"{WS}/{project}").status_code == 202
    assert ann.delete(f"{API}/trash/workspaces/{project}").status_code < 300
    wait_for(lambda: left() == 0)


def test_folders_that_are_like_another_one(team):
    ann, *_, project = team
    own = folder(ann, project, "Own", tags=["Model A", "2.4", "Winter"])["id"]
    whole = folder(ann, project, "All tags", tags=["winter", "2.4", "MODEL A", "Snow"])["id"]
    some = folder(ann, project, "One tag", tags=["Model A", "2.3"])["id"]
    folder(ann, project, "Others", tags=["Model B"])
    plain = folder(ann, project, "No tag")["id"]
    folder(ann, create(ann, "Elsewhere"), "Own", tags=["Model A", "2.4", "Winter"])

    def alike(folder_id):
        with session_scope() as s:
            return folders.alike(s, Measurement(folder_id=folder_id))

    assert alike(own) == {own: folders.SAME, whole: folders.ALL_TAGS, some: folders.ALL_TAGS + 2}
    assert alike(plain) == {plain: folders.SAME}, "no tag is not the same as all tags"
    assert alike(None) == alike("gone") == {}
