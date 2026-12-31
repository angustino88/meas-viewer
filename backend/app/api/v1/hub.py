"""Organization knowledge. Return only public labels and passage text."""

from dataclasses import asdict
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select

from app.api.deps import Admin, CurrentUser, Db, EditWorkspace, OpenWorkspace
from app.domain.models import HubDecision, HubPolicy, HubVote, Knowledge, KnowledgePart, new_id
from app.services import hub, roles

router = APIRouter(prefix="/hub", tags=["knowledge"])
Mode = Literal["auto", "review", "local"]


class Rule(BaseModel):
    labels: list[str] = Field(max_length=40)
    mode: Mode

    @field_validator("labels")
    @classmethod
    def valid(cls, labels):
        if any(not label.strip() for label in labels):
            raise ValueError("Empty selector")
        cleaned = [" ".join(x.split()) for x in labels]
        if any(len(x) > 128 for x in cleaned):
            raise ValueError("A label can have up to 128 characters")
        return list(dict.fromkeys(cleaned))


class Context(Rule):
    locked: bool = False


class Policy(BaseModel):
    version: str
    rules: list[Rule] = Field(max_length=100)


class Action(BaseModel):
    revision: str
    value: bool


class Sharing(BaseModel):
    mode: Mode


def check(w, user):
    if not hub.member(user) or w.owner.tenant_id != user.tenant_id:
        raise HTTPException(403, "Organization membership required.")


@router.get("")
def browse(
    s: Db,
    user: CurrentUser,
    w: OpenWorkspace,
    q: str = Query("", max_length=500),
    label: str = "",
    tab: Literal["published", "review", "source", "rejected"] = "published",
    offset: int = Query(0, ge=0),
):
    check(w, user)
    admin = roles.is_admin(user)
    items = hub.catalog(s, user, w.id, manage=tab != "published")
    if tab in ("review", "rejected"):
        items = {i: x for i, x in items.items() if x.state == tab}
    if tab == "source":
        items = {i: x for i, x in items.items() if x.local}
    labels = sorted({v for x in items.values() for v in x.labels}, key=str.casefold)
    if label:
        items = {i: x for i, x in items.items() if hub.matches(x.labels, [label])}
    context = w.hub_context or {"mode": "auto", "labels": []}
    stats = {
        "entries": len(items),
        "cases": sum(x.kind == "case" for x in items.values()),
        "confirmed": sum(x.confirmed for x in items.values()),
        "useful": sum(x.useful for x in items.values()),
        "failed": sum(x.failed for x in items.values()),
    }
    if q.strip():
        hits = hub.search(s, w.id, q, items, context["labels"], most=50)
        results = {}
        for hit in hits:
            i = hit.entry.id
            results.setdefault(
                i, asdict(items[i]) | {"snippet": hit.part.text, "part": hit.part.number}
            )
    else:
        results = {i: asdict(x) for i, x in items.items()}
    policy = s.get(HubPolicy, user.tenant_id) if admin else None
    return dict(
        admin=admin,
        context=context,
        labels=labels,
        stats=stats,
        total=len(results),
        items=list(results.values())[offset : offset + 30],
        policy=(
            {"version": policy.version, "rules": policy.rules}
            if policy
            else {"version": "", "rules": []}
        )
        if admin
        else None,
    )


@router.put("/policy", status_code=204)
def policy(s: Db, user: Admin, body: Policy):
    row = s.get(HubPolicy, user.tenant_id, with_for_update=True)
    if body.version != (row.version if row else ""):
        raise HTTPException(409, "The policy changed. Reload before saving.")
    if not row:
        row = HubPolicy(tenant=user.tenant_id)
        s.add(row)
    row.rules = [x.model_dump() for x in body.rules]
    row.version = new_id()
    s.commit()


@router.put("/context", status_code=204)
def context(s: Db, user: CurrentUser, w: EditWorkspace, body: Context):
    check(w, user)
    s.refresh(w, with_for_update=True)
    if (body.locked or (w.hub_context or {}).get("locked")) and not roles.is_admin(user):
        raise HTTPException(403, "An administrator controls this workspace context.")
    w.hub_context = body.model_dump() | {"version": new_id()}
    s.commit()


@router.put("/{entry}/sharing", status_code=204)
def sharing(entry: str, s: Db, user: CurrentUser, w: EditWorkspace, body: Sharing):
    check(w, user)
    x = s.get(Knowledge, entry, with_for_update=True)
    if not x or x.workspace_id != w.id:
        raise HTTPException(404, "Unknown source.")
    x.sharing = body.mode
    s.commit()


def item_for(s, user, w, entry, manage=False):
    check(w, user)
    item = hub.catalog(s, user, w.id, manage=manage, one=entry).get(entry)
    if not item:
        raise HTTPException(404, "This contribution is no longer available.")
    return item


@router.get("/{entry}")
def read(entry: str, s: Db, user: CurrentUser, w: OpenWorkspace, start: int = Query(0, ge=0)):
    x = item_for(s, user, w, entry, True)
    p = KnowledgePart
    parts = (
        s.execute(
            select(p.heading, p.text, p.number, p.state)
            .where(p.knowledge_id == entry, p.number >= start)
            .order_by(p.number)
            .limit(51)
        )
        .mappings()
        .all()
    )
    related = []
    if x.state == "published":
        labels = {v for v in x.labels if not v.startswith("kind=")}
        for other in hub.catalog(s, user, w.id).values():
            common = sorted(labels.intersection(other.labels))
            if common and other.id != entry:
                related.append(dict(id=other.id, title=other.title, via=common))
    related.sort(key=lambda r: -len(r["via"]))
    return dict(**asdict(x), parts=parts[:50], more=len(parts) > 50, related=related[:8])


@router.put("/{entry}/decision", status_code=204)
def review(entry: str, s: Db, user: Admin, w: OpenWorkspace, body: Action):
    x = item_for(s, user, w, entry, True)
    if x.revision != body.revision or x.state == "local":
        raise HTTPException(409, "The source or policy changed. Review again.")
    s.merge(HubDecision(entry_id=entry, revision=x.revision, reviewer=user.id, approved=body.value))
    s.commit()


@router.put("/{entry}/vote", status_code=204)
def feedback(entry: str, s: Db, user: CurrentUser, w: OpenWorkspace, body: Action):
    x = item_for(s, user, w, entry)
    if x.revision != body.revision:
        raise HTTPException(409, "Read the new revision before rating.")
    s.merge(HubVote(entry_id=entry, user_id=user.id, revision=x.revision, useful=body.value))
    s.commit()
