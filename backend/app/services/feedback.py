"""Bugs, wishes and questions of the users about the tool, and the board on which the administrators
work on them.

What somebody writes can say something about a private recording, so only this person and the
administrators can read it. `unseen` and `waiting` say on which side something new has to be read.
"""

import logging
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.domain.models import Feedback, FeedbackComment, FeedbackState, User, utcnow
from app.services import roles
from app.services.errors import ServiceError

log = logging.getLogger(__name__)

MOST_OPEN = 100  # of one person
MOST_COMMENTS = 500  # on one of them
CLOSED = (FeedbackState.DONE, FeedbackState.DECLINED)
MOST_CLOSED = 200  # on the board


def _text(text: str, what: str) -> str:
    if not (text := text.strip()):
        raise ServiceError(400, f"Enter a {what}.")
    return text


def find(s: Session, user: User, feedback_id: str) -> Feedback:
    f = s.get(Feedback, feedback_id)
    if f is None or not (f.user_id == user.id or roles.is_admin(user)):
        raise ServiceError(404, "This request does not exist or was deleted.")
    return f


def create(s: Session, user: User, title: str, text: str, **rest: str) -> Feedback:
    f = Feedback(user_id=user.id, title=_text(title, "title"), text=_text(text, "text"), **rest)
    mine = select(func.count()).select_from(Feedback).where(Feedback.user_id == user.id)
    if s.scalar(mine.where(Feedback.state.not_in(CLOSED))) >= MOST_OPEN:
        raise ServiceError(409, f"You can have {MOST_OPEN} open requests. Delete one first.")
    s.add(f)
    s.flush()
    return f


def comments(s: Session, f: Feedback) -> list[FeedbackComment]:
    rows = select(FeedbackComment).where(FeedbackComment.feedback_id == f.id)
    order = (FeedbackComment.created_at, FeedbackComment.id)
    return list(s.scalars(rows.options(joinedload(FeedbackComment.user)).order_by(*order)))


def comment(s: Session, user: User, f: Feedback, text: str) -> None:
    text = _text(text, "text")
    count = select(func.count()).where(FeedbackComment.feedback_id == f.id)
    if s.scalar(count) >= MOST_COMMENTS:
        raise ServiceError(409, f"One request can have {MOST_COMMENTS} comments.")
    s.add(FeedbackComment(feedback_id=f.id, user_id=user.id, text=text))
    _moved(f, user)


def _moved(f: Feedback, by: User) -> None:
    """The other side has something to read. An administrator can also have own requests."""
    f.updated_at = utcnow()
    f.unseen = by.id != f.user_id
    f.waiting = not roles.is_admin(by)


def change(s: Session, by: User, f: Feedback, changes: dict[str, Any]) -> None:
    if person := changes.get("assigned_to_id"):
        user = s.get(User, person)
        if user is None or not roles.is_admin(user):
            raise ServiceError(400, "Only administrators can work on a request.")
    if changes.get("state", f.state) != f.state:
        _moved(f, by)
    for key, value in changes.items():
        setattr(f, key, value)


def can_delete(s: Session, user: User, f: Feedback) -> bool:
    """One's own only as long as nobody has begun with it."""
    if roles.is_admin(user):
        return True
    answered = select(FeedbackComment.id).where(
        FeedbackComment.feedback_id == f.id, FeedbackComment.user_id != f.user_id
    )
    return f.state == FeedbackState.NEW and s.scalar(answered.limit(1)) is None


def delete(s: Session, user: User, f: Feedback) -> None:
    if not can_delete(s, user, f):
        raise ServiceError(403, "Somebody works on it already, so only administrators delete it.")
    log.info("User %s deleted the feedback %s of user %s", user.id, f.id, f.user_id)
    s.delete(f)


def _with_count():
    count = (
        select(func.count())
        .where(FeedbackComment.feedback_id == Feedback.id)
        .correlate(Feedback)
        .scalar_subquery()
    )
    people = joinedload(Feedback.user), joinedload(Feedback.assigned_to)
    return select(Feedback, count).options(*people)


def own(s: Session, user: User) -> list[tuple[Feedback, int]]:
    rows = _with_count().where(Feedback.user_id == user.id)
    return [tuple(x) for x in s.execute(rows.order_by(Feedback.created_at.desc(), Feedback.id))]


def board(s: Session) -> tuple[list[tuple[Feedback, int]], int]:
    """All that are open and the latest of the others, and how many are left out."""
    closed = Feedback.state.in_(CLOSED)
    # One that waits for an answer is never left out.
    latest = Feedback.waiting.desc(), Feedback.updated_at.desc(), Feedback.id
    rows = [tuple(x) for x in s.execute(_with_count().where(~closed))]
    done = [
        tuple(x)
        for x in s.execute(_with_count().where(closed).order_by(*latest).limit(MOST_CLOSED))
    ]
    all_closed = s.scalar(select(func.count()).select_from(Feedback).where(closed))
    return rows + done, all_closed - len(done)


def administrators(s: Session) -> list[User]:
    people = s.scalars(select(User).where(User.active).order_by(func.lower(User.display_name)))
    return [x for x in people if roles.is_admin(x)]


def news(s: Session, user: User) -> tuple[int, int | None]:
    def count(*where) -> int:
        return s.scalar(select(func.count()).select_from(Feedback).where(*where))

    answers = count(and_(Feedback.user_id == user.id, Feedback.unseen))
    if not roles.is_admin(user):
        return answers, None
    return answers, count(or_(Feedback.state == FeedbackState.NEW, Feedback.waiting))
