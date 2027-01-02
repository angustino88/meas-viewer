"""Prices, the token of a team, what a month costs, its limits, services and bills."""

from datetime import date, timedelta

import pytest
from conftest import API, give_team
from pydantic import SecretStr
from sqlalchemy import delete, func, select, update
from test_admin import ADMIN, root  # noqa: F401
from test_auth import entra, sign_in  # noqa: F401
from test_notifications import bell
from test_workspaces import add, create, me, person

from app.core.config import AiProvider, get_settings
from app.core.days import today
from app.core.db import session_scope
from app.domain.models import (
    AiUsageDay,
    AiWay,
    Bill,
    BilledMonth,
    ModelPrice,
    PriceList,
    Team,
    TeamChange,
    TeamDay,
    TeamMember,
    TeamRole,
    TeamService,
    User,
)
from app.llm import ai, ai_tokens, ai_usage
from app.services import auth, bills, costs, maintenance, money, teams
from app.services.errors import ServiceError

pytestmark = pytest.mark.usefixtures("entra")
TEAMS = f"{API}/teams"
KEY = "k" * 40
TOKEN = "sk-team-0123456789-wxyz"
EURO = money.ONE


class Said(ai.Answer):
    x: int


@pytest.fixture(autouse=True)
def _clean(client):
    """The database is the same for all tests, and prices count for everybody."""
    yield
    with session_scope() as s:
        for x in s.scalars(select(Bill)):
            s.delete(x)
        for table in (PriceList, ModelPrice, BilledMonth, TeamService, TeamDay, AiUsageDay):
            s.execute(delete(table))


@pytest.fixture
def ann(root):  # noqa: F811
    """The only manager of a team"""
    return person("Ann")[0]


def team_of(b):
    return b.get(f"{TEAMS}/mine").json()["team"]["id"]


def member(name, team, role=TeamRole.MEMBER):
    b, username = person(name, role=None)
    with session_scope() as s:
        give_team(s, s.get(User, me(b)), role, team)
    return b, username


def shown(b, team=None):
    r = b.get(f"{TEAMS}/{team or team_of(b)}")
    assert r.status_code == 200, r.text
    return r.json()


def change(team, **values):
    with session_scope() as s:
        s.execute(update(Team).where(Team.id == team).values(**values))


def price(person=25, person_gb=100, storage="0.10", month=None, **models):
    """A list that has begun already"""
    with session_scope() as s:
        by = s.scalar(select(User.id).limit(1))
        s.merge(
            PriceList(
                month=month or money.this_month(),
                person=person * EURO,
                person_bytes=person_gb * money.GB,
                storage=round(float(storage) * EURO),
                by_id=by,
            )
        )
        for model, (sent, received) in models.items():
            name = model.replace("_", "-")
            s.merge(ModelPrice(model=name, sent=sent, received=received, by_id=by))


def who(b):
    with session_scope() as s:
        user = s.get_one(User, me(b))
    user.cookie = b.cookies.get(auth.COOKIE)
    return user


def ask(b):
    return ai.ask("", "", Said, ai.asker(who(b), "find"))


def spend(b, amount, day=None, model="own-model", token=AiWay.SERVER):
    """As if this person had asked the AI for so much"""
    with session_scope() as s:
        user = s.get_one(User, me(b))
        row = {"kind": "assistant", "model": model, "token": token, "team_id": user.in_team.team_id}
        numbers = {"questions": 1, "failed": 0, "uncounted": 0, "seconds": 1.0}
        tokens = {"prompt_tokens": 1000, "answer_tokens": 10}
        x = s.get(AiUsageDay, (day or today(), user.id, *row.values()))
        if x:
            x.cost += amount
            return
        s.add(
            AiUsageDay(day=day or today(), user_id=user.id, cost=amount, **row, **numbers, **tokens)
        )


def month_of(team, month=None):
    with session_scope() as s:
        now = costs.of_month(s, s.get_one(Team, team), month)
        return {x.part: (x.text, x.amount / EURO) for x in now.lines}, now.total / EURO


