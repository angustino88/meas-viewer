"""What people should know: in the tool behind the bell, and by e-mail if the server can send some.

`tell` only writes rows, in the same transaction as what has happened. So nobody hears of something
that was rolled back, and nothing is lost when the mail server is down: `send_waiting` runs every
minute and tries again later.

`about` says what it is about, such as "membership:<user>". It keeps people from getting the same
thing twice: one that is unread is changed or replaced instead, and when somebody has answered a
question, it is read for all others too. What was read within the first minute needs no e-mail, and
what stays unread gets another one when something new happens, but not within an hour.
"""

import logging
from collections.abc import Iterable
from datetime import timedelta
from enum import StrEnum

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.core.db import session_scope
from app.domain.models import MailState, Notification, User, utcnow
from app.services import mail

log = logging.getLogger(__name__)


class Topic(StrEnum):
    """People choose for each of them whether they want e-mails."""

    MEMBERSHIP = "membership"
    WORKSPACES = "workspaces"
    FEEDBACK = "feedback"
    SERVER = "server"  # only for administrators


MOST = 50  # in the list
KEPT = timedelta(days=90)
WAIT = timedelta(minutes=1)  # before the e-mail
QUIET = timedelta(hours=1)  # between two e-mails about the same
AGAIN = [timedelta(minutes=x) for x in (2, 10, 60, 240, 720)]  # after each e-mail that failed
TOO_OLD = timedelta(days=2)  # for an e-mail, for example when it was only set up now
LEASE = timedelta(minutes=10)  # when a worker disappears while it sends
AT_ONCE = 50


def address_of(user: User) -> str | None:
    """The user name is mostly the address too. Microsoft only says it when it is set up so."""
    return next((x for x in (user.email, user.username) if mail.is_address(x)), None)


def wants_mail(user: User, topic: str) -> bool:
    return topic not in (user.no_mail or [])


def tell(
    s: Session,
    people: Iterable[User],
    topic: Topic,
    about: str,
    title: str,
    text: str = "",
    link: str = "#/",
) -> None:
    now, title = utcnow(), title[:300]
    for user in people:
        if not user.active:
            continue
        same = select(Notification).where(
            Notification.user_id == user.id, Notification.about == about
        )
        latest = s.scalar(same.order_by(Notification.created_at.desc()).limit(1))
        unread = latest is not None and latest.read_at is None
        recent = same.where(Notification.mail == MailState.SENT, Notification.mail_at > now - QUIET)
        by_mail = (
            mail.available()
            and wants_mail(user, topic)
            and address_of(user) is not None
            and s.scalar(recent.limit(1)) is None
        )
        if unread and (latest.mail == MailState.WAITING or not by_mail):
            latest.title, latest.text, latest.link, latest.created_at = title, text, link, now
            continue
        if unread:
            # Its e-mail was sent long ago, or there was none, for example before the mail server
            # was set up. A new row and not the same again: a mail server can drop an e-mail whose
            # Message-ID it has seen.
            s.delete(latest)
        s.add(
            Notification(
                user_id=user.id,
                topic=topic,
                about=about,
                title=title,
                text=text,
                link=link,
                created_at=now,
                mail=MailState.WAITING if by_mail else MailState.NONE,
                mail_at=now + WAIT if by_mail else None,
            )
        )


def settle(s: Session, about: str, user: User | None = None) -> None:
    """There is nothing to do or to read any more, for this person or for all."""
    rows = update(Notification).where(Notification.about == about, Notification.read_at.is_(None))
    if user:
        rows = rows.where(Notification.user_id == user.id)
    s.execute(rows.values(read_at=utcnow()))


def forget(s: Session, *about: str) -> None:
    """What it was about is gone, so its link would lead nowhere."""
    s.execute(delete(Notification).where(Notification.about.in_(about)))


def latest(s: Session, user: User) -> tuple[list[Notification], int]:
    """And how many are unread"""
    rows = select(Notification).where(Notification.user_id == user.id)
    order = Notification.created_at.desc(), Notification.id
    unread = select(func.count()).where(
        Notification.user_id == user.id, Notification.read_at.is_(None)
    )
    return list(s.scalars(rows.order_by(*order).limit(MOST))), s.scalar(unread)


def read(s: Session, user: User, ids: list[str] | None) -> None:
    rows = update(Notification).where(
        Notification.user_id == user.id, Notification.read_at.is_(None)
    )
    if ids is not None:
        rows = rows.where(Notification.id.in_(ids))
    s.execute(rows.values(read_at=utcnow()))


def forget_old(s: Session) -> None:
    s.execute(delete(Notification).where(Notification.created_at < utcnow() - KEPT))


# ---------------------------------------------------------------- e-mails


def send_waiting() -> int:
    """How many were sent"""
    if not mail.available():
        return 0
    with session_scope() as s:
        ids = s.scalars(
            select(Notification.id)
            .where(Notification.mail == MailState.WAITING, Notification.mail_at <= utcnow())
            .order_by(Notification.mail_at)
            .limit(AT_ONCE)
        ).all()
    sent = 0
    for x in ids:
        if (taken := _take(x)) is None:
            continue
        tries, message = taken
        state, wait = MailState.SENT, None
        # No addresses in the log
        try:
            mail.send(message)
            sent += 1
        except mail.MailRefused:
            log.warning("The e-mail %s was refused", x)
            state = MailState.FAILED
        except mail.MailFailed as e:
            log.warning("The e-mail %s was not sent, try %s: %s", x, tries, e)
            wait = AGAIN[tries - 1] if tries <= len(AGAIN) else None
            state = MailState.WAITING if wait else MailState.FAILED
        with session_scope() as s:
            values = {"mail": state, "mail_at": utcnow() + (wait or timedelta(0))}
            s.execute(update(Notification).where(Notification.id == x).values(**values))
        if wait:
            break  # the server is mostly down for all. The others are tried again in a minute.
    return sent


def _take(notification_id: str) -> tuple[int, mail.Mail] | None:
    """Only one worker gets it, with the number of the try. Nobody waits for a mail server while
    the database is locked."""
    with session_scope() as s:
        x = s.get(Notification, notification_id)
        if x is None:
            return None
        user = s.get_one(User, x.user_id)
        to = address_of(user)
        still = x.read_at is None and x.created_at > utcnow() - TOO_OLD
        wanted = still and user.active and wants_mail(user, x.topic) and to is not None
        tries = x.mail_tries + 1
        taken = s.execute(
            update(Notification)
            .where(
                Notification.id == x.id,
                Notification.mail == MailState.WAITING,
                Notification.mail_tries == x.mail_tries,
            )
            .values(
                mail=MailState.WAITING if wanted else MailState.NONE,
                mail_tries=tries,
                mail_at=utcnow() + LEASE,
            )
            .execution_options(synchronize_session=False)
        )
        if not taken.rowcount or not wanted:
            return None
        return tries, mail.Mail(x.id, to, x.topic.capitalize(), x.title, x.text, x.link)


def problems(s: Session) -> int:
    """E-mails of the last days that did not arrive, for the administrators"""
    late = Notification.mail == MailState.WAITING, Notification.mail_tries > 0
    count = select(func.count()).select_from(Notification)
    count = count.where(Notification.created_at > utcnow() - timedelta(days=7))
    failed = s.scalar(count.where(Notification.mail == MailState.FAILED))
    return failed + s.scalar(count.where(*late))
