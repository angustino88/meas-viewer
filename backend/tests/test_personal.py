"""What each user has set, and the standard display."""

import re
from pathlib import Path
from typing import get_args

import pytest
from conftest import API
from test_auth import entra  # noqa: F401
from test_workspaces import add, create, person, share

from app.api.v1 import personal

pytestmark = pytest.mark.usefixtures("entra")


def test_settings_belong_to_one_user():
    (ann, _), (bob, _) = person("Ann"), person("Bob")
    url = f"{API}/settings"
    assert ann.get(url).json() == {}
    for value in ({"Speed": {"color": 3}}, {"Speed": {"color": 4}}):
        assert ann.put(f"{url}/signal-styles", json={"value": value}).status_code == 204
    ann.put(f"{url}/bus-missing-frames", json={"value": 5})
    assert ann.get(url).json() == {"signal-styles": value, "bus-missing-frames": 5}
    # The server and the browser know the same ones. Those of others are refused.
    ts = (Path(__file__).parents[2] / "frontend/src/shared/settings.ts").read_text("utf-8")
    keys = re.findall(r"'([\w-]+)'", ts.split("const KEYS")[1].split("\n")[0])
    assert set(keys) == set(get_args(personal.Key)) and "ai-where" in keys
    assert bob.get(url).json() == {}
    assert ann.put(f"{url}/anything", json={"value": 1}).status_code == 422
    assert ann.put(f"{url}/search", json={"value": "x" * 1_000_001}).status_code == 413


def test_everyone_has_an_own_view_of_a_recording(samples):
    (ann, _), (vic, vic_name), (eve, _) = person("Ann"), person("Vic"), person("Eve")
    project = create(ann)
    view = f"{add(ann, samples, project)}/view"
    share(ann, project, vic_name)
    assert ann.get(view).json() == {"content": None}
    ann.put(view, json={"content": {"at": 1}})
    assert vic.put(view, json={"content": {"at": 2}}).status_code == 204, "viewers have one too"
    ann.put(view, json={"content": {"at": 3}})
    assert ann.get(view).json()["content"] == {"at": 3}
    assert vic.get(view).json()["content"] == {"at": 2}
    assert eve.get(view).status_code == 404
    assert eve.put(view, json={"content": {}}).status_code == 404


def test_one_display_is_the_standard_one():
    (ann, _), (ed, ed_name) = person("Ann"), person("Ed")
    project = create(ann)
    share(ann, project, ed_name, True)
    where, url = {"workspace": project}, f"{API}/displays"

    def save(name):
        return ann.put(url, json={"name": name, "content": {}}, params=where).json()

    def standard():
        return [d["name"] for d in ed.get(url, params=where).json() if d["standard"]]

    a, b = save("A"), save("B")
    other = ann.put(url, json={"name": "A", "content": {}}).json()  # in the first workspace
    ann.put(f"{url}/{other['id']}/standard", json={"standard": True})
    assert standard() == [] and not a["standard"]
    assert ed.put(f"{url}/{a['id']}/standard", json={"standard": True}).status_code == 403
    r = ann.put(f"{url}/{a['id']}/standard", json={"standard": True}).json()
    assert r["standard"] and r["updated_at"] == a["updated_at"]
    assert ann.put(f"{url}/{b['id']}/standard", json={"standard": True}).status_code == 200
    assert standard() == ["B"]
    assert save("B")["standard"], "it stays the standard one with another content"
    ann.put(f"{url}/{b['id']}/standard", json={"standard": False})
    assert standard() == []
    assert ann.get(url).json()[0]["standard"]