# ---------------------------------------------------------------- amounts and prices


def test_amounts_are_rounded_to_cents():
    assert [money.rounded(x) for x in (4_999, 5_000, 14_999, -4_999, -5_000)] == [
        0, 10_000, 10_000, 0, -10_000,
    ]  # fmt: skip
    assert money.text(1_234_500_000) == "€1,234.50" and money.text(-5 * EURO) == "-€5.00"
    assert money.before(date(2027, 1, 1)) == date(2026, 12, 1)
    assert money.after(date(2026, 12, 1)) == date(2027, 1, 1)


def test_another_currency(monkeypatch):
    monkeypatch.setattr(get_settings(), "currency", "CHF")
    assert money.text(EURO) == "CHF 1.00"


def test_administrators_set_the_prices_from_the_next_month_on(root, ann):  # noqa: F811
    new = {"person": 25 * EURO, "person_bytes": 100 * money.GB, "storage": 100_000}
    url = f"{ADMIN}/prices"
    assert ann.put(url, json=new).status_code == 403
    assert ann.get(f"{API}/prices").json()["active"] is False
    r = root.put(url, json=new)
    assert r.status_code == 200, r.text
    now = ann.get(f"{API}/prices").json()
    month = str(money.after(money.this_month()))
    assert now["active"] and now["now"] is None and now["next"] == new | {"month": month}
    told = bell(ann)["items"][0]
    assert told["title"].startswith("New prices from 1 ") and "€25.00 per person" in told["text"]
    assert shown(ann)["costs"] is None, "not in this month"
    assert root.put(url, json=new).status_code == 409
    assert root.put(url, json=new | {"person": -1}).status_code == 422
    assert root.put(url, json=new | {"person": 0}).json()["next"]["person"] == 0
    assert root.delete(url).json()["next"] is None
    assert root.delete(url).status_code == 409


def test_the_price_of_a_model_counts_at_once(root, ann, endpoint):  # noqa: F811
    url = f"{ADMIN}/prices/models"
    endpoint.says({"x": 1}, {"x": 2}, {"x": 3})
    ask(ann)  # without any price, as before
    one = {"model": "another", "sent": 3 * EURO, "received": 15 * EURO}
    assert root.put(url, json=one).json()["unpriced"] == "own-model"
    with pytest.raises(ServiceError, match="no price has been set for the model own-model"):
        ask(ann)
    assert root.put(url, json=one | {"model": " own-model "}).json()["unpriced"] is None
    ask(ann)
    cost = 1234 * 3 + 56 * 15
    assert shown(ann)["costs"]["people"][me(ann)] == {"used": cost, "limit": None}
    # The next question costs something else, but not the first one.
    root.put(url, json=one | {"model": "own-model", "sent": 0})
    ask(ann)
    assert shown(ann)["costs"]["people"][me(ann)]["used"] == cost + 56 * 15
    assert ann.put(url, json=one).status_code == 403
    assert len(root.delete(url, params={"model": "another"}).json()["models"]) == 1
    assert root.delete(url, params={"model": "another"}).status_code == 404


# ---------------------------------------------------------------- what a month costs


def test_the_parts_of_a_month(root, ann):  # noqa: F811
    team = team_of(ann)
    bob, _ = member("Bob", team)
    assert month_of(team) == ({}, 0)
    price(person=25, person_gb=100)
    spend(ann, 1_234_567)
    spend(bob, 1_000_000)
    spend(bob, 9 * EURO, token=AiWay.OWN)
    spend(bob, 9 * EURO, day=money.this_month() - timedelta(days=1))
    with session_scope() as s:
        s.add(TeamDay(day=today(), team_id=team, size_bytes=240 * money.GB))
    r = root.post(f"{ADMIN}/teams/{team}/services", json={"text": "Paid  back", "amount": -EURO})
    assert r.status_code == 201, r.text
    lines, total = month_of(team)
    assert lines == {
        "people": ("2 people, €25.00 each", 50),
        "ai": ("own-model: 2,000 tokens sent, 20 received", 2.23),
        "storage": ("Peak usage 240 GB, 200 GB included", 4),
        "service": ("Paid back", -1),
    }
    assert total == 55.23
    now = shown(ann)["costs"]
    assert now["total"] == 55_230_000 and now["forecast"] >= now["total"]
    assert now["ai_days"] == [{"day": str(today()), "cost": 2_234_567}]


