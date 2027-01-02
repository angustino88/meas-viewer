"""How the knowledge and the answers of a workspace belong together, and which entries contradict
each other. See knowledge/graph.py and knowledge/conflicts.py"""

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.api.deps import CurrentUser, Db, EditWorkspace, OpenWorkspace
from app.knowledge import comparing, conflicts
from app.knowledge.extraction import Thing
from app.knowledge.graph import View

router = APIRouter(prefix="/graph", tags=["knowledge"])

Trust = Literal["confirmed", "written", "proposed", "ruled_out"]


class ThingOut(BaseModel):
    kind: str
    key: str
    name: str
    count: int  # of the entries and answers that it is in
    trust: Trust | None = None  # the best one of them


class GraphOut(BaseModel):
    things: list[ThingOut]
    entries: int  # that were read
    sessions: int
    comparing: int  # entries that still wait to be compared


class SourceOut(BaseModel):
    id: str
    origin: Literal["entry", "session", "archive"]
    kind: str | None
    title: str
    local: bool  # else another team has published it
    at: datetime
    measurement_id: str | None


class LinkOut(ThingOut):
    weight: float
    relation: str  # from the thing in the middle to this one, such as “is solved by”


class TrustedSource(SourceOut):
    trust: Trust
    contradicted: bool  # another entry says something else, and nobody has decided it


class ThingWhole(BaseModel):
    kind: str
    key: str
    name: str
    links: list[LinkOut]
    sources: list[TrustedSource]
    total: int
    similar: list[ThingOut]


class Via(BaseModel):
    kind: str
    key: str
    name: str


class RelatedOut(SourceOut):
    via: list[Via]


class SideOut(BaseModel):
    id: str
    title: str
    kind: str
    says: str
    local: bool


class ConflictOut(BaseModel):
    id: str
    kind: Literal["contradiction", "unclear", "possible"]
    why: str
    sides: list[SideOut]
    note: str | None
    by: str | None
    decided_at: datetime | None


class NoteIn(BaseModel):
    note: str | None = Field(max_length=conflicts.MOST_NOTE)


@router.get("")
def things(
    s: Db, user: CurrentUser, w: OpenWorkspace, text: str = Query("", max_length=200),
    kind: Thing | None = None,
) -> GraphOut:  # fmt: skip
    view = View(s, user, w.id)
    found = [ThingOut(**x) for x in view.things(text, kind)]
    return GraphOut(things=found, **view.counts(), comparing=comparing.waiting(s, w.id))


@router.get("/thing")
def thing(s: Db, user: CurrentUser, w: OpenWorkspace, kind: Thing, key: str) -> ThingWhole:
    if (x := View(s, user, w.id).thing(kind, key)) is None:
        raise HTTPException(404, "This topic no longer has any connections.")
    return ThingWhole(**x)


@router.get("/related/{source}")
def related(source: str, s: Db, user: CurrentUser, w: OpenWorkspace) -> list[RelatedOut]:
    """Entries and answers that are about the same things as this one"""
    return [RelatedOut(**x) for x in View(s, user, w.id).related(source)]


@router.get("/conflicts")
def list_conflicts(
    s: Db, user: CurrentUser, w: OpenWorkspace, entry: str | None = None
) -> list[ConflictOut]:
    shared = View(s, user, w.id).shared
    found = conflicts.listed(s, w.id, shared, None if entry is None else [entry])
    return [ConflictOut(**x) for x in found]


@router.post("/conflicts/compare")
def compare(s: Db, user: CurrentUser, w: EditWorkspace) -> int:
    """All cases, rules and terms again. Returns how many"""
    n = comparing.ask_all(s, w.id, user)
    s.commit()
    return n


@router.put("/conflicts/{conflict_id}", status_code=204)
def decide(conflict_id: str, body: NoteIn, s: Db, user: CurrentUser, w: EditWorkspace) -> None:
    conflicts.decide(s, w.id, conflict_id, user, body.note)
    s.commit()
