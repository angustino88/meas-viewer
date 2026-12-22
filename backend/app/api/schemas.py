from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, FiniteFloat

from app.domain.models import Measurement, User
from app.query.events import Operator
from app.services.cleanup import expires_at


class UploadRequest(BaseModel):
    filename: str = Field(min_length=1, max_length=255)
    size_bytes: int = Field(gt=0)


class UploadState(BaseModel):
    id: str
    chunk_bytes: int
    total_chunks: int
    received: list[int]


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
    created_at: datetime
    last_opened_at: datetime
    expires_at: datetime | None

    @classmethod
    def of(cls, m: Measurement, user: User | None) -> "MeasurementOut":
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