def test_nobody_is_paid_twice(root, ann):  # noqa: F811
    """Who changes the team in a month is still paid by the old one."""
    price()
    team, (bob, _) = team_of(ann), person("Bob")
    old = team_of(bob)
    dan, _ = member("Dan", old, TeamRole.MANAGER)
    bob.post(f"{TEAMS}/requests/join", json={"team_id": team, "reason": "New work"})
    change(team, most=25 * EURO)  # only enough for one
    request = shown(ann)["waiting"][0]
    url = f"{TEAMS}/{team}/requests/{request['id']}"
    assert ann.put(url, json={"approve": True}).status_code == 204
    assert month_of(team)[0]["people"][1] == 25
    assert month_of(old)[0]["people"] == ("2 people, €25.00 each", 50)
    # In the next month, Bob only counts here.
    after = money.after(money.this_month())
    assert month_of(team, after)[0]["people"][1] == 50
    assert month_of(old, after)[0]["people"][1] == 25
    assert dan


def test_what_was_stored_is_noted_each_hour(ann, samples):
    team, project = team_of(ann), create(ann)
    add(ann, samples, project)
    with session_scope() as s:
        costs.note_storage(s)
        first = s.get_one(TeamDay, (today(), team)).size_bytes
    assert first > 0
    change(team, name="Same")
    with session_scope() as s:
        s.execute(update(TeamDay).values(size_bytes=10**12))
        costs.note_storage(s)
        assert s.get_one(TeamDay, (today(), team)).size_bytes == 10**12, "the highest stays"


# ---------------------------------------------------------------- the token of a team


@pytest.fixture
def more(endpoint, monkeypatch):
    url = f"{get_settings().ai_base_url.replace('/v1/', '/other')}/"
    x = AiProvider(name="Other AI", url=url, model="other-model")
    monkeypatch.setattr(get_settings(), "ai_providers", [x])
    monkeypatch.setattr(get_settings(), "token_key", SecretStr(KEY))
    return x


def use(b, way="team", status=204, **body):
    body = {"way": way, "provider": "Other AI", "token": TOKEN} | body
    r = b.put(f"{TEAMS}/{team_of(b)}/ai", json=body)
    assert r.status_code == status, r.text
    return r.json() if r.content else shown(b)["ai"]


def test_a_team_has_one_token_for_everybody(ann, endpoint, more):
    team = team_of(ann)
    bob, _ = member("Bob", team)
    assert use(bob, status=403) and endpoint.asked == []
    endpoint.says("OK", {"x": 1}, "OK", {"x": 2})
    now = use(ann, model="better")
    assert (now["way"], now["provider"], now["model"], now["ending"]) == (
        "team", "Other AI", "better", "wxyz",
    )  # fmt: skip
    assert TOKEN not in str(now) and "ai" in shown(ann) and shown(bob)["ai"] is None
    ask(bob)
    assert endpoint.headers[-1]["Authorization"] == f"Bearer {TOKEN}"
    assert endpoint.paths[-1] == "/other/chat/completions"
    state = bob.get(f"{API}/ai").json()
    assert state["uses"] == "team" and state["shared"]["model"] == "better"
    # A background worker can use it too.
    user = who(bob)
    user.cookie = ""
    assert ai_tokens.token_of(user) == AiWay.TEAM and ai.asker(user, "find").token == AiWay.TEAM
    # A personal one always comes first.
    bob.put(f"{API}/ai/token", json={"token": "sk-of-bob-0123456789", "provider": "Other AI"})
    ask(bob)
    assert endpoint.headers[-1]["Authorization"] == "Bearer sk-of-bob-0123456789"
    with session_scope() as s:
        row = s.get_one(Team, team)
        assert TOKEN not in row.ai_token
        kinds = set(s.scalars(select(AiUsageDay.token).where(AiUsageDay.team_id == team)))
        assert kinds == {"team", "own"}
        # The line of this team is worth nothing for another one, or for another AI.
        other = Team(id="x" * 32, ai_token=row.ai_token, ai_address=row.ai_address, ai_model="")
        with pytest.raises(ServiceError, match="can no longer be read"):
            ai_tokens.of_team(other)
    changes = shown(ann)["changes"]
    assert changes[0]["what"] == "ai_way" and "…wxyz, Other AI" in changes[0]["after"]


