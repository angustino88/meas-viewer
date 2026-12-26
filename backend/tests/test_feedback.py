"""Bugs, wishes and questions of the users, and the board of the administrators."""

import json
import os
import time

import pytest
from conftest import API
from test_admin import ADMIN, root  # noqa: F401
from test_auth import entra  # noqa: F401
from test_workspaces import me, person

from app.core.db import session_scope
from app.domain.models import Feedback, FeedbackComment, FeedbackPicture
from app.services import cleanup, feedback
from app.storage.local import get_storage

pytestmark = pytest.mark.usefixtures("entra")
URL = f"{API}/feedback"
PNG, JPEG = b"\x89PNG\r\n\x1a\n one", b"\xff\xd8\xff two"
WEBP = b"RIFF\0\0\0\0WEBP three"


@pytest.fixture(autouse=True)
def empty(client):
    """The board has everything of everybody, also of the tests before."""
    with session_scope() as s:
        s.query(FeedbackPicture).delete()
        s.query(FeedbackComment).delete()
        s.query(Feedback).delete()


def post(b, url, body, pictures=()):
    # A name and a type that are wrong: only the content counts
    files = [("pictures", ("x.txt", x, "text/html")) for x in pictures]
    return b.post(url, data={"body": json.dumps(body)}, files=files)


def write(b, title="No curves", pictures=(), **more):
    body = {"kind": "bug", "title": title, "text": "The graph is empty.", **more}
    r = post(b, URL, body, pictures)
    assert r.status_code == 201, r.text
    return r.json()


def say(b, f, text, pictures=()):
    return post(b, f"{URL}/{f['id']}/comments", {"text": text}, pictures)


def change(b, f, **what):
    return b.patch(f"{ADMIN}/feedback/{f['id']}", json=what)


def show(b, f):
    r = b.get(f"{URL}/{f['id']}")
    assert r.status_code == 200, r.text
    return r.json()


def news(b):
    x = b.get(f"{URL}/news").json()
    return x["answers"], x["board"]


def board(b):
    r = b.get(f"{ADMIN}/feedback")
    assert r.status_code == 200, r.text
    return r.json()


def card(b, f):
    return next(x for x in board(b)["rows"] if x["id"] == f["id"])


def test_only_the_person_and_administrators_see_a_request(root):  # noqa: F811
    (ann, _), (bob, _) = person("Ann"), person("Bob")
    f = write(ann, "  No curves ", page="#/m/abc", about="Firefox")
    assert (f["title"], f["state"], f["by"], f["mine"]) == ("No curves", "new", "Ann", True)
    assert [x["id"] for x in ann.get(URL).json()] == [f["id"]]
    assert bob.get(URL).json() == [] and root.get(URL).json() == [], "own ones only"

    for r in (
        bob.get(f"{URL}/{f['id']}"),
        bob.put(f"{URL}/{f['id']}/seen"),
        bob.delete(f"{URL}/{f['id']}"),
        say(bob, f, "Me too"),
    ):
        assert r.status_code == 404
    assert bob.get(f"{ADMIN}/feedback").status_code == 403
    assert change(ann, f, state="done").status_code == 403

    seen = show(root, f)
    assert (seen["page"], seen["about"], seen["mine"]) == ("#/m/abc", "Firefox", False)
    assert (seen["priority"], show(ann, f)["priority"]) == ("normal", None)


def test_a_request_needs_a_title_a_text_and_a_page_of_the_tool():
    ann, _ = person("Ann")

    def status(**wrong):
        body = {"kind": "bug", "title": "a", "text": "b", **wrong}
        return post(ann, URL, body).status_code

    assert status(title="  ") == status(text="\n") == 400
    assert status(kind="praise") == status(title="a" * 121) == 422
    assert status(page="javascript:alert(1)") == status(page="https://example.com") == 422
    assert status(page="#/m/1\njavascript:") == 422
    assert ann.get(URL).json() == []
    assert say(ann, write(ann), " ").status_code == 400


