import pytest
from conftest import API, upload_ready, wait_for
from test_auth import entra, sign_in  # noqa: F401

from app.api.v1 import bookmarks
from app.core.db import session_scope
from app.domain.models import Bookmark


def mark(start, end=None, text="Look here"):
    return {"start_ns": start, "end_ns": start if end is None else end, "text": text}


@pytest.fixture
def drive(client, samples):
    m = upload_ready(client, samples / "sample.mf4")
    return f"{API}/measurements/{m['id']}"


def test_bookmarks_are_listed_in_the_order_of_time(client, drive):
    url = f"{drive}/bookmarks"
    late = client.post(url, json=mark(9_000_000_001, text="  Braking \n")).json()
    early = client.post(url, json=mark(10, 5_000)).json()
    assert late["text"] == "Braking"
    assert [b["id"] for b in client.get(url).json()] == [early["id"], late["id"]]

    changed = client.put(f"{url}/{early['id']}", json=mark(9_500_000_000, text="Later"))
    assert changed.status_code == 200 and changed.json()["text"] == "Later"
    assert [b["start_ns"] for b in client.get(url).json()] == [9_000_000_001, 9_500_000_000]
    assert client.delete(f"{url}/{late['id']}").status_code == 204
    assert client.delete(f"{url}/{late['id']}").status_code == 404
    assert len(client.get(url).json()) == 1


def test_what_a_bookmark_needs(client, drive, monkeypatch):
    url = f"{drive}/bookmarks"
    assert client.post(url, json=mark(5, text="  ")).status_code == 400
    assert client.post(url, json=mark(5, 4)).status_code == 400
    assert client.post(url, json=mark(-1)).status_code == 422
    monkeypatch.setattr(bookmarks, "MOST", 1)
    assert client.post(url, json=mark(5)).status_code == 201
    assert client.post(url, json=mark(5)).status_code == 409


def test_bookmarks_belong_to_one_recording_and_go_with_it(client, drive, mf4):
    b = client.post(f"{drive}/bookmarks", json=mark(5)).json()
    other = f"{API}/measurements/{mf4['id']}/bookmarks/{b['id']}"
    assert client.put(other, json=mark(6)).status_code == 404
    assert client.delete(other).status_code == 404
    assert client.delete(drive).status_code == 202
    body = {"ids": [drive.rsplit("/", 1)[-1]], "action": "remove"}
    assert client.post(f"{API}/measurements/bulk", json=body).json()["done"]

    def gone():
        with session_scope() as s:
            return s.get(Bookmark, b["id"]) is None

    assert wait_for(gone)


def test_others_see_the_bookmarks_of_a_shared_recording(entra, samples):  # noqa: F811
    ann, bob = sign_in("Ann"), sign_in("Bob")
    url = f"{API}/measurements/{upload_ready(ann, samples / 'sample.mf4')['id']}"
    b = ann.post(f"{url}/bookmarks", json=mark(5)).json()
    assert bob.get(f"{url}/bookmarks").status_code == 404
    ann.patch(url, json={"shared": True})
    assert [x["text"] for x in bob.get(f"{url}/bookmarks").json()] == ["Look here"]
    assert bob.post(f"{url}/bookmarks", json=mark(6)).status_code == 403
    assert bob.put(f"{url}/bookmarks/{b['id']}", json=mark(6)).status_code == 403
    assert bob.delete(f"{url}/bookmarks/{b['id']}").status_code == 403
