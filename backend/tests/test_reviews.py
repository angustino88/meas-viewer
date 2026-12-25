"""Who has looked at the differences of two database files, and what they say about them."""

import pytest
from conftest import API, wait_for
from sqlalchemy import func, select
from test_auth import entra  # noqa: F401
from test_workspaces import create, person, share

from app import samples_network
from app.core.db import session_scope
from app.domain.models import DatabaseComment, DatabaseReview

pytestmark = pytest.mark.usefixtures("entra")

URL = f"{API}/databases/compare/review"


def upload(b, workspace, text, name="a.dbc"):
    r = b.post(
        f"{API}/databases", files={"file": (name, text.encode())}, params={"workspace": workspace}
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


def dbc(b, workspace, signal):
    text = f'VERSION "1"\nBU_: A\nBO_ 1 M: 8 A\n SG_ {signal} : 0|8@1+ (1,0) [0|0] "" A\n'
    return upload(b, workspace, text)


@pytest.fixture
def team(entra):  # noqa: F811
    """The owner, somebody who can edit, somebody who can only look, and a stranger"""
    (ann, _), (ed, ed_name), (vic, vic_name), (eve, _) = map(person, ("Ann", "Ed", "Vic", "Eve"))
    project = create(ann)
    share(ann, project, ed_name, True)
    share(ann, project, vic_name)
    files = {"before": dbc(ann, project, "X"), "after": dbc(ann, project, "Y")}
    return ann, ed, vic, eve, files, project


def show(b, files, **more):
    r = b.get(URL, params=files | more)
    assert r.status_code == 200, r.text
    return r.json()


def test_a_team_reviews_together(team):
    ann, ed, vic, _, files, _ = team
    assert show(vic, files) == {"marks": [], "comments": []}
    r = ann.put(URL, json={**files, "key": "0-0", "reviewed": True})
    assert r.status_code == 200, r.text
    # The first one stays.
    again = ed.put(URL, json={**files, "key": "0-0", "reviewed": True}).json()
    assert [(x["key"], x["by"]) for x in again["marks"]] == [("0-0", "Ann")]
    assert show(vic, files)["marks"] == again["marks"]
    # Another node has other changes, and the other way round is another comparison.
    assert show(ed, files, node="any ESP")["marks"] == []
    swapped = {"before": files["after"], "after": files["before"]}
    assert show(ed, swapped)["marks"] == []
    for _ in range(2):
        gone = ed.put(URL, json={**files, "key": "0-0", "reviewed": False})
        assert gone.status_code == 200 and gone.json()["marks"] == []


def test_comments_have_a_name(team):
    ann, ed, vic, _, files, _ = team
    url = f"{URL}/comments"
    ed.post(url, json={**files, "key": "0-0", "text": " The supplier has confirmed it. "})
    r = ann.post(url, json={**files, "key": "0-0", "text": "Good", "node": "any A"})
    assert r.status_code == 201, r.text
    first, second = r.json()["comments"]
    assert (first["by"], first["text"]) == ("Ed", "The supplier has confirmed it.")
    assert (second["by"], first["can_delete"], second["can_delete"]) == ("Ann", True, True)
    assert [x["can_delete"] for x in show(ed, files)["comments"]] == [True, False]
    assert [x["can_delete"] for x in show(vic, files, node="any A")["comments"]] == [False, False]

    assert ed.delete(f"{url}/{second['id']}").status_code == 403
    assert ed.delete(f"{url}/{first['id']}").status_code == 204
    assert ed.delete(f"{url}/{first['id']}").status_code == 404
    assert [x["text"] for x in show(vic, files)["comments"]] == ["Good"]
    assert ed.post(url, json={**files, "key": "0-0", "text": "  "}).status_code == 400
    assert ed.post(url, json={**files, "key": "", "text": "x"}).status_code == 422


def test_who_can_see_and_change_it(team):
    ann, _, vic, eve, files, _ = team
    mark = {**files, "key": "0-0", "reviewed": True}
    comment = {**files, "key": "0-0", "text": "x"}
    made = ann.post(f"{URL}/comments", json=comment).json()["comments"][0]["id"]
    for b, status in ((vic, 403), (eve, 404)):
        assert b.put(URL, json=mark).status_code == status
        assert b.post(f"{URL}/comments", json=comment).status_code == status
        assert b.delete(f"{URL}/comments/{made}").status_code == status
    assert eve.get(URL, params=files).status_code == 404
    # One of the two files is hers.
    own = dbc(eve, create(eve), "X")
    for pair in ({"before": own, "after": files["after"]}, {**files, "after": own}):
        assert eve.get(URL, params=pair).status_code == 404
        assert eve.put(URL, json={**mark, **pair}).status_code == 404


def test_each_bus_has_its_own(team):
    ann, *_, project = team
    file = upload(ann, project, samples_network.arxml(), "a.arxml")
    pair = {"before": file, "after": file}
    names = [c["name"] for c in ann.get(f"{API}/databases", params={"workspace": project}).json()
             if c["id"] == file for c in c["clusters"]]  # fmt: skip
    one, other = ({"before_cluster": x, "after_cluster": x} for x in names[:2])
    ann.put(URL, json={**pair, **one, "key": "0-0", "reviewed": True})
    assert len(show(ann, pair | one)["marks"]) == 1 and not show(ann, pair | other)["marks"]
    wrong = {**pair, **one, "after_cluster": "Nothing"}
    assert ann.get(URL, params=wrong).status_code == 404


def test_it_goes_with_the_files(team):
    ann, *_, files, project = team

    def left():
        with session_scope() as s:
            return [
                s.scalar(select(func.count()).select_from(t).filter_by(before_id=files["before"]))
                for t in (DatabaseReview, DatabaseComment)
            ]

    def fill():
        ann.put(URL, json={**files, "key": "0-0", "reviewed": True})
        ann.post(f"{URL}/comments", json={**files, "key": "0-0", "text": "x"})
        assert left() == [1, 1]

    fill()
    assert ann.delete(f"{API}/databases/{files['after']}").status_code == 204
    assert left() == [0, 0]
    files["after"] = dbc(ann, project, "Z")
    fill()
    assert ann.delete(f"{API}/workspaces/{project}").status_code == 202
    assert ann.delete(f"{API}/trash/workspaces/{project}").status_code == 202
    wait_for(lambda: left() == [0, 0])
