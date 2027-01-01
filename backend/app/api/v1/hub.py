"""Organization knowledge. Return only public labels and passage text."""

from dataclasses import asdict
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, select

from app.api.deps import Admin, CurrentUser, Db, EditWorkspace, OpenWorkspace, needs
from app.core.db import only_reads
from app.domain.models import (
    FixResult,
    HubDecision,
    HubOpinion,
    HubPolicy,
    HubVote,
    Knowledge,
    KnowledgeKind,
    KnowledgePart,
    User,
    new_id,
    utcnow,
)
from app.knowledge import attempts, experience, hub, insights, issues
from app.llm import ai
from app.processing import sensitive
from app.services import roles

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


class Term(BaseModel):
    text: str
    mode: Literal["review", "local"]


class Policy(BaseModel):
    version: str
    rules: list[Rule] = Field(max_length=100)
    # None: they stay as they are
    terms: list[Term] | None = Field(None, max_length=sensitive.MOST_TERMS)


class Action(BaseModel):
    revision: str
    value: bool


class Decision(Action):
    reason: str = Field("", max_length=500)


class Sharing(BaseModel):
    mode: Mode


class AttemptIn(BaseModel):
    seen: datetime  # the date of the text that this person has read
    result: FixResult
    where: str = Field("", max_length=300)
    done: str = Field("", max_length=300)


class AttemptOut(BaseModel):
    id: str
    result: FixResult
    where: str
    done: str
    at: datetime
    own: bool
    mine: bool
    earlier: bool
    hidden: bool


class Attempts(BaseModel):
    seen: datetime
    back: bool  # the problem came back, and nobody has looked at the case since
    shared: bool  # others can read what is written here
    attempts: list[AttemptOut]


class Opinion(BaseModel):
    revision: str
    value: bool | None  # None: it is taken back
    why: str = Field("", max_length=500)


class Experts(BaseModel):
    names: list[str] = Field(max_length=200)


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
        only_reads(s)
        hits = hub.search(s, w.id, q, items, context["labels"], most=50)
        results = {}
        for hit in hits:
            i = hit.entry.id
            results.setdefault(
                i, items[i].public(admin) | {"snippet": hit.part.text, "part": hit.part.number}
            )
    else:
        results = {i: x.public(admin) for i, x in items.items()}
    policy = s.get(HubPolicy, user.tenant_id) if admin else None
    return dict(
        admin=admin,
        context=context,
        labels=labels,
        stats=stats,
        total=len(results),
        items=list(results.values())[offset : offset + 30],
        policy=(
            {
                "version": policy.version,
                "rules": policy.rules,
                "terms": policy.terms,
                "experts": names_of(s, policy.experts),
            }
            if policy
            else {"version": "", "rules": [], "terms": [], "experts": []}
        )
        if admin
        else None,
    )


def names_of(s, ids: list[str]) -> list[str]:
    return list(s.scalars(select(User.username).where(User.id.in_(ids)).order_by(User.username)))


@router.put("/experts", status_code=204)
def experts(s: Db, user: Admin, body: Experts):
    """Who may say that an entry is right. It does not change the policy: approvals stay."""
    wanted = {x.strip().casefold() for x in body.names if x.strip()}
    people = select(User).where(User.tenant_id == user.tenant_id, User.active)
    found = {x.username.casefold(): x for x in s.scalars(people)} if wanted else {}
    if unknown := sorted(x for x in wanted if x not in found or not hub.member(found[x])):
        raise HTTPException(400, f"Not a member of the organization: {', '.join(unknown[:5])}.")
    row = s.get(HubPolicy, user.tenant_id, with_for_update=True)
    if not row:
        row = HubPolicy(tenant=user.tenant_id, rules=[], terms=[])
        s.add(row)
    row.experts = sorted(found[x].id for x in wanted)
    s.commit()


def is_expert(s, user) -> bool:
    row = s.get(HubPolicy, user.tenant_id)
    return bool(row and user.id in row.experts)


class SameProblem(BaseModel):
    entries: list[str] = Field(min_length=2, max_length=issues.MOST_CASES)
    same: bool
    one: str | None = None  # that is about something else than the others


def may_judge(s, user) -> bool:
    return roles.is_admin(user) or is_expert(s, user)


