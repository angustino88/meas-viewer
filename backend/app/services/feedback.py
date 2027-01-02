"""Bugs, wishes and questions of the users about the tool, and the board on which the administrators
work on them.

What somebody writes or shows in a picture can say something about a private recording, so only
this person and the administrators can read it. `unseen` and `waiting` say on which side something
new has to be read.
"""

import logging
import re
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.core.config import get_settings
from app.domain.models import (
    Feedback,
    FeedbackComment,
    FeedbackNumber,
    FeedbackPicture,
    FeedbackState,
    User,
    new_id,
    utcnow,
)
from app.services import cleanup, notifications, roles
from app.services.errors import ServiceError
from app.services.notifications import Topic
from app.storage.local import LocalStorage

log = logging.getLogger(__name__)

MOST_OPEN = 100  # of one person
MOST_COMMENTS = 500  # on one of them
MOST_PICTURES = 5  # at once, and
MOST_PICTURES_IN_ALL = 50  # with all comments. The page says these too, see feedback.ts there
MOST_PICTURE_BYTES = 5_000_000
CLOSED = (FeedbackState.DONE, FeedbackState.DECLINED)
MOST_CLOSED = 200  # on the board


def _text(text: str, what: str) -> str:
    if not (text := text.strip()):
        raise ServiceError(400, f"Enter a {what}.")
    return text


def find(s: Session, user: User, feedback_id: str) -> Feedback:
    """With the ID, or with the number that people see."""
    if re.fullmatch(r"[0-9]{1,9}", feedback_id):  # an ID has 32 characters
        f = s.scalar(select(Feedback).where(Feedback.number == int(feedback_id)))
    else:
        f = s.get(Feedback, feedback_id)
    if f is None or not (f.user_id == user.id or roles.is_admin(user)):
        raise ServiceError(404, "This request does not exist or was deleted.")
    return f


def _media_type(content: bytes) -> str:
    """From what is in the file, because its name and what the browser says can be wrong."""
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if content.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if content.startswith(b"RIFF") and content[8:12] == b"WEBP":
        return "image/webp"
    raise ServiceError(400, "Only PNG, JPEG and WebP pictures can be added.")


def _add_pictures(
    s: Session, storage: LocalStorage, pictures: list[bytes], f: Feedback, comment_id: str | None
) -> None:
    """If the transaction fails after this, the cleanup removes the files."""
    if not pictures:
        return
    if len(pictures) > MOST_PICTURES:
        raise ServiceError(400, f"You can add {MOST_PICTURES} pictures at once.")
    if any(len(x) > MOST_PICTURE_BYTES for x in pictures):
        raise ServiceError(413, f"A picture can have {MOST_PICTURE_BYTES // 1_000_000} MB.")
    types = [_media_type(x) for x in pictures]
    if len(picture_ids(s, f)) + len(pictures) > MOST_PICTURES_IN_ALL:
        raise ServiceError(409, f"One request can have {MOST_PICTURES_IN_ALL} pictures.")
    if cleanup.used_percent() > get_settings().disk_block_percent:
        raise ServiceError(507, "The disk of the server is full. Send it without pictures.")
    for i, (content, media_type) in enumerate(zip(pictures, types, strict=True)):
        p = FeedbackPicture(
            id=new_id(),
            feedback_id=f.id,
            comment_id=comment_id,
            position=i,
            media_type=media_type,
        )
        storage.picture_path(p.id).write_bytes(content)
        s.add(p)


def picture_ids(s: Session, f: Feedback) -> list[tuple[str, str | None]]:
    """(ID, ID of the comment) in the order in which they were added to each comment."""
    rows = select(FeedbackPicture.id, FeedbackPicture.comment_id)
    rows = rows.where(FeedbackPicture.feedback_id == f.id)
    return [tuple(x) for x in s.execute(rows.order_by(FeedbackPicture.position))]


def find_picture(s: Session, user: User, feedback_id: str, picture_id: str) -> FeedbackPicture:
    f, p = find(s, user, feedback_id), s.get(FeedbackPicture, picture_id)
    if p is None or p.feedback_id != f.id:
        raise ServiceError(404, "This picture does not exist.")
    return p


