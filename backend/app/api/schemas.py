import math
import re
from datetime import date, datetime
from typing import Annotated, Any, Literal, Self, get_args

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    FiniteFloat,
    NonNegativeInt,
    SecretStr,
    field_validator,
    model_validator,
)

from app.agent.asking import Mode as AskingMode
from app.domain import buses
from app.domain.models import (
    AiWay,
    AnalysisState,
    BillState,
    ChangedRecording,
    CheckState,
    FeedbackKind,
    FeedbackPriority,
    FeedbackState,
    Gap,
    KnowledgeKind,
    KnowledgeState,
    Measurement,
    Outcome,
    RequestState,
    SystemRole,
    TeamAccess,
    TeamRole,
    Verdict,
)
from app.knowledge.skill_texts import State as SkillState
from app.processing.changes import Kind as ChangeKind
from app.processing.findings import KINDS
from app.processing.vocabulary import AROUND
from app.query.events import Operator
from app.services import money
from app.services.access_keys import Days
from app.services.cleanup import expires_at
from app.services.notifications import Topic
from app.services.workspaces import Access, FolderColor, Role


class UploadRequest(BaseModel):
    filename: str = Field(min_length=1, max_length=255)
    size_bytes: int = Field(gt=0)
    # Missing when the page was not opened with HTTPS: browsers then offer no SHA-256.
    fingerprint: str | None = Field(default=None, pattern="^[0-9a-f]{64}$")
    allow_duplicate: bool = False
    # None: the first one of the user, or the one of the access key
    workspace_id: str | None = None
    folder_id: str | None = None  # in this workspace
    video_of: str | None = None  # the recording that gets this video. None: found by its name


class ChunkOut(BaseModel):
    index: int
    sha256: str | None


class UploadState(BaseModel):
    status: Literal["uploading"] = "uploading"
    id: str
    chunk_bytes: int
    total_chunks: int
    received: list[ChunkOut]


class CheckResultOut(BaseModel):
    state: CheckState
    stale: bool  # the checks were changed since then
    items: list[dict]  # one for each check, see services/auto_checks.py
    checked_at: datetime | None


class VideoOut(BaseModel):
    id: str  # that it had while it was uploaded
    filename: str
    duration_ns: int
    start_ns: int  # time in the recording at which it begins


class VideoIn(BaseModel):
    start_ns: int = Field(ge=-(2**53), le=2**53)


class VideoTake(BaseModel):
    video_id: str


class ComingVideo(BaseModel):
    id: str
    filename: str
    status: str
    progress: float
    error: str | None


class VideoState(BaseModel):
    video: VideoOut | None
    coming: ComingVideo | None  # on its way to this recording, or not usable
    waiting: list[ComingVideo]  # in the workspace, without a recording of the same name


class WorkingOut(BaseModel):
    """A question that the assistant works on"""

    id: str
    question: str
    by: str
    step: int
    most_steps: int
    paused: bool
    asks: bool  # the person who has asked, and waits for the answer


class ChangedOut(BaseModel):
    """The recording was made from another one"""

    source_id: str  # which can be deleted by now
    source_name: str
    count: int  # changes
    notes: list[str]

    @classmethod
    def of(cls, x: ChangedRecording) -> ChangedOut:
        about = {name: getattr(x, name) for name in ("source_id", "source_name", "notes")}
        return cls(count=len(x.changes), **about)


Time = Annotated[int, Field(ge=0, le=2**53)]


class ChangeIn(BaseModel):
    """See processing/changes.py. What belongs to its kind is checked by services/changes.py."""

    kind: ChangeKind
    channel: int
    can_id: int = Field(ge=0, le=0x1FFFFFFF)
    extended: bool
    message: str = Field("", max_length=200)
    signal: str | None = Field(None, max_length=200)
    start_ns: Time | None = None
    end_ns: Time | None = None
    value: FiniteFloat | None = None
    end_value: FiniteFloat | None = None
    delay_ns: Time | None = None
    data: str | None = Field(None, max_length=400)
    cycle_ns: Time | None = None