def test_each_side_learns_of_what_is_new(root):  # noqa: F811
    ann, _ = person("Ann")
    assert news(ann) == (0, None) and news(root) == (0, 0)
    f = write(ann)
    assert news(ann) == (0, None) and news(root) == (0, 1)

    # Who works on it, and how urgent it is, is nothing to read for the person.
    assert change(root, f, priority="high", assigned_to_id=me(root)).status_code == 204
    assert news(ann) == (0, None)
    x = card(root, f)
    assert (x["priority"], x["assigned_to"], x["state"]) == ("high", "Root", "new")

    assert change(root, f, state="planned").status_code == 204
    assert news(ann) == (1, None) and news(root) == (0, 0)
    root.put(f"{URL}/{f['id']}/seen")
    assert show(ann, f)["unseen"] and not show(root, f)["unseen"], "only the person reads it"
    assert ann.put(f"{URL}/{f['id']}/seen").status_code == 204
    assert news(ann) == (0, None) and not show(ann, f)["unseen"]

    assert say(ann, f, "Any news?").status_code == 201
    assert news(root) == (0, 1) and card(root, f)["waiting"] and news(ann) == (0, None)
    r = say(root, f, "Next week.")
    assert [(x["by"], x["text"]) for x in r.json()["said"]] == [
        ("Ann", "Any news?"),
        ("Root", "Next week."),
    ]
    assert news(root) == (0, 0) and news(ann) == (1, None)
    assert card(root, f)["comments"] == ann.get(URL).json()[0]["comments"] == 2

    # The same state again is no news.
    ann.put(f"{URL}/{f['id']}/seen")
    change(root, f, state="planned")
    assert news(ann) == (0, None)


def test_requests_of_an_administrator(root):  # noqa: F811
    f = write(root)
    say(root, f, "I look at it myself.")
    change(root, f, state="active")
    assert news(root) == (0, 0), "nobody has to read what they did themselves"


def test_changes_of_the_board(root):  # noqa: F811
    ann, _ = person("Ann")
    f = write(ann)
    assert change(root, f, assigned_to_id=me(ann)).status_code == 400
    assert change(root, f, assigned_to_id="nobody").status_code == 400
    assert change(root, f, state="sleeping").status_code == 422
    assert change(root, f, state=None).status_code == 422
    assert change(root, {"id": "nothing"}, state="done").status_code == 404
    change(root, f, assigned_to_id=me(root), kind="support")
    change(root, f, priority="low")
    x = card(root, f)
    assert (x["kind"], x["assigned_to_id"], x["priority"]) == ("support", me(root), "low")
    assert me(root) in [x["id"] for x in board(root)["administrators"]]
    assert me(ann) not in [x["id"] for x in board(root)["administrators"]]
    change(root, f, assigned_to_id=None)
    assert card(root, f)["assigned_to"] is None


def test_who_can_delete(root):  # noqa: F811
    ann, _ = person("Ann")

    def delete(b, f):
        return b.delete(f"{URL}/{f['id']}").status_code

    f = write(ann)
    say(ann, f, "One more thing")
    assert show(ann, f)["can_delete"] and delete(ann, f) == 204
    assert ann.get(f"{URL}/{f['id']}").status_code == 404

    answered, planned = write(ann), write(ann)
    say(root, answered, "Which file?")
    change(root, planned, state="planned")
    for f in (answered, planned):
        assert not show(ann, f)["can_delete"] and delete(ann, f) == 403
        assert show(root, f)["can_delete"] and delete(root, f) == 204
    with session_scope() as s:
        assert s.query(FeedbackComment).count() == 0


def test_limits(root, monkeypatch):  # noqa: F811
    ann, _ = person("Ann")
    monkeypatch.setattr(feedback, "MOST_OPEN", 2)
    monkeypatch.setattr(feedback, "MOST_COMMENTS", 1)
    monkeypatch.setattr(feedback, "MOST_CLOSED", 1)
    first, second = write(ann, "1"), write(ann, "2")
    body = {"kind": "bug", "title": "3", "text": "x"}
    assert post(ann, URL, body).status_code == 409
    assert say(ann, first, "a").status_code == 201 and say(ann, first, "b").status_code == 409

    change(root, second, state="done")
    third = write(ann, "3")
    change(root, third, state="declined")
    x = board(root)
    assert [r["title"] for r in x["rows"]] == ["1", "3"] and x["older"] == 1
    say(ann, second, "It is back.")
    assert [r["title"] for r in board(root)["rows"]] == ["1", "2"], "one that waits is not hidden"


