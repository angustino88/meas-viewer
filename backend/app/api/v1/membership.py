"""The own membership. The rules are in app/services/membership.py, and administrators answer in
admin.py."""

from fastapi import APIRouter

from app.api.deps import CurrentUser, Db
from app.api.schemas import MembershipAsk, MembershipOut, MembershipRequestOut
from app.core.config import get_settings
from app.domain.models import User
from app.services import membership, roles

router = APIRouter(prefix="/membership", tags=["membership"])


def _out(s: Db, user: User) -> MembershipOut:
    settings, request = get_settings(), membership.latest(s, user)
    return MembershipOut(
        role=roles.role_of(user),
        visitor_bytes=settings.visitor_quota_bytes,
        member_bytes=settings.member_quota_bytes,
        admin_bytes=settings.admin_quota_bytes,
        visitor_signals=settings.visitor_signals,
        request=request and MembershipRequestOut.model_validate(request, from_attributes=True),
    )


@router.get("")
def show(s: Db, user: CurrentUser) -> MembershipOut:
    return _out(s, user)


@router.post("", status_code=201)
def ask(body: MembershipAsk, s: Db, user: CurrentUser) -> MembershipOut:
    membership.ask(s, user, body.reason)
    s.commit()
    return _out(s, user)


@router.delete("")
def withdraw(s: Db, user: CurrentUser) -> MembershipOut:
    membership.withdraw(s, user)
    s.commit()
    return _out(s, user)


@router.put("/seen", status_code=204)
def seen(s: Db, user: CurrentUser) -> None:
    membership.seen(s, user)
    s.commit()