def test_the_token_of_a_team_is_tried_first(ann, endpoint, more, monkeypatch):
    endpoint.says(401, "OK")
    said = use(ann, status=502)["detail"]
    assert said == "The AI refused your team token."
    assert shown(ann)["ai"]["way"] == "server", "as before"
    assert use(ann, token="", status=400)["detail"] == "Enter the token of your team for Other AI."
    assert use(ann, provider="Third", status=404)
    use(ann)
    endpoint.says("OK")
    assert use(ann, token="", model="better")["model"] == "better", "the same token"
    assert endpoint.headers[-1]["Authorization"] == f"Bearer {TOKEN}"
    monkeypatch.setattr(get_settings(), "token_key", SecretStr(""))
    assert "TOKEN_KEY" in use(ann, status=409)["detail"]
    with pytest.raises(ServiceError, match="can no longer be read"):
        ask(ann)
    now = use(ann, "own")
    assert (now["way"], now["used"], now["ending"], now["can_keep"]) == ("own", "own", "", False)
    with pytest.raises(ServiceError, match="Enter your personal token"):
        ask(ann)


def test_managers_hear_once_when_the_ai_refuses_the_token(ann, endpoint, more):
    bob, _ = member("Bob", team_of(ann))
    endpoint.says("OK", 401, 401, 429, {"x": 1})
    use(ann)
    for _ in range(2):
        with pytest.raises(ServiceError, match="refused your team token. Your managers have been"):
            ask(bob)
    with pytest.raises(ServiceError, match="limit of your team token"):
        ask(bob)
    told = [x for x in bell(ann)["items"] if "no longer accepts the token" in x["title"]]
    assert len(told) == 1 and shown(ann)["ai"]["refused_at"]
    assert len(endpoint.asked) == 4, "never with another token instead"
    ask(bob)
    assert shown(ann)["ai"]["refused_at"] is None


def test_an_ai_of_a_team_that_is_taken_away(ann, endpoint, more, monkeypatch):
    endpoint.says("OK")
    use(ann)
    monkeypatch.setattr(get_settings(), "ai_providers", [])
    with pytest.raises(ServiceError, match="no longer offers the AI of your team token"):
        ask(ann)
    assert shown(ann)["ai"]["provider"] == ""
    monkeypatch.setattr(get_settings(), "ai_base_url", "")
    assert use(ann, "server", status=409)


# ---------------------------------------------------------------- limits


def limit(b, most=None, most_ai=None):
    body = {"most": most and most * EURO, "most_ai": most_ai and most_ai * EURO}
    r = b.put(f"{TEAMS}/{team_of(b)}/limits", json=body)
    assert r.status_code == 204, r.text


