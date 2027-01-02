"""What using Meadas costs. Administrators choose the prices, and everybody can read them.

- New prices for people and storage begin with the next month, and the managers of all teams hear
  about them before. So nobody pays more for a month that has begun.
- The price of a model counts at once, because its provider can change it at any time. Each question
  keeps the cost that it had.
- As soon as there is any price, a model without one cannot be used with the token of Meadas: nobody
  would notice what it costs. 0 is a price too, such as for a model on an own server.
- As long as there is no price above 0, nothing costs anything, and nobody sees amounts.
"""

import logging
from datetime import date

from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from app.domain.models import ModelPrice, PriceList, Team, TeamMember, TeamRole, User, utcnow
from app.services import money, notifications
from app.services.errors import ServiceError
from app.services.notifications import Topic

log = logging.getLogger(__name__)


def of_month(s: Session, month: date) -> PriceList | None:
    """The newest list that had begun by then"""
    rows = select(PriceList).where(PriceList.month <= month)
    return s.scalar(rows.order_by(PriceList.month.desc()).limit(1))


def coming(s: Session) -> PriceList | None:
    return s.get(PriceList, money.after(money.this_month()))


def models(s: Session) -> list[ModelPrice]:
    return list(s.scalars(select(ModelPrice).order_by(ModelPrice.model)))


def active(s: Session, month: date | None = None) -> bool:
    """Whether anything costs something in this month"""
    x = of_month(s, month or money.this_month())
    if x and (x.person or x.storage):
        return True
    some = select(ModelPrice.model).where(or_(ModelPrice.sent > 0, ModelPrice.received > 0))
    return s.scalar(some.limit(1)) is not None


def set_next(s: Session, by: User, person: int, person_bytes: int, storage: int) -> PriceList:
    """For the next month, also again until it begins"""
    month = money.after(money.this_month())
    now = of_month(s, month)
    new = (person, person_bytes, storage)
    if now and (now.person, now.person_bytes, now.storage) == new:
        raise ServiceError(409, "These prices already apply.")
    x = s.get(PriceList, month) or PriceList(month=month)
    x.person, x.person_bytes, x.storage = new
    x.by_id, x.at = by.id, utcnow()
    s.add(x)
    s.flush()
    log.warning("User %s set the prices from %s on: %s", by.id, month, new)
    title = f"New prices from 1 {money.name_of(month)}"
    text = (
        f"Subscription: {money.text(person)} per person and month, including "
        f"{person_bytes / money.GB:g} GB of storage. Additional storage: {money.text(storage)} per "
        "GB and month."
    )
    _tell(s, "prices", title, text)
    return x


def _tell(s: Session, about: str, title: str, text: str) -> None:
    managers = (
        select(User)
        .join(TeamMember, TeamMember.user_id == User.id)
        .join(Team, TeamMember.team_id == Team.id)
        .where(
            TeamMember.until.is_(None),
            TeamMember.role == TeamRole.MANAGER,
            Team.closed_at.is_(None),
            User.active,
        )
    )
    notifications.tell(s, s.scalars(managers).unique(), Topic.TEAMS, about, title, text, "#/team")


def drop_next(s: Session) -> None:
    """Before it has begun"""
    if (x := coming(s)) is None:
        raise ServiceError(409, "No new prices are planned.")
    s.delete(x)
    title = "The planned prices were withdrawn"
    _tell(s, "prices", title, "The current prices continue to apply.")


def set_model(s: Session, by: User, model: str, sent: int, received: int) -> None:
    if not (model := " ".join(model.split())):
        raise ServiceError(400, "Enter the name of the model.")
    x = s.get(ModelPrice, model) or ModelPrice(model=model)
    x.sent, x.received, x.by_id, x.at = sent, received, by.id, utcnow()
    s.add(x)
    log.warning("User %s set the price of the model %s: %s, %s", by.id, model, sent, received)


def drop_model(s: Session, model: str) -> None:
    if not s.execute(delete(ModelPrice).where(ModelPrice.model == model)).rowcount:
        raise ServiceError(404, "This model has no price.")


def of_model(s: Session, model: str) -> tuple[int, int]:
    """For the tokens sent and received. Before a question with the token of Meadas."""
    if x := s.get(ModelPrice, model):
        return x.sent, x.received
    if active(s):
        raise ServiceError(
            409,
            f"The Meadas token cannot be used at the moment, because no price has been set for the "
            f"model {model}. Contact an administrator.",
        )
    return 0, 0
