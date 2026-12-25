"""Comparisons of two databases that a team finds again, and works on at the same time."""

import pytest
from conftest import API
from test_auth import entra  # noqa: F401
from test_live import Window
from test_reviews import URL as REVIEW
from test_reviews import dbc, team  # noqa: F401
from test_workspaces import WS, create, me, person, share

pytestmark = pytest.mark.usefixtures("entra")

URL = f"{API}/comparisons"


def kept(b, project):
    r = b.get(URL, params={"workspace": project})
    assert r.status_code == 200, r.text
    return r.json()


def keep(b, files, status=200, **more):
    r = b.post(URL, json={**files, **more})
    assert r.status_code == status, r.text
    return r.json()


def test_it_is_in_the_list_when_somebody_works_on_it(team):  # noqa: F811
    ann, ed, vic, eve, files, project = team
    ann.get(REVIEW, params=files)
    assert kept(vic, project) == [], "only looking at it leaves nothing behind"
    ed.put(REVIEW, json={**files, "key": "0-0", "reviewed": True, "joined": "1-2"})
    ann.put(REVIEW, json={**files, "key": "0-0", "node": "any A", "reviewed": True})
    ann.post(f"{REVIEW}/comments", json={**files, "key": "0-0", "text": "Good"})
    (x,) = kept(vic, project)
    assert (x["before"], x["after"]) == (files["before"], files["after"])
    assert (x["before_name"], x["reviewed"], x["comments"]) == ("a.dbc", 1, 1)
    assert x["joined"] == "1-2" and x["updated_by"] == "Ann" and x["live"] == []
    assert vic.get(f"{URL}/{x['id']}").json() == x
    assert eve.get(f"{URL}/{x['id']}").status_code == 404
    assert eve.get(URL, params={"workspace": project}).status_code == 404

    # The other way round is another one, and the last one comes first.
    swapped = {"before": files["after"], "after": files["before"]}
    keep(vic, swapped)
    assert [y["before"] for y in kept(ann, project)] == [files["after"], files["before"]]


def test_the_pairs_are_those_of_people_who_can_edit(team):  # noqa: F811
    _, ed, vic, eve, files, _ = team
    x = keep(vic, files, joined="1-2")
    assert x["joined"] == "1-2"
    assert keep(ed, files, joined="3-4", apart="5")["id"] == x["id"]
    assert keep(vic, files, joined="9-9")["joined"] == "3-4"
    keep(eve, files, status=404)
    keep(ed, files, status=404, before_cluster="No such bus")


def test_deleting_one(team):  # noqa: F811
    ann, ed, vic, _, files, project = team
    x = f"{URL}/{keep(vic, files)['id']}"
    assert vic.delete(x).status_code == 403
    ed.post(f"{REVIEW}/comments", json={**files, "key": "0-0", "text": "Mine"})
    assert ed.delete(x).status_code == 204
    assert kept(ann, project) == []
    assert ann.get(REVIEW, params=files).json() == {"marks": [], "comments": []}

    x = f"{URL}/{keep(vic, files)['id']}"
    ann.post(f"{REVIEW}/comments", json={**files, "key": "0-0", "text": "Of Ann"})
    r = ed.delete(x)
    assert r.status_code == 403 and "Other people" in r.json()["detail"]
    assert ann.delete(x).status_code == 204
    assert ann.delete(x).status_code == 404


def test_it_goes_with_its_files_and_is_only_for_those_who_see_both(team):  # noqa: F811
    ann, _, vic, _, files, project = team
    private = create(ann, "Private")
    hidden = {"before": files["before"], "after": dbc(ann, private, "Z")}
    keep(ann, files)
    x = keep(ann, hidden)
    assert len(kept(ann, project)) == 2 and len(kept(vic, project)) == 1
    assert vic.get(f"{URL}/{x['id']}").status_code == 404
    assert ann.delete(f"{API}/databases/{hidden['after']}").status_code == 204
    assert len(kept(ann, project)) == 1


def test_working_on_it_at_the_same_time(team):  # noqa: F811
    ann, ed, vic, eve, files, project = team
    x = f"{URL}/{keep(vic, files)['id']}"
    a, v, e = Window(ann, x), Window(vic, x), Window(eve, x)
    a.join({"message": "0-0"})
    before = v.join()
    assert before["state"] == {"message": "0-0"} and list(before["changes"]) == ["review"]
    assert kept(ed, project)[0]["live"] == ["Ann", "Vic"]
    e.join(status=404)

    row = {"t": None, "y": None, "lane": None, "signal": None, "row": "0-0"}
    a.sync(pointer=row)
    assert v.sync()["people"][0]["pointer"] == row

    # What anybody reviews or writes reaches the others with their next question.
    stamps = [before["changes"]["review"]]
    ed.put(REVIEW, json={**files, "key": "0-0", "reviewed": True})
    stamps.append(v.sync()["changes"]["review"])
    ed.post(f"{REVIEW}/comments", json={**files, "key": "0-0", "text": "Good"})
    stamps.append(v.sync()["changes"]["review"])
    ed.put(REVIEW, json={**files, "key": "0-0", "reviewed": False})
    stamps.append(v.sync()["changes"]["review"])
    assert len(set(stamps)) == 4

    v.lead()
    assert a.answer(v, True)["leader"] == v.client
    ann.delete(f"{WS}/{project}/members/{me(vic)}")
    v.sync(status=404)


def test_somebody_new_can_join(team):  # noqa: F811
    ann, _, _, _, files, project = team
    x = f"{URL}/{keep(ann, files)['id']}"
    zoe, zoe_name = person("Zoe")
    z = Window(zoe, x)
    z.join(status=404)
    share(ann, project, zoe_name)
    assert z.join()["leader"] == z.client