def test_who_reaches_the_own_limit_can_request_more(ann, endpoint):
    team = team_of(ann)
    (bob, _), (carla, _) = member("Bob", team), member("Carla", team)
    url = f"{API}/ai/requests"
    body = {"amount": 5 * EURO, "reason": "Winter tests"}
    assert bob.post(url, json=body).status_code == 409, "nothing has a price"
    price(person=0, own_model=(EURO, EURO))
    assert bob.post(url, json=body).status_code == 409, "no limit"
    limit(ann, most_ai=10)
    spend(bob, 10 * EURO)
    with pytest.raises(ServiceError, match="reached your AI limit .* €10.00 of €10.00"):
        ask(bob)
    now = bob.get(f"{API}/ai").json()["month"]
    assert (now["used"], now["limit"], now["left"]) == (10 * EURO, 10 * EURO, None)
    assert bob.post(url, json=body | {"reason": " "}).status_code == 400
    assert bob.post(url, json=body).json()["month"]["request"]["state"] == "waiting"
    assert bob.post(url, json=body).status_code == 409, "one at a time"
    assert "€5.00 more for the AI" in bell(ann)["items"][0]["title"]
    assert ann.get(f"{TEAMS}/mine").json()["team"]["waiting"] == 1
    # A proxy can answer it, and still sees no costs.
    proxy = {"user_id": me(carla), "first_day": str(today())}
    ann.put(f"{TEAMS}/{team}/people/{me(ann)}/proxy", json=proxy)
    seen = shown(carla)
    assert seen["costs"] is None and seen["bills"] == [] and seen["most_ai"] is None
    [request] = seen["waiting"]
    assert request["amount"] == 5 * EURO and request["from_team"] is None
    answer = f"{TEAMS}/{team}/requests/{request['id']}"
    assert bob.put(answer, json={"approve": True}).status_code == 403
    assert carla.put(answer, json={"approve": True}).status_code == 204
    assert "You can use €5.00 more" in bell(bob)["items"][0]["text"]
    assert team_of(bob) == team
    endpoint.says({"x": 1})
    ask(bob)
    assert shown(ann)["costs"]["people"][me(bob)]["limit"] == 15 * EURO
    assert shown(ann)["answered"][0]["amount"] == 5 * EURO


def test_requests_for_more_ai_end_with_the_month(ann, endpoint):
    bob, _ = member("Bob", team_of(ann))
    price(own_model=(1, 1))
    limit(ann, most_ai=1)
    url, body = f"{API}/ai/requests", {"amount": EURO, "reason": "Tests"}
    bob.post(url, json=body)
    assert bob.delete(url).json()["month"]["request"] is None
    assert bob.delete(url).status_code == 409
    bob.post(url, json=body)
    from app.domain.models import TeamRequest

    with session_scope() as s:
        old = money.before(money.this_month())
        s.execute(update(TeamRequest).where(TeamRequest.user_id == me(bob)).values(month=old))
    assert bob.get(f"{API}/ai").json()["month"]["request"] is None
    assert bob.post(url, json=body).status_code == 201, "that of before is gone"
    with session_scope() as s:
        s.execute(update(TeamRequest).where(TeamRequest.user_id == me(bob)).values(month=old))
        teams.look_at_all(s)
    assert shown(ann)["waiting"] == []
    # And with the membership
    bob.post(url, json=body)
    ann.delete(f"{TEAMS}/{team_of(ann)}/people/{me(bob)}")
    assert shown(ann)["waiting"] == []


def test_at_the_limit_of_the_team_nothing_new_begins(root, ann, endpoint, samples):  # noqa: F811
    team, project = team_of(ann), create(ann)
    price(person=25, person_gb=0, storage="100", own_model=(EURO, EURO))
    limit(ann, most=40)
    endpoint.says({"x": 1})
    ask(ann)
    _, name = person("Vic", role=None)
    r = ann.post(f"{TEAMS}/{team}/people", json={"username": name})
    assert r.status_code == 409 and "€15.00 left of its monthly limit" in r.json()["detail"]
    offered = f"{ADMIN}/teams/{team}/services"
    root.post(offered, json={"text": "Training", "amount": 20 * EURO})
    [service] = shown(ann)["services"]
    url = f"{TEAMS}/{team}/services/{service['id']}"
    r = ann.put(url, json={"approve": True})
    assert r.status_code == 409 and "This service costs €20.00" in r.json()["detail"]
    with session_scope() as s:
        row = s.get_one(Team, team)
        assert costs.most_bytes(s, row) == pytest.approx(0.15 * money.GB, rel=1e-2)
    spend(ann, 15 * EURO)
    with pytest.raises(ServiceError, match="has reached its monthly limit of €40.00"):
        ask(ann)
    body = {"filename": "a.asc", "size_bytes": 1000, "workspace_id": project}
    r = ann.post(f"{API}/measurements/uploads", json=body)
    assert r.status_code == 413 and "can pay for this month" in r.json()["detail"]
    # Raising the limit is enough, and a credit is always possible.
    assert root.post(offered, json={"text": "Credit", "amount": -EURO}).status_code == 201
    limit(ann, most=100)
    add(ann, samples, project)
    assert ann.put(url, json={"approve": True}).status_code == 204
    assert ann.put(url, json={"approve": True}).status_code == 409