def create(
    s: Session,
    storage: LocalStorage,
    user: User,
    pictures: list[bytes],
    title: str,
    text: str,
    **rest: str,
) -> Feedback:
    f = Feedback(user_id=user.id, title=_text(title, "title"), text=_text(text, "text"), **rest)
    mine = select(func.count()).select_from(Feedback).where(Feedback.user_id == user.id)
    if s.scalar(mine.where(Feedback.state.not_in(CLOSED))) >= MOST_OPEN:
        raise ServiceError(409, f"You can have {MOST_OPEN} open requests. Delete one first.")
    number = FeedbackNumber()
    s.add(number)
    s.flush()
    f.number = number.id
    s.add(f)
    s.flush()
    _add_pictures(s, storage, pictures, f, None)
    _tell_board(s, f, user, f"{user.display_name} has sent #{f.number}: {f.title}")
    return f


def _about(f: Feedback, board: bool) -> str:
    return f"{'board' if board else 'feedback'}:{f.id}"


def _tell_board(s: Session, f: Feedback, by: User, title: str) -> None:
    """The one who works on it, or all administrators"""
    people = [f.assigned_to] if f.assigned_to else roles.administrators(s)
    people = [x for x in people if x.id != by.id]
    link = f"#/feedback/board/{f.number}"
    notifications.tell(s, people, Topic.FEEDBACK, _about(f, True), title, link=link)


def comments(s: Session, f: Feedback) -> list[FeedbackComment]:
    rows = select(FeedbackComment).where(FeedbackComment.feedback_id == f.id)
    order = (FeedbackComment.created_at, FeedbackComment.id)
    return list(s.scalars(rows.options(joinedload(FeedbackComment.user)).order_by(*order)))


def comment(
    s: Session, storage: LocalStorage, user: User, f: Feedback, pictures: list[bytes], text: str
) -> None:
    text = text.strip() if pictures else _text(text, "text")
    count = select(func.count()).where(FeedbackComment.feedback_id == f.id)
    if s.scalar(count) >= MOST_COMMENTS:
        raise ServiceError(409, f"One request can have {MOST_COMMENTS} comments.")
    c = FeedbackComment(feedback_id=f.id, user_id=user.id, text=text)
    s.add(c)
    s.flush()
    _add_pictures(s, storage, pictures, f, c.id)
    _moved(s, f, user, "There is an answer to")


def _moved(s: Session, f: Feedback, by: User, what: str) -> None:
    """The other side has something to read. An administrator can also have own requests.

    What was said is not in the notification: it can be about a private recording, and an e-mail
    leaves the server."""
    f.updated_at = utcnow()
    f.unseen = by.id != f.user_id
    f.waiting = not roles.is_admin(by)
    if f.unseen:
        title, link = f"{what} your request #{f.number}: {f.title}", f"#/feedback/{f.number}"
        notifications.tell(s, [f.user], Topic.FEEDBACK, _about(f, False), title, link=link)
    if f.waiting:
        _tell_board(s, f, by, f"{by.display_name} has answered in #{f.number}: {f.title}")
    else:
        notifications.settle(s, _about(f, True))


def seen(s: Session, user: User, f: Feedback) -> None:
    for board in (False, True):
        notifications.settle(s, _about(f, board), user)
    if f.user_id == user.id:  # an administrator who reads it does not count
        f.unseen = False


_NOW = {
    FeedbackState.NEW: "New again:",
    FeedbackState.PLANNED: "Planned now:",
    FeedbackState.ACTIVE: "In progress now:",
    FeedbackState.DONE: "Done:",
    FeedbackState.DECLINED: "Declined:",
}


def change(s: Session, by: User, f: Feedback, changes: dict[str, Any]) -> None:
    if person := changes.get("assigned_to_id"):
        user = s.get(User, person)
        if user is None or not roles.is_admin(user):
            raise ServiceError(400, "Only administrators can work on a request.")
    if changes.get("state", f.state) != f.state:
        _moved(s, f, by, _NOW[changes["state"]])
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


def delete(s: Session, user: User, f: Feedback) -> list[str]:
    """The pictures whose files have to be deleted after the transaction."""
    if not can_delete(s, user, f):
        raise ServiceError(
            403, "This request is already in progress. Only administrators can delete it."
        )
    log.info("User %s deleted the feedback #%s of user %s", user.id, f.number, f.user_id)
    pictures = [x for x, _ in picture_ids(s, f)]
    notifications.forget(s, _about(f, False), _about(f, True))
    s.delete(f)
    return pictures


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


def news(s: Session, user: User) -> tuple[int, int | None]:
    def count(*where) -> int:
        return s.scalar(select(func.count()).select_from(Feedback).where(*where))

    answers = count(and_(Feedback.user_id == user.id, Feedback.unseen))
    if not roles.is_admin(user):
        return answers, None
    return answers, count(or_(Feedback.state == FeedbackState.NEW, Feedback.waiting))
