"""How people get into the workspaces of each other: names, links and questions."""

from datetime import timedelta

import pytest
from conftest import API
from sqlalchemy import update
from test_auth import entra  # noqa: F401
from test_workspaces import WS, add, create, listed, me, person, share

from app.core.db import session_scope
from app.domain.models import AccessRequest, utcnow
from app.services import workspaces

pytestmark = pytest.mark.usefixtures("entra")

ASKED = f"{API}/access-requests"


def link(b, workspace, access, status=200):
    r = b.put(f"{WS}/{workspace}/link", json={"access": access})
    assert r.status_code == status, r.text
    return r.json().get("link_key")


def join(b, workspace, key, status=200):
    r = b.post(f"{WS}/{workspace}/join", json={"key": key})
    assert r.status_code == status, r.text
    return r.json()


def test_people_are_found_by_their_name():
    (ann, ann_name), (_, zoe_name) = person("Ann"), person("Zoe%Q")

    def find(text):
        r = ann.get(f"{API}/people", params={"q": text})
        assert r.status_code == 200, r.text
        return r.json()

    found = {"name": "Zoe%Q", "username": zoe_name.lower()}
    assert found in [{**x, "username": x["username"].lower()} for x in find("oe%q")]
    assert find(zoe_name[:-5]), "also by the user name"
    assert find("z") == [] and find("  ") == [], "not everybody at once"
    assert all("%" in x["name"] + x["username"] for x in find("e%")), "a sign as any other"
    assert find(ann_name) == [], "nobody shares something with himself or herself"


def test_who_opens_the_link_takes_part():
    (ann, _), (bob, _), (eve, _) = person("Ann"), person("Bob"), person("Eve")
    project = create(ann)
    assert listed(ann)["Project"]["link_key"] is None
    join(bob, project, "guessed", status=404)

    key = link(ann, project, "view")
    assert link(ann, project, "view") == key, "the same link as long as it is on"
    w = join(bob, project, key)
    assert w["role"] == "view" and not w["is_new"] and w["link_key"] is None
    link(bob, project, "edit", status=403)
    # It gives more, but it never takes something away.
    assert link(ann, project, "edit") == key
    assert join(bob, project, key)["role"] == "edit"
    link(ann, project, "view")
    assert join(bob, project, key)["role"] == "edit"
    assert join(ann, project, key)["role"] == "owner"
    assert listed(ann)["Project"]["members"] == 1

    # After it was switched off, it never works again. Who is in stays in.
    assert link(ann, project, "off") is None
    assert join(bob, project, key)["role"] == "edit"
    new = link(ann, project, "view")
    assert new != key
    join(eve, project, key, status=404)
    ann.delete(f"{WS}/{project}")
    join(eve, project, new, status=404)


def test_the_link_does_not_let_in_more_than_there_is_space_for(monkeypatch):
    (ann, _), (bob, _), (eve, _) = person("Ann"), person("Bob"), person("Eve")
    project = create(ann)
    key = link(ann, project, "view")
    monkeypatch.setattr(workspaces, "MOST_MEMBERS", 1)
    join(bob, project, key)
    join(eve, project, key, status=409)
    join(bob, project, key)


def test_a_shared_workspace_is_new_until_it_is_opened():
    (ann, _), (bob, bob_name) = person("Ann"), person("Bob")
    project = create(ann)
    share(ann, project, bob_name)
    assert listed(bob)["Project"]["is_new"] and not listed(ann)["Project"]["is_new"]
    assert bob.put(f"{WS}/{project}/seen").status_code == 204
    assert not listed(bob)["Project"]["is_new"]
    share(ann, project, bob_name, True)
    assert not listed(bob)["Project"]["is_new"], "other rights do not make it new"


def test_asking_for_access(samples):
    (ann, _), (bob, bob_name), (eve, _) = person("Ann"), person("Bob"), person("Eve")
    project = create(ann)
    key = add(ann, samples, project).rsplit("/", 1)[-1]

    def ask(b, **body):
        r = b.post(ASKED, json=body)
        assert r.status_code == 202 and r.json() is None

    def asked(b=ann):
        r = b.get(ASKED).json()
        return [(x["name"], x["workspace"], x["filename"]) for x in r]

    # Everybody gets the same answer, also when there is nothing to ask for.
    ask(bob, workspace_id="nothing")
    ask(bob, measurement_id="nothing")
    ask(bob)
    ask(ann, workspace_id=project)
    assert asked() == []
    ask(bob, measurement_id=key)
    ask(bob, measurement_id=key)
    ask(eve, workspace_id=project)
    assert asked() == [("Bob", "Project", "sample.asc"), ("Eve", "Project", None)]
    assert asked(bob) == [], "only the owner is asked"

    assert bob.delete(f"{WS}/{project}/requests/{me(bob)}").status_code == 404
    assert ann.delete(f"{WS}/{project}/requests/{me(eve)}").status_code == 204
    share(ann, project, bob_name)
    assert asked() == []
    ask(bob, workspace_id=project)
    assert asked() == [], "Bob has access now"
    assert bob.delete(f"{WS}/{project}/requests/{me(eve)}").status_code == 403

    # One that nobody answers is forgotten.
    ask(eve, workspace_id=project)
    old = utcnow() - workspaces.ASKED_FOR - timedelta(days=1)
    with session_scope() as s:
        s.execute(update(AccessRequest).values(created_at=old))
        workspaces.forget_old_requests(s)
    assert asked() == []