def test_managers_hear_at_80_percent_and_at_the_limit(ann, endpoint):
    price(person=0, own_model=(10 * EURO, 10 * EURO))
    team = team_of(ann)

    def told():
        with session_scope() as s:
            teams.look_at_all(s)
        return [x["title"] for x in bell(ann)["items"] if "limit for" in x["title"]]

    limit(ann, most=10)
    spend(ann, 7 * EURO)
    assert told() == []
    spend(ann, EURO)
    assert len(told()) == 1 and "has reached 80% of its limit" in told()[0]
    ann.put(f"{API}/notifications/read", json={})
    endpoint.says({"x": 1})
    spend(ann, 1_990_000)
    ask(ann)  # the last one is finished, and tells them at once
    assert "has reached its limit" in bell(ann)["items"][0]["title"]
    first = len(told())
    assert len(told()) == first, "each only once"
    change(team, told_cost="2020-01 100")
    assert "has reached its limit" in told()[0]


def test_managers_hear_when_the_storage_is_nearly_full(ann, samples):
    project = create(ann)
    add(ann, samples, project)
    used = shown(ann)["used_bytes"]
    change(team_of(ann), quota_bytes=used)
    for _ in range(2):
        with session_scope() as s:
            teams.look_at_all(s)
    told = [x for x in bell(ann)["items"] if "more than 80% full" in x["title"]]
    assert len(told) == 1


def test_the_server_can_hide_what_each_person_has_spent(ann, endpoint, monkeypatch):
    price(own_model=(1, 1))
    assert shown(ann)["costs"]["people"]
    monkeypatch.setattr(get_settings(), "cost_of_people", False)
    assert shown(ann)["costs"]["people"] is None


# ---------------------------------------------------------------- services and bills


def test_a_service_needs_a_manager(root, ann):  # noqa: F811
    team = team_of(ann)
    bob, _ = member("Bob", team)
    url = f"{ADMIN}/teams/{team}/services"
    one = {"text": "Import", "amount": 90 * EURO}
    assert ann.post(url, json=one).status_code == 403
    assert root.post(url, json=one | {"amount": 0}).status_code == 400
    assert root.post(url, json=one | {"feedback": 999}).status_code == 404
    first = root.post(url, json=one).json()["id"]
    assert bell(ann)["items"][0]["title"].endswith("€90.00")
    assert shown(bob)["services"] == [] and len(shown(ann)["services"]) == 1
    answer = {"approve": False, "answer": "Too late"}
    assert bob.put(f"{TEAMS}/{team}/services/{first}", json=answer).status_code == 403
    assert root.put(f"{TEAMS}/{team}/services/{first}", json=answer).status_code == 403
    assert ann.put(f"{TEAMS}/{team}/services/{first}", json=answer).status_code == 204
    assert bell(root)["items"][0]["text"] == "Import. Too late"
    assert month_of(team) == ({}, 0)
    second = root.post(url, json=one).json()["id"]
    assert [x["id"] for x in root.get(f"{ADMIN}/costs").json()["services"]] == [second]
    assert root.delete(f"{url}/{second}").status_code == 204
    assert root.delete(f"{url}/{second}").status_code == 409


def past(team, month):
    """As if this team had been there at that time"""
    at = money.start_of(month)
    change(team, created_at=at)
    with session_scope() as s:
        s.execute(update(TeamMember).where(TeamMember.team_id == team).values(since=at))


