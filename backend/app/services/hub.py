"""Live tenant catalog. Local Knowledge APIs keep their workspace access checks."""

import hashlib
import json
from collections.abc import Collection
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.models import (
    Analysis,
    HubDecision,
    HubPolicy,
    HubVote,
    KeptAnalysis,
    Knowledge,
    KnowledgeKind,
    KnowledgeState,
    Outcome,
    SystemRole,
    User,
    Workspace,
)
from app.services import knowledge, roles

MODES = ("auto", "review", "local")


def member(user: User) -> bool:
    return user.active and roles.role_of(user) != SystemRole.VISITOR


def matches(labels: Collection[str], selectors: Collection[str]) -> bool:
    paths = {x.strip().casefold() for x in labels}
    return all(
        any(x == y or x.startswith(y + "/") for x in paths)
        for y in (v.strip().casefold() for v in selectors)
    )


def effect(mode, labels, rules):
    effects = [mode, *(r["mode"] for r in rules if matches(labels, r["labels"]))]
    return max(effects, key=MODES.index)


@dataclass
class Item:
    id: str
    title: str
    kind: str
    labels: list[str]
    revision: str
    state: str
    validation: str
    local: bool
    useful: int = 0
    failed: int = 0
    vote: bool | None = None
    confirmed: bool = False

    def priority(self, context):
        overlap = sum(matches(self.labels, [x]) for x in context)
        return (
            min(overlap, 4)
            + int(self.confirmed)
            + (self.useful - self.failed) / (2 + self.useful + self.failed)
        )


def catalog(s: Session, user: User, space: str, *, manage=False, one=None) -> dict[str, Item]:
    """Filter before indexing, scoring, counting, or traversing related entries."""
    if not member(user):
        return {}
    policy = s.get(HubPolicy, user.tenant_id)
    k, w = Knowledge, Workspace
    stmt = (
        select(
            k.id,
            k.title,
            k.kind,
            k.tags,
            k.domain,
            k.sharing,
            k.updated_at,
            k.details[knowledge.UNREAD].as_boolean(),
            w.id,
            w.hub_context,
        )
        .join(w, k.workspace_id == w.id)
        .join(User, w.owner_id == User.id)
        .where(
            User.tenant_id == user.tenant_id,
            w.trashed_at.is_(None),
            k.kind != KnowledgeKind.SKILL,
            k.outdated.is_(False),
            k.state == KnowledgeState.READY,
        )
        .order_by(k.updated_at.desc(), k.id)
    )
    if one:
        stmt = stmt.where(k.id == one)
    if not manage:
        stmt = stmt.where(k.sharing.in_(("auto", "review")))
    candidates = {}
    for i, title, kind, tags, domain, mode, at, unread, origin, settings in s.execute(stmt):
        context = settings or {}
        labels = list(
            dict.fromkeys(
                [
                    *context.get("labels", []),
                    *tags,
                    f"kind={kind}",
                    *([f"domain={domain}"] if domain else []),
                ]
            )
        )
        base = max(
            mode or "local",
            context.get("mode", "auto"),
            "review" if unread or kind == KnowledgeKind.DOCUMENT else "auto",
            key=MODES.index,
        )
        state = effect(base, labels, policy.rules if policy else [])
        if state == "local" and not (manage and origin == space):
            continue
        data = [user.tenant_id, i, at.isoformat(), context, labels, mode, policy and policy.version]
        revision = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
        trust = (
            "Unchecked AI text" if unread else "Reported case" if kind == "case" else "Contributed"
        )
        candidates[i] = Item(i, title, kind, labels, revision, state, trust, origin == space)
    if not candidates:
        return {}
    decisions = select(HubDecision).where(HubDecision.entry_id.in_(candidates.keys()))
    for d in s.scalars(decisions.order_by(HubDecision.decided_at)):
        item = candidates[d.entry_id]
        if item.revision == d.revision and item.state != "local":
            item.state = "published" if d.approved else "rejected"
        elif not d.approved and item.state == "auto":
            # Editing a rejected article cannot silently publish it.
            item.state = "review"
    visible = {}
    for item in candidates.values():
        if item.state == "auto":
            item.state = "published"
        if item.state == "published" or (manage and (item.local or roles.is_admin(user))):
            visible[item.id] = item
    cases = [i for i, x in visible.items() if x.kind == KnowledgeKind.CASE]
    if cases:
        for answer in (Analysis, KeptAnalysis):
            confirmed = select(answer.case_id).where(
                answer.case_id.in_(cases), answer.outcome == Outcome.CONFIRMED
            )
            if answer is Analysis:
                confirmed = confirmed.where(Analysis.test_id.is_(None))
            else:
                confirmed = confirmed.where(KeptAnalysis.outdated.is_(False))
            for entry in s.scalars(confirmed.distinct()):
                item = visible[entry]
                item.confirmed = True
                item.validation = "Confirmed cause · " + item.validation
    if visible:
        for v in s.scalars(select(HubVote).where(HubVote.entry_id.in_(visible.keys()))):
            item = visible[v.entry_id]
            if v.revision == item.revision:
                item.useful += int(v.useful)
                item.failed += int(not v.useful)
                if v.user_id == user.id:
                    item.vote = v.useful
    return visible


def search(
    s: Session,
    space: str,
    text: str,
    items: dict[str, Item],
    context: Collection[str],
    domain: str | None = None,
    most: int = 20,
    tags: Collection[str] = (),
) -> list[knowledge.Hit]:
    if not items:
        return []
    hits = knowledge.search(
        s, space, text, most * 3, tags=tags, for_ai=True, domain=domain, eligible=list(items)
    )
    ids = knowledge.named_in(text)

    def score(pair):
        index, hit = pair
        named = hit.part.heading.casefold() in ids and hit.entry.details.get(knowledge.REQUIREMENTS)
        return (bool(named), items[hit.entry.id].priority(context) * 2 - index)

    return [hit for _, hit in sorted(enumerate(hits), key=score, reverse=True)[:most]]


def external(s: Session, user: User | None, space: str | None) -> dict[str, Item]:
    if not user or not space or not member(user):
        return {}
    w = s.get(Workspace, space)
    if not w or w.owner.tenant_id != user.tenant_id:
        return {}
    return {i: x for i, x in catalog(s, user, space).items() if not x.local}