@router.get("/issues")
def list_issues(s: Db, user: CurrentUser, w: OpenWorkspace):
    """Problems that several cases are about"""
    check(w, user)
    judge, found = may_judge(s, user), issues.groups(s, user, w.id)
    if found:
        experience.attach(s, issues.visible(s, user, w.id), found, judge)
    may_ask = judge and ai.available() and roles.may(user, roles.Feature.AI)
    return {"judge": judge, "ai": may_ask, "issues": found}


@router.put("/issues", status_code=204)
def decide_issue(s: Db, user: CurrentUser, w: OpenWorkspace, body: SameProblem):
    check(w, user)
    if not may_judge(s, user):
        raise HTTPException(403, "Only experts and administrators can do this.")
    issues.decide(s, user, w.id, body.entries, body.same, body.one)
    s.commit()


class Together(BaseModel):
    entries: list[str] = Field(min_length=experience.LEAST, max_length=issues.MOST_CASES)


class Point(BaseModel):
    about: Literal["common", "where", "how", "helps", "differs"]
    text: str = Field(max_length=experience.LONGEST)
    cases: list[str] = Field(max_length=experience.MOST)


class Confirmed(BaseModel):
    title: str = Field(max_length=200)
    points: list[Point] = Field(max_length=experience.MOST_POINTS)


@router.post("/experiences", status_code=204, dependencies=[needs(roles.Feature.AI)])
def propose_experience(s: Db, user: CurrentUser, w: OpenWorkspace, body: Together):
    """The AI writes down what these cases have in common. Nobody else sees it until it was
    checked."""
    check(w, user)
    if not may_judge(s, user):
        raise HTTPException(403, "Only experts and administrators can do this.")
    experience.propose(s, user, w.id, body.entries)
    s.commit()


@router.put("/experiences/{one}", status_code=204)
def confirm_experience(one: str, s: Db, user: CurrentUser, w: OpenWorkspace, body: Confirmed):
    """It is right, as it is written here"""
    check(w, user)
    if not may_judge(s, user):
        raise HTTPException(403, "Only experts and administrators can do this.")
    experience.confirm(s, user, w.id, one, body.title, [x.model_dump() for x in body.points])
    s.commit()


@router.delete("/experiences/{one}", status_code=204)
def remove_experience(one: str, s: Db, user: CurrentUser, w: OpenWorkspace):
    check(w, user)
    if not may_judge(s, user):
        raise HTTPException(403, "Only experts and administrators can do this.")
    experience.remove(s, user, w.id, one)
    s.commit()


@router.get("/insights")
def numbers(s: Db, user: CurrentUser, w: OpenWorkspace, whole: bool = False):
    """How well the knowledge works. `whole`: of all teams, which are only numbers, but of
    workspaces that the administrator is perhaps no member of"""
    check(w, user)
    if whole and not roles.is_admin(user):
        raise HTTPException(403, "Only administrators see the numbers of all teams.")
    spaces = insights.spaces_of(s, user.tenant_id) if whole else [w.id]
    return insights.of(s, spaces) | {"admin": roles.is_admin(user)}


def words_of(terms: list[Term]) -> list[dict]:
    try:
        kept = sensitive.cleaned(x.text for x in terms)
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    # The same word twice: the stricter one counts.
    modes = {" ".join(x.text.split()).casefold(): x.mode
             for x in sorted(terms, key=lambda x: x.mode == "local")}  # fmt: skip
    return [{"text": x, "mode": modes[x.casefold()]} for x in kept]


@router.put("/policy", status_code=204)
def policy(s: Db, user: Admin, body: Policy):
    row = s.get(HubPolicy, user.tenant_id, with_for_update=True)
    if body.version != (row.version if row else ""):
        raise HTTPException(409, "The policy changed. Reload before saving.")
    if not row:
        row = HubPolicy(tenant=user.tenant_id, terms=[])
        s.add(row)
    row.rules = [x.model_dump() for x in body.rules]
    if body.terms is not None:
        row.terms = words_of(body.terms)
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
    admin = roles.is_admin(user)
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
    author = s.scalar(select(Knowledge.added_by_id).where(Knowledge.id == entry))
    expert = x.state == "published" and author != user.id and is_expert(s, user)
    own = s.get(HubOpinion, (entry, user.id)) if expert else None
    checked = own.right if own and own.seen == x.seen else None
    reason = ""
    if admin or x.local:
        decided = s.get(HubDecision, (entry, x.revision))
        reason = decided.reason if decided else ""
    return dict(
        **x.public(admin), reason=reason, expert=expert, checked=checked,
        parts=parts[:50],
        more=len(parts) > 50,
        related=related[:8],
    )  # fmt: skip


