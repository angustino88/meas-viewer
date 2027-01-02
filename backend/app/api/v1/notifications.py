"""What is behind the bell. The rules are in app/services/notifications.py."""

from fastapi import APIRouter

from app.api.deps import CurrentUser, Db
from app.api.schemas import MailChoice, MailState, NotificationOut, NotificationsOut, ReadIn
from app.services import mail, notifications, roles
from app.services.notifications import Topic

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("")
def show(s: Db, user: CurrentUser) -> NotificationsOut:
    rows, unread = notifications.latest(s, user)
    return NotificationsOut(
        unread=unread,
        items=[
            NotificationOut(
                id=x.id,
                topic=x.topic,
                title=x.title,
                text=x.text,
                link=x.link,
                at=x.created_at,
                read=x.read_at is not None,
            )
            for x in rows
        ],
        mail=MailState(
            address=notifications.address_of(user) if mail.available() else None,
            topics={
                x: notifications.wants_mail(user, x)
                for x in Topic
                if x != Topic.SERVER or roles.is_admin(user)
            },
        ),
    )


@router.put("/read", status_code=204)
def read(body: ReadIn, s: Db, user: CurrentUser) -> None:
    notifications.read(s, user, body.ids)
    s.commit()


@router.put("/mail", status_code=204)
def choose_mail(body: MailChoice, s: Db, user: CurrentUser) -> None:
    """Whether to get e-mails about this"""
    others = [x for x in user.no_mail or [] if x != body.topic]
    user.no_mail = others if body.wanted else [*others, body.topic]
    s.commit()
