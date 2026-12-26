"""How a visitor becomes a member: the person asks, and an administrator answers.

    ask ──> waiting ──> approved   the person is a member at once, without signing in again
               │  └───> declined   with an answer, if the administrator has written one
               └ withdraw          forgets it, because nobody has answered yet

A person has at most one that is waiting. The database makes sure of that, also when the button is
clicked in two windows. After an answer, the person can ask again. Answers stay, so that the next
administrator knows about them.
"""

from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.domain.models import MembershipRequest, RequestState, SystemRole, User, utcnow
from app.services import notifications, roles
from app.services.errors import ServiceError
from app.services.notifications import Topic


def _about(user: User) -> str:
    return f"membership:{user.id}"


def latest(s: Session, user: User) -> MembershipRequest | None:
    return s.scalar(
        select(MembershipRequest)
        .where(MembershipRequest.user_id == user.id)
        .order_by(MembershipRequest.created_at.desc())
        .limit(1)
    )


def ask(s: Session, user: User, reason: str) -> None:
    if roles.role_of(user) != SystemRole.VISITOR:
        raise ServiceError(409, "You are a member already.")
    if not (reason := reason.strip()):
        raise ServiceError(400, "Say in a few words what you need it for.")
    s.add(MembershipRequest(user_id=user.id, reason=reason))
    try:
        s.flush()
    except IntegrityError as e:
        s.rollback()
        raise ServiceError(409, "You have already asked. An administrator will answer.") from e
    title = f"{user.display_name} wants to become a member"
    people = roles.administrators(s)
    notifications.tell(s, people, Topic.MEMBERSHIP, _about(user), title, reason, "#/admin")


def withdraw(s: Session, user: User) -> None:
    found = s.execute(
        delete(MembershipRequest).where(
            MembershipRequest.user_id == user.id,
            MembershipRequest.state == RequestState.WAITING,
        )
    )
    if not found.rowcount:
        raise ServiceError(409, "This request was answered already.")
    notifications.settle(s, _about(user))


def seen(s: Session, user: User) -> None:
    """The person has read the answer."""
    s.execute(
        update(MembershipRequest).where(MembershipRequest.user_id == user.id).values(unseen=False)
    )
    for about in (f"role:{user.id}", f"declined:{user.id}"):
        notifications.settle(s, about, user)


def waiting(s: Session) -> list[tuple[MembershipRequest, MembershipRequest | None]]:
    """The oldest first, each with the last answer that the person got before."""
    rows = s.scalars(
        select(MembershipRequest)
        .join(MembershipRequest.user)
        .where(MembershipRequest.state == RequestState.WAITING, User.active)
        .options(joinedload(MembershipRequest.user))
        .order_by(MembershipRequest.created_at, MembershipRequest.id)
    ).all()
    # Somebody can be in MV_ADMINS since then.
    rows = [x for x in rows if roles.role_of(x.user) == SystemRole.VISITOR]
    before: dict[str, MembershipRequest] = {}
    for x in s.scalars(
        select(MembershipRequest)
        .where(
            MembershipRequest.user_id.in_([x.user_id for x in rows]),
            MembershipRequest.state != RequestState.WAITING,
        )
        .options(joinedload(MembershipRequest.decided_by))
        .order_by(MembershipRequest.created_at)
    ):
        before[x.user_id] = x
    return [(x, before.get(x.user_id)) for x in rows]


def answer(s: Session, by: User, request_id: str, approve: bool, text: str) -> None:
    # Only one of two administrators who click at the same moment gets a row.
    found = s.execute(
        update(MembershipRequest)
        .where(MembershipRequest.id == request_id, MembershipRequest.state == RequestState.WAITING)
        .values(
            state=RequestState.APPROVED if approve else RequestState.DECLINED,
            answer=text.strip(),
            decided_at=utcnow(),
            decided_by_id=by.id,
            unseen=True,
        )
    )
    if not found.rowcount:
        raise ServiceError(
            409, "This request was withdrawn, or another administrator has answered it."
        )
    user = s.get_one(User, s.get_one(MembershipRequest, request_id).user_id)
    notifications.settle(s, _about(user))
    if approve:
        roles.give(s, by, user, SystemRole.MEMBER)
        return
    title = "Your request for the membership was declined"
    said = text.strip() or "You can ask again, and write more about what you need it for."
    notifications.tell(
        s, [user], Topic.MEMBERSHIP, f"declined:{user.id}", title, said, "#/membership"
    )