def files():
    return {x.name for x in (get_storage().root / "feedback").iterdir()}


def test_pictures(root):  # noqa: F811
    (ann, _), (bob, _) = person("Ann"), person("Bob")
    before = files()
    f = write(ann, pictures=[PNG, JPEG])
    said = say(root, f, "", [WEBP]).json()["said"]
    assert said[0]["text"] == "" and len(f["pictures"]) == 2 and len(said[0]["pictures"]) == 1
    assert show(ann, f)["pictures"] == f["pictures"], "in the same order"

    def get(b, picture, of=f):
        return b.get(f"{URL}/{of['id']}/pictures/{picture}")

    ids = [*f["pictures"], said[0]["pictures"][0]]
    for picture, content, kind in zip(ids, (PNG, JPEG, WEBP), ("png", "jpeg", "webp"), strict=True):
        for b in (ann, root):
            r = get(b, picture)
            assert (r.content, r.headers["content-type"]) == (content, f"image/{kind}")
            assert "no-store" in r.headers["cache-control"]
        assert get(bob, picture).status_code == 404
        assert get(bob, picture, write(bob)).status_code == 404, "not with an own request either"
    assert get(ann, "nothing").status_code == 404

    assert files() - before == set(ids)
    assert root.delete(f"{URL}/{f['id']}").status_code == 204
    assert files() == before
    with session_scope() as s:
        assert s.query(FeedbackPicture).count() == 0


def test_what_is_no_picture_or_too_much(monkeypatch):
    ann, _ = person("Ann")
    before, body = files(), {"kind": "bug", "title": "a", "text": "b"}
    svg = b"<svg xmlns='http://www.w3.org/2000/svg' onload='alert(1)'/>"
    for wrong in (svg, b"", b"GIF89a", b"RIFF\0\0\0\0WAVE"):
        r = post(ann, URL, body, [PNG, wrong])
        assert r.status_code == 400 and "PNG, JPEG and WebP" in r.json()["detail"]
    monkeypatch.setattr(feedback, "MOST_PICTURE_BYTES", len(PNG))
    assert post(ann, URL, body, [PNG + b"x"]).status_code == 413
    assert post(ann, URL, body, [PNG] * 6).status_code == 400
    assert ann.get(URL).json() == [] and files() == before, "nothing is left of them"

    f = write(ann, pictures=[PNG] * 5)
    monkeypatch.setattr(feedback, "MOST_PICTURES_IN_ALL", 6)
    assert say(ann, f, "a", [PNG] * 2).status_code == 409
    assert say(ann, f, "a", [PNG]).status_code == 201
    assert show(ann, f)["comments"] == 1
    monkeypatch.setattr(cleanup, "used_percent", lambda: 100.1)
    assert post(ann, URL, body, [PNG]).status_code == 507
    assert post(ann, URL, body).status_code == 201, "the text still arrives"


def test_the_cleanup_keeps_pictures_that_are_used(client):
    ann, _ = person("Ann")
    used = write(ann, pictures=[PNG])["pictures"][0]
    left = get_storage().picture_path("0" * 32)
    left.write_bytes(PNG)
    old = time.time() - 2 * 24 * 3600
    for path in (left, get_storage().picture_path(used)):
        os.utime(path, (old, old))
    cleanup.cleanup()
    assert used in files() and left.name not in files()


def test_numbers(root):  # noqa: F811
    (ann, _), (bob, _) = person("Ann"), person("Bob")
    first, second = write(ann), write(bob)
    assert second["number"] > first["number"]
    assert ann.get(URL).json()[0]["number"] == card(root, first)["number"] == first["number"]

    # It is in the address of a request. Who may see it is the same as with the ID.
    name = f"FB-{first['number']}"
    assert show(ann, {"id": name})["id"] == show(root, {"id": name})["id"] == first["id"]
    assert bob.get(f"{URL}/{name}").status_code == 404
    for wrong in ("FB-0", "FB-", "FB-1x", "FB-" + "9" * 30, str(first["number"])):
        assert root.get(f"{URL}/{wrong}").status_code == 404

    root.delete(f"{URL}/{second['id']}")
    assert write(ann)["number"] > second["number"], "never the same again"