@router.put("/{entry}/decision", status_code=204)
def review(entry: str, s: Db, user: Admin, w: OpenWorkspace, body: Decision):
    x = item_for(s, user, w, entry, True)
    if x.revision != body.revision or x.state == "local":
        raise HTTPException(409, "The source or policy changed. Review again.")
    s.merge(
        HubDecision(
            entry_id=entry,
            revision=x.revision,
            reviewer=user.id,
            approved=body.value,
            reason=body.reason.strip(),
            decided_at=utcnow(),
        )  # fmt: skip
    )
    s.commit()


@router.put("/{entry}/vote", status_code=204)
def feedback(entry: str, s: Db, user: CurrentUser, w: OpenWorkspace, body: Action):
    x = item_for(s, user, w, entry)
    if x.revision != body.revision:
        raise HTTPException(409, "Read the new revision before rating.")
    s.merge(HubVote(entry_id=entry, user_id=user.id, revision=x.revision, useful=body.value))
    s.commit()


def case_for(s, user, w, entry) -> Knowledge:
    """Of this workspace, also when nobody else can read it, or shared by another team"""
    x = s.get(Knowledge, entry)
    if x is None or x.workspace_id != w.id:
        item_for(s, user, w, entry)
    if x.kind != KnowledgeKind.CASE:
        raise HTTPException(400, "Only a case has a fix.")
    return x


@router.get("/{entry}/attempts")
def list_attempts(entry: str, s: Db, user: CurrentUser, w: OpenWorkspace) -> Attempts:
    """What became of the fix of a case"""
    x = case_for(s, user, w, entry)
    return Attempts(
        seen=x.updated_at,
        back=x.id in attempts.came_back(s, [x.id]),
        shared=x.workspace_id != w.id or entry in hub.catalog(s, user, w.id, one=entry),
        attempts=[asdict(y) for y in attempts.listed(s, x, w.id)],
    )


@router.post("/{entry}/attempts", status_code=204)
def add_attempt(entry: str, s: Db, user: CurrentUser, w: EditWorkspace, body: AttemptIn):
    x = case_for(s, user, w, entry)
    if x.updated_at != body.seen:
        raise HTTPException(409, "The case has changed. Read it again before you report a result.")
    attempts.add(s, user, w.id, x, body.result, body.where, body.done)
    s.commit()


@router.delete("/{entry}/attempts/{attempt}", status_code=204)
def take_back_attempt(entry: str, attempt: str, s: Db, user: CurrentUser, w: EditWorkspace):
    attempts.take_back(s, w.id, entry, attempt)
    s.commit()


@router.put("/{entry}/opinion", status_code=204)
def opinion(entry: str, s: Db, user: CurrentUser, w: OpenWorkspace, body: Opinion):
    """What an expert says about the text. Others may share it already, so this is not the same as
    an approval."""
    x = item_for(s, user, w, entry)
    if not is_expert(s, user):
        raise HTTPException(403, "Administrators name the experts in the organization policy.")
    if s.scalar(select(Knowledge.added_by_id).where(Knowledge.id == entry)) == user.id:
        raise HTTPException(403, "Somebody else has to check what you have written.")
    if x.revision != body.revision:
        raise HTTPException(409, "Read the new revision before you check it.")
    if body.value is None:
        s.execute(delete(HubOpinion).filter_by(entry_id=entry, user_id=user.id))
    elif why := body.why.strip():
        s.merge(HubOpinion(entry_id=entry, user_id=user.id, seen=x.seen, right=body.value, why=why,
                           at=utcnow()))  # fmt: skip
    else:
        raise HTTPException(400, "Say for which vehicles and versions it is right, or what is "
                                 "wrong.")  # fmt: skip
    s.commit()
