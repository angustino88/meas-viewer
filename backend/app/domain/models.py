"""Relational metadata. Measurement samples and CAN frames are never stored here."""

import uuid
from datetime import UTC, date, datetime
from enum import StrEnum
from typing import Any, ClassVar

from pgvector.sqlalchemy import VECTOR
from sqlalchemy import (
    JSON,
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy.types import TypeDecorator


class Status(StrEnum):
    UPLOADING = "UPLOADING"
    QUEUED = "QUEUED"
    INDEXING = "INDEXING"
    READY = "READY"
    FAILED = "FAILED"
    CANCELED = "CANCELED"
    WAITING = "WAITING"  # a video whose recording is not there yet, see services/videos.py
    TRASHED = "TRASHED"  # was ready, and can be restored for some days
    DELETING = "DELETING"


class SystemRole(StrEnum):
    """What somebody can do in the whole system, see services/roles.py"""

    ADMIN = "admin"
    MEMBER = "member"
    VISITOR = "visitor"


class RequestState(StrEnum):
    """Of somebody who wants to join or to create a team, see services/teams.py"""

    WAITING = "waiting"
    APPROVED = "approved"
    DECLINED = "declined"


class TeamRole(StrEnum):
    """What somebody can do in the own team, see services/teams.py"""

    MANAGER = "manager"
    MEMBER = "member"


class TeamAccess(StrEnum):
    """What everybody in the team can do in one of its workspaces"""

    NONE = "none"  # only the people who are chosen, and the managers
    VIEW = "view"
    EDIT = "edit"


class AiWay(StrEnum):
    """Which token the questions of a team use, unless somebody has entered a personal one"""

    OWN = "own"  # each member enters one
    TEAM = "team"  # the team has one for everybody
    SERVER = "server"  # that of Meadas, and the team pays for it


class RequestKind(StrEnum):
    TEAM = "team"  # to join a team, or to create one
    AI = "ai"  # to use more of the token of Meadas in this month


class BillState(StrEnum):
    OPEN = "open"  # the managers can object, and administrators can correct it
    CHARGED = "charged"  # never changes again


class MailState(StrEnum):
    """Of the e-mail for a notification, see services/notifications.py"""

    NONE = "none"  # nobody wants or needs one
    WAITING = "waiting"
    SENT = "sent"
    FAILED = "failed"


class JobState(StrEnum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    DONE = "DONE"
    FAILED = "FAILED"
    CANCELED = "CANCELED"


class GroupState(StrEnum):
    PENDING = "PENDING"  # known, not converted yet
    QUEUED = "QUEUED"
    READY = "READY"
    FAILED = "FAILED"


class CheckState(StrEnum):
    PENDING = "PENDING"
    DONE = "DONE"


class KnowledgeKind(StrEnum):
    """See knowledge/entries.py"""

    DOCUMENT = "document"
    CASE = "case"
    RULE = "rule"
    TERM = "term"  # an abbreviation or a word, and what it means here
    SKILL = "skill"  # a method that the assistant follows, see knowledge/skills.py


class KnowledgeState(StrEnum):
    WAITING = "waiting"  # a document that is not read yet
    READY = "ready"
    FAILED = "failed"


class AnalysisState(StrEnum):
    """Of a question to the assistant, see agent/runs.py"""

    RUNNING = "running"
    ASKING = "asking"  # the user back, and waits for the answer. See agent/asking.py
    DONE = "done"
    STOPPED = "stopped"
    FAILED = "failed"


class Gap(StrEnum):
    """Why the knowledge did not answer a question. See services/open_questions.py"""

    NOTHING = "nothing"  # nothing in it helped
    WRONG = "wrong"  # people have ruled out all causes
    CLOSED = "closed"  # it was one of these, and somebody has dealt with it


class Outcome(StrEnum):
    """What people have said about the causes in an answer of the assistant. See
    services/kept_analyses.py"""

    OPEN = "open"  # nothing yet
    CONFIRMED = "confirmed"  # there is a case for it
    WRONG = "wrong"  # all of them were ruled out
    SETTLED = "settled"  # there is nothing to confirm


class FixResult(StrEnum):
    """What became of a fix"""

    WORKED = "worked"
    FAILED = "failed"
    BACK = "back"  # it seemed to work, and then the problem came back


class FeedbackKind(StrEnum):
    BUG = "bug"
    FEATURE = "feature"
    IMPROVEMENT = "improvement"
    SUPPORT = "support"


class FeedbackState(StrEnum):
    """The columns of the board, in this order"""

    NEW = "new"
    PLANNED = "planned"
    ACTIVE = "active"
    DONE = "done"
    DECLINED = "declined"


class FeedbackPriority(StrEnum):
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"


class UtcDateTime(TypeDecorator):
    """Timezone-aware UTC on every database, including SQLite."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_result_value(self, value, dialect):
        if value is not None and value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value


def new_id() -> str:
    return uuid.uuid4().hex


def utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class User(Base):
    """A person from the directory in Entra ID, created at the first login."""

    __tablename__ = "users"
    __table_args__ = (UniqueConstraint("tenant_id", "object_id", name="uq_user_identity"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    # Tenant and object ID never change. User names can, so they only serve for display.
    tenant_id: Mapped[str] = mapped_column(String(36))
    object_id: Mapped[str] = mapped_column(String(36))
    username: Mapped[str] = mapped_column(String(255))
    display_name: Mapped[str] = mapped_column(String(255))
    active: Mapped[bool] = mapped_column(default=True)
    # As chosen in the tool. Ask services/roles.py, which also knows ADMINS and the teams.
    admin: Mapped[bool] = mapped_column(default=False)
    # Only when Microsoft says it. Ask services/notifications.py, which also knows the user name.
    email: Mapped[str | None] = mapped_column(String(255))
    no_mail: Mapped[list[str] | None] = mapped_column(JSON)  # topics about which it is not wanted
    # Uses a personal token for the AI, and not what the team has chosen, see llm/ai_tokens.py
    ai_own: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    last_login_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    # No column: that of the browser that asks now, see api/deps.py. It opens the own token.
    cookie = ""
    # No column: with an access key, the only workspace that this request can use
    only_in: ClassVar[str | None] = None

    # The team of now. Always loaded too, because nearly every request asks for it.
    in_team: Mapped[TeamMember | None] = relationship(
        primaryjoin="and_(User.id == TeamMember.user_id, TeamMember.until.is_(None))",
        uselist=False,
        viewonly=True,
        lazy="joined",
    )


class Team(Base):
    """People who work together, with their own workspaces, storage and cost center. See
    services/teams.py"""

    __tablename__ = "teams"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    tenant_id: Mapped[str] = mapped_column(String(36))
    name: Mapped[str] = mapped_column(String(80))
    about: Mapped[str] = mapped_column(String(200), default="")  # what it does
    cost_center: Mapped[str] = mapped_column(String(40))
    quota_bytes: Mapped[int] = mapped_column(BigInteger)  # in all its workspaces together
    # The token for the AI, see llm/ai_tokens.py. None: nobody has chosen yet. The next five are
    # only for the one of the team, which is encrypted
    ai_way: Mapped[str | None] = mapped_column(String(8))
    ai_token: Mapped[str] = mapped_column(Text, default="")
    ai_ending: Mapped[str] = mapped_column(String(8), default="")  # to recognize it
    ai_address: Mapped[str] = mapped_column(Text, default="")  # of the AI for which it was entered
    ai_model: Mapped[str] = mapped_column(String(200), default="")  # empty: that of the settings
    ai_refused_at: Mapped[datetime | None] = mapped_column(UtcDateTime)  # by the AI
    # The most that a month may cost, and the AI for one person of it, in millionths, see
    # services/money.py. None: no limit
    most: Mapped[int | None] = mapped_column(BigInteger)
    most_ai: Mapped[int | None] = mapped_column(BigInteger)
    # What the managers have been told already: "2027-01 80", and that the storage is nearly full
    told_cost: Mapped[str] = mapped_column(String(12), default="")
    told_storage: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    closed_at: Mapped[datetime | None] = mapped_column(UtcDateTime)  # its row stays


class TeamMember(Base):
    """Somebody in a team. The rows of the past stay: they say who was in which team, and when."""

    __tablename__ = "team_members"
    __table_args__ = (
        Index(
            "uq_team_member_now",
            "user_id",
            unique=True,
            sqlite_where=text("until IS NULL"),
            postgresql_where=text("until IS NULL"),
        ),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    team_id: Mapped[str] = mapped_column(
        ForeignKey("teams.id", name="fk_team_member_team"), index=True
    )
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", name="fk_team_member_user"), index=True
    )
    role: Mapped[str] = mapped_column(String(8), default=TeamRole.MEMBER)
    since: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    until: Mapped[datetime | None] = mapped_column(UtcDateTime)  # None: is there now

    team: Mapped[Team] = relationship(lazy="joined")  # says which token the AI gets
    user: Mapped[User] = relationship()


class TeamRequest(Base):
    """Somebody wants to join a team or to use more AI, and its managers answer. Or to create a
    team, and administrators do. Answered ones stay."""

    __tablename__ = "team_requests"
    __table_args__ = (
        Index(
            "uq_team_request_waiting",
            "user_id",
            "kind",
            unique=True,
            sqlite_where=text("state = 'waiting'"),
            postgresql_where=text("state = 'waiting'"),
        ),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE", name="fk_team_request_user"), index=True
    )
    kind: Mapped[str] = mapped_column(String(8), default=RequestKind.TEAM)
    # For more AI: how much more, and in which month
    amount: Mapped[int | None] = mapped_column(BigInteger)
    month: Mapped[date | None] = mapped_column(Date)
    # None: a new team, with what is in the next three columns
    team_id: Mapped[str | None] = mapped_column(
        ForeignKey("teams.id", name="fk_team_request_team"), index=True
    )
    name: Mapped[str] = mapped_column(String(80), default="")
    about: Mapped[str] = mapped_column(String(200), default="")
    cost_center: Mapped[str] = mapped_column(String(40), default="")
    reason: Mapped[str] = mapped_column(Text, default="")
    state: Mapped[str] = mapped_column(String(8), default=RequestState.WAITING, index=True)
    answer: Mapped[str] = mapped_column(Text, default="")  # can be empty
    unseen: Mapped[bool] = mapped_column(default=False)  # the person has not read the answer yet
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    decided_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    decided_by_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", name="fk_team_request_decided_by")
    )
    # The manager for whom a proxy has answered
    decided_for_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", name="fk_team_request_decided_for")
    )

    user: Mapped[User] = relationship(foreign_keys=[user_id])
    team: Mapped[Team | None] = relationship()
    decided_by: Mapped[User | None] = relationship(foreign_keys=[decided_by_id])
    decided_for: Mapped[User | None] = relationship(foreign_keys=[decided_for_id])


class TeamProxy(Base):
    """Somebody in the team who answers the requests for a manager who is away"""

    __tablename__ = "team_proxies"

    manager_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE", name="fk_team_proxy_manager"), primary_key=True
    )
    proxy_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE", name="fk_team_proxy_proxy"), index=True
    )
    team_id: Mapped[str] = mapped_column(
        ForeignKey("teams.id", name="fk_team_proxy_team"), index=True
    )
    first_day: Mapped[date] = mapped_column(Date)
    last_day: Mapped[date | None] = mapped_column(Date)  # None: until the manager ends it

    manager: Mapped[User] = relationship(foreign_keys=[manager_id])
    proxy: Mapped[User] = relationship(foreign_keys=[proxy_id])


class TeamChange(Base):
    """Who has changed the name, the cost center, the token or the limits of a team. Rows are only
    added."""

    __tablename__ = "team_changes"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    team_id: Mapped[str] = mapped_column(
        ForeignKey("teams.id", name="fk_team_change_team"), index=True
    )
    by_id: Mapped[str] = mapped_column(ForeignKey("users.id", name="fk_team_change_by"))
    what: Mapped[str] = mapped_column(String(12))  # the column of the team
    before: Mapped[str] = mapped_column(String(80))
    after: Mapped[str] = mapped_column(String(80))
    at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)

    by: Mapped[User] = relationship()


class TeamDay(Base):
    """The most that was stored in the workspaces of a team on one day, for the bill"""

    __tablename__ = "team_days"

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    team_id: Mapped[str] = mapped_column(
        ForeignKey("teams.id", name="fk_team_day_team"), primary_key=True
    )
    size_bytes: Mapped[int] = mapped_column(BigInteger)


class PriceList(Base):
    """What a team pays from this month on, see services/prices.py. All amounts are millionths."""

    __tablename__ = "price_lists"

    month: Mapped[date] = mapped_column(Date, primary_key=True)  # its first day
    person: Mapped[int] = mapped_column(BigInteger)  # for each one in the team
    person_bytes: Mapped[int] = mapped_column(BigInteger)  # of storage that come with this
    storage: Mapped[int] = mapped_column(BigInteger)  # for each GB above it
    by_id: Mapped[str] = mapped_column(ForeignKey("users.id", name="fk_price_list_by"))
    at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)

    by: Mapped[User] = relationship()


class ModelPrice(Base):
    """What a model of the AI costs with the token of Meadas, in millionths for 1 million tokens. It
    counts at once. What was asked before keeps its cost."""

    __tablename__ = "model_prices"

    model: Mapped[str] = mapped_column(String(200), primary_key=True)
    sent: Mapped[int] = mapped_column(BigInteger)
    received: Mapped[int] = mapped_column(BigInteger)
    by_id: Mapped[str] = mapped_column(ForeignKey("users.id", name="fk_model_price_by"))
    at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, onupdate=utcnow)


class TeamService(Base):
    """Work of the development team that one team pays for, after one of its managers has agreed. Or
    a credit, which is a negative amount and counts at once. See services/bills.py"""

    __tablename__ = "team_services"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    team_id: Mapped[str] = mapped_column(
        ForeignKey("teams.id", name="fk_team_service_team"), index=True
    )
    text: Mapped[str] = mapped_column(String(300))
    amount: Mapped[int] = mapped_column(BigInteger)
    feedback: Mapped[int | None] = mapped_column()  # the number of what was asked for there
    state: Mapped[str] = mapped_column(String(8), default=RequestState.WAITING)
    answer: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    created_by_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", name="fk_team_service_created_by")
    )
    decided_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    decided_by_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", name="fk_team_service_decided_by")
    )
    decided_for_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", name="fk_team_service_decided_for")
    )

    team: Mapped[Team] = relationship()
    created_by: Mapped[User] = relationship(foreign_keys=[created_by_id])
    decided_by: Mapped[User | None] = relationship(foreign_keys=[decided_by_id])
    decided_for: Mapped[User | None] = relationship(foreign_keys=[decided_for_id])


class BilledMonth(Base):
    """The bills of this month were made, so they are not made again."""

    __tablename__ = "billed_months"

    month: Mapped[date] = mapped_column(Date, primary_key=True)
    at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)


class Bill(Base):
    """What a team pays for one month, see services/bills.py. It has the name and the cost center
    itself, because a charged one never changes."""

    __tablename__ = "bills"
    __table_args__ = (UniqueConstraint("team_id", "month", name="uq_bill_month"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    team_id: Mapped[str] = mapped_column(ForeignKey("teams.id", name="fk_bill_team"), index=True)
    month: Mapped[date] = mapped_column(Date, index=True)
    name: Mapped[str] = mapped_column(String(80))
    cost_center: Mapped[str] = mapped_column(String(40))
    lines: Mapped[list] = mapped_column(JSON)  # as in services/costs.py
    total: Mapped[int] = mapped_column(BigInteger)
    state: Mapped[str] = mapped_column(String(8), default=BillState.OPEN)
    object_until: Mapped[date] = mapped_column(Date)  # with this day
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    charged_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    charged_by_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", name="fk_bill_charged_by")
    )

    charged_by: Mapped[User | None] = relationship()
    objections: Mapped[list[BillObjection]] = relationship(
        order_by="BillObjection.at", cascade="all, delete-orphan"
    )


class BillObjection(Base):
    """A manager does not agree with a bill, and an administrator answers."""

    __tablename__ = "bill_objections"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    bill_id: Mapped[str] = mapped_column(
        ForeignKey("bills.id", ondelete="CASCADE", name="fk_bill_objection_bill"), index=True
    )
    text: Mapped[str] = mapped_column(Text)
    by_id: Mapped[str] = mapped_column(ForeignKey("users.id", name="fk_bill_objection_by"))
    at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    answer: Mapped[str] = mapped_column(Text, default="")  # empty: nobody has answered yet
    answered_by_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", name="fk_bill_objection_answered_by")
    )
    answered_at: Mapped[datetime | None] = mapped_column(UtcDateTime)

    by: Mapped[User] = relationship(foreign_keys=[by_id])
    answered_by: Mapped[User | None] = relationship(foreign_keys=[answered_by_id])


class RoleChange(Base):
    """Who has made whom an administrator, or has taken it away. Rows are only added."""

    __tablename__ = "role_changes"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", name="fk_role_change_user"))
    by_id: Mapped[str] = mapped_column(ForeignKey("users.id", name="fk_role_change_by"))
    admin: Mapped[bool] = mapped_column()  # afterwards
    at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, index=True)

    user: Mapped[User] = relationship(foreign_keys=[user_id])
    by: Mapped[User] = relationship(foreign_keys=[by_id])


class Notification(Base):
    """Something that a person should know, see services/notifications.py"""

    __tablename__ = "notifications"
    __table_args__ = (
        Index("ix_notifications_user", "user_id", "created_at"),
        Index("ix_notifications_mail", "mail", "mail_at"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE", name="fk_notification_user")
    )
    topic: Mapped[str] = mapped_column(String(16))
    about: Mapped[str] = mapped_column(String(100), index=True)
    title: Mapped[str] = mapped_column(String(300))
    text: Mapped[str] = mapped_column(Text, default="")
    link: Mapped[str] = mapped_column(String(200))  # in the tool, such as #/admin
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    read_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    mail: Mapped[str] = mapped_column(String(8), default=MailState.NONE)
    mail_at: Mapped[datetime | None] = mapped_column(UtcDateTime)  # when it was or will be sent
    mail_tries: Mapped[int] = mapped_column(default=0)


class Workspace(Base):
    """A place for recordings with their DBC files, displays and names of counters. It belongs to
    a team, which can have many, or to one person, who has exactly one.

    Everything else refers to its workspace, and not to a user. Without a reference it belongs
    to nobody and is hidden, as a recording whose workspace was just deleted.
    """

    __tablename__ = "workspaces"
    __table_args__ = (
        CheckConstraint("(owner_id IS NULL) <> (team_id IS NULL)", name="ck_workspace_one_owner"),
    )

    hub_context: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))

    # That of a person has the ID of the person, so it always exists exactly once.
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    tenant_id: Mapped[str] = mapped_column(String(36))  # of the team or the person
    owner_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", name="fk_workspace_owner"), index=True
    )
    team_id: Mapped[str | None] = mapped_column(
        ForeignKey("teams.id", name="fk_workspace_team"), index=True
    )
    team_access: Mapped[str] = mapped_column(String(4), default=TeamAccess.NONE)
    # In a team, this person can do everything in it, as the managers
    created_by_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", name="fk_workspace_created_by")
    )
    name: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    trashed_at: Mapped[datetime | None] = mapped_column(UtcDateTime)  # deleted, can be restored
    # When somebody has uploaded or opened a recording
    last_used_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    # How the bus health of every recording is judged, see services/auto_checks.py
    bus_check: Mapped[dict | None] = mapped_column(JSON)
    # Of its knowledge, see knowledge/domains.py. None: the usual ones
    domains: Mapped[list[str] | None] = mapped_column(JSON(none_as_null=True))
    # Skills that come with Meadas and that the assistant does not use here, see knowledge/skills.py
    skills_off: Mapped[list[str] | None] = mapped_column(JSON(none_as_null=True))
    # Whoever has this key in a link takes part by opening it. None: only chosen people
    link_key: Mapped[str | None] = mapped_column(String(32))
    link_edit: Mapped[bool] = mapped_column(default=False)

    owner: Mapped[User | None] = relationship(foreign_keys=[owner_id])
    team: Mapped[Team | None] = relationship()

    @property
    def holder(self) -> Team | User:
        """To whom it belongs, and for whom its recordings count"""
        return self.team or self.owner

    @property
    def owner_name(self) -> str:
        return self.team.name if self.team else self.owner.display_name


class WorkspaceMember(Base):
    """Somebody else who can open a workspace."""

    __tablename__ = "workspace_members"

    workspace_id: Mapped[str] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    can_edit: Mapped[bool] = mapped_column(default=False)
    # When this person has opened it for the first time. None: it is new
    seen_at: Mapped[datetime | None] = mapped_column(UtcDateTime)

    user: Mapped[User] = relationship()


class AccessRequest(Base):
    """Somebody has a link to something in a workspace, and asks its owner to open it."""

    __tablename__ = "access_requests"

    workspace_id: Mapped[str] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    filename: Mapped[str | None] = mapped_column(String(255))  # of the recording in the link
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)

    user: Mapped[User] = relationship()
    workspace: Mapped[Workspace] = relationship()


class Folder(Base):
    """Recordings of a workspace that belong together. Who can open the workspace sees it."""

    __tablename__ = "folders"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(
        ForeignKey("workspaces.id", name="fk_folder_workspace"), index=True
    )
    name: Mapped[str] = mapped_column(String(80))
    color: Mapped[str] = mapped_column(String(8))  # its name, see services/folders.py
    tags: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)


class UsageDay(Base):
    """One day of a workspace, for the report, see services/usage.py. This is not a foreign key,
    because the past of the server includes workspaces that are gone."""

    __tablename__ = "usage_days"

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    workspace_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    uploads: Mapped[int] = mapped_column(Integer, default=0)
    # At the end of the day. None: not noted yet
    recordings: Mapped[int | None] = mapped_column(Integer)
    size_bytes: Mapped[int | None] = mapped_column(BigInteger)


class FileTime(Base):
    """One finished step of a file, see services/file_times.py. There are no foreign keys, as in
    UsageDay: the times stay when the recording is gone."""

    __tablename__ = "file_times"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    day: Mapped[date] = mapped_column(Date, index=True)
    at: Mapped[datetime] = mapped_column(UtcDateTime)  # when it was done
    measurement_id: Mapped[str] = mapped_column(String(32), index=True)
    workspace_id: Mapped[str] = mapped_column(String(32))
    kind: Mapped[str] = mapped_column(String(12))  # as in Job
    format: Mapped[str] = mapped_column(String(8))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    # Only with the first step of a file that somebody has sent. None: it was in a ZIP, or is
    # read again
    upload_seconds: Mapped[float | None] = mapped_column(Float)
    wait_seconds: Mapped[float] = mapped_column(Float)
    work_seconds: Mapped[float] = mapped_column(Float)


class AiUsageDay(Base):
    """What one person has asked the AI on one day, for the report. Only numbers: not what was
    asked, and not about which recording."""

    __tablename__ = "ai_usage_days"

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    user_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    kind: Mapped[str] = mapped_column(String(16), primary_key=True)  # see ai.Asker
    model: Mapped[str] = mapped_column(String(200), primary_key=True)
    token: Mapped[str] = mapped_column(String(8), primary_key=True)  # whose, see AiWay
    team_id: Mapped[str] = mapped_column(String(32), primary_key=True, index=True)  # empty: none
    questions: Mapped[int] = mapped_column(Integer)
    failed: Mapped[int] = mapped_column(Integer)  # of these questions. They can cost tokens too
    uncounted: Mapped[int] = mapped_column(Integer)  # answers without a number of tokens
    prompt_tokens: Mapped[int] = mapped_column(BigInteger)
    answer_tokens: Mapped[int] = mapped_column(BigInteger)
    # With the price of the moment, in millionths, see services/money.py. Only with the token of
    # Meadas
    cost: Mapped[int] = mapped_column(BigInteger)
    seconds: Mapped[float] = mapped_column(Float)


class PeopleDay(Base):
    """The most people who were active in the same ten minutes of a day, for the report, see
    services/active_people.py. Only the number: not who it was."""

    __tablename__ = "people_days"

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    people: Mapped[int] = mapped_column(Integer)
    at: Mapped[datetime] = mapped_column(UtcDateTime)  # when these ten minutes began


class ActivePerson(Base):
    """Who was active in these ten minutes, so that nobody is counted twice. The rows go when the
    next ten minutes have begun."""

    __tablename__ = "active_people"

    at: Mapped[datetime] = mapped_column(UtcDateTime, primary_key=True)  # when they began
    user_id: Mapped[str] = mapped_column(String(32), primary_key=True)


class UserSession(Base):
    __tablename__ = "user_sessions"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    expires_at: Mapped[datetime] = mapped_column(UtcDateTime)

    user: Mapped[User] = relationship()


class AccessKey(Base):
    """With it, a program can upload to one workspace, see services/access_keys.py."""

    __tablename__ = "access_keys"
    __table_args__ = (UniqueConstraint("key_hash", name="uq_access_key_hash"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    key_hash: Mapped[str] = mapped_column(String(64))
    ending: Mapped[str] = mapped_column(String(8))  # of the key, so that people recognize it
    name: Mapped[str] = mapped_column(String(80))
    workspace_id: Mapped[str] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE", name="fk_access_key_workspace"), index=True
    )
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE", name="fk_access_key_user"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(UtcDateTime)
    used_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    told: Mapped[bool] = mapped_column(default=False)  # its person knows that it ends soon

    user: Mapped[User] = relationship()
    workspace: Mapped[Workspace] = relationship()


class LoginNonce(Base):
    """Used login tokens. The primary key makes a second use impossible."""

    __tablename__ = "login_nonces"

    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    expires_at: Mapped[datetime] = mapped_column(UtcDateTime)


class Measurement(Base):
    __tablename__ = "measurements"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    workspace_id: Mapped[str | None] = mapped_column(
        ForeignKey("workspaces.id", name="fk_measurement_workspace"), index=True
    )
    folder_id: Mapped[str | None] = mapped_column(
        ForeignKey("folders.id", name="fk_measurement_folder", ondelete="SET NULL"), index=True
    )
    shared: Mapped[bool] = mapped_column(default=False)  # with everyone who can sign in
    filename: Mapped[str] = mapped_column(String(255))
    format: Mapped[str] = mapped_column(String(8))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    processed_bytes: Mapped[int] = mapped_column(BigInteger, default=0)
    chunk_bytes: Mapped[int] = mapped_column(Integer)
    # Recognizes the same file again, see services/uploads.py. Until the upload is complete
    # it is what the browser claims, afterwards what the server has calculated.
    fingerprint: Mapped[str | None] = mapped_column(String(64), index=True)
    # Only for recordings that came in a ZIP, see services/archives.py. The ZIP itself is
    # deleted after it was unpacked, so these are not foreign keys.
    archive_id: Mapped[str | None] = mapped_column(String(32), index=True)
    archive_path: Mapped[str | None] = mapped_column(Text)  # "drives.zip/monday/a.mf4"
    archive_fingerprint: Mapped[str | None] = mapped_column(String(64), index=True)
    # Only for videos on their way: the recording that gets it. Not a foreign key, as folder_id
    video_of: Mapped[str | None] = mapped_column(String(32), index=True)
    status: Mapped[str] = mapped_column(String(12), index=True)
    progress: Mapped[float] = mapped_column(Float, default=0.0)
    error: Mapped[str | None] = mapped_column(Text)
    warnings: Mapped[list] = mapped_column(JSON, default=list)
    start_time_ns: Mapped[int | None] = mapped_column(BigInteger)
    duration_ns: Mapped[int | None] = mapped_column(BigInteger)
    frame_count: Mapped[int | None] = mapped_column(BigInteger)
    keep: Mapped[bool] = mapped_column(default=False)
    # DBC files may still be attached by themselves: that was not done yet, and the user has
    # not attached or removed one.
    auto_dbc: Mapped[bool] = mapped_column(default=True)
    auto_names: Mapped[bool] = mapped_column(default=True)  # the same for NamesFile
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    last_opened_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    uploaded_by_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", name="fk_measurement_uploaded_by")
    )
    trashed_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    trashed_by_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", name="fk_measurement_trashed_by")
    )

    workspace: Mapped[Workspace | None] = relationship()
    uploaded_by: Mapped[User] = relationship(foreign_keys=[uploaded_by_id])
    trashed_by: Mapped[User | None] = relationship(foreign_keys=[trashed_by_id])
    check: Mapped[CheckResult | None] = relationship(passive_deletes=True)
    video: Mapped[Video | None] = relationship(passive_deletes=True)
    changed: Mapped[ChangedRecording | None] = relationship(passive_deletes=True)
    groups: Mapped[list[ChannelGroup]] = relationship(
        back_populates="measurement", cascade="all, delete-orphan", passive_deletes=True
    )


class Video(Base):
    """What a camera has recorded at the same time, see services/videos.py"""

    __tablename__ = "videos"

    measurement_id: Mapped[str] = mapped_column(
        ForeignKey("measurements.id", ondelete="CASCADE"), primary_key=True
    )
    id: Mapped[str] = mapped_column(String(32))  # that it had while it was uploaded
    filename: Mapped[str] = mapped_column(String(255))
    fingerprint: Mapped[str | None] = mapped_column(String(64), index=True)  # of the upload
    duration_ns: Mapped[int] = mapped_column(BigInteger)
    # Time in the recording at which the video begins
    start_ns: Mapped[int] = mapped_column(BigInteger, default=0)


class ChangedRecording(Base):
    """How a recording was made from another one, see services/changes.py. It is not real: nobody
    has recorded it like this."""

    __tablename__ = "changed_recordings"

    measurement_id: Mapped[str] = mapped_column(
        ForeignKey("measurements.id", ondelete="CASCADE"), primary_key=True
    )
    # Not a foreign key: the original can be deleted before this one.
    source_id: Mapped[str] = mapped_column(String(32))
    source_name: Mapped[str] = mapped_column(String(255))
    changes: Mapped[list] = mapped_column(JSON)  # see processing/changes.py
    repair: Mapped[bool] = mapped_column(default=True)  # the checksums
    counts: Mapped[list | None] = mapped_column(JSON(none_as_null=True))  # frames of each change
    notes: Mapped[list] = mapped_column(JSON, default=list)  # what the user has to know


class UploadChunk(Base):
    __tablename__ = "upload_chunks"

    measurement_id: Mapped[str] = mapped_column(
        ForeignKey("measurements.id", ondelete="CASCADE"), primary_key=True
    )
    index: Mapped[int] = mapped_column(Integer, primary_key=True)
    digest: Mapped[str | None] = mapped_column(String(64))  # SHA-256 of what is on the disk
    received_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)


class BusDatabase(Base):
    __tablename__ = "bus_databases"
    __table_args__ = (
        UniqueConstraint("workspace_id", "checksum", name="uq_database_workspace_checksum"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    workspace_id: Mapped[str | None] = mapped_column(
        ForeignKey("workspaces.id", name="fk_database_workspace")
    )
    filename: Mapped[str] = mapped_column(String(255))
    checksum: Mapped[str] = mapped_column(String(64))
    message_count: Mapped[int] = mapped_column(Integer)
    has_j1939: Mapped[bool] = mapped_column(default=False)
    # Buses in an ARXML file, each with name, bus (index in buses.NAMES) and number of messages
    clusters: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)


class DatabaseAttachment(Base):
    """A DBC, or one bus of an ARXML file, attached to one channel of one measurement."""

    __tablename__ = "database_attachments"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    measurement_id: Mapped[str] = mapped_column(
        ForeignKey("measurements.id", ondelete="CASCADE"), index=True
    )
    database_id: Mapped[str] = mapped_column(ForeignKey("bus_databases.id"))
    can_channel: Mapped[int] = mapped_column(Integer)
    j1939: Mapped[bool] = mapped_column(default=False)
    cluster: Mapped[str] = mapped_column(String(255), default="")  # ARXML only
    matched_messages: Mapped[int] = mapped_column(Integer, default=0)
    warnings: Mapped[list] = mapped_column(JSON, default=list)
    # Attached by itself: the name of the recording that had the same DBC on this channel
    same_as: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)

    database: Mapped[BusDatabase] = relationship()


class DatabaseChoice(Base):
    """A DBC as the user had it in one recording, to attach it to later ones by itself.

    This is not a foreign key to the recording, because the choice outlives it: recordings
    expire after some days.
    """

    __tablename__ = "database_choices"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    workspace_id: Mapped[str | None] = mapped_column(
        ForeignKey("workspaces.id", name="fk_choice_workspace"), index=True
    )
    recording_id: Mapped[str] = mapped_column(String(32), index=True)
    recording: Mapped[str] = mapped_column(String(255))  # its file name
    database_id: Mapped[str] = mapped_column(ForeignKey("bus_databases.id", ondelete="CASCADE"))
    can_channel: Mapped[int] = mapped_column(Integer)
    j1939: Mapped[bool] = mapped_column(default=False)
    cluster: Mapped[str] = mapped_column(String(255), default="")  # ARXML only
    matched_messages: Mapped[int] = mapped_column(Integer, default=0)
    used_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)


class NamesFile(Base):
    """Names and units for the diagnostics of ECUs, see uds_catalog.py."""

    __tablename__ = "names_files"
    __table_args__ = (
        UniqueConstraint("workspace_id", "checksum", name="uq_names_workspace_checksum"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(
        ForeignKey("workspaces.id", name="fk_names_workspace")
    )
    filename: Mapped[str] = mapped_column(String(255))
    checksum: Mapped[str] = mapped_column(String(64))
    dids: Mapped[int] = mapped_column(Integer)
    dtcs: Mapped[int] = mapped_column(Integer)
    # Numbers of the ECUs that it names, see buses.ecu_number. Empty: a CSV file is for all of
    # them, and another one does not say it
    ecus: Mapped[list] = mapped_column(JSON, default=list)
    format: Mapped[str] = mapped_column(String(8), default="csv")
    # ECUs and their variants, see schemas.NamesLayer. Empty for a CSV file
    layers: Mapped[list] = mapped_column(JSON, default=list)
    unread: Mapped[int] = mapped_column(Integer, default=0)
    # As in NamesAttachment, for later recordings
    choices: Mapped[dict] = mapped_column(JSON, default=dict)
    # Later recordings get it by themselves: the name of the last one to which it was attached
    used_in: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)


class NamesAttachment(Base):
    """A file with names that is used for one recording."""

    __tablename__ = "names_attachments"

    measurement_id: Mapped[str] = mapped_column(
        ForeignKey("measurements.id", ondelete="CASCADE"), primary_key=True
    )
    file_id: Mapped[str] = mapped_column(ForeignKey("names_files.id"), primary_key=True)
    same_as: Mapped[str | None] = mapped_column(String(255))  # attached by itself, as in this one
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    # What the user has chosen: number of an ECU: name of a layer, or empty for none
    choices: Mapped[dict] = mapped_column(JSON, default=dict)

    file: Mapped[NamesFile] = relationship()


class KeptComparison(Base):
    """Two database files that people work through together. It stays in the list of the workspace,
    and is the room of a session, see services/live.py."""

    __tablename__ = "kept_comparisons"
    __table_args__ = (
        UniqueConstraint(
            *("before_id", "after_id", "before_cluster", "after_cluster"),
            name="uq_kept_comparison",
        ),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    before_id: Mapped[str] = mapped_column(ForeignKey("bus_databases.id", ondelete="CASCADE"))
    after_id: Mapped[str] = mapped_column(
        ForeignKey("bus_databases.id", ondelete="CASCADE"), index=True
    )
    before_cluster: Mapped[str] = mapped_column(String(255))
    after_cluster: Mapped[str] = mapped_column(String(255))
    # Messages that were joined or separated by hand, as in the address of the page
    joined: Mapped[str] = mapped_column(Text, default="")
    apart: Mapped[str] = mapped_column(Text, default="")
    updated_by_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", name="fk_kept_comparison_user")
    )
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)

    before: Mapped[BusDatabase] = relationship(foreign_keys=[before_id])
    after: Mapped[BusDatabase] = relationship(foreign_keys=[after_id])
    updated_by: Mapped[User] = relationship()


class DatabaseReview(Base):
    """Somebody has looked at one difference of two database files."""

    __tablename__ = "database_reviews"
    __table_args__ = (
        UniqueConstraint(
            *("before_id", "after_id", "before_cluster", "after_cluster", "node", "key"),
            name="uq_database_review",
        ),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    before_id: Mapped[str] = mapped_column(ForeignKey("bus_databases.id", ondelete="CASCADE"))
    after_id: Mapped[str] = mapped_column(
        ForeignKey("bus_databases.id", ondelete="CASCADE"), index=True
    )
    before_cluster: Mapped[str] = mapped_column(String(255))
    after_cluster: Mapped[str] = mapped_column(String(255))
    node: Mapped[str] = mapped_column(String(200))  # who looks at one node sees other changes
    key: Mapped[str] = mapped_column(String(200))  # the difference, given by the frontend
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", name="fk_database_review_user"))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)

    user: Mapped[User] = relationship()


class DatabaseComment(Base):
    """What somebody says about one difference of two database files."""

    __tablename__ = "database_comments"
    __table_args__ = (Index("ix_database_comment_files", "before_id", "after_id"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    before_id: Mapped[str] = mapped_column(ForeignKey("bus_databases.id", ondelete="CASCADE"))
    after_id: Mapped[str] = mapped_column(
        ForeignKey("bus_databases.id", ondelete="CASCADE"), index=True
    )
    before_cluster: Mapped[str] = mapped_column(String(255))
    after_cluster: Mapped[str] = mapped_column(String(255))
    key: Mapped[str] = mapped_column(String(200))
    text: Mapped[str] = mapped_column(Text)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", name="fk_database_comment_user"))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)

    user: Mapped[User] = relationship()


class FeedbackNumber(Base):
    """Gives each request its number. The rows stay when requests are deleted, so that a number is
    never given again."""

    __tablename__ = "feedback_numbers"

    id: Mapped[int] = mapped_column(primary_key=True)


class Feedback(Base):
    """A bug, a wish or a question of somebody about the tool itself, for the administrators. See
    services/feedback.py."""

    __tablename__ = "feedback"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    number: Mapped[int] = mapped_column(unique=True)  # people see it as "#12"
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", name="fk_feedback_user"), index=True
    )
    kind: Mapped[str] = mapped_column(String(12))
    title: Mapped[str] = mapped_column(String(120))
    text: Mapped[str] = mapped_column(Text)
    # Where the person was, as in the address: "#/m/…". Empty: they did not want to send it
    page: Mapped[str] = mapped_column(String(500), default="")
    about: Mapped[str] = mapped_column(String(500), default="")  # version of the tool, and browser
    state: Mapped[str] = mapped_column(String(8), default=FeedbackState.NEW, index=True)
    priority: Mapped[str] = mapped_column(String(8), default=FeedbackPriority.NORMAL)
    assigned_to_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", name="fk_feedback_assigned_to")
    )
    unseen: Mapped[bool] = mapped_column(default=False)  # the person has not read the answer yet
    waiting: Mapped[bool] = mapped_column(default=False)  # the person has written after the answer
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    # When something was written, or the state has changed
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)

    user: Mapped[User] = relationship(foreign_keys=[user_id])
    assigned_to: Mapped[User | None] = relationship(foreign_keys=[assigned_to_id])


class FeedbackComment(Base):
    __tablename__ = "feedback_comments"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    feedback_id: Mapped[str] = mapped_column(
        ForeignKey("feedback.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", name="fk_feedback_comment_user"))
    text: Mapped[str] = mapped_column(Text)  # can be empty when there are pictures
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)

    user: Mapped[User] = relationship()


class FeedbackPicture(Base):
    """The file has the ID as its name, see storage/local.py."""

    __tablename__ = "feedback_pictures"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    feedback_id: Mapped[str] = mapped_column(
        ForeignKey("feedback.id", ondelete="CASCADE"), index=True
    )
    # None: it belongs to the request itself
    comment_id: Mapped[str | None] = mapped_column(
        ForeignKey("feedback_comments.id", ondelete="CASCADE")
    )
    position: Mapped[int] = mapped_column()
    media_type: Mapped[str] = mapped_column(String(16))


class ChannelGroup(Base):
    """Signals that share one time axis: an MDF channel group, a decoded CAN message, or one
    computed signal."""

    __tablename__ = "channel_groups"
    __table_args__ = (Index("ix_group_measurement", "measurement_id", "kind"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    measurement_id: Mapped[str] = mapped_column(ForeignKey("measurements.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(8))  # native | decoded | computed | uds
    name: Mapped[str] = mapped_column(String(255))
    source: Mapped[str] = mapped_column(String(255), default="")
    sample_count: Mapped[int] = mapped_column(BigInteger, default=0)
    state: Mapped[str] = mapped_column(String(8), default=GroupState.PENDING)
    error: Mapped[str | None] = mapped_column(Text)

    source_index: Mapped[int | None] = mapped_column(Integer)  # native
    attachment_id: Mapped[str | None] = mapped_column(
        ForeignKey("database_attachments.id", ondelete="CASCADE")
    )
    # DBC frame ID. uds: the channel and the identifier of the responses, see buses.pack
    message_id: Mapped[int | None] = mapped_column(BigInteger)
    source_address: Mapped[int | None] = mapped_column(Integer)  # J1939. uds: the DID
    # uds: of what the files with names say. Another one means other values.
    fingerprint: Mapped[str | None] = mapped_column(String(16))

    measurement: Mapped[Measurement] = relationship(back_populates="groups")
    signals: Mapped[list[Signal]] = relationship(
        back_populates="group",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="Signal.source_index",
    )


class Signal(Base):
    __tablename__ = "signals"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    group_id: Mapped[str] = mapped_column(
        ForeignKey("channel_groups.id", ondelete="CASCADE"), index=True
    )
    source_index: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(512))
    unit: Mapped[str] = mapped_column(String(64), default="")
    comment: Mapped[str] = mapped_column(Text, default="")
    kind: Mapped[str] = mapped_column(String(12), default="numeric")  # numeric | text | unsupported
    # Its control unit or device, when an MF4 file says it for each signal and not for the group
    origin: Mapped[str] = mapped_column(String(512), default="")
    # Discrete values are drawn as steps and never interpolated.
    discrete: Mapped[bool] = mapped_column(default=False)
    value_table: Mapped[dict | None] = mapped_column(JSON)
    file: Mapped[str | None] = mapped_column(String(255))  # relative to the measurement folder
    column: Mapped[str | None] = mapped_column(String(32))
    formula: Mapped[str | None] = mapped_column(Text)  # computed signals only
    inputs: Mapped[dict | None] = mapped_column(JSON)  # name in the formula -> signal ID

    group: Mapped[ChannelGroup] = relationship(back_populates="signals")


class FrameIdSummary(Base):
    __tablename__ = "frame_id_summary"

    measurement_id: Mapped[str] = mapped_column(
        ForeignKey("measurements.id", ondelete="CASCADE"), primary_key=True
    )
    can_channel: Mapped[int] = mapped_column(Integer, primary_key=True)  # see domain/buses.py
    can_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    extended: Mapped[bool] = mapped_column(primary_key=True)
    frame_count: Mapped[int] = mapped_column(BigInteger)
    first_ns: Mapped[int] = mapped_column(BigInteger)
    last_ns: Mapped[int] = mapped_column(BigInteger)


class Bookmark(Base):
    """A comment on a point in time or on a time range of one recording."""

    __tablename__ = "bookmarks"
    __table_args__ = (Index("ix_bookmark_measurement", "measurement_id", "start_ns"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    measurement_id: Mapped[str] = mapped_column(ForeignKey("measurements.id", ondelete="CASCADE"))
    start_ns: Mapped[int] = mapped_column(BigInteger)
    end_ns: Mapped[int] = mapped_column(BigInteger)  # the same as the start for a point
    text: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, onupdate=utcnow)


class Display(Base):
    """What was arranged in the graph, saved under a name for any recording of the workspace."""

    __tablename__ = "displays"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    workspace_id: Mapped[str | None] = mapped_column(
        ForeignKey("workspaces.id", name="fk_display_workspace"), index=True
    )
    name: Mapped[str] = mapped_column(String(120))
    content: Mapped[dict] = mapped_column(JSON)
    # Opens by itself with every new recording. At most one in a workspace
    standard: Mapped[bool] = mapped_column(default=False)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, onupdate=utcnow)


class UserSetting(Base):
    """What a user has set for all recordings, such as the colors of signals. The content
    belongs to the frontend."""

    __tablename__ = "user_settings"

    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    key: Mapped[str] = mapped_column(String(32), primary_key=True)
    value: Mapped[Any] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, onupdate=utcnow)


class AiToken(Base):
    """An own token of a person for one of the AIs. It goes with the sign-in, and only its cookie
    can open it, see llm/ai_tokens.py."""

    __tablename__ = "ai_tokens"

    session_hash: Mapped[str] = mapped_column(
        ForeignKey("user_sessions.token_hash", ondelete="CASCADE"), primary_key=True
    )
    token: Mapped[str] = mapped_column(Text)  # encrypted
    ending: Mapped[str] = mapped_column(String(8))  # to recognize it
    address: Mapped[str] = mapped_column(Text)  # of the AI for which it was entered
    model: Mapped[str] = mapped_column(String(200))  # empty: that of the settings
    used_at: Mapped[datetime | None] = mapped_column(UtcDateTime)  # for a question


class AccessToken(Base):
    """The token of a person for Jira, GitHub or Bitbucket, see services/access_tokens.py."""

    __tablename__ = "access_tokens"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)  # made from the next four
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    # Only in this browser, until the sign-out. None: in all browsers of this person
    session_hash: Mapped[str | None] = mapped_column(
        ForeignKey("user_sessions.token_hash", ondelete="CASCADE"), index=True
    )
    service: Mapped[str] = mapped_column(String(16))  # jira or git
    address: Mapped[str] = mapped_column(Text)  # of the server. It is never sent to another one
    token: Mapped[str] = mapped_column(Text)  # encrypted
    ending: Mapped[str] = mapped_column(String(8))  # to recognize it
    email: Mapped[str] = mapped_column(String(255))  # of the account. Only Jira Cloud needs it
    site: Mapped[str] = mapped_column(String(64))  # of Jira Cloud, for a token with scopes
    terms: Mapped[int]  # the number of the agreement, 0 without one
    created_at: Mapped[datetime] = mapped_column(UtcDateTime)  # and agreed
    used_at: Mapped[datetime] = mapped_column(UtcDateTime)


class RecordingView(Base):
    """How a user has left a recording: the graph and the panels below it."""

    __tablename__ = "recording_views"

    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    measurement_id: Mapped[str] = mapped_column(
        ForeignKey("measurements.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    content: Mapped[dict] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, onupdate=utcnow)


class LiveSession(Base):
    """People who work on the same thing together. They can see what one of them has arranged."""

    __tablename__ = "live_sessions"

    # The ID of a Measurement or of a KeptComparison. It is no foreign key because it can be both.
    # Who can open that is asked with every request, and the cleanup removes what nobody uses.
    room: Mapped[str] = mapped_column(String(32), primary_key=True)
    leader: Mapped[str] = mapped_column(String(32))  # LivePerson.client. Can be gone meanwhile
    seq: Mapped[int] = mapped_column(BigInteger)  # another number for every state
    state: Mapped[dict] = mapped_column(JSON)  # belongs to the frontend
    # Another number each time when the one with control asks all others to look
    called: Mapped[int] = mapped_column(BigInteger, default=0)
    started_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)


class LivePerson(Base):
    """One browser window in a session. A person can take part with several."""

    __tablename__ = "live_people"

    room: Mapped[str] = mapped_column(
        ForeignKey("live_sessions.room", ondelete="CASCADE"), primary_key=True
    )
    client: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    following: Mapped[bool] = mapped_column(default=True)  # not working alone
    # Where the mouse is in the graph, and what was marked for the others. See LivePointer.
    pointer: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    mark: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    asked_at: Mapped[datetime | None] = mapped_column(UtcDateTime)  # for control
    joined_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    seen_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)

    user: Mapped[User] = relationship()


class Check(Base):
    """An event search that runs on every new recording of a workspace."""

    __tablename__ = "checks"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(
        ForeignKey("workspaces.id", name="fk_check_workspace"), index=True
    )
    name: Mapped[str] = mapped_column(String(120))
    # False: a recording fails when it is found. True: when it is not found
    content: Mapped[dict] = mapped_column(JSON)  # conditions, with signals by their names
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)


class CheckResult(Base):
    """What the automatic checks have found in a recording."""

    __tablename__ = "check_results"

    measurement_id: Mapped[str] = mapped_column(
        ForeignKey("measurements.id", ondelete="CASCADE"), primary_key=True
    )
    state: Mapped[str] = mapped_column(String(8), default=CheckState.PENDING)
    stale: Mapped[bool] = mapped_column(default=False)  # the checks were changed since then
    items: Mapped[list] = mapped_column(JSON, default=list)
    checked_at: Mapped[datetime | None] = mapped_column(UtcDateTime)


class SignalLink(Base):
    """Two names of the same signal, as a user has said it for a search over recordings."""

    __tablename__ = "signal_links"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    owner: Mapped[str] = mapped_column(String(32), index=True)  # user
    name: Mapped[str] = mapped_column(String(512))
    group_name: Mapped[str] = mapped_column(String(255))
    source: Mapped[str] = mapped_column(String(255), default="")
    other_name: Mapped[str] = mapped_column(String(512))
    other_group: Mapped[str] = mapped_column(String(255))
    # Only used when the message is on several channels
    other_source: Mapped[str] = mapped_column(String(255), default="")
    states: Mapped[dict] = mapped_column(JSON, default=dict)  # text -> text of the other one
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, onupdate=utcnow)


class SavedSearch(Base):
    """A search over recordings with what it has found, which stays when they are deleted."""

    __tablename__ = "saved_searches"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    owner_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", name="fk_saved_search_owner"), index=True
    )
    name: Mapped[str] = mapped_column(String(120))
    content: Mapped[dict] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, onupdate=utcnow)


class VehicleSetup(Base):
    """Which signals move the car in the vehicle view, for all recordings that have them."""

    __tablename__ = "vehicle_setups"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    owner: Mapped[str] = mapped_column(String(32), index=True)  # user
    signals: Mapped[dict] = mapped_column(JSON)  # role -> name, group and source
    options: Mapped[dict] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, onupdate=utcnow)


class Learned(Base):
    """What one person says about a signal, for everybody in the workspace. See
    services/learned.py."""

    __tablename__ = "learned_signals"

    workspace_id: Mapped[str] = mapped_column(
        ForeignKey("workspaces.id", name="fk_learned_workspace", ondelete="CASCADE"),
        primary_key=True,
    )
    user_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    key: Mapped[str] = mapped_column(String(40), primary_key=True)  # of what is said
    kind: Mapped[str] = mapped_column(String(8))  # input of the vehicle view, or same
    # The input, such as object.{n}.distance_x, or the other name of the same signal
    meaning: Mapped[str] = mapped_column(String(512))
    meaning_group: Mapped[str] = mapped_column(String(255))
    meaning_unit: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(512))
    group_name: Mapped[str] = mapped_column(String(255))
    source: Mapped[str] = mapped_column(String(255))
    unit: Mapped[str] = mapped_column(String(64))
    right: Mapped[bool]
    origin: Mapped[str] = mapped_column(String(8))  # hand, name, memory, ai or file
    details: Mapped[dict] = mapped_column(JSON)  # what its numbers and texts mean
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime)


class Knowledge(Base):
    """What a workspace knows about its vehicles: a document, a case that somebody has confirmed, a
    rule, a term, or a skill of the assistant. See knowledge/entries.py"""

    __tablename__ = "knowledge"
    # Who can find it: local (this workspace), review (others after an approval) or auto (others)
    sharing: Mapped[str] = mapped_column(String(12), default="local")

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(
        ForeignKey("workspaces.id", name="fk_knowledge_workspace", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(8))
    title: Mapped[str] = mapped_column(String(200))
    # Of a document. The file itself is not kept, only its text
    filename: Mapped[str | None] = mapped_column(String(255))
    checksum: Mapped[str | None] = mapped_column(String(64))
    pages: Mapped[int | None] = mapped_column(Integer)
    size: Mapped[int] = mapped_column(Integer)  # letters
    details: Mapped[dict] = mapped_column(JSON, default=dict)  # what was typed in, by its field
    tags: Mapped[list[str]] = mapped_column(JSON, default=list)
    # The part of the vehicle, see knowledge/domains.py. None: nobody has sorted it yet
    domain: Mapped[str | None] = mapped_column(String(40))
    outdated: Mapped[bool] = mapped_column(default=False)  # people still find it, the assistant not
    # What new colleagues read first, see services/overview.py
    start_here: Mapped[bool] = mapped_column(default=False)
    # Of a case: the event search that finds it in new recordings, see services/auto_checks.py
    pattern: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    # Of a case: the steps of the assistant that have proved it, with their signals, see
    # services/evidence.py. None: it was written without the assistant
    evidence: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    state: Mapped[str] = mapped_column(String(8), default=KnowledgeState.READY)
    error: Mapped[str | None] = mapped_column(Text)
    tries: Mapped[int] = mapped_column(Integer, default=0)
    busy_until: Mapped[datetime | None] = mapped_column(UtcDateTime)  # while it is read
    # How many words each passage has, see processing/passages.py
    lengths: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
    added_by_id: Mapped[str] = mapped_column(ForeignKey("users.id", name="fk_knowledge_added_by"))
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, onupdate=utcnow)

    added_by: Mapped[User] = relationship()


class CodeVersion(Base):
    """The source code of a control unit, as it was at one version. Its files are in one file of the
    storage. See services/source_code.py"""

    __tablename__ = "code_versions"
    __table_args__ = (
        UniqueConstraint("workspace_id", "project", "version", name="uq_code_version"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(
        ForeignKey("workspaces.id", name="fk_code_version_workspace", ondelete="CASCADE")
    )
    project: Mapped[str] = mapped_column(String(100))
    version: Mapped[str] = mapped_column(String(100))
    ready: Mapped[bool] = mapped_column(default=False)  # else files are still sent
    files: Mapped[int] = mapped_column(Integer, default=0)
    lines: Mapped[int] = mapped_column(Integer, default=0)
    functions: Mapped[int] = mapped_column(Integer, default=0)
    size_bytes: Mapped[int] = mapped_column(BigInteger, default=0)
    skipped: Mapped[dict] = mapped_column(JSON, default=dict)  # why, and how many files
    added_by_id: Mapped[str] = mapped_column(ForeignKey("users.id", name="fk_code_version_user"))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)

    added_by: Mapped[User] = relationship()


class CodeShare(Base):
    """A project of the source code can also be used in another workspace: all of its versions,
    also later ones. They stay in the workspace where they were imported."""

    __tablename__ = "code_shares"
    __table_args__ = (
        UniqueConstraint("workspace_id", "project", "target_id", name="uq_code_share"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(
        ForeignKey("workspaces.id", name="fk_code_share_workspace", ondelete="CASCADE")
    )
    project: Mapped[str] = mapped_column(String(100))
    target_id: Mapped[str] = mapped_column(
        ForeignKey("workspaces.id", name="fk_code_share_target", ondelete="CASCADE"), index=True
    )
    by_id: Mapped[str] = mapped_column(ForeignKey("users.id", name="fk_code_share_user"))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)


class CodeLink(Base):
    """What people have said: a variable of the source code is a signal. For all versions of a
    project. See services/code_links.py"""

    __tablename__ = "code_links"
    __table_args__ = (
        UniqueConstraint("workspace_id", "project", "name", "path", name="uq_code_link"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(
        ForeignKey("workspaces.id", name="fk_code_link_workspace", ondelete="CASCADE")
    )
    project: Mapped[str] = mapped_column(String(100))
    name: Mapped[str] = mapped_column(String(200))
    path: Mapped[str] = mapped_column(String(500))  # the file where it is meant, or everywhere
    signal_name: Mapped[str] = mapped_column(String(512))
    group_name: Mapped[str] = mapped_column(String(255))
    by_id: Mapped[str] = mapped_column(ForeignKey("users.id", name="fk_code_link_user"))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)

    by: Mapped[User] = relationship()


class CaseSighting(Base):
    """A recording in which the pattern of a case was found. It stays when the recording is
    deleted, so that people see how often a problem really happens."""

    __tablename__ = "case_sightings"

    knowledge_id: Mapped[str] = mapped_column(
        ForeignKey("knowledge.id", ondelete="CASCADE"), primary_key=True
    )
    # The checksum of the file, so that one that was uploaded twice counts once
    file: Mapped[str] = mapped_column(String(64), primary_key=True)
    measurement_id: Mapped[str] = mapped_column(String(32), index=True)  # it can be gone
    filename: Mapped[str] = mapped_column(String(255))
    total: Mapped[int] = mapped_column(Integer)  # how often in this recording
    seen_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)


class KnowledgePart(Base):
    """A passage, which is what a search finds."""

    __tablename__ = "knowledge_parts"
    __table_args__ = (
        Index(
            "ix_pending_embeddings",
            "knowledge_id",
            "number",
            sqlite_where=text("embedding IS NULL"),
            postgresql_where=text("embedding IS NULL"),
        ),
    )
    embedding: Mapped[Any | None] = mapped_column(
        VECTOR(384).with_variant(LargeBinary(), "sqlite"), deferred=True
    )

    knowledge_id: Mapped[str] = mapped_column(
        ForeignKey("knowledge.id", ondelete="CASCADE"), primary_key=True
    )
    number: Mapped[int] = mapped_column(Integer, primary_key=True)
    page: Mapped[int | None] = mapped_column(Integer)
    heading: Mapped[str] = mapped_column(String(200))
    text: Mapped[str] = mapped_column(Text)
    # Of a requirement: rejected, draft, or None, see knowledge/requirement_status.py
    state: Mapped[str | None] = mapped_column(String(8))
    # Of its first passage: the columns that can be a status, so that people can choose another one
    fields: Mapped[dict[str, str] | None] = mapped_column(JSON(none_as_null=True))


class TicketGroup(Base):
    """Tickets of an export that are probably about the same problem, and the case that the AI
    proposes for them. See knowledge/ticket_groups.py and services/ticket_cases.py"""

    __tablename__ = "ticket_groups"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    knowledge_id: Mapped[str] = mapped_column(
        ForeignKey("knowledge.id", ondelete="CASCADE"), index=True
    )
    # Key, title, links and passages of each. The first one says most
    tickets: Mapped[list[dict]] = mapped_column(JSON)
    count: Mapped[int] = mapped_column(Integer)
    worth: Mapped[int] = mapped_column(Integer)  # of two with the same count, the higher one first
    # waiting, nothing (no ticket says the cause), proposed, kept or declined
    state: Mapped[str] = mapped_column(String(8), default="waiting")
    busy_until: Mapped[datetime | None] = mapped_column(UtcDateTime)  # while the AI reads it
    found: Mapped[dict] = mapped_column(JSON, default=dict)
    case_id: Mapped[str | None] = mapped_column(
        ForeignKey("knowledge.id", name="fk_ticket_group_case", ondelete="SET NULL"), index=True
    )


class CaseFix(Base):
    """A part of the change of the source code that has solved a case. Only people who can edit the
    workspace see it. See knowledge/fixes.py"""

    __tablename__ = "case_fixes"

    case_id: Mapped[str] = mapped_column(
        ForeignKey("knowledge.id", ondelete="CASCADE"), primary_key=True
    )
    number: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200))  # of the change: front-radar #212
    path: Mapped[str] = mapped_column(Text)  # empty: the messages of its commits
    text: Mapped[str] = mapped_column(Text)
    embedding: Mapped[Any | None] = mapped_column(
        VECTOR(384).with_variant(LargeBinary(), "sqlite"), deferred=True
    )


class KnowledgeWord(Base):
    """In which passages of an entry a word is, and how often. A search only reads the rows of its
    own words, so it is fast with thousands of documents. See processing/passages.py"""

    __tablename__ = "knowledge_words"

    word: Mapped[str] = mapped_column(String(60), primary_key=True)
    knowledge_id: Mapped[str] = mapped_column(
        ForeignKey("knowledge.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    found: Mapped[bytes] = mapped_column(LargeBinary)


class StatusRule(Base):
    """What people have said about the status of requirements, for files with the same columns. See
    knowledge/requirement_status.py"""

    __tablename__ = "status_rules"

    workspace_id: Mapped[str] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    header: Mapped[str] = mapped_column(String(64), primary_key=True)  # of the names of the columns
    column: Mapped[str | None] = mapped_column(Text)  # None: no column is the status
    values: Mapped[dict[str, str]] = mapped_column(JSON)  # what each one means, in small letters
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, onupdate=utcnow)


class Verdict(StrEnum):
    """How the answer to a standard question compares with what people have confirmed"""

    RIGHT = "right"  # the first cause, or the answer itself
    NAMED = "named"  # among the other causes
    WRONG = "wrong"
    NONE = "none"  # there was no answer, because a person has skipped it


class StandardQuestion(Base):
    """A question about a recording whose answer is known. See agent/standard.py"""

    __tablename__ = "standard_questions"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    measurement_id: Mapped[str] = mapped_column(
        ForeignKey("measurements.id", ondelete="CASCADE"), index=True
    )
    question: Mapped[str] = mapped_column(Text)
    expected: Mapped[str] = mapped_column(Text)  # the confirmed answer
    tags: Mapped[list[str]] = mapped_column(JSON, default=list)  # of the knowledge that is used
    added_by_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)

    added_by: Mapped[User] = relationship()


class StandardTest(Base):
    """All standard questions, asked at one time. Its answers are analyses."""

    __tablename__ = "standard_tests"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    note: Mapped[str] = mapped_column(String(200))  # what has changed since the last one
    model: Mapped[str] = mapped_column(String(200))
    entries: Mapped[int] = mapped_column(Integer)  # of the knowledge, at that time
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)

    user: Mapped[User] = relationship()


class Analysis(Base):
    """A question about a recording, what the assistant has done for it, and its answer."""

    __tablename__ = "analyses"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    measurement_id: Mapped[str] = mapped_column(
        ForeignKey("measurements.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    question: Mapped[str] = mapped_column(Text)
    # What the user was looking at, and what the AI may see
    context: Mapped[dict] = mapped_column(JSON)
    state: Mapped[str] = mapped_column(String(8), default=AnalysisState.RUNNING)
    error: Mapped[str | None] = mapped_column(Text)
    # The signals that the AI knows, by the short names that it uses: S1, S2
    signals: Mapped[dict] = mapped_column(JSON, default=dict)
    steps: Mapped[list] = mapped_column(JSON, default=list)
    result: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    # Causes that people know to be wrong: by their number in the result, who said it and why
    ruled_out: Mapped[dict] = mapped_column(JSON, default=dict)
    gap: Mapped[str | None] = mapped_column(String(8))  # see Gap
    outcome: Mapped[str | None] = mapped_column(String(10))  # see Outcome. None: no answer yet
    # The case that was written for it, and which cause of the answer it was, if it was one
    case_id: Mapped[str | None] = mapped_column(
        ForeignKey("knowledge.id", name="fk_analysis_case", ondelete="SET NULL"), index=True
    )
    cause: Mapped[int | None] = mapped_column(Integer)
    confirmed_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    # Only in a test: the ID of the standard question, its answer, and the verdict
    test_id: Mapped[str | None] = mapped_column(
        ForeignKey("standard_tests.id", name="fk_analyses_test", ondelete="CASCADE"), index=True
    )
    test: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    # One request at a time works on it. After this time, another one can go on
    busy_until: Mapped[datetime | None] = mapped_column(UtcDateTime)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)

    user: Mapped[User] = relationship()


class KeptAnalysis(Base):
    """An answer of the assistant whose recording was deleted for good, with everything that is
    needed to read it without the recording. See services/kept_analyses.py"""

    __tablename__ = "kept_analyses"
    __table_args__ = (Index("ix_kept_analysis_list", "workspace_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True)  # that it had before
    workspace_id: Mapped[str] = mapped_column(
        ForeignKey("workspaces.id", name="fk_kept_analysis_workspace", ondelete="CASCADE")
    )
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", name="fk_kept_analysis_user"))
    question: Mapped[str] = mapped_column(Text)
    context: Mapped[dict] = mapped_column(JSON)
    # ID, name, format, start and length of the recording
    recording: Mapped[dict] = mapped_column(JSON)
    fingerprint: Mapped[str | None] = mapped_column(String(64))  # of its file, to find it again
    signals: Mapped[list] = mapped_column(JSON)  # by their names, because their rows are gone
    steps: Mapped[list] = mapped_column(JSON)
    result: Mapped[dict] = mapped_column(JSON)
    ruled_out: Mapped[dict] = mapped_column(JSON)
    outcome: Mapped[str] = mapped_column(String(10))
    case_id: Mapped[str | None] = mapped_column(
        ForeignKey("knowledge.id", name="fk_kept_analysis_case", ondelete="SET NULL"), index=True
    )
    cause: Mapped[int | None] = mapped_column(Integer)
    confirmed_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    outdated: Mapped[bool] = mapped_column(default=False)
    text: Mapped[str] = mapped_column(Text)  # what a search looks through, in small letters
    created_at: Mapped[datetime] = mapped_column(UtcDateTime)  # when it was asked
    kept_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)

    user: Mapped[User] = relationship()


class CheckNames(Base):
    """What was said about live counters and checksums, see processing/checks.py."""

    __tablename__ = "check_names"

    workspace: Mapped[str] = mapped_column(String(32), primary_key=True)  # its ID
    counters: Mapped[list] = mapped_column(JSON)
    checksums: Mapped[list] = mapped_column(JSON)
    # Checksum algorithms of the workspace, and which signals use them or a standard one
    algorithms: Mapped[list] = mapped_column(JSON, default=list)
    uses: Mapped[list] = mapped_column(JSON, default=list)


class Job(Base):
    """Durable job row. The database, not the broker, is the source of truth."""

    __tablename__ = "jobs"
    __table_args__ = (Index("ix_job_state", "state", "created_at"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    measurement_id: Mapped[str] = mapped_column(
        ForeignKey("measurements.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(
        String(12)
    )  # ingest | change | unpack | convert | decode | compute | bus | check | delete
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    state: Mapped[str] = mapped_column(String(8), default=JobState.QUEUED)
    attempt: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    dispatched_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    heartbeat_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    finished_at: Mapped[datetime | None] = mapped_column(UtcDateTime)


class ServerSign(Base):
    """The last sign of life of a part of the server that the API cannot ask, see
    services/server_state.py. infra/backup.sh writes the one of the backup with SQL."""

    __tablename__ = "server_signs"

    part: Mapped[str] = mapped_column(String(20), primary_key=True)
    at: Mapped[datetime] = mapped_column(UtcDateTime)
    error: Mapped[str] = mapped_column(Text, default="", server_default="")  # empty: it went well
    next_at: Mapped[datetime | None] = mapped_column(UtcDateTime)  # when the next one is due


class ServerProblem(Base):
    """A part of the server that does not work now. The row goes when it works again."""

    __tablename__ = "server_problems"

    part: Mapped[str] = mapped_column(String(20), primary_key=True)
    since: Mapped[datetime] = mapped_column(UtcDateTime)
    told_at: Mapped[datetime | None] = mapped_column(UtcDateTime)  # to the administrators


class HubPolicy(Base):
    __tablename__ = "hub_policies"
    tenant: Mapped[str] = mapped_column(String(36), primary_key=True)
    version: Mapped[str] = mapped_column(String(32), default=new_id)
    rules: Mapped[list] = mapped_column(JSON)
    # Words that limit the sharing of an entry with one of them, such as names of customers:
    # {"text", "mode"}, see knowledge/publication.py
    terms: Mapped[list] = mapped_column(JSON, default=list, server_default="[]")
    # IDs of the people who may say that an entry is technically right
    experts: Mapped[list] = mapped_column(JSON, default=list, server_default="[]")


class HubCheck(Base):
    """What was found in the text of a shared entry that others should perhaps not read. It is only
    kept to be fast: without a row, or with one of an older text, the entry is checked again. See
    knowledge/publication.py"""

    __tablename__ = "hub_checks"
    entry_id: Mapped[str] = mapped_column(
        ForeignKey("knowledge.id", ondelete="CASCADE"), primary_key=True
    )
    seen: Mapped[datetime] = mapped_column(UtcDateTime)  # `updated_at` of the entry
    version: Mapped[str] = mapped_column(String(64))  # of the rules and words
    found: Mapped[list | None] = mapped_column(JSON(none_as_null=True))


class HubDecision(Base):
    __tablename__ = "hub_decisions"
    entry_id: Mapped[str] = mapped_column(
        ForeignKey("knowledge.id", ondelete="CASCADE"), primary_key=True
    )
    revision: Mapped[str] = mapped_column(String(64), primary_key=True)
    reviewer: Mapped[str] = mapped_column(String(32))
    approved: Mapped[bool]
    reason: Mapped[str] = mapped_column(String(500), default="", server_default="")
    decided_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)


class HubVote(Base):
    __tablename__ = "hub_votes"
    entry_id: Mapped[str] = mapped_column(
        ForeignKey("knowledge.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    revision: Mapped[str] = mapped_column(String(64), primary_key=True)
    useful: Mapped[bool]


class FixAttempt(Base):
    """What became of the fix of a case in one workspace, see knowledge/attempts.py"""

    __tablename__ = "fix_attempts"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    entry_id: Mapped[str] = mapped_column(
        ForeignKey("knowledge.id", ondelete="CASCADE"), index=True
    )
    workspace_id: Mapped[str] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[str] = mapped_column(String(32))
    seen: Mapped[datetime] = mapped_column(UtcDateTime)  # `updated_at` of the entry
    result: Mapped[str] = mapped_column(String(10))  # see FixResult
    # The vehicle, the version and the conditions, and what was done if it was something else
    where: Mapped[str] = mapped_column(String(300), default="")
    done: Mapped[str] = mapped_column(String(300), default="")
    at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)


class HubOpinion(Base):
    """What an expert says about the text of a shared entry: right for these vehicles and versions,
    or wrong. It only counts for the text that the expert has read."""

    __tablename__ = "hub_opinions"
    entry_id: Mapped[str] = mapped_column(
        ForeignKey("knowledge.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    seen: Mapped[datetime] = mapped_column(UtcDateTime)
    right: Mapped[bool]
    why: Mapped[str] = mapped_column(String(500))  # where it is true, or what is wrong
    at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)


class HubPair(Base):
    """Two cases that are probably about the same problem, or that have the same symptoms and
    another cause, and what a person has said about it. See knowledge/issues.py"""

    __tablename__ = "hub_pairs"
    a_id: Mapped[str] = mapped_column(
        ForeignKey("knowledge.id", ondelete="CASCADE"), primary_key=True
    )  # the smaller ID
    b_id: Mapped[str] = mapped_column(
        ForeignKey("knowledge.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    kind: Mapped[str | None] = mapped_column(
        String(8)
    )  # same or alike. None: only a person says so
    score: Mapped[float | None]
    same: Mapped[bool | None]  # what a person has said
    user_id: Mapped[str | None] = mapped_column(String(32))
    at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)


class Experience(Base):
    """What several cases about the same problem teach together. A proposal until somebody has
    checked it, see knowledge/experience.py"""

    __tablename__ = "experiences"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    tenant: Mapped[str] = mapped_column(String(36), index=True)
    title: Mapped[str] = mapped_column(String(200))
    points: Mapped[list] = mapped_column(JSON)  # each with `about`, `text` and the IDs of `cases`
    total: Mapped[int]  # cases. When there are less, one of them was deleted
    by_id: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    checked_by_id: Mapped[str | None] = mapped_column(String(32))
    checked_at: Mapped[datetime | None] = mapped_column(UtcDateTime)

    cases: Mapped[list[ExperienceCase]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True, order_by="ExperienceCase.case_id"
    )


class ExperienceCase(Base):
    __tablename__ = "experience_cases"
    experience_id: Mapped[str] = mapped_column(
        ForeignKey("experiences.id", ondelete="CASCADE"), primary_key=True
    )
    case_id: Mapped[str] = mapped_column(
        ForeignKey("knowledge.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    seen: Mapped[datetime] = mapped_column(UtcDateTime)  # `updated_at` of the text that was read


class HubCompared(Base):
    """Which text of a case was compared with the others, and how. It is the queue too."""

    __tablename__ = "hub_compared"
    entry_id: Mapped[str] = mapped_column(
        ForeignKey("knowledge.id", ondelete="CASCADE"), primary_key=True
    )
    seen: Mapped[datetime] = mapped_column(UtcDateTime)
    version: Mapped[str] = mapped_column(String(40))


class Extraction(Base):
    """An entry of the knowledge or an answer of the assistant whose facts are in the graph, see
    knowledge/graph.py. Its row is the queue too: one that is missing or `stale` is read again."""

    __tablename__ = "knowledge_extractions"

    source: Mapped[str] = mapped_column(String(32), primary_key=True)  # its ID
    origin: Mapped[str] = mapped_column(String(8))  # entry or session
    workspace_id: Mapped[str] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    seen: Mapped[datetime | None] = mapped_column(UtcDateTime)  # `updated_at` of the entry
    stale: Mapped[bool] = mapped_column(default=False)
    # How it is still to be compared with other entries: rules, ai, or None when it is done. See
    # knowledge/comparing.py
    compare: Mapped[str | None] = mapped_column(String(8), index=True)
    asked_by: Mapped[str | None] = mapped_column(String(32))  # who wants it. None: who wrote it


class Fact(Base):
    """What an entry or an answer says about one thing, such as a cause or a signal."""

    __tablename__ = "knowledge_facts"
    __table_args__ = (Index("ix_fact_node", "kind", "key"),)

    source: Mapped[str] = mapped_column(
        ForeignKey("knowledge_extractions.source", ondelete="CASCADE"), primary_key=True
    )
    number: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(String(12))  # of the thing: cause, signal, code, ...
    key: Mapped[str] = mapped_column(String(200))  # the same for all ways to write it
    name: Mapped[str] = mapped_column(String(200))
    trust: Mapped[str] = mapped_column(String(10))  # confirmed, written, proposed or ruled_out
    cause: Mapped[str | None] = mapped_column(String(200))  # the key of the cause that it shows
    # Whether the text of the entry says it. The rest is from the recording, so that it stays in the
    # workspace when the entry is published
    in_text: Mapped[bool] = mapped_column(default=True)


class Conflict(Base):
    """Two entries of the knowledge that do not fit together. See knowledge/conflicts.py"""

    __tablename__ = "knowledge_conflicts"
    __table_args__ = (UniqueConstraint("workspace_id", "a_id", "b_id", name="uq_conflict"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    a_id: Mapped[str] = mapped_column(ForeignKey("knowledge.id", ondelete="CASCADE"), index=True)
    b_id: Mapped[str] = mapped_column(ForeignKey("knowledge.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16))  # see knowledge/conflicts.py
    why: Mapped[str] = mapped_column(Text)
    a_says: Mapped[str] = mapped_column(Text)  # the words of each that do not fit
    b_says: Mapped[str] = mapped_column(Text)
    texts: Mapped[str] = mapped_column(String(64))  # of both, to see that nothing has changed
    checked_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    # A person has said that both are right, and why. None: nobody has decided it yet
    note: Mapped[str | None] = mapped_column(Text)
    by_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    decided_at: Mapped[datetime | None] = mapped_column(UtcDateTime)

    by: Mapped[User | None] = relationship()