@pytest.fixture
def bill(root, ann):  # noqa: F811
    """Ann's bill for the last month: €25.00 for the subscription, and €2.50 for the AI"""
    month = money.before(money.this_month())
    price(month=month)
    past(team_of(ann), month)
    spend(ann, 2_500_000, day=month)
    bills.make()
    return shown(ann)["bills"][0]


def test_each_month_has_one_bill(root, ann, bill):  # noqa: F811
    team, month = team_of(ann), money.before(money.this_month())
    assert bill["month"] == str(month) and bill["total"] == 27_500_000
    assert [x["part"] for x in bill["lines"]] == ["people", "ai", "storage"]
    assert (bill["state"], bill["cost_center"], bill["can_object"]) == ("open", "4711", True)
    assert bell(ann)["items"][0]["title"].endswith("€27.50")
    assert "are ready" in bell(root)["items"][0]["title"]
    assert bills.make() == 0
    spend(ann, EURO, day=month)
    maintenance.run()
    assert shown(ann)["bills"] == [bill], "only once, and with what was known then"
    everything = root.get(f"{ADMIN}/costs").json()
    assert everything["billed"] == [str(month)]
    row = next(x for x in everything["teams"] if x["id"] == team)
    assert (row["people"], row["costs"]["people"], row["total"]) == (1, 25 * EURO, 25 * EURO)
    assert ann.get(f"{ADMIN}/costs").status_code == 403
    assert ann.get(f"{ADMIN}/bills", params={"month": str(month)}).status_code == 403
    bob, _ = member("Bob", team)
    assert shown(bob)["bills"] == []


def test_an_objection_and_a_correction(root, ann, bill):  # noqa: F811
    team = team_of(ann)
    url = f"{TEAMS}/{team}/bills/{bill['id']}/objections"
    carla, _ = person("Carla")
    assert carla.post(url, json={"text": "x"}).status_code == 404
    other = f"{TEAMS}/{team_of(carla)}/bills/{bill['id']}/objections"
    assert carla.post(other, json={"text": "x"}).status_code == 404
    assert ann.post(url, json={"text": " "}).status_code == 400
    assert ann.post(url, json={"text": "We were not there"}).status_code == 204
    assert ann.post(url, json={"text": "Again"}).status_code == 409
    assert "objects to the bill" in bell(root)["items"][0]["title"]
    answer = f"{ADMIN}/bills/{bill['id']}/answer"
    too_much = {"answer": "Right", "amount": -99 * EURO, "text": "x"}
    assert root.put(answer, json=too_much).status_code == 400
    body = {"answer": "You are right", "amount": -5 * EURO, "text": "Not used"}
    assert root.put(answer, json=body).status_code == 204
    assert root.put(answer, json=body).status_code == 409
    now = shown(ann)["bills"][0]
    assert now["total"] == 22_500_000 and now["lines"][-1]["part"] == "correction"
    assert now["objections"][0]["answer"] == "You are right"
    told = bell(ann)["items"][0]
    assert "was answered" in told["title"] and "€22.50" in told["text"]
    more = f"{ADMIN}/bills/{bill['id']}/corrections"
    assert root.post(more, json={"text": "", "amount": EURO}).status_code == 400
    assert root.post(more, json={"text": "Rounding", "amount": EURO}).status_code == 204
    assert shown(ann)["bills"][0]["total"] == 23_500_000