class ChangesIn(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    format: Literal["blf", "asc"]
    repair: bool = True  # the checksums
    changes: list[ChangeIn] = Field(max_length=1000)
    # From the start of the recording to local time, which is what bus logs hold. 0 for them
    zone_minutes: int = Field(0, ge=-900, le=900)


class ChangesOut(BaseModel):
    source_id: str | None  # None: the user cannot open the original, or it was deleted
    source_name: str
    repair: bool
    changes: list[ChangeIn]
    counts: list[int] | None  # frames of each change. None: not written yet
    notes: list[str]


class MeasurementOut(BaseModel):
    id: str
    filename: str
    format: str
    size_bytes: int
    processed_bytes: int
    status: str
    progress: float
    error: str | None
    warnings: list[str]
    start_time_ns: str | None  # epoch nanoseconds exceed the exact range of JS numbers
    duration_ns: int | None
    frame_count: int | None
    keep: bool
    shared: bool
    mine: bool  # the user may change and delete it
    # None: the user cannot open the workspace, only this recording, which is shared with everyone
    workspace_id: str | None
    folder_id: str | None  # also None when the user cannot open the workspace
    owner: str | None  # of the workspace
    uploaded_by: str | None  # None: the user cannot open the workspace
    checks: CheckResultOut | None  # None: nothing is checked
    video: VideoOut | None
    changed: ChangedOut | None  # None: it was recorded like this
    archive_id: str | None  # of the ZIP it came in
    archive_path: str | None
    created_at: datetime
    last_opened_at: datetime
    expires_at: datetime | None
    live: list[str] = []  # names of the people in a session, only in the list of recordings
    # Answers of the assistant that nobody has confirmed. Only in the list, for who can edit
    unconfirmed: int = 0
    working: list[WorkingOut] = []  # only in the list, for who can open the workspace

    @classmethod
    def of(
        cls,
        m: Measurement,
        access: Access,
        live: dict[str, list[str]] | None = None,
        unconfirmed: dict[str, int] | None = None,
        working: dict[str, list[WorkingOut]] | None = None,
    ) -> MeasurementOut:
        fields = {name: getattr(m, name) for name in cls.model_fields if hasattr(m, name)}
        start = None if m.start_time_ns is None else str(m.start_time_ns)
        inside = access.role(m.workspace_id) is not None
        return cls(
            **{
                **fields,
                "start_time_ns": start,
                "expires_at": expires_at(m),
                "mine": access.can_edit(m.workspace_id),
                "workspace_id": m.workspace_id if inside else None,
                "folder_id": m.folder_id if inside else None,
                "owner": m.workspace.owner_name if m.workspace else None,
                "uploaded_by": m.uploaded_by.display_name if inside else None,
                "checks": CheckResultOut.model_validate(m.check, from_attributes=True)
                if inside and m.check
                else None,
                "video": m.video and VideoOut.model_validate(m.video, from_attributes=True),
                "changed": m.changed and ChangedOut.of(m.changed),
                "live": (live or {}).get(m.id, []),
                "unconfirmed": (unconfirmed or {}).get(m.id, 0),
                "working": (working or {}).get(m.id, []),
            }
        )


class Duplicate(BaseModel):
    """The user has this file already, so nothing was started."""

    status: Literal["duplicate"] = "duplicate"
    measurement: MeasurementOut


class MeasurementPatch(BaseModel):
    keep: bool | None = None
    shared: bool | None = None
    workspace_id: str | None = None  # move it there
    folder_id: str | None = None  # put it there. Empty: into no folder
    name: str | None = Field(None, max_length=255)  # without the extension, which stays


class Bulk(BaseModel):
    """One change for several recordings."""

    ids: list[str] = Field(min_length=1, max_length=2000)
    action: Literal["move", "folder", "keep", "release", "check", "delete", "restore", "remove"]
    workspace_id: str | None = None  # for "move"
    folder_id: str | None = None  # for "folder", and for "move" one of the other workspace


class FolderIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    color: FolderColor = "grey"
    tags: list[str] = Field(default=[], max_length=50)


class FolderPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    color: FolderColor | None = None
    tags: list[str] | None = Field(default=None, max_length=50)


class FolderOut(BaseModel):
    id: str
    name: str
    color: FolderColor
    tags: list[str]


class BulkProblem(BaseModel):
    id: str
    filename: str | None
    detail: str


class BulkOut(BaseModel):
    done: list[str]
    problems: list[BulkProblem]


class TrashedWorkspace(BaseModel):
    id: str
    name: str
    recordings: int
    size_bytes: int
    trashed_at: datetime
    gone_at: datetime


class TrashedRecording(BaseModel):
    id: str
    filename: str
    format: str
    size_bytes: int
    workspace: str
    trashed_by: str | None
    trashed_at: datetime
    gone_at: datetime


class TrashOut(BaseModel):
    days: int
    workspaces: list[TrashedWorkspace]
    recordings: list[TrashedRecording]


class AiOwnToken(BaseModel):
    ending: str  # the last letters of it. The rest is never shown again
    provider: str  # the name of the AI for which it was entered
    model: str  # empty: that of the provider
    used_at: datetime | None  # for a question
    outdated: bool  # this AI is not in the settings any more, so the token is not used
    until: datetime  # the sign-in ends


class AiToday(BaseModel):
    """Tokens of today with the key of the server"""

    used: int
    limit: int


class AiShared(BaseModel):
    """What somebody can use without a personal token"""

    kind: Literal["team", "server"]  # the token of the team, or that of Meadas
    host: str  # empty: this AI is not in the settings any more
    model: str


class AiMonth(BaseModel):
    """What the person has spent in this month with the token of Meadas, in millionths. Only when it
    has a price"""

    currency: str
    used: int
    limit: int | None
    left: int | None  # for the whole team. None: no limit
    request: AiRequestOut | None  # the last one of this month


class AiRequestOut(BaseModel):
    amount: int
    state: RequestState
    answer: str


class AiProviderOut(BaseModel):
    """An AI that a person can choose"""

    name: str
    host: str
    model: str  # without another one of the person
    takes_own: bool  # False: without HTTPS, others could read an own token on the way
    sign_in: bool = False  # with GitHub, instead of entering a token


class AiState(BaseModel):
    available: bool
    # Whose token is used. “own” without an own token: the person has to enter one first, or to
    # choose the shared one.
    uses: Literal["own", "team", "server"] = "own"
    source_code: Literal["off", "server", "all"] = "off"  # whether it may read source code
    shared: AiShared | None = None  # None: only a personal token is possible
    providers: list[AiProviderOut] = []  # that of the server is the first one
    hours: int = 0  # that a sign-in lasts at most, and with it the own token
    own: AiOwnToken | None = None
    day: AiToday | None = None  # without a limit, nothing
    month: AiMonth | None = None


class OwnAccessToken(BaseModel):
    ending: str  # the last letters
    email: str  # only for Jira Cloud
    kept: bool  # for all browsers of this person, or only until the sign-out
    created_at: datetime  # and agreed, if it is kept
    used_at: datetime
    until: datetime | None  # the end of the sign-in, if it is not kept
    works: bool  # it can be read, and its server is still in the settings


class AccessTokenServer(BaseModel):
    """A server for which people can enter an own token"""

    service: Literal["jira", "git"]
    address: str
    host: str
    cloud: bool  # Jira Cloud, which needs the e-mail address of the account with the token
    allowed: bool  # whether a token can be entered
    can_keep: bool  # for all browsers
    own: OwnAccessToken | None


class AccessTokens(BaseModel):
    servers: list[AccessTokenServer]
    hours: int  # that a sign-in lasts at most
    unused_days: int  # after which one that is kept is deleted


class AccessTokenIn(BaseModel):
    service: Literal["jira", "git"]
    address: str = Field(max_length=2000)
    token: SecretStr
    email: str = Field(default="", max_length=255)
    repository: str = Field(default="", max_length=2000)  # that it can read, to try it there
    keep: bool = False  # for all browsers of this person
    # That this server keeps it, and that it can only read, or for Jira Data Center that it can
    # also write. Needed to keep it
    agreed: bool = False


class JiraState(BaseModel):
    available: bool


# Of Jira: their keys, or links to them
TicketKeys = Annotated[list[Annotated[str, Field(max_length=2000)]], Field(max_length=3)]


class TicketsIn(BaseModel):
    tickets: TicketKeys = Field(min_length=1)


# What each status of Jira belongs to, whatever it is called. Empty: Jira does not say it
TicketStage = Literal["new", "doing", "done", ""]


class TicketRow(BaseModel):
    """A ticket that a question is about, as it was then"""

    key: str
    url: str
    title: str
    status: str  # in the words of this Jira
    stage: TicketStage = ""


class LinkedTicket(BaseModel):
    key: str
    url: str
    title: str
    status: str


class TicketOut(TicketRow):
    text: str  # exactly what the AI gets
    comments: int  # that are in it
    changes: int
    others: list[LinkedTicket]  # that Jira links with it


class TicketIssue(BaseModel):
    """Something wrong that a ticket reports, in the words of the AI"""

    ticket: str  # its key
    title: str
    solved: bool  # says the ticket


class AiModel(BaseModel):
    model: str = Field(default="", max_length=180)  # empty: that of the provider

    @field_validator("model")
    @classmethod
    def _clean(cls, value: str) -> str:
        return " ".join(value.split())


class AiTokenIn(AiModel):
    token: SecretStr = SecretStr("")  # empty: that of before
    provider: str = Field(default="", max_length=300)  # empty: that of before, or the first one


class AiSignIn(BaseModel):
    page: str  # of GitHub


class AiSignInAnswer(BaseModel):
    """What GitHub has added to the address of the page to which it leads back"""

    code: str = Field(min_length=1, max_length=500)
    state: str = Field(max_length=4000)


class AiTokenUse(BaseModel):
    used: bool  # the own one. False: that of the team or of Meadas


class SettingIn(BaseModel):
    value: Any


class ViewIn(BaseModel):
    content: dict


class ViewOut(BaseModel):
    content: dict | None


# Made by the browser window for itself. The server ties it to the person who has joined with it.
LiveClient = Annotated[str, Field(pattern="^[0-9a-f]{32}$")]


class LiveJoin(BaseModel):
    client: LiveClient
    state: dict  # what the window shows. Counts when it starts the session, or takes control


class LivePointer(BaseModel):
    """A place that somebody points at. Every window has other sizes, so it is said by what is
    there: something in the graph, or a row in the comparison of two databases."""

    t: int | None = Field(default=None, ge=-(2**62), le=2**62)  # ns. None: in the legend
    y: float | None = Field(default=None, ge=0, le=1)  # in the lane, from the top
    lane: str | None = Field(default=None, max_length=64)  # ID of a signal in it
    signal: str | None = Field(default=None, max_length=64)  # ID of the curve
    row: str | None = Field(default=None, max_length=200)  # ReviewMark.key


class LiveSync(BaseModel):
    client: LiveClient
    known: int  # LiveOut.seq of the last answer
    state: dict | None = None  # when it has changed. Only counts from the one with control
    following: bool = True
    pointer: LivePointer | None = None
    mark: LivePointer | None = None  # “look here”, for some seconds


class LivePersonOut(BaseModel):
    client: str
    name: str
    following: bool
    pointer: LivePointer | None
    mark: LivePointer | None
    asks: bool  # for control
    may_take: bool  # has got no answer to that


class LiveAsk(BaseModel):
    client: LiveClient


class LiveAnswer(LiveAsk):
    """From the one with control, also to somebody who has not asked"""

    to: LiveClient
    give: bool


class LiveOut(BaseModel):
    leader: str | None  # client. None: the one with control has left
    seq: int
    state: dict | None  # None: still the one that the browser knows
    people: list[LivePersonOut]
    called: int  # another number each time when all are asked to look. 0: not yet
    # For each part of what is saved: another text when somebody has changed it
    changes: dict[str, str]


class WorkspaceName(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class WorkspaceIn(WorkspaceName):
    team_access: TeamAccess = TeamAccess.NONE


class TeamAccessIn(BaseModel):
    access: TeamAccess


class WorkspaceOut(BaseModel):
    id: str
    name: str
    role: Role  # what the user can do. An administrator can do everything, as an owner
    mine: bool  # My workspace of the user, which cannot be shared or deleted
    owner: str  # the name of the team, or of the person whose My workspace it is
    team_id: str | None  # None: it is My workspace of somebody
    team_access: TeamAccess  # what everybody in the team can do
    examples: bool = False  # the sample recordings: everyone can view them, nobody can change them
    recordings: int
    size_bytes: int  # with the converted data
    databases: int = 0  # DBC, ARXML, KCD and SYM files in its library
    members: int  # the people who are chosen
    as_admin: bool = False  # not shared with the user, who only sees it as an administrator
    is_new: bool = False  # shared with the user, who has not opened it yet
    link_key: str | None = None  # only for owners. None: there is no link
    link_edit: bool = False  # what people can do who come by the link


class OthersWorkspace(BaseModel):
    """What an administrator sees to choose one of somebody else"""

    id: str
    name: str
    owner: str  # a team or a person
    owner_username: str  # empty for a team
    recordings: int
    size_bytes: int
    databases: int


class OthersWorkspaces(BaseModel):
    workspaces: list[OthersWorkspace]
    more: bool  # there are more than these


class LinkIn(BaseModel):
    access: Literal["off", "view", "edit"]


class JoinIn(BaseModel):
    key: str = Field(min_length=1, max_length=64)


class PersonOut(BaseModel):
    name: str
    username: str


class AccessRequestIn(BaseModel):
    """Something that the link of the user points to"""

    workspace_id: str | None = Field(default=None, max_length=64)
    measurement_id: str | None = Field(default=None, max_length=64)


class AccessRequestOut(BaseModel):
    workspace_id: str
    workspace: str
    user_id: str
    name: str
    username: str
    filename: str | None  # of the recording in the link
    at: datetime


class WorkspaceRow(WorkspaceOut):
    """In the report for administrators"""

    owner_username: str  # empty for a team
    uploads: int  # in the chosen time
    created_at: datetime
    last_used_at: datetime
    trashed_at: datetime | None
    gone_at: datetime | None


class PersonRow(BaseModel):
    id: str
    name: str
    username: str
    role: SystemRole
    fixed: bool  # an administrator by ADMINS, which cannot be changed in the tool
    active: bool
    team_id: str | None
    team: str | None
    manager: bool  # of this team
    used_bytes: int  # in My workspace
    quota_bytes: int
    last_login_at: datetime


class TeamRow(BaseModel):
    """In the report"""

    id: str
    name: str
    about: str
    cost_center: str
    managers: list[str]
    people: int
    workspaces: int
    used_bytes: int
    quota_bytes: int
    created_at: datetime


class ReportDay(BaseModel):
    day: date
    uploads: int
    recordings: int | None  # at the end of the day. None: not known
    size_bytes: int | None


class PeopleDay(BaseModel):
    day: date
    people: int
    at: datetime | None  # when the ten minutes with the most people began. None: nobody was there


class PeopleReport(BaseModel):
    """How many people were active in the same ten minutes. Not who they were"""

    since: date | None  # the first day that was counted
    history: list[PeopleDay]


class AiNumbers(BaseModel):
    questions: int
    failed: int
    uncounted: int  # answers for which the endpoint has not said the tokens
    prompt_tokens: int
    answer_tokens: int
    seconds: float


class AiDay(AiNumbers):
    day: date


class AiUse(AiNumbers):
    kind: Literal["search", "vehicle", "find", "assistant"]
    model: str
    token: Literal["own", "team", "server"]


class AiOwnUsage(BaseModel):
    """What one person has used with own tokens"""

    days: int
    since: date | None  # the first day that is known. None: never
    history: list[AiDay]  # days without a question are left out, except today
    uses: list[AiUse]


class AiReport(BaseModel):
    since: date | None  # the first day with a question
    history: list[AiDay]
    uses: list[AiUse]
    people: dict[str, AiNumbers]  # by the ID of the user
    # Suggestions for the vehicle view by names, by the memory and by the AI: kept and changed
    suggestions: dict[Literal["name", "memory", "ai"], dict[Literal["kept", "changed"], int]]


class FileTimes(BaseModel):
    """Seconds are sums. `prepared` are groups of signals that were converted or decoded."""

    files: int
    size_bytes: int
    uploads: int  # fewer than the files: those in a ZIP have no upload of their own
    upload_bytes: int
    upload_seconds: float
    wait_seconds: float
    read_seconds: float
    read_longest: float
    whole_bytes: int  # of files that are read from the beginning to the end, for the speed
    whole_seconds: float
    prepared: int
    prepare_seconds: float


class FileTimesDay(FileTimes):
    day: date


class FileTimesFormat(FileTimes):
    format: str


class FileTimesRow(BaseModel):
    id: str
    at: datetime
    filename: str | None  # None: the recording is gone
    workspace: str | None
    format: str
    size_bytes: int
    upload_seconds: float | None
    wait_seconds: float
    read_seconds: float
    prepare_seconds: float | None  # None: nobody has looked at a signal yet


class FileTimesReport(BaseModel):
    since: date | None
    history: list[FileTimesDay]
    formats: list[FileTimesFormat]
    latest: list[FileTimesRow]
    slowest: list[FileTimesRow]


class Report(BaseModel):
    days: int
    ai: AiReport | None  # None: this server has no AI, and never had one
    since: date | None  # the first day that is known
    times: FileTimesReport
    history: list[ReportDay]
    together: PeopleReport
    disk_total: int
    disk_free: int
    disk_warn_percent: float
    disk_block_percent: float
    trash_bytes: int
    # From a version without login: they belong to nobody and are hidden
    nobody_recordings: int
    nobody_bytes: int
    workspaces: list[WorkspaceRow]
    teams: list[TeamRow]
    people: list[PersonRow]


class AdminIn(BaseModel):
    admin: bool


class RoleChangeRow(BaseModel):
    at: datetime
    name: str
    username: str
    admin: bool  # afterwards
    by: str


class TeamQuota(BaseModel):
    quota_bytes: int = Field(ge=0, le=2**53)


# ---------------------------------------------------------------- teams


class TeamListed(BaseModel):
    """What everybody can see of a team, to choose the right one"""

    id: str
    name: str
    about: str
    managers: list[str]
    people: int


class OwnTeam(BaseModel):
    id: str
    name: str
    role: TeamRole
    waiting: int  # requests that the user can answer


class TeamRequestOut(BaseModel):
    """What the person sees of the own request"""

    team: str  # the name
    new: bool  # to create it, and not to join it
    cost_center: str  # of a new one
    reason: str
    state: RequestState
    answer: str
    unseen: bool
    created_at: datetime
    decided_at: datetime | None
    decided_by: str | None


class MyTeam(BaseModel):
    role: SystemRole  # so that the browser notices when it has changed
    team: OwnTeam | None
    person_bytes: int  # limit of My workspace
    team_bytes: int  # of a new team
    visitor_signals: int  # at once in the graph, without a team
    request: TeamRequestOut | None  # the last one


class JoinTeam(BaseModel):
    team_id: str = Field(max_length=32)
    reason: str = Field(max_length=1000)


class TeamIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    about: str = Field(default="", max_length=200)
    cost_center: str = Field(min_length=1, max_length=40)


class TeamProxyOut(BaseModel):
    user_id: str
    name: str
    first_day: date
    last_day: date | None


class TeamPerson(BaseModel):
    user_id: str
    name: str
    username: str
    role: TeamRole
    since: datetime
    last_login_at: datetime | None  # only for managers
    proxy: TeamProxyOut | None  # who answers for this manager


class TeamWaiting(BaseModel):
    """Somebody who wants to join a team, or to create one"""

    id: str
    name: str
    username: str
    from_team: str | None  # which this person would leave
    reason: str
    team: TeamIn | None  # the new one
    amount: int | None = None  # this much more for the AI in this month
    created_at: datetime


class TeamAnswered(BaseModel):
    id: str
    name: str
    amount: int | None  # None: to join
    state: RequestState
    answer: str
    at: datetime
    by: str
    for_: str | None  # the manager for whom a proxy has answered


class TeamChangeOut(BaseModel):
    what: Literal["name", "cost_center", "ai_way", "most", "most_ai"]
    before: str
    after: str
    at: datetime
    by: str


Amount = Annotated[int, Field(ge=0, le=money.MOST)]  # in millionths, see services/money.py
Change = Annotated[int, Field(ge=-money.MOST, le=money.MOST)]  # also a negative one


class CostLine(BaseModel):
    part: Literal["people", "ai", "storage", "service", "correction"]
    text: str
    amount: int


class AiCostDay(BaseModel):
    day: date
    cost: int


class AiCostPerson(BaseModel):
    used: int
    limit: int | None  # with what was added for this month


class TeamCosts(BaseModel):
    """What this month costs until now, in millionths of the currency"""

    month: date
    lines: list[CostLine]
    total: int
    forecast: int  # at the end of the month
    ai_days: list[AiCostDay]  # those with a cost
    people: dict[str, AiCostPerson] | None  # None: the server does not show them


class AiChoice(BaseModel):
    """An AI for which a team can have a token"""

    name: str
    model: str


class TeamAi(BaseModel):
    way: AiWay | None  # None: nobody has chosen yet
    used: AiWay  # without a choice, what counts
    provider: str  # of the token of the team. Empty: none, or not in the settings any more
    model: str
    ending: str
    refused_at: datetime | None
    choices: list[AiChoice]
    can_keep: bool  # False: the server has no TOKEN_KEY
    own: bool  # whether personal tokens are possible
    server: AiChoice | None  # the AI of Meadas


class TeamAiIn(AiModel):
    way: AiWay
    provider: str = Field(default="", max_length=300)
    token: SecretStr = SecretStr("")  # empty: that of before


class TeamLimits(BaseModel):
    most: Amount | None
    most_ai: Amount | None


class AiRequestIn(BaseModel):
    amount: Annotated[int, Field(gt=0, le=money.MOST)]
    reason: str = Field(max_length=1000)


class ServiceOut(BaseModel):
    id: str
    text: str
    amount: int  # negative: a credit
    feedback: int | None
    state: RequestState
    answer: str
    created_at: datetime
    decided_at: datetime | None
    decided_by: str | None
    decided_for: str | None


class ServiceIn(BaseModel):
    text: str = Field(max_length=300)
    amount: Change
    feedback: Annotated[int, Field(ge=1, le=2**31 - 1)] | None = None


class ObjectionOut(BaseModel):
    text: str
    by: str
    at: datetime
    answer: str
    answered_by: str | None
    answered_at: datetime | None


class BillOut(BaseModel):
    id: str
    month: date
    name: str
    cost_center: str
    lines: list[CostLine]
    total: int
    state: BillState
    object_until: date
    can_object: bool
    can_charge: bool
    created_at: datetime
    charged_at: datetime | None
    charged_by: str | None
    objections: list[ObjectionOut]


class ObjectionIn(BaseModel):
    text: str = Field(max_length=2000)


class CorrectionIn(BaseModel):
    text: str = Field(default="", max_length=300)
    amount: Change = 0


class ObjectionAnswer(CorrectionIn):
    answer: str = Field(max_length=2000)


class PricesIn(BaseModel):
    """From the next month on"""

    person: Amount
    person_bytes: int = Field(ge=0, le=2**53)
    storage: Amount


class PricesOut(PricesIn):
    month: date  # the first one


class ModelPriceIn(BaseModel):
    """For 1 million tokens"""

    model: str = Field(min_length=1, max_length=200)
    sent: Amount
    received: Amount


class Prices(BaseModel):
    currency: str
    active: bool  # False: nothing costs anything
    now: PricesOut | None
    next: PricesOut | None
    next_month: date
    models: list[ModelPriceIn]
    unpriced: str | None  # the model of Meadas, which cannot be used without a price


class TeamCostRow(BaseModel):
    """What one team costs in this month, for administrators"""

    id: str
    name: str
    cost_center: str
    used: AiWay
    people: int
    costs: dict[str, int]  # by part
    total: int
    most: int | None


class AllCosts(BaseModel):
    currency: str
    month: date
    teams: list[TeamCostRow]
    billed: list[date]  # months with bills, the last one first
    services: list[ServiceWaiting]


class ServiceWaiting(BaseModel):
    id: str
    team_id: str
    team: str
    text: str
    amount: int
    created_at: datetime


class MonthIn(BaseModel):
    month: date


class TeamOut(BaseModel):
    id: str
    name: str
    about: str
    manages: bool
    answers: bool  # as a manager or a proxy
    proxy_for: list[str]
    used_bytes: int
    quota_bytes: int
    recordings: int
    workspaces: int
    people: list[TeamPerson]
    currency: str
    # Only for those who answer
    waiting: list[TeamWaiting] = []
    answered: list[TeamAnswered] = []
    services: list[ServiceOut] = []  # a proxy only sees those that wait
    # Only for the managers
    cost_center: str | None = None
    changes: list[TeamChangeOut] = []
    ai: TeamAi | None = None
    costs: TeamCosts | None = None  # None: nothing has a price
    most: int | None = None  # for the whole month, in millionths. None: no limit
    most_ai: int | None = None  # for the AI of one person
    bills: list[BillOut] = []


class TeamPersonIn(BaseModel):
    username: str = Field(min_length=1, max_length=255)


class TeamRoleIn(BaseModel):
    role: TeamRole


class TeamProxyIn(BaseModel):
    user_id: str = Field(max_length=32)
    first_day: date
    last_day: date | None = None


class TeamAnswer(BaseModel):
    approve: bool
    answer: str = Field(default="", max_length=1000)


class TeamTarget(BaseModel):
    team_id: str = Field(max_length=32)


class NotificationOut(BaseModel):
    id: str
    topic: str
    title: str
    text: str
    link: str
    at: datetime
    read: bool


class MailState(BaseModel):
    address: str | None  # None: this person cannot get e-mails from this server
    topics: dict[str, bool]


class NotificationsOut(BaseModel):
    unread: int
    items: list[NotificationOut]
    mail: MailState


class ReadIn(BaseModel):
    ids: list[str] | None = Field(default=None, max_length=100)  # None: all


class MailChoice(BaseModel):
    topic: Topic
    wanted: bool


class MailReport(BaseModel):
    """For the administrators"""

    sender: str | None  # None: this server sends no e-mails
    problems: int


class ServerPart(BaseModel):
    """See services/server_state.py"""

    part: str
    state: str  # good | warning | bad | off
    text: str
    at: datetime | None  # the last sign of life
    since: datetime | None  # when it stopped working


class FailedJob(BaseModel):
    id: str
    kind: str
    error: str
    at: datetime
    measurement_id: str
    filename: str


class ServerReport(BaseModel):
    parts: list[ServerPart]
    failed: list[FailedJob]  # of the last 7 days, the last ones first


class MemberIn(BaseModel):
    username: str = Field(min_length=1, max_length=255)
    can_edit: bool = False


class MemberOut(BaseModel):
    user_id: str
    name: str
    username: str
    can_edit: bool


class KeyIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    days: Days


class KeyOut(BaseModel):
    """An access key for programs, without the key itself"""

    id: str
    name: str
    ending: str
    by: str
    mine: bool
    created_at: datetime
    expires_at: datetime
    used_at: datetime | None  # None: never
    works: bool


class NewKey(KeyOut):
    key: str  # only now


class SignalOut(BaseModel):
    id: str
    name: str
    unit: str
    comment: str
    kind: str
    discrete: bool
    value_table: dict[str, str] | None
    origin: str
    formula: str | None  # computed signals only
    inputs: dict[str, str] | None


class GroupOut(BaseModel):
    id: str
    name: str
    kind: str
    source: str
    sample_count: int
    state: str
    error: str | None
    signals: list[SignalOut]


class SignalQuery(BaseModel):
    signal_ids: list[str] = Field(min_length=1, max_length=500)
    start_ns: int | None = None
    end_ns: int | None = None
    max_points: int = Field(default=2000, ge=10)


class AlignmentIn(BaseModel):
    other_id: str = Field(pattern="^[0-9a-f]{32}$")
    # Signals of this and of the other recording that show the same, although their names differ
    pairs: list[tuple[str, str]] = Field(default=[], max_length=8)


class ProbeQuery(BaseModel):
    signal_ids: list[str] = Field(min_length=1, max_length=500)
    p1_ns: int
    p2_ns: int
    method: Literal["previous", "nearest", "linear", "exact"] = "previous"


class StepQuery(BaseModel):
    signal_id: str
    t_ns: int
    forward: bool


class StatisticsQuery(BaseModel):
    signal_ids: list[str] = Field(min_length=1, max_length=500)
    start_ns: int
    end_ns: int


class AnyCondition(BaseModel):
    operator: Operator
    value: FiniteFloat = 0.0  # not used by "invalid"
    # Instead of one signal: any signal with such a name, see app/query/wildcards.py
    pattern: str | None = Field(default=None, min_length=1, max_length=200)
    # Instead of the value: a state. Its number can be another one in every signal.
    text: str | None = Field(default=None, min_length=1, max_length=200)

    @model_validator(mode="after")
    def _text_of_a_pattern(self) -> Self:
        if self.text is not None and (self.pattern is None or self.operator not in ("=", "!=")):
            raise ValueError('A text needs a pattern, and "=" or "!=".')
        return self


class EventCondition(AnyCondition):
    signal_id: str | None = None

    @model_validator(mode="after")
    def _one_of_them(self) -> Self:
        if (self.signal_id is None) == (self.pattern is None):
            raise ValueError("A condition needs either a signal or a pattern.")
        return self


class EventQuery(BaseModel):
    conditions: list[EventCondition] = Field(min_length=1, max_length=10)
    match: Literal["all", "any"] = "all"
    min_duration_ns: int = Field(default=0, ge=0)


class SignalRef(BaseModel):
    """A signal by its names, because its ID is different in every recording."""

    name: str = Field(min_length=1, max_length=512)
    group: str = Field(max_length=255)
    source: str = Field(max_length=255)


class NamedCondition(AnyCondition):
    signal: SignalRef | None = None

    @model_validator(mode="after")
    def _one_of_them(self) -> Self:
        if (self.signal is None) == (self.pattern is None):
            raise ValueError("A condition needs either a signal or a pattern.")
        return self


class NamedComputed(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    unit: str = Field(default="", max_length=64)
    formula: str = Field(max_length=2000)
    inputs: dict[str, SignalRef] = Field(max_length=100)


class NamedSearch(BaseModel):
    conditions: list[NamedCondition] = Field(min_length=1, max_length=10)
    match: Literal["all", "any"] = "all"
    min_duration_ns: int = Field(default=0, ge=0)
    # Created in recordings that do not have them, inputs first
    computed: list[NamedComputed] = Field(default=[], max_length=50)


class SearchCheck(NamedSearch):
    name: str = Field(min_length=1, max_length=120)


class CheckOut(SearchCheck):
    id: str


class BusRule(BaseModel):
    on: bool
    # Kinds of findings with which a recording fails
    kinds: list[Literal[KINDS]]
    limit: int  # missing frames in a row


class ChecksOut(BaseModel):
    bus: BusRule
    searches: list[CheckOut]
    cases: int  # solved ones with a pattern
    recordings: int
    outdated: int  # of them, never checked or not since the last change


class HitQuery(EventQuery):
    values: list[str] = Field(default=[], max_length=30)  # signals to measure in each event
    most: int = Field(default=20, ge=1, le=1000)  # events that are listed


class WantedSignal(BaseModel):
    """A signal as it is called in the recording where the search was written."""

    name: str = Field(min_length=1, max_length=512)
    group: str = Field(max_length=255)
    source: str = Field(default="", max_length=255)
    unit: str = Field(default="", max_length=64)
    # Texts it is compared with, and their numbers
    states: dict[str, FiniteFloat] = Field(default={}, max_length=20)


class MatchQuery(BaseModel):
    # None when all conditions are on patterns, which need no names
    signals: list[WantedSignal] = Field(max_length=40)


# Messages and channels that the AI gets, such as "ESP*, CAN 1, -Diag*". Empty: all of them
AiWhere = Annotated[str, Field(max_length=500)]


class AiFindQuery(BaseModel):
    where: AiWhere = ""
    text: str = Field(min_length=1, max_length=500)  # what the user is looking for


class AiSignalsQuery(BaseModel):
    where: AiWhere = ""
    signals: list[WantedSignal] = Field(min_length=1, max_length=40)


class SignalLinkIn(BaseModel):
    # The recording with the other signal. Its workspace remembers it for everybody.
    measurement_id: str | None = None
    unit: str = Field(default="", max_length=64)  # of the first one
    by: Literal["name", "memory", "ai"] | None = None  # who has suggested it
    name: str = Field(min_length=1, max_length=512)
    group: str = Field(max_length=255)
    source: str = Field(default="", max_length=255)
    other_name: str = Field(min_length=1, max_length=512)
    other_group: str = Field(max_length=255)
    other_source: str = Field(default="", max_length=255)
    states: dict[str, str] = Field(default={}, max_length=200)


class SignalLinkOut(BaseModel):
    id: str
    name: str
    group: str
    source: str
    other_name: str
    other_group: str
    other_source: str
    states: dict[str, str]


class SavedSearchOut(BaseModel):
    id: str
    name: str
    updated_at: datetime


class SavedSearchFull(SavedSearchOut):
    content: dict


class ComputedSignal(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    unit: str = Field(default="", max_length=64)
    formula: str = Field(max_length=2000)
    inputs: dict[str, str] = Field(max_length=100)  # name in the formula -> signal ID


class ExportRequest(BaseModel):
    signal_ids: list[str] = Field(min_length=1, max_length=500)
    start_ns: int
    end_ns: int
    format: Literal["csv", "mf4"]
    # CSV only. None: one row for every recorded time.
    raster_ns: int | None = Field(default=None, ge=1000)


class FramesExport(BaseModel):
    format: Literal["csv", "blf", "asc"]
    # First and last row of each part, as the trace shows them with its filter and order. None: all
    rows: list[tuple[NonNegativeInt, NonNegativeInt]] | None = Field(
        default=None, min_length=1, max_length=10_000
    )
    start_ns: int | None = None
    end_ns: int | None = None
    # From the start of the recording to local time, which is what bus logs hold. 0 for them
    zone_minutes: int = Field(0, ge=-900, le=900)


class XyQuery(BaseModel):
    x_id: str
    y_id: str
    start_ns: int
    end_ns: int


class HistogramQuery(BaseModel):
    start_ns: int
    end_ns: int
    bars: int = Field(default=40, ge=2, le=200)  # about as many, because their limits are round


class SpectrumQuery(BaseModel):
    start_ns: int
    end_ns: int
    smooth: bool = False
    # Only these frequencies, so that they are sent in more detail.
    low_hz: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    high_hz: float | None = Field(default=None, ge=0, allow_inf_nan=False)


class TableRows(BaseModel):
    """Every row is a sample of this signal, or only those in which its value changes."""

    rows_of: str
    changes: bool = False


class TableQuery(TableRows):
    signal_ids: list[str] = Field(min_length=1, max_length=100)
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=200, ge=1, le=500)


class TableSeek(TableRows):
    t_ns: int


VehicleRole = Literal[
    "speed", "wheel_speed_fl", "wheel_speed_fr", "wheel_speed_rl", "wheel_speed_rr",
    "yaw_rate", "acceleration_x", "acceleration_y", "steering", "brake", "gear",
    "latitude", "longitude",
    "turn_signal", "turn_left", "turn_right", "hazard",
    "low_beam", "high_beam", "fog_front", "fog_rear", "brake_light",
    # Of the dashboard, as in processing/vocabulary.py
    "engine_speed", "power", "coolant_temperature", "battery_temperature", "outside_temperature",
    "fuel_level", "battery_level", "range", "odometer",
    "brake_pressure", "pedal_pressure", "steering_speed",
    "check_engine", "oil_pressure", "coolant_hot", "charging", "brake_system", "parking_brake",
    "abs", "esc", "airbag", "seat_belt", "tyre_pressure", "fuel_low", "door_open", "ready",
    "power_limited", "ev_system",
    "door_fl", "door_fr", "door_rl", "door_rr", "trunk", "hood",
]  # fmt: skip
# object.3.distance_x is of the third object. Without a number, one message is sent for each
# object, and object.id says which one it is. With several sensors, the name of the sensor is in
# front of it: front_radar/object.3.distance_x.
SensorName = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,31}$")]
Around = Annotated[str, Field(pattern=AROUND)]


class Adjust(BaseModel):
    """What the DBC file does not say, or says differently. factor * value + offset"""

    factor: float = Field(default=1, allow_inf_nan=False)
    offset: float = Field(default=0, allow_inf_nan=False)
    unit: str = Field(default="", max_length=32)  # after that. Empty: as in the DBC file
    values: dict[str, str] = Field(default={}, max_length=200)  # texts of numbers

    @field_validator("values")
    @classmethod
    def _numbers(cls, values: dict[str, str]) -> dict[str, str]:
        for number, text in values.items():
            if not math.isfinite(float(number)):
                raise ValueError("This is not a number.")
            if len(text) > 255:
                raise ValueError("A text is too long.")
        return values


class SensorOptions(BaseModel):
    """Where a sensor is, and how it measures. Its x axis is the direction in which it looks."""

    x: float = Field(default=3.65, ge=-20, le=20)  # m ahead of the rear axle
    y: float = Field(default=0, ge=-5, le=5)  # m to the left
    z: float = Field(default=0.2, ge=-1, le=5)  # m above the rear axle, for heights of objects
    yaw: float = Field(default=0, ge=-180, le=180)  # degrees to the left
    objects_right: bool = False  # positive to the right
    objects_ground: bool = False  # speeds over ground, not relative to the car
    objects_center: bool = False  # distances to the middle, not to the closest side
    lanes_right: bool = False


class VehicleOptions(BaseModel):
    wheelbase: float = Field(default=2.7, ge=0.5, le=15)  # m
    ratio: float = Field(default=15, ge=0.5, le=50)  # of the steering wheel to the road wheels
    yaw_right: bool = False  # positive to the right
    steering_right: bool = False
    acceleration_right: bool = False  # the one to the side
    path: Literal["auto", "all", "gps", "yaw_rate", "wheels", "lateral", "steering"] = "auto"
    track: float = Field(default=1.55, ge=0.5, le=3)  # m between the left and the right wheel
    wheel_radius: float = Field(default=0.32, ge=0.1, le=1)  # m, for wheels in rpm
    speed_signal: bool = False  # the speed of the car from its own signal, not from the wheels
    objects_right: bool = False
    objects_ground: bool = False  # speeds over ground, not relative to the car
    objects_center: bool = False  # distances to the middle, not to the closest side
    objects_from: float = Field(default=3.65, ge=-10, le=20)  # m ahead of the rear axle
    objects_from_z: float = Field(default=0.2, ge=-1, le=5)  # m above the rear axle
    lanes_right: bool = False
    lanes_from: float = Field(default=3.65, ge=-10, le=20)
    # Those above are for the signals without the name of a sensor.
    sensors: dict[SensorName, SensorOptions] = Field(default={}, max_length=20)


class VehicleQuery(BaseModel):
    signals: dict[VehicleRole, str] = Field(min_length=1)  # signal IDs
    adjust: dict[VehicleRole, Adjust] = {}
    options: VehicleOptions = VehicleOptions()
    start_ns: int
    end_ns: int
    max_points: int = Field(default=4000, ge=2, le=10_000)


MOST_AROUND_CAR = 20_000  # signals. A sensor can have 40 objects with 30 each


class AroundQuery(BaseModel):
    signals: dict[Around, str] = Field(min_length=1, max_length=MOST_AROUND_CAR)
    adjust: dict[Around, Adjust] = {}
    options: VehicleOptions = VehicleOptions()
    start_ns: int = Field(ge=0, le=2**62)
    end_ns: int = Field(ge=0, le=2**62)


class MeaningsQuery(BaseModel):
    """What the numbers of the signals of one input mean. Those of all objects are asked at once."""

    input: VehicleRole | Around
    ids: list[str] = Field(min_length=1, max_length=1000)
    values: dict[str, str] = Field(default={}, max_length=200)  # as the user has written them
    unit: str = Field(default="", max_length=32)  # this too
    signals: dict[VehicleRole, str] = {}  # of the own car, to find the reverse gear
    adjust: dict[VehicleRole, Adjust] = {}

    _numbers = field_validator("values")(Adjust._numbers.__func__)


class SignalName(BaseModel):
    name: str = Field(min_length=1, max_length=512)
    group: str = Field(max_length=255)
    source: str = Field(default="", max_length=255)


class MappedSignal(SignalName):
    adjust: Adjust | None = None


class OfferedSignal(SignalName):
    by: Literal["name", "memory", "ai"]


class VehicleSetupIn(BaseModel):
    # The recording where it was chosen. Its workspace remembers it for everybody.
    measurement_id: str | None = None
    # What was suggested there. What the user has replaced or removed was wrong.
    offered: dict[VehicleRole | Around, OfferedSignal] = Field(
        default={}, max_length=MOST_AROUND_CAR
    )
    signals: dict[VehicleRole | Around, MappedSignal] = Field(
        min_length=1, max_length=MOST_AROUND_CAR
    )
    options: VehicleOptions = VehicleOptions()


class VehicleSetupOut(BaseModel):
    known: bool  # chosen by the user in an earlier recording, not only suggested
    signals: dict[VehicleRole | Around, str]
    adjust: dict[VehicleRole | Around, Adjust] = {}
    options: VehicleOptions
    # Those that are known in the workspace, and how many people have confirmed them
    learned: dict[VehicleRole | Around, int] = {}


class LearnedDetails(BaseModel):
    """What the numbers of an input mean, or the texts of the other signal."""

    adjust: Adjust | None = None
    options: dict[str, FiniteFloat | bool] = Field(default={}, max_length=10)
    states: dict[str, str] = Field(default={}, max_length=200)

    @field_validator("options")
    @classmethod
    def _allowed(cls, options: dict) -> dict:
        found = VehicleOptions.model_validate(options).model_dump(exclude_unset=True)
        if any(not isinstance(x, (bool, float, int)) for x in found.values()):
            raise ValueError("This is not a setting of a signal.")
        if len(found) != len(options):
            raise ValueError("This setting does not exist.")
        return found


class LearnedIn(BaseModel):
    kind: Literal["input", "same"]
    meaning: str = Field(min_length=1, max_length=512)
    meaning_group: str = Field(default="", max_length=255)
    meaning_unit: str = Field(default="", max_length=64)
    name: str = Field(min_length=1, max_length=512)
    group: str = Field(default="", max_length=255)
    source: str = Field(default="", max_length=255)
    unit: str = Field(default="", max_length=64)
    right: bool = True
    details: LearnedDetails = LearnedDetails()

    @model_validator(mode="after")
    def _input(self) -> Self:
        """object.{n}.distance_x, but not with the name of a sensor"""
        if self.kind == "input" and self.meaning not in get_args(VehicleRole):
            counted = "{n}" in self.meaning
            if "/" in self.meaning or not re.fullmatch(AROUND, self.meaning.replace("{n}", "1")):
                raise ValueError(f"{self.meaning} is not an input of the vehicle view.")
            if counted != ("{n}" in self.name + self.group):
                raise ValueError(f"{self.meaning}: write {{n}} on both sides, or on none.")
        return self


class LearnedImport(BaseModel):
    signals: list[LearnedIn] = Field(min_length=1, max_length=5000)


class LearnedOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    key: str
    kind: Literal["input", "same"]
    meaning: str
    meaning_group: str
    meaning_unit: str
    name: str
    group: str
    source: str
    unit: str
    details: dict
    right: int  # people who say so
    wrong: int
    mine: bool  # the user is one of them
    updated_at: datetime


class AiVehicleQuery(BaseModel):
    where: AiWhere = ""
    part: Literal["car", "around"]
    # Those that are chosen already. They stay, and the AI is only asked for the others.
    signals: dict[VehicleRole | Around, str] = Field(default={}, max_length=MOST_AROUND_CAR)


Paragraphs = Annotated[str, Field(max_length=10_000)]


KnowledgeTags = Annotated[list[Annotated[str, Field(max_length=100)]], Field(max_length=50)]
KnowledgeIds = Annotated[list[Annotated[str, Field(max_length=32)]], Field(max_length=5000)]


DomainName = Annotated[str, Field(max_length=40)]
SkillArea = Literal["recording", "code"]
# Of the entry in the knowledge, or the name of one that comes with Meadas
SkillId = Annotated[str, Field(max_length=100)]


# As many as agent/skill_draft.py reads
WrongIds = Annotated[list[Annotated[str, Field(max_length=32)]], Field(max_length=5)]


class KnowledgeIn(BaseModel):
    """A case, a rule, a term or a skill. The fields of a document come from its file."""

    kind: Literal[KnowledgeKind.CASE, KnowledgeKind.RULE, KnowledgeKind.TERM, KnowledgeKind.SKILL]
    title: str = Field(max_length=200)
    sharing: Literal["local", "review", "auto"] | None = None
    symptom: Paragraphs = ""  # of a case
    cause: Paragraphs = ""
    proof: Paragraphs = ""  # how the cause was proved
    not_it: Paragraphs = ""  # causes that were ruled out, and why
    fix: Paragraphs = ""
    lesson: Paragraphs = ""  # what to do or to look at the next time
    text: Paragraphs = ""  # of a rule or a term
    when: Paragraphs = ""  # of a skill, see knowledge/skills.py. The AI chooses it by this
    needs: Paragraphs = ""
    steps: Paragraphs = ""
    decide: Paragraphs = ""
    avoid: Paragraphs = ""
    area: SkillArea = "recording"
    draft: bool = False  # the assistant only uses it when a person chooses it
    replaces: SkillId | None = None  # the skill of Meadas that it was made from
    answers: WrongIds = []  # the wrong answers that the AI has made it from
    pattern: NamedSearch | None = None  # of a case, to find it in new recordings
    measurement_id: str | None = None  # where the case was found
    analysis_id: str | None = None  # the question to the assistant that it answers
    # Which cause of its answer it was. None: another one
    cause_number: int | None = Field(default=None, ge=0)
    # Of a case: the steps of this answer that prove it, such as E4. When a case is changed: those
    # that stay. None: those that the cause names, or all that the case has
    evidence: list[Annotated[str, Field(max_length=8)]] | None = Field(default=None, max_length=50)
    tags: KnowledgeTags = []
    domain: DomainName | None = None  # None: as it is, and if it has none yet, the AI says it
    outdated: bool = False
    start_here: bool = False


class ConfirmIn(BaseModel):
    """One click says what it was, or a few words"""

    cause_number: int | None = Field(default=None, ge=0)  # None: something else
    said: str = Field(default="", max_length=2000)


class LaterIn(BaseModel):
    never: bool = False  # there is nothing to confirm


class LessonIn(BaseModel):
    """What a person says to a rule or term that the assistant has proposed"""

    keep: bool | None  # None: takes a no back


class LessonOut(BaseModel):
    answer: Literal["kept", "no"] | None
    entry: str | None  # that was written


class AskBackCause(BaseModel):
    number: int
    title: str


class AskBack(BaseModel):
    """An answer whose real cause nobody has said, see agent/collecting.py"""

    id: str
    workspace_id: str
    measurement_id: str | None  # None: the recording was deleted
    filename: str
    question: str
    created_at: datetime
    causes: list[AskBackCause]  # without those that were ruled out
    said: str  # what the person has written about it in the conversation


class EvidenceStep(BaseModel):
    id: str  # that it had in the conversation, such as E4
    title: str
    detail: str
    text: str
    signals: list[str]  # by their names


class EvidenceSignal(BaseModel):
    name: str
    unit: str | None
    group: str
    source: str
    origin: str | None


class EvidencePlace(BaseModel):
    path: str
    line: int
    function: str


class EvidenceCode(BaseModel):
    project: str
    version: str


class EvidenceOut(BaseModel):
    """What has proved a case, see services/evidence.py"""

    steps: list[EvidenceStep]
    signals: list[EvidenceSignal]
    places: list[EvidencePlace]  # in the source code, without its lines
    code: list[EvidenceCode]


class PatternChoice(BaseModel):
    why: str  # where it is from
    pattern: dict
    proved: bool  # it is evidence of the cause


class Steps(EvidenceOut):
    """Of a conversation, to choose from for a case"""

    patterns: list[PatternChoice]


class DraftIn(BaseModel):
    """For the AI, that reads the conversation of an answer and proposes what to write"""

    cause_number: int | None = Field(default=None, ge=0)  # that was right. None: another one
    case: bool = True  # else only rules and terms
    # What the person has already written. It counts more than the conversation
    title: str = Field(default="", max_length=200)
    symptom: Paragraphs = ""
    cause: Paragraphs = ""
    proof: Paragraphs = ""
    not_it: Paragraphs = ""
    fix: Paragraphs = ""
    lesson: Paragraphs = ""


class DraftCase(BaseModel):
    title: str
    symptom: str
    cause: str
    proof: str
    not_it: str
    fix: str
    lesson: str
    domain: str | None  # None: it is not clear
    evidence: list[str]  # steps, such as E4


class DraftEntry(BaseModel):
    kind: Literal[KnowledgeKind.RULE, KnowledgeKind.TERM]
    title: str
    text: str
    domain: str | None
    evidence: list[str]


class DraftOut(BaseModel):
    """Nothing of it is saved."""

    case: DraftCase | None
    more: list[DraftEntry]  # what is also useful for other recordings


class KnowledgeAbout(BaseModel):
    """Of a document"""

    title: str = Field(max_length=200)
    tags: KnowledgeTags = []
    domain: DomainName | None = None  # None: as it is
    outdated: bool = False
    start_here: bool = False


class KnowledgeMarks(BaseModel):
    """What changes for these entries. The rest stays."""

    ids: KnowledgeIds
    add: KnowledgeTags = []
    remove: KnowledgeTags = []
    domain: DomainName | None = None
    outdated: bool | None = None
    read: bool = False  # a person has read the texts of these cases, and they are right
    draft: bool | None = None  # of skills


class KnowledgeChosen(BaseModel):
    ids: KnowledgeIds


class KnowledgeFiles(BaseModel):
    checksums: list[Annotated[str, Field(max_length=64)]] = Field(max_length=500)


class KnowledgeNew(BaseModel):
    """A rule or a term that somebody wants to save"""

    title: str = Field(max_length=200)
    text: Paragraphs
    without: str | None = None  # the entry that is changed


class KnowledgeSet(BaseModel):
    """Tags that are used together"""

    tags: list[str]
    count: int  # of the entries that the assistant can use


class DomainOut(BaseModel):
    """A part of the vehicle, see knowledge/domains.py"""

    name: str
    count: int  # entries


class DomainIn(BaseModel):
    name: str = Field(max_length=100)
    was: DomainName | None = None  # how it was called until now. None: it is new


class DomainsIn(BaseModel):
    domains: list[DomainIn] = Field(max_length=50)  # without “General”, which is always there


class StatusValue(BaseModel):
    value: str
    count: int
    meaning: Literal["used", "draft", "rejected"]
    known: bool  # else it is only used because nobody has said anything


class StatusColumn(BaseModel):
    name: str
    values: list[StatusValue]  # the most frequent one first
    empty: int  # requirements without a value


class StatusOut(BaseModel):
    """What can be the status of the requirements in a file"""

    proposed: str | None
    columns: list[StatusColumn]


class StatusIn(BaseModel):
    column: str | None = Field(max_length=1000)  # None: no column is the status
    values: dict[Annotated[str, Field(max_length=100)], Literal["used", "draft", "rejected"]] = (
        Field(default={}, max_length=1000)
    )


class StatusSaved(BaseModel):
    others: int  # files with the same columns, for which it counts too


class KnowledgeSummary(BaseModel):
    waiting: int  # documents that are not read yet
    sets: list[KnowledgeSet]
    domains: list[DomainOut]  # “General” is the last one
    unsorted: int  # entries without a domain
    sort_at_once: int  # so many of them can be sent to the AI in one question


class KnowledgeOut(BaseModel):
    id: str
    kind: KnowledgeKind
    title: str
    filename: str | None
    pages: int | None
    size: int  # letters
    details: dict
    pattern: dict | None
    tags: list[str]
    domain: str | None  # None: nobody has sorted it yet
    outdated: bool
    start_here: bool  # new colleagues read it first
    unread: bool  # a case that was made with one click. Nobody has read its texts yet
    state: KnowledgeState
    error: str | None
    by: str
    updated_at: datetime


class KnowledgeAdded(KnowledgeOut):
    new: bool  # False: the document was there already


class EntryName(BaseModel):
    id: str
    title: str


class TicketLink(BaseModel):
    url: str
    key: str  # of the ticket that has it
    code: bool  # a pull request or a commit


class TicketQuote(BaseModel):
    what: Literal["cause", "fix"]
    key: str  # of the ticket, or the name of the change whose commits say it
    text: str  # exactly as it is there


class TicketChange(BaseModel):
    """A change of the source code that was read for a case, or not"""

    url: str
    name: str  # such as front-radar #212
    files: int
    why_not: str


class TicketCase(BaseModel):
    """Tickets about one problem, and the case that the AI proposes for them"""

    id: str
    state: Literal["nothing", "proposed", "kept", "declined"]
    count: int
    keys: list[str]
    read: list[str]  # those that the AI has read
    title: str
    case: dict[str, str]
    domain: str | None
    says: list[TicketQuote]
    unknown: list[str]  # names in the case that no ticket has
    changes: list[TicketChange]
    why_not: str  # there is no case
    links: list[TicketLink]
    alike: list[EntryName]  # cases that are there already
    case_id: str | None  # that was written


class TicketCases(BaseModel):
    tickets: int
    left_out: dict[str, int]  # by the reason, see knowledge/ticket_groups.py
    code: bool  # changes of the source code can be read too
    problems: int
    waiting: int  # that the AI has not read yet
    nothing: int
    groups: list[TicketCase]


class FixPart(BaseModel):
    """A part of the code of a fix"""

    name: str  # of the change: front-radar #212
    path: str  # empty: the messages of its commits
    text: str


class TicketDecision(BaseModel):
    keep: bool | None  # None: nobody has decided it


class TicketDecided(BaseModel):
    case_id: str | None


class PassageOut(BaseModel):
    number: int
    page: int | None
    heading: str
    text: str
    state: str | None  # of a requirement: rejected, draft or None


class Sighting(BaseModel):
    """A recording that has the pattern of a case"""

    filename: str
    measurement_id: str | None  # None: it was deleted
    total: int
    seen_at: datetime


class KnowledgeText(KnowledgeOut):
    parts: list[PassageOut]
    recording_there: bool  # the one in which a case was found
    kept_analysis: str | None  # the answer of the assistant in the archive that a case is about
    sightings: list[Sighting]  # the newest ones
    seen_in: int  # all of them
    evidence: EvidenceOut | None  # of a case
    answer: str | None  # of the assistant, for which a case was written, if it is still there
    cause: int | None  # of this answer


class KnowledgeHit(PassageOut):
    entry: KnowledgeOut


class SkillTexts(BaseModel):
    when: str
    needs: str
    steps: str
    decide: str
    avoid: str


class SkillOut(BaseModel):
    """A method that the assistant can follow, see knowledge/skills.py"""

    id: SkillId
    title: str
    builtin: bool  # it comes with Meadas. False: it is an entry of the knowledge
    area: SkillArea
    state: SkillState
    replaces: str | None
    tags: list[str]
    domain: str | None
    texts: SkillTexts
    by: str | None  # None: it comes with Meadas
    updated_at: datetime | None
    answers: int  # that have used it
    solved: int  # of them, about which people have said what it was
    named: int  # of these, in which the assistant had named the cause


class SkillAction(BaseModel):
    """What the assistant can do, with the name that a skill uses"""

    title: str
    code: bool  # only with source code


class SkillsOut(BaseModel):
    skills: list[SkillOut]
    actions: list[SkillAction]
    most: int  # own ones of a workspace
    most_letters: int  # of one
    most_when: int  # letters that say when to use it


class SkillSwitch(BaseModel):
    on: bool


class SkillLink(BaseModel):
    id: SkillId
    title: str


class WrongAnswer(BaseModel):
    """The assistant did not name the cause, or wrong ones too, and people know it now"""

    id: str
    filename: str
    question: str
    by: str
    created_at: datetime
    said: list[str]  # causes that were wrong
    named: bool  # the real one was among the others
    case: SkillLink  # what it really was
    skills: list[SkillLink]  # that were made from it


class SkillDraftIn(BaseModel):
    answers: Annotated[WrongIds, Field(min_length=1)]


class Improved(SkillLink):
    builtin: bool


class SkillDraft(SkillTexts):
    """What the AI proposes. Nothing of it is saved."""

    title: str
    area: SkillArea
    tags: list[str]
    missed: str  # what went wrong, for the person who reads it
    improves: Improved | None  # one that is there already
    answers: list[str]


class SkillFile(BaseModel):
    """To keep it somewhere else, or for another workspace"""

    name: str
    text: str


class KnownProblem(BaseModel):
    """A solved case whose pattern is in a recording"""

    entry: KnowledgeOut
    total: int
    total_ns: int
    first_ns: int


class FitReason(BaseModel):
    """See services/fit.py"""

    about: str
    says: Literal["same", "partly", "other", "unknown"]
    text: str


class KnownProblems(BaseModel):
    checking: bool  # the recording is still searched
    found: list[KnownProblem]


class CodeIn(BaseModel):
    project: str = Field(max_length=100)
    version: str = Field(max_length=100)


class CodeHosts(BaseModel):
    hosts: list[str]  # whose repositories can be read. Empty: none


class CodeToken(BaseModel):
    """For a submodule that the token of the repository cannot read. Used once, never kept"""

    address: str = Field(max_length=2000)
    token: SecretStr = Field(max_length=4000)


class CodeRepositoryIn(BaseModel):
    address: str = Field(max_length=2000)  # also the link of a folder
    ref: str = Field(default="", max_length=300)  # branch, tag or commit. Empty: the usual one
    token: SecretStr = Field(default=SecretStr(""), max_length=4000)  # used once, never kept
    tokens: list[CodeToken] = Field(default=[], max_length=100)  # for submodules


class CodeFolder(BaseModel):
    path: str  # "" is the repository itself
    files: list[str]  # names of the source files directly in it


class CodeModule(BaseModel):
    """A folder that is a repository of its own (submodule)"""

    path: str
    commit: str  # that the repository uses
    address: str  # empty if it is not known
    why: str  # it cannot be read, or empty
    needs_token: bool  # another token can perhaps read it


class CodeRepository(BaseModel):
    """The source files of a repository, to choose from"""

    address: str
    ref: str
    commit: str
    project: str
    version: str
    folder: str
    folders: list[CodeFolder]
    skipped: dict[str, int]  # why files are not listed, and how many
    modules: list[CodeModule]


class CodeRepositoryLoad(BaseModel):
    address: str = Field(max_length=2000)
    commit: str = Field(pattern=r"^([0-9a-f]{40}|[0-9a-f]{64})$")
    files: list[Annotated[str, Field(max_length=4096)]] = Field(max_length=50_000)
    top: str = Field(default="", max_length=4096)  # the folder that the paths begin at
    token: SecretStr = Field(default=SecretStr(""), max_length=4000)
    tokens: list[CodeToken] = Field(default=[], max_length=100)


class CodeWorkspace(BaseModel):
    id: str
    name: str


class CodeOut(CodeIn):
    """One version of the source code of a control unit"""

    id: str
    home: CodeWorkspace  # where it was imported. Others can use it when the project is shared
    can_edit: bool
    shared_with: list[CodeWorkspace]  # the whole project. Empty for who cannot edit it
    files: int
    lines: int
    functions: int
    size_bytes: int
    skipped: dict[str, int]  # why files were left out, and how many
    by: str
    created_at: datetime


class CodePlaceLine(BaseModel):
    line: int
    text: str


class CodePlace(BaseModel):
    path: str
    line: int
    function: str
    writes: bool  # something that was looked for gets a value here
    lines: list[CodePlaceLine]


class CodeFound(BaseModel):
    places: list[CodePlace]
    more: int
    similar: dict[str, list[str]]  # names that were searched instead of a wanted one


class CodeFunction(BaseModel):
    name: str
    line: int
    end: int


class CodeFile(BaseModel):
    path: str
    text: str
    functions: list[CodeFunction]


class CodeUse(BaseModel):
    path: str
    line: int
    text: str
    function: str
    writes: bool
    kind: Literal["", "function", "constant", "variable", "type"]  # only of a definition


class CodeLinkIn(BaseModel):
    """A variable is this signal, in one file or everywhere"""

    name: str = Field(max_length=200)
    path: str = Field(default="", max_length=500)
    signal_name: str = Field(max_length=512)
    group: str = Field(max_length=255)


class CodeLinkOut(CodeLinkIn):
    id: str | None  # of what people have said, to delete it
    function: str  # the only one where it is meant, or everywhere
    signal: str | None  # its ID in the recording, if it is there
    how: Literal["people", "code", "name"]
    place: str  # in the code, that says it
    by: str


class CodeChange(BaseModel):
    """What is different to another version. Without `path` it is gone, without `old_path` new."""

    kind: Literal["changed", "added", "removed"]
    what: Literal["function", "constant", "file"]
    name: str
    path: str
    line: int
    old_path: str
    old_line: int
    value: str  # of a constant
    old_value: str
    added: int  # lines
    removed: int
    names: list[str]  # in the lines that are different


class CodeChanges(BaseModel):
    changes: list[CodeChange]
    more: int  # that are not listed


class CodeDifferenceLine(BaseModel):
    """Of both versions, or only of the old (-) or the new one (+)"""

    mark: Literal[" ", "-", "+"]
    old: int | None
    new: int | None
    text: str


class CodeName(BaseModel):
    """What a name in the code is"""

    definitions: list[CodeUse]
    uses: list[CodeUse]
    more: bool  # there are more uses
    within: str  # the function or the file where it has this meaning, or nothing: everywhere


class BesideIn(BaseModel):
    """Another file in the same window"""

    id: str = Field(pattern="^[0-9a-f]{32}$")
    letter: Literal["B", "C", "D"]
    offset_ns: int = Field(ge=-(2**62), le=2**62)  # when it begins in the open recording


class BesideOut(BaseModel):
    letter: str
    filename: str | None  # None: deleted, or this user cannot open it any more


class AnalysisIn(BaseModel):
    # Goes on with the conversation of this question, with its `where`, `tags` and source code
    after: str | None = Field(default=None, max_length=32)
    beside: list[BesideIn] = Field(default=[], max_length=3)
    where: AiWhere = ""
    code: str | None = Field(default=None, max_length=32)  # source code that the AI may read
    more_code: list[Annotated[str, Field(max_length=32)]] = Field(default=[], max_length=10)
    tags: KnowledgeTags = []  # only entries of the knowledge with all of them, or with none
    skill: SkillId | None = None  # that the assistant has to use. None: it chooses itself
    # Whether the AI can ask back: only when it is needed, until all is clear, or never
    asking: AskingMode = AskingMode.NEEDED
    tickets: TicketKeys = []
    question: str = Field(max_length=2000)
    # What the user looks at: the signals in the graph, and the time if only a part is shown
    signals: list[str] = Field(default=[], max_length=500)
    start_ns: int | None = Field(default=None, ge=0, le=2**62)
    end_ns: int | None = Field(default=None, ge=0, le=2**62)


class AnalysisRow(BaseModel):
    id: str
    question: str
    thread: str = ""  # of its conversation: the ID of the first question
    begins: str = ""  # the first question, if it is not this one
    tickets: list[TicketRow] = []  # of Jira, that the question is about
    state: AnalysisState
    background: bool = False  # the server works on it. False: the browser of who asked has to
    paused: bool = False  # it is running, but no browser asks for the next step
    by: str
    mine: bool
    created_at: datetime
    outcome: Outcome | None  # what people have said about its causes. None: no answer yet


class AskedBack(BaseModel):
    question: str
    why: str
    choices: list[str]
    answer: str | None


class AnswersIn(BaseModel):
    """What the user says to the questions of the assistant"""

    step: str = Field(max_length=10)  # that has asked
    # One for each question, null: they do not know. Without the list, it goes on without an answer
    answers: list[Annotated[str, Field(max_length=1000)] | None] | None = Field(
        default=None, max_length=3
    )


class AnalysisStep(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str  # E1, as the evidence of the causes calls it
    action: str  # the tool, see agent/tools
    title: str
    why: str
    detail: str = ""
    state: Literal["waiting", "done"]
    text: str  # what the AI has got
    signals: list[str]
    ranges: list[dict]
    search: dict | None = None  # of an event search, to use it as the pattern of a case
    sources: list[dict]
    recordings: list[dict]
    places: list[dict] = []  # lines of the source code
    logic: list[dict] = []  # conditions of the source code, calculated on the recording
    setters: dict | None = None  # which places of it can have set something at a moment
    rule: dict | None = None  # when the whole recording did something else than the code says
    requirement: dict | None = None  # of the knowledge, and whether the recording meets it
    compared: dict | None = None  # the other version of the source code
    ticket: TicketRow | None = None  # that this step has read
    cause: dict | None = None  # that was tested, and how it goes together with its effect
    given: bool = False  # that the server has done by itself, before the first step of the AI
    # That the AI has asked the user, each with its `answer`. Empty: they do not know
    questions: list[AskedBack] = []
    until: datetime | None = None  # after this time, it goes on without an answer
    skipped: bool = False  # nobody has answered
    earlier: bool = False  # from an earlier question of the conversation


class RuledOut(BaseModel):
    by: str
    note: str
    at: datetime


class CaseLink(BaseModel):
    id: str
    title: str


class SettledIn(BaseModel):
    settled: bool  # there is nothing to confirm


class RuleOutIn(BaseModel):
    ruled_out: bool
    note: str = Field(default="", max_length=500)


class OpenQuestion(BaseModel):
    """What the knowledge could not answer"""

    id: str  # of the analysis
    measurement_id: str
    filename: str
    question: str
    by: str
    created_at: datetime
    why: Gap
    searched: list[str]  # the words that the assistant looked for in the knowledge
    ruled_out: list[str]  # causes, each with why it was wrong
    tags: list[str]  # of the knowledge that was used, empty: all


class AnalysisCodeRow(BaseModel):
    id: str
    project: str
    version: str
    folder: str = ""  # that its paths begin with, if there are several


class AnalysisCode(AnalysisCodeRow):
    others: list[AnalysisCodeRow] = []
    hidden: str  # why this user cannot see it, or nothing


class AnalysisOut(AnalysisRow):
    beside: list[BesideOut] = []  # files that were in the window with this one, and could be read
    tags: list[str]  # of the knowledge that was used, empty: all
    where: str  # the messages and channels that the AI was allowed to see, empty: all
    code: AnalysisCode | None  # the source code that the AI could read
    error: str | None
    steps: list[AnalysisStep]
    most_steps: int
    corrects: bool = False  # the server has found something wrong in a first answer
    result: dict | None  # see agent/report.py
    ruled_out: dict[int, RuledOut]  # by the number of the cause
    case: CaseLink | None  # that was written for it, if the user can read it
    cause: int | None  # the one that it was


class KeptRecording(BaseModel):
    """Of a recording that was deleted"""

    id: str
    filename: str
    format: str
    start_time_ns: str | None
    duration_ns: int | None


class KeptSignal(BaseModel):
    id: str  # in the steps and proposals of the answer
    short: str  # S1, as the AI calls it
    name: str
    unit: str
    group: str
    source: str
    value_table: dict | None


class KeptRow(BaseModel):
    """An answer of the assistant whose recording was deleted"""

    id: str
    question: str
    begins: str = ""
    filename: str
    by: str
    mine: bool
    created_at: datetime
    outcome: Outcome
    outdated: bool
    tags: list[str]
    summary: str


class KeptList(BaseModel):
    rows: list[KeptRow]  # the first ones
    total: int
    counts: dict[Outcome, int]  # of all in the archive, whatever is searched
    days: int  # how long they stay. 0: no limit


class KeptAgain(BaseModel):
    """The same file, which somebody has uploaded again"""

    id: str
    filename: str


class KeptAnalysisOut(AnalysisOut):
    recording: KeptRecording
    start_ns: int | None  # what the user looked at
    end_ns: int | None
    signals: list[KeptSignal]
    outdated: bool
    kept_at: datetime
    again: KeptAgain | None


class KeptChange(BaseModel):
    outdated: bool | None = None
    settled: bool | None = None


class FrequentCase(BaseModel):
    entry: KnowledgeOut
    recordings: int
    last_at: datetime


class WaitingAnswer(BaseModel):
    """An answer whose causes nobody has confirmed or ruled out"""

    id: str
    measurement_id: str
    filename: str
    question: str
    by: str
    created_at: datetime
    expires_at: datetime | None


class OpenLesson(BaseModel):
    """A rule or term that the assistant has proposed, and nobody has decided on"""

    analysis_id: str
    number: int
    kind: KnowledgeKind
    title: str
    text: str
    domain: str | None
    question: str


class Overview(BaseModel):
    """The knowledge of a workspace at a glance, see services/overview.py"""

    counts: dict[KnowledgeKind, int]
    most: int  # entries that a workspace can have
    letters: int  # of all entries together
    most_letters: int
    proved: int  # cases that have the steps which prove them
    answers: int  # of the assistant, whose recording is still there
    start: list[KnowledgeOut]
    back: list[KnowledgeOut]  # the problem came back after the fix of these cases
    frequent: list[FrequentCase]
    lessons: list[KnowledgeOut]
    learned: list[OpenLesson]  # the first ones
    learned_total: int
    unread: list[KnowledgeOut]  # cases whose texts nobody has read, the first ones
    unread_total: int
    waiting: list[WaitingAnswer]  # the first ones
    waiting_total: int
    archived: int
    archived_open: int
    solved: int  # answers that people have checked: a cause was right, or all were wrong
    named: int  # of these, the assistant has named the cause


class StandardQuestionIn(BaseModel):
    measurement_id: str
    question: str = Field(max_length=2000)
    expected: str = Field(max_length=4000)  # the confirmed answer
    tags: KnowledgeTags = []


class StandardQuestionOut(StandardQuestionIn):
    id: str
    filename: str
    by: str


class StandardTestIn(BaseModel):
    where: AiWhere = ""
    note: str = Field(default="", max_length=200)


class StandardTestRow(BaseModel):
    id: str
    by: str
    mine: bool
    note: str
    model: str
    entries: int  # of the knowledge at that time
    created_at: datetime
    questions: int
    verdicts: dict[Verdict, int]  # what is missing up to `questions` has no answer yet


class StandardAnswer(BaseModel):
    id: str  # of the analysis
    measurement_id: str
    filename: str
    question: str
    expected: str
    verdict: Verdict | None
    why: str
    by: str | None  # who has corrected the verdict of the AI
    before: Verdict | None  # of the same question in the test before
    result: dict | None  # see agent/report.py


class StandardTestOut(StandardTestRow):
    answers: list[StandardAnswer]
    problem: str | None  # why it does not go on


class StandardTestNext(StandardTestOut):
    wait: bool  # a moment before the next request


class StandardVerdict(BaseModel):
    verdict: Literal[Verdict.RIGHT, Verdict.NAMED, Verdict.WRONG]


class StandardOut(BaseModel):
    questions: list[StandardQuestionOut]
    tests: list[StandardTestRow]


class AnalysisNext(AnalysisOut):
    wait: bool  # a moment before the next request


class BookmarkIn(BaseModel):
    start_ns: int = Field(ge=0, le=2**62)
    end_ns: int = Field(ge=0, le=2**62)
    text: str = Field(max_length=2000)


class BookmarkOut(BookmarkIn):
    id: str
    updated_at: datetime


Names = Annotated[list[Annotated[str, Field(max_length=200)]], Field(max_length=100)]


ByteNumber = Annotated[int, Field(ge=0, le=253)]  # of a FlexRay frame
Formula = Annotated[str, Field(max_length=10_000)]
# A table with one line for each message can be long.
AlgorithmValues = Annotated[
    dict[Annotated[str, Field(max_length=100)], Annotated[str, Field(max_length=100_000)]],
    Field(max_length=50),
]


class Algorithm(BaseModel):
    name: str = Field(max_length=100)
    formula: Formula


class KnownAlgorithm(Algorithm):
    group: str
    about: str


class AlgorithmUse(BaseModel):
    message: str = Field(max_length=200)  # empty: every message
    signal: str = Field(max_length=200)
    algorithm: str = Field(max_length=100)
    values: AlgorithmValues = {}
    first: ByteNumber | None = None  # protected bytes. None: the whole frame
    last: ByteNumber | None = None


class CheckNamesBody(BaseModel):
    counters: Names
    checksums: Names
    algorithms: Annotated[list[Algorithm], Field(max_length=200)]
    uses: Annotated[list[AlgorithmUse], Field(max_length=1000)]


class CheckNamesOut(CheckNamesBody):
    known: list[KnownAlgorithm]  # which cannot be changed


class ChecksumPlace(BaseModel):
    channel: int
    can_id: int
    extended: bool
    pdu: str | None = Field(None, max_length=200)  # the name of a PDU in this container
    signal: str = Field(max_length=200)


class FormulaTry(BaseModel):
    formula: Formula
    values: AlgorithmValues = {}
    first: ByteNumber | None = None
    last: ByteNumber | None = None


class ChecksumTry(ChecksumPlace, FormulaTry):
    pass


class ChecksumTryMany(FormulaTry):
    places: Annotated[list[ChecksumPlace], Field(min_length=1, max_length=1000)]


class DisplayIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    content: dict


class DisplayOut(DisplayIn):
    id: str
    standard: bool  # opens by itself with every new recording
    updated_at: datetime


class StandardIn(BaseModel):
    standard: bool


class BusCluster(BaseModel):
    name: str
    bus: int  # index in buses.NAMES
    messages: int


class DatabaseOut(BaseModel):
    id: str
    filename: str
    message_count: int
    has_j1939: bool
    clusters: list[BusCluster]  # buses in an ARXML or KCD file. Empty for a DBC or SYM file
    created_at: datetime


class NamesLayer(BaseModel):
    """An ECU, or a variant of one, in a description file."""

    name: str
    title: str
    ids: list[int]  # see buses.ecu_number. Empty: the file does not say them
    base: str  # of a variant: the name of the ECU
    dids: int
    dtcs: int


class NamesFileOut(BaseModel):
    id: str
    filename: str
    dids: int
    dtcs: int
    ecus: list[int]  # see buses.ecu_number. Empty: a CSV file is for all, else not known
    format: str
    layers: list[NamesLayer]
    unread: int  # DIDs and routines whose data are described in a way that cannot be read
    created_at: datetime


class NamesChoice(BaseModel):
    ecu: int = Field(ge=0, le=buses.LOGICAL | 0xFFFF)  # one of its numbers, see buses.ecu_number
    layer: str | None = Field(max_length=500)  # empty: none of them. None: found automatically


class UsedNamesOut(BaseModel):
    id: str
    filename: str
    format: str
    layers: list[NamesLayer]
    choices: dict[int, str]
    same_as: str | None  # used by itself, as in this recording


class DatabaseMessageHead(BaseModel):
    number: int  # finds the message again in its file
    name: str
    id: int | None  # of a PDU in containers the ID in its header, if it has one
    extended: bool
    containers: list[str]  # the frames that can carry this PDU. Empty for a message


class DatabaseMessageRow(DatabaseMessageHead):
    length: int
    cycle_ms: float | None
    senders: str
    receivers: list[str]  # of at least one of its signals
    signals: list[str]  # only the names


class DatabaseContent(BaseModel):
    unread: int  # frames of the file that could not be read
    messages: list[DatabaseMessageRow]


class DatabaseSignal(BaseModel):
    name: str
    multiplexer: str | None
    start: int
    length: int
    byte_order: str
    type: Literal["signed", "unsigned", "float"]
    factor: float
    offset: float
    minimum: float | None
    maximum: float | None
    unit: str | None
    initial: float | str | None
    values: dict[str, str]
    receivers: str | None
    comment: str | None


class DatabaseMessage(DatabaseMessageHead):
    length: int
    fd: bool
    cycle_ms: float | None
    repetition: int | None  # FlexRay: sent in every so many cycles
    send_type: str | None
    senders: str | None
    protection: str | None  # end-to-end, as text
    comment: str | None
    signals: list[DatabaseSignal]


# breaks: values are wrong or missing with the other file. check: names, units, texts or times
Importance = Literal["breaks", "check", "harmless"]


class DatabaseChange(BaseModel):
    what: str  # a field of the message or signal
    before: bool | int | float | str | None
    after: bool | int | float | str | None
    level: Importance
    note: str | None  # what it does to the values, if that can be said


class SignalDifference(BaseModel):
    status: Literal["added", "removed", "changed"]
    before: str | None  # its name
    after: str | None
    changes: list[DatabaseChange]
    level: Importance
    sure: bool  # False: probably the same signal with another name
    receivers: list[str]  # in one of the files, or in both
    moved: str | None  # removed or added: the message that has it in the other file


class MessageDifference(BaseModel):
    status: Literal["added", "removed", "changed"]
    before: DatabaseMessageHead | None
    after: DatabaseMessageHead | None
    changes: list[DatabaseChange]
    signals: list[SignalDifference]
    level: Importance
    sure: bool  # False: probably the same message with another name
    notes: list[str]
    by_hand: bool  # somebody has put the two together
    alike: float | None  # 0 to 1, of messages with another name. None: not known, or no signals
    senders: list[str]  # in one of the files, or in both, with their new names
    receivers: list[str]


class DatabaseNode(BaseModel):
    """How many messages of both files a node has. The same message counts once."""

    name: str
    before: str | None  # its name in the old file, when that was another one
    sure: bool  # False: probably the same node
    messages: int
    senders: int  # it sends them
    receivers: int  # it receives them


class DatabaseComparison(BaseModel):
    unread_before: int
    unread_after: int
    same: int  # messages without a difference
    differences: list[MessageDifference]
    nodes: list[DatabaseNode]


class SimilarMessage(DatabaseMessageHead):
    alike: float | None  # 0 to 1. None: neither has signals
    shared: int  # signals that both have
    partner: str | None  # the message that it is compared with now
    current: bool  # that is the one that was asked for


class DatabasesCompared(BaseModel):
    """One bus of each file. That of a DBC file has no name."""

    before: str
    after: str
    before_cluster: str = ""
    after_cluster: str = ""
    # Messages that somebody has put together or separated, with their numbers: 3-5.8-9
    joined: str = ""
    apart: str = ""


class ReviewMark(BaseModel):
    key: str
    by: str
    at: datetime


class ReviewComment(BaseModel):
    id: str
    key: str
    text: str
    by: str
    at: datetime
    can_delete: bool


class ComparisonReview(BaseModel):
    """What people have looked at, and what they say about it."""

    marks: list[ReviewMark]  # of the chosen node only
    comments: list[ReviewComment]  # the oldest first


class ReviewedFiles(BaseModel):
    before: str
    after: str
    before_cluster: str = Field("", max_length=255)
    after_cluster: str = Field("", max_length=255)
    node: str = Field("", max_length=200)  # and what it does. Empty: all of them


class ReviewMarkIn(ReviewedFiles):
    key: str = Field(min_length=1, max_length=200)
    reviewed: bool
    joined: str | None = None  # as in DatabasesCompared. None: as they are
    apart: str | None = None


class ReviewCommentIn(ReviewedFiles):
    key: str = Field(min_length=1, max_length=200)
    text: str = Field(max_length=2000)
    joined: str | None = None
    apart: str | None = None


class KeptComparisonOut(DatabasesCompared):
    """Two files that people work through together"""

    id: str
    before_name: str
    after_name: str
    reviewed: int  # for all nodes together
    comments: int
    updated_by: str
    updated_at: datetime
    live: list[str]  # names of the people in a session
    can_delete: bool


class BusComparison(BaseModel):
    bus: int  # index in buses.NAMES
    before: str | None  # its name. None: only the other file has it
    after: str | None
    messages: int
    same: int  # messages, as all that follow
    changed: int
    added: int
    removed: int
    breaks: int
    check: int
    harmless: int


class UsedIn(BaseModel):
    kind: Literal["display", "check", "case", "vehicle"]
    name: str


class LostSignal(BaseModel):
    """It is used in the workspace, but the second file has no signal with its name."""

    message: str
    signal: str
    new_message: str | None  # None: it is gone
    new_signal: str | None
    sure: bool  # False: probably this one
    places: list[UsedIn]


class LostName(BaseModel):
    message: str
    signal: str


class DatabaseRename(DatabasesCompared):
    signals: list[LostName] = Field(min_length=1, max_length=10_000)


class DatabaseRenamed(BaseModel):
    displays: int
    checks: int
    cases: int  # patterns of solved cases


class FitSign(BaseModel):
    """Something in the recording that is like only one of the two files."""

    message: str
    id: int
    extended: bool
    what: Literal["id", "length", "cycle_ms"]  # id: only one file knows it
    recorded: float | None
    before: float | None
    after: float | None
    fits: Literal["before", "after"]


class FitOfFile(BaseModel):
    identifiers: int  # that the file knows
    frames: int
    signs: int


class FitChannel(BaseModel):
    channel: int
    name: str


class DatabaseFit(BaseModel):
    channel: int
    channels: list[FitChannel]
    identifiers: int
    frames: int
    before: FitOfFile
    after: FitOfFile
    fits: Literal["before", "after"] | None  # None: it is not clear
    signs: list[FitSign]


class ReadValues(BaseModel):
    minimum: float
    maximum: float
    mean: float
    outside: float | None  # 0 to 1: outside of the limits in the file. None: it has no limits


class ReadCurve(BaseModel):
    seconds: list[float]
    before: list[float | None]
    after: list[float | None]


class ReadSignal(BaseModel):
    before_name: str
    after_name: str
    same: bool
    unit: str | None
    after_unit: str | None  # not the same: one cannot be converted into the other
    before: ReadValues | None  # None: no frame has this signal
    after: ReadValues | None
    curve: ReadCurve | None


class KnownBy(BaseModel):
    before: bool
    after: bool


class DatabaseValues(BaseModel):
    channel: int
    channels: list[FitChannel]
    known: KnownBy  # does the file find the frames by their ID?
    frames: int
    used: int  # fewer than all frames of a long recording
    signals: list[ReadSignal]


class AttachRequest(BaseModel):
    database_id: str
    can_channel: int = Field(ge=0)
    # None: use what the DBC file declares.
    j1939: bool | None = None
    # The bus in an ARXML file. None: the one that fits best.
    cluster: str | None = Field(default=None, max_length=255)


class DatabaseOnChannel(BaseModel):
    """How many of the identifiers of a channel are in one bus of a file"""

    database_id: str
    cluster: str
    channel: int
    known: int
    identifiers: int  # of the channel


class SameDatabase(BaseModel):
    database_id: str
    cluster: str
    filename: str


class SuggestedDatabase(DatabaseOnChannel):
    filename: str
    channel_name: str
    attached: bool  # there already
    used_in: str | None  # the last recording that had this file
    same: list[SameDatabase]  # other files that fit just as well


class BetterDatabase(BaseModel):
    """Another version of an attached file, that fits better or is newer"""

    attachment_id: str
    database_id: str
    cluster: str
    filename: str
    created_at: datetime
    channel: int
    more: int  # identifiers that only this one knows
    corrected: int  # messages whose length or cycle time is right only here. Both 0: as good


class ReplaceRequest(BaseModel):
    database_id: str
    cluster: str = Field(default="", max_length=255)


class FittingDatabases(BaseModel):
    complete: bool  # False: some files were not read yet, so ask again
    fits: list[DatabaseOnChannel]
    suggested: list[SuggestedDatabase]
    replacements: list[BetterDatabase]


class AttachmentOut(BaseModel):
    id: str
    database_id: str
    filename: str
    can_channel: int
    j1939: bool
    matched_messages: int
    message_count: int
    warnings: list[str]
    same_as: str | None  # attached by itself, as in this recording
    cluster: str  # the bus in an ARXML file


class FeedbackIn(BaseModel):
    kind: FeedbackKind
    title: str = Field(max_length=120)
    text: str = Field(max_length=10_000)
    page: str = Field("", max_length=500, pattern="^(#/.*)?$")  # it becomes a link
    about: str = Field("", max_length=500)


class FeedbackCommentIn(BaseModel):
    text: str = Field(max_length=10_000)  # can be empty when there are pictures


class FeedbackChange(BaseModel):
    """Only what is in the request is changed, so these defaults are never used."""

    kind: FeedbackKind = FeedbackKind.BUG
    state: FeedbackState = FeedbackState.NEW
    priority: FeedbackPriority = FeedbackPriority.NORMAL
    assigned_to_id: str | None = None


class FeedbackRow(BaseModel):
    id: str
    number: int  # people see it as "#12"
    kind: FeedbackKind
    title: str
    state: FeedbackState
    by: str
    mine: bool
    unseen: bool  # I have not read the answer yet. Always false for those of others
    comments: int
    created_at: datetime
    updated_at: datetime


class BoardRow(FeedbackRow):
    priority: FeedbackPriority
    assigned_to_id: str | None
    assigned_to: str | None
    waiting: bool  # the person has written after the last answer


class FeedbackCommentOut(BaseModel):
    id: str
    by: str
    text: str
    at: datetime
    pictures: list[str]  # their IDs


class FeedbackOut(FeedbackRow):
    text: str
    pictures: list[str]  # their IDs. Those of the comments are there
    page: str
    about: str
    can_delete: bool
    # Only for administrators, else None
    priority: FeedbackPriority | None
    assigned_to_id: str | None
    said: list[FeedbackCommentOut]  # the oldest first


class FeedbackNews(BaseModel):
    answers: int  # own ones with an answer that is not read yet
    board: int | None  # what is new or waits for an answer. None: not an administrator


class Assignee(BaseModel):
    id: str
    name: str


class Board(BaseModel):
    rows: list[BoardRow]
    older: int  # done or declined ones that are not in the rows
    administrators: list[Assignee]
