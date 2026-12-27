"""Solved cases that are found by their pattern in other recordings"""

import pytest
from conftest import API, wait_for
from test_assistant import FINISH, ask, clean, report, run  # noqa: F401
from test_auth import entra  # noqa: F401
from test_checks_auto import SPEED, bus, items, result, search
from test_workspaces import add, create, dbc, person, share

from app.services import auto_checks


def case(b, workspace=None, status=201, title="Battery", value=10.0, **more):
    pattern = {k: v for k, v in search(value=value).items() if k != "name"}
    body = {"kind": "case", "title": title, "symptom": "The radar is gone", "cause": "Old battery"}
    body |= {"pattern": pattern, **more}
    where = {"workspace": workspace} if workspace else {}
    r = b.post(f"{API}/knowledge", json=body, params=where)
    assert r.status_code == status, r.text
    return r.json()


def found(b, m):
    """`m`: the address of the recording"""

    def done():
        r = b.get(f"{API}/knowledge/found/{m.rsplit('/', 1)[-1]}")
        assert r.status_code == 200, r.text
        return None if r.json()["checking"] else r.json()

    return {x["entry"]["title"]: x for x in wait_for(done)["found"]}


def with_dbc(b, samples, project):
    m = add(b, samples, project)
    if not b.get(f"{m}/databases").json():  # the second one gets it by itself
        body = {"database_id": dbc(b, samples, project), "can_channel": 1}
        assert b.post(f"{m}/databases", json=body).status_code == 201
    return m


def again(b, *recordings):
    ids = [m.rsplit("/", 1)[-1] for m in recordings]
    assert b.post(f"{API}/measurements/bulk", json={"ids": ids, "action": "check"}).json()["done"]


@pytest.mark.usefixtures("entra")
def test_a_new_recording_with_the_pattern_gets_the_case(samples):
    ann, _ = person("Ann")
    bob, bobs = person("Bob")
    eve, _ = person("Eve")
    project = create(ann)
    share(ann, project, bobs)
    bus(ann, project, on=False)
    first = with_dbc(ann, samples, project)
    origin = first.rsplit("/", 1)[-1]
    saved = case(ann, project, measurement_id=origin, fix="A new one", tags=["Model A"])
    assert saved["pattern"]["conditions"][0]["signal"] == SPEED
    case(ann, project, title="Never", value=1e6)
    case(ann, project, title="Without a pattern", pattern=None)
    case(ann, project, title="Old one", outdated=True)
    altitude = {"signal": {**SPEED, "name": "Altitude"}, "operator": ">", "value": 1}
    case(ann, project, title="Other car", pattern={"conditions": [altitude]})

    second = with_dbc(ann, samples, project)
    wait_for(lambda: found(ann, second))
    (x,) = found(bob, second).values()
    assert x["total"] > 0 and x["entry"]["details"]["fix"] == "A new one"
    item = items(ann, second)["Known problems"]
    assert (item["checked"], item["unchecked"]) == (2, 1)
    assert item["found"][0]["pattern"] == "VehicleSpeed > 10"
    # Where it comes from, people know it already.
    again(ann, first)
    assert found(ann, first) == {} and items(ann, first)["Known problems"]["checked"] == 1

    # Who only gets the recording does not see what the workspace knows.
    assert eve.get(f"{API}/knowledge/found/{second.rsplit('/', 1)[-1]}").status_code == 404
    ann.patch(second, json={"shared": True})
    assert found(eve, second) == {}

    # The search in the knowledge finds the case by its signals too.
    hits = ann.get(f"{API}/knowledge/search", params={"workspace": project, "text": "VehicleSpeed"})
    assert "Battery" in {h["entry"]["title"] for h in hits.json()}


@pytest.mark.usefixtures("entra")
def test_a_changed_case_is_not_suggested_until_it_was_searched(samples):
    ann, _ = person("Ann")
    project = create(ann)
    bus(ann, project, on=False)
    x = case(ann, project)
    m = with_dbc(ann, samples, project)
    wait_for(lambda: found(ann, m))
    url = f"{API}/knowledge/{x['id']}"
    body = {k: x[k] for k in ("kind", "title", "pattern")} | x["details"]

    # Another text is there at once, and nothing has to be searched again.
    assert ann.put(url, json=body | {"title": "Low voltage"}).status_code == 200
    assert "Low voltage" in found(ann, m) and not result(ann, m)["stale"]
    body["pattern"]["min_duration_ns"] = 1000
    ann.put(url, json=body)
    assert found(ann, m) == {} and result(ann, m)["stale"]
    again(ann, m)
    assert "Battery" in found(ann, m) and not result(ann, m)["stale"]

    marks = {"ids": [x["id"]], "outdated": True}
    where = {"workspace": project}
    assert ann.post(f"{API}/knowledge/marks", json=marks, params=where).status_code == 204
    assert found(ann, m) == {} and result(ann, m)["stale"]
    ann.post(f"{API}/knowledge/marks", json=marks | {"outdated": False}, params=where)
    again(ann, m)
    assert "Battery" in found(ann, m)
    ann.delete(url)
    assert found(ann, m) == {} and result(ann, m)["stale"]
    again(ann, m)
    assert ann.get(m).json()["checks"] is None, "nothing is left to be checked"


@pytest.mark.usefixtures("entra")
def test_what_can_have_a_pattern(monkeypatch):
    ann, _ = person("Ann")
    case(ann, status=400, kind="rule", text="Something")
    case(ann, status=422, pattern={"conditions": []})
    monkeypatch.setattr(auto_checks, "MOST_PATTERNS", 1)
    x = case(ann)
    assert "1 cases" in case(ann, status=409)["detail"]
    body = {"kind": "case", "title": "Battery", **x["details"], "pattern": x["pattern"]}
    assert ann.put(f"{API}/knowledge/{x['id']}", json=body).status_code == 200


def test_the_assistant_gets_the_case(client, blf, endpoint):
    case(client, fix="A new one", tags=["Model A"])
    m = f"{API}/measurements/{blf['id']}"
    again(client, m)
    assert "Battery" in found(client, m)

    def told(**body):
        asked = len(endpoint.asked)
        endpoint.says(FINISH, report())
        run(client, blf["id"], ask(client, blf["id"], **body))
        return str(endpoint.asked[asked])

    text = told()
    assert "“Battery”. Its pattern “VehicleSpeed > 10” is true" in text
    assert "cause: Old battery fix: A new one" in text
    assert "“Battery”" in told(tags=["Model A"])
    assert "“Battery”" not in told(tags=["Model B"])
    assert "“Battery”" not in told(where="CAN 2"), "the AI may not know this signal"
