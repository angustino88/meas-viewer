from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, FiniteFloat

from app.domain.models import Measurement, User
from app.query.events import Operator
from app.services.cleanup import expires_at


class UploadRequest(BaseModel):
    filename: str = Field(min_length=1, max_length=255)
    size_bytes: int = Field(gt=0)
    # Missing when the page was not opened with HTTPS: browsers then offer no SHA-256.
    fingerprint: str | None = Field(default=None, pattern="^[0-9a-f]{64}$")
    allow_duplicate: bool = False


class ChunkOut(BaseModel):
    index: int
    sha256: str | None


class UploadState(BaseModel):
    status: Literal["uploading"] = "uploading"
    id: str
    chunk_bytes: int
    total_chunks: int
    received: list[ChunkOut]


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
    owner: str | None
    archive_id: str | None  # of the ZIP it came in
    archive_path: str | None
    created_at: datetime
    last_opened_at: datetime
    expires_at: datetime | None

    @classmethod
    def of(cls, m: Measurement, user: User | None) -> MeasurementOut:
        fields = {name: getattr(m, name) for name in cls.model_fields if hasattr(m, name)}
        start = None if m.start_time_ns is None else str(m.start_time_ns)
        return cls(
            **{
                **fields,
                "start_time_ns": start,
                "expires_at": expires_at(m),
                "mine": user is None or m.owner_id == user.id,
                "owner": m.owner.display_name if m.owner else None,
            }
        )


class Duplicate(BaseModel):
    """The user has this file already, so nothing was started."""

    status: Literal["duplicate"] = "duplicate"
    measurement: MeasurementOut


class MeasurementPatch(BaseModel):
    keep: bool | None = None
    shared: bool | None = None


class SignalOut(BaseModel):
    id: str
    name: str
    unit: str
    comment: str
    kind: str
    discrete: bool
    value_table: dict[str, str] | None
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


class EventCondition(BaseModel):
    signal_id: str
    operator: Operator
    value: FiniteFloat = 0.0  # not used by "invalid"


class EventQuery(BaseModel):
    conditions: list[EventCondition] = Field(min_length=1, max_length=10)
    match: Literal["all", "any"] = "all"
    min_duration_ns: int = Field(default=0, ge=0)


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


class XyQuery(BaseModel):
    x_id: str
    y_id: str
    start_ns: int
    end_ns: int


class BookmarkIn(BaseModel):
    start_ns: int = Field(ge=0, le=2**62)
    end_ns: int = Field(ge=0, le=2**62)
    text: str = Field(max_length=2000)


class BookmarkOut(BookmarkIn):
    id: str
    updated_at: datetime


Names = Annotated[list[Annotated[str, Field(max_length=200)]], Field(max_length=100)]


ByteNumber = Annotated[int, Field(ge=0, le=63)]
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


class ChecksumTry(BaseModel):
    channel: int
    can_id: int
    extended: bool
    signal: str = Field(max_length=200)
    formula: Formula
    values: AlgorithmValues = {}
    first: ByteNumber | None = None
    last: ByteNumber | None = None


class DisplayIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    content: dict


class DisplayOut(DisplayIn):
    id: str
    updated_at: datetime


class DatabaseOut(BaseModel):
    id: str
    filename: str
    message_count: int
    has_j1939: bool
    created_at: datetime


class AttachRequest(BaseModel):
    database_id: str
    can_channel: int = Field(ge=0)
    # None: use what the DBC file declares.
    j1939: bool | None = None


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