def test_a_charged_bill_never_changes(root, ann, bill):  # noqa: F811
    team, url = team_of(ann), f"{ADMIN}/bills/charge"
    body = {"month": bill["month"]}
    r = root.post(url, json=body)
    assert r.status_code == 409 and "time for objections" in r.json()["detail"]
    # Until then, it follows the cost center.
    settings = {"name": "Chassis 7", "cost_center": "4712", "about": ""}
    ann.put(f"{TEAMS}/{team}", json=settings)
    now = shown(ann)["bills"][0]
    assert (now["name"], now["cost_center"]) == ("Chassis 7", "4712")
    with session_scope() as s:
        s.execute(update(Bill).values(object_until=today() - timedelta(days=1)))
    objection = f"{TEAMS}/{team}/bills/{bill['id']}/objections"
    assert "were possible until" in ann.post(objection, json={"text": "x"}).json()["detail"]
    assert ann.post(url, json=body).status_code == 403
    assert root.post(url, json=body).status_code == 204
    assert "was charged" in bell(ann)["items"][0]["title"]
    ann.put(f"{TEAMS}/{team}", json=settings | {"cost_center": "4713"})
    now = shown(ann)["bills"][0]
    assert (now["state"], now["cost_center"], now["charged_by"]) == ("charged", "4712", "Root")
    correction = f"{ADMIN}/bills/{bill['id']}/corrections"
    assert root.post(correction, json={"text": "x", "amount": 1 * EURO}).status_code == 409
    assert now in root.get(f"{ADMIN}/bills", params=body).json()
    assert root.post(url, json=body).status_code == 409


def test_an_objection_stops_the_charge(root, ann, bill):  # noqa: F811
    ann.post(f"{TEAMS}/{team_of(ann)}/bills/{bill['id']}/objections", json={"text": "Why?"})
    with session_scope() as s:
        s.execute(update(Bill).values(object_until=today() - timedelta(days=1)))
    assert not shown(ann)["bills"][0]["can_charge"]
    root.post(f"{ADMIN}/bills/charge", json={"month": bill["month"]})  # those of other teams
    assert shown(ann)["bills"][0]["state"] == "open"
    root.put(f"{ADMIN}/bills/{bill['id']}/answer", json={"answer": "Because"})
    assert shown(ann)["bills"][0]["can_charge"]


def test_bills_after_the_server_was_off(root, ann):  # noqa: F811
    """Those of the last three months, also of a team that is closed by now"""
    month = money.this_month()
    for _ in range(5):
        month = money.before(month)
    price(month=month)
    past(team_of(ann), month)
    bob, _ = person("Bob")
    gone = team_of(bob)
    past(gone, month)
    assert bob.delete(f"{TEAMS}/{gone}").status_code == 204
    last = money.before(money.this_month())
    with session_scope() as s:
        at = money.start_of(last) + timedelta(days=3)
        s.execute(update(Team).where(Team.id == gone).values(closed_at=at))
        s.execute(update(TeamMember).where(TeamMember.team_id == gone).values(until=at))
    bills.make()
    assert [x["month"] for x in shown(ann)["bills"]] == [
        str(last), str(money.before(last)), str(money.before(money.before(last))),
    ]  # fmt: skip
    with session_scope() as s:
        count = select(func.count()).where(Bill.team_id == gone)
        assert s.scalar(count) == 3
    assert bills.make() == 0


def test_five_working_days():
    assert bills.last_day(date(2027, 1, 1)) == date(2027, 1, 8)  # a Friday
    assert bills.last_day(date(2026, 12, 1)) == date(2026, 12, 8)
    assert bills.last_day(date(2026, 8, 1)) == date(2026, 8, 7)  # a Saturday


def test_limits_are_in_the_history(ann):
    limit(ann, most=900, most_ai=100)
    limit(ann, most=900)
    with session_scope() as s:
        rows = s.scalars(select(TeamChange).where(TeamChange.team_id == team_of(ann)))
        found = {(x.what, x.before, x.after) for x in rows}
    assert found == {
        ("most", "", "900000000"), ("most_ai", "", "100000000"), ("most_ai", "100000000", ""),
    }  # fmt: skip
    assert ai_usage.report


def test_nobody_asks_without_somebody_who_pays(monkeypatch):
    """A program that forgets to import services/ai_payer.py would else bill nothing."""
    monkeypatch.setattr(get_settings(), "ai_base_url", "http://localhost:9/v1")
    monkeypatch.setattr(get_settings(), "ai_model", "m")
    monkeypatch.setattr(ai, "payer", ai.Payer())
    with pytest.raises(NotImplementedError):
        ai.ask("", "", ai.Answer, ai.Asker("x", "search", token=AiWay.SERVER))
