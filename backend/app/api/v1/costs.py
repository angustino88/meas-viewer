"""Prices, costs, services and bills. The rules are in app/services: prices.py, costs.py, and
bills.py. What the managers of a team do with them is in teams.py."""

from datetime import date

from fastapi import APIRouter, Depends

from app.api.deps import Admin, CurrentUser, Db, administrator
from app.api.schemas import (
    AllCosts,
    BillOut,
    CorrectionIn,
    CostLine,
    ModelPriceIn,
    MonthIn,
    ObjectionAnswer,
    ObjectionOut,
    Prices,
    PricesIn,
    PricesOut,
    ServiceIn,
    ServiceWaiting,
    TeamCostRow,
)
from app.core.config import get_settings
from app.core.days import today
from app.domain.models import Bill, BillState, PriceList
from app.llm import ai_tokens
from app.services import bills, costs, money, prices, teams

router = APIRouter(tags=["costs"])
# Required here for all of them, as in admin.py
for_admins = APIRouter(prefix="/admin", tags=["costs"], dependencies=[Depends(administrator)])


def _list(x: PriceList | None) -> PricesOut | None:
    return x and PricesOut(
        month=x.month, person=x.person, person_bytes=x.person_bytes, storage=x.storage
    )


@router.get("/prices")
def show_prices(s: Db, _user: CurrentUser) -> Prices:
    """Everybody can read them."""
    models, server = prices.models(s), ai_tokens.of_server()
    known, next_list = {x.model for x in models}, prices.coming(s)
    active = prices.active(s) or next_list is not None
    return Prices(
        currency=get_settings().currency,
        active=active,
        now=_list(prices.of_month(s, money.this_month())),
        next=_list(next_list),
        next_month=money.after(money.this_month()),
        models=[ModelPriceIn(model=x.model, sent=x.sent, received=x.received) for x in models],
        unpriced=server.model if server and active and server.model not in known else None,
    )


@for_admins.put("/prices")
def set_prices(body: PricesIn, s: Db, admin: Admin) -> Prices:
    """From the next month on"""
    prices.set_next(s, admin, body.person, body.person_bytes, body.storage)
    s.commit()
    return show_prices(s, admin)


@for_admins.delete("/prices")
def drop_prices(s: Db, admin: Admin) -> Prices:
    """Those of the next month"""
    prices.drop_next(s)
    s.commit()
    return show_prices(s, admin)


@for_admins.put("/prices/models")
def set_model(body: ModelPriceIn, s: Db, admin: Admin) -> Prices:
    prices.set_model(s, admin, body.model, body.sent, body.received)
    s.commit()
    return show_prices(s, admin)


@for_admins.delete("/prices/models")
def drop_model(model: str, s: Db, admin: Admin) -> Prices:
    prices.drop_model(s, model)
    s.commit()
    return show_prices(s, admin)


# ---------------------------------------------------------------- what the teams owe


@for_admins.get("/costs")
def all_costs(s: Db, admin: Admin) -> AllCosts:
    rows, waiting = [], []
    for team in teams.all_of(s, admin):
        now = costs.of_month(s, team)
        rows.append(
            TeamCostRow(
                id=team.id,
                name=team.name,
                cost_center=team.cost_center,
                used=ai_tokens.way_of(team),
                people=now.people,
                costs={x: now.of(x) for x in ("people", "ai", "storage", "service")},
                total=now.total,
                most=team.most,
            )
        )
        waiting += [
            ServiceWaiting(
                id=x.id,
                team_id=team.id,
                team=team.name,
                text=x.text,
                amount=x.amount,
                created_at=x.created_at,
            )
            for x in bills.services(s, team)
            if x.decided_at is None
        ]
    return AllCosts(
        currency=get_settings().currency,
        month=money.this_month(),
        teams=rows,
        billed=bills.months(s),
        services=waiting,
    )


def bill_row(x: Bill) -> BillOut:
    still_open = x.state == BillState.OPEN
    return BillOut(
        id=x.id,
        month=x.month,
        name=x.name,
        cost_center=x.cost_center,
        lines=[CostLine(**y) for y in x.lines],
        total=x.total,
        state=x.state,
        object_until=x.object_until,
        can_object=still_open and today() <= x.object_until and bills.unanswered(x) is None,
        can_charge=bills.can_charge(x),
        created_at=x.created_at,
        charged_at=x.charged_at,
        charged_by=x.charged_by and x.charged_by.display_name,
        objections=[
            ObjectionOut(
                text=y.text,
                by=y.by.display_name,
                at=y.at,
                answer=y.answer,
                answered_by=y.answered_by and y.answered_by.display_name,
                answered_at=y.answered_at,
            )
            for y in x.objections
        ],
    )


@for_admins.get("/bills")
def bills_of(month: date, s: Db) -> list[BillOut]:
    return [bill_row(x) for x in bills.of_all(s, month)]


@for_admins.post("/bills/charge", status_code=204)
def charge(body: MonthIn, s: Db, admin: Admin) -> None:
    bills.charge(s, admin, body.month)
    s.commit()


@for_admins.post("/bills/{bill_id}/corrections", status_code=204)
def correct(bill_id: str, body: CorrectionIn, s: Db, admin: Admin) -> None:
    bills.correct(s, admin, bills.find(s, bill_id), body.text, body.amount)
    s.commit()


@for_admins.put("/bills/{bill_id}/answer", status_code=204)
def answer(bill_id: str, body: ObjectionAnswer, s: Db, admin: Admin) -> None:
    x = bills.find(s, bill_id)
    bills.answer(s, admin, x, body.answer, body.amount, body.text)
    s.commit()


@for_admins.post("/teams/{team_id}/services", status_code=201)
def offer_service(team_id: str, body: ServiceIn, s: Db, admin: Admin) -> dict:
    team = teams.find(s, admin, team_id)
    x = bills.offer(s, admin, team, body.text, body.amount, body.feedback)
    s.commit()
    return {"id": x.id}


@for_admins.delete("/teams/{team_id}/services/{service_id}", status_code=204)
def withdraw_service(team_id: str, service_id: str, s: Db, admin: Admin) -> None:
    bills.withdraw(s, teams.find(s, admin, team_id), service_id)
    s.commit()
