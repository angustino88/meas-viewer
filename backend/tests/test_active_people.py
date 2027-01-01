"""How many people work at the same time."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from conftest import API
from sqlalchemy import delete, select
from test_admin import report, root  # noqa: F401, F811
from test_auth import entra  # noqa: F401
from test_workspaces import me, person

from app.core import days
from app.core.db import session_scope
from app.domain.models import ActivePerson, PeopleDay
from app.services import active_people

pytestmark = pytest.mark.usefixtures("entra")


@pytest.fixture
def nobody_active():
    """Waits for what requests of other tests have started."""
    active_people._worker().submit(int).result()
    with session_scope() as s:
        s.execute(delete(ActivePerson))
        s.execute(delete(PeopleDay))
    active_people._noted = None


def active():
    active_people._worker().submit(int).result()
    with session_scope() as s:
        return sorted(s.scalars(select(ActivePerson.user_id)))


def test_the_report_counts_the_people_at_the_same_time(root, nobody_active, monkeypatch):  # noqa: F811
    clock = [datetime(2026, 5, 4, 10, 1, tzinfo=UTC)]
    for x in (active_people, days):
        monkeypatch.setattr(x, "utcnow", lambda: clock[0])

    def together(**period):
        active_people._worker().submit(int).result()
        return report(root, **period)["together"]

    ann, bob = person("Ann")[0], person("Bob")[0]
    ids = sorted(me(x) for x in (ann, bob, root))
    for _ in range(3):
        for b in (ann, bob):
            b.get(f"{API}/measurements")
    assert active() == ids
    first = {"day": "2026-05-04", "people": 3, "at": "2026-05-04T10:00:00Z"}
    assert together() == {"since": "2026-05-04", "history": [first]}

    # Fewer later do not change it, and it is not known any more who was there.
    clock[0] += timedelta(minutes=9)
    ann.get(f"{API}/measurements")
    assert active() == [me(ann)]
    assert together()["history"] == [first]
    # The next day has its own number, until midnight (UTC).
    clock[0] = datetime(2026, 5, 5, 23, 59, tzinfo=UTC)
    bob.get(f"{API}/measurements")
    active()
    clock[0] = datetime(2026, 5, 7, 0, 0, tzinfo=UTC)
    with session_scope() as s:
        s.add(PeopleDay(day=days.today() - timedelta(days=500), people=9, at=clock[0]))
        history = active_people.report(s, 365)["history"]  # without a request, which counts too
    assert [(str(x["day"]), x["people"]) for x in history] == [
        ("2026-05-04", 3), ("2026-05-05", 1), ("2026-05-07", 0),
    ]  # fmt: skip
    assert history[1]["at"].isoformat() == "2026-05-05T23:50:00+00:00"
    assert history[2]["at"] is None
    assert len(together(days=1)["history"]) == 1
    # In the night nobody comes. The cleanup removes who was there.
    active()
    clock[0] += timedelta(minutes=10)
    active_people.forget_old()
    assert not active() and together()["since"] == "2026-05-04"


def test_several_processes_count_the_same_people_once(nobody_active):
    """Each process has its own memory of whom it has noted, so all of them ask the database."""
    at = active_people._begin()
    people = [f"p{i}" for i in range(12)] * 4
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda x: active_people.note(at, x), people))
    with session_scope() as s:
        assert s.get(PeopleDay, at.date()).people == 12


def test_requests_do_not_need_the_count(root, nobody_active, monkeypatch):  # noqa: F811
    monkeypatch.setattr(active_people, "note", lambda *_: 1 / 0)
    assert root.get(f"{API}/measurements").status_code == 200
    assert not active()
    monkeypatch.undo()
    root.get(f"{API}/auth/me")
    assert len(active()) == 1, "tried again with the next request"
