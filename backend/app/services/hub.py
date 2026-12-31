"""Live tenant catalog. Local Knowledge APIs keep their workspace access checks."""

import hashlib
import json
from collections import defaultdict
from collections.abc import Collection
from dataclasses import dataclass, field

from sqlalchemy import Select, case, func, select
from sqlalchemy.orm import Session

from app.domain.models import (
    Analysis,
    HubCheck,
    HubDecision,
    HubPolicy,
    HubVote,
    KeptAnalysis,
    Knowledge,
    KnowledgeKind,
    KnowledgePart,
    KnowledgeState,
    Measurement,
    Outcome,
    SystemRole,
    User,
    Workspace,
)
from app.services import knowledge, publication, roles

MODES = ("auto", "review", "local")
PREFIX = "hub-"  # before the ID of an entry of another team, wherever both can be meant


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
    recordings: int = 0  # in so many different ones, people have confirmed the cause
    # What limits the sharing, see publication.py. Only for those who can change or approve it
    findings: list[dict] = field(default_factory=list)

    def priority(self, context):
        """Votes say that a text was useful, not that it is true. So they can bring an entry before
        others with the same evidence, but never one that nobody has confirmed before one with a
        confirmed cause."""
        overlap = sum(matches(self.labels, [x]) for x in context)
        votes = (self.useful - self.failed) / (2 + self.useful + self.failed)
        return min(overlap, 4) + EVIDENCE[min(self.recordings, 2)] + VOTES * votes


# Nobody has confirmed the cause, in one recording, or in several that are independent
EVIDENCE = (0, 1, 1.5)
VOTES = 0.4  # both ends together are less than one step above


def catalog(
    s: Session, user: User, space: str, *, manage=False, one=None, elsewhere=False
) -> dict[str, Item]:
    """Filter before indexing, scoring, counting, or traversing related entries. `elsewhere`: not
    those of this workspace."""
    if not member(user):
        return {}
    policy = s.get(HubPolicy, user.tenant_id)
    k, w, c = Knowledge, Workspace, HubCheck
    where = [
        User.tenant_id == user.tenant_id,
        w.trashed_at.is_(None),
        k.kind != KnowledgeKind.SKILL,
        k.outdated.is_(False),
        k.state == KnowledgeState.READY,
    ]
    if one:
        where.append(k.id == one)
    if elsewhere:
        where.append(w.id != space)
    if not manage:
        where.append(k.sharing.in_(("auto", "review")))

    def of_these(*columns):
        rows = select(*columns).select_from(k).join(w, k.workspace_id == w.id)
        return rows.join(User, w.owner_id == User.id).where(*where)

    rows = s.execute(
        of_these(
            k.id, k.title, k.kind, k.tags, k.domain, k.sharing, k.updated_at, k.size,
            k.details[knowledge.UNREAD].as_boolean(), k.workspace_id,
            c.seen, c.version, c.found,
        )
        .outerjoin(c, c.entry_id == k.id)
        .order_by(k.updated_at.desc(), k.id)
    ).all()  # fmt: skip
    # After the entries, so that none is there without the limits of its workspace.
    spaces = select(w.id, w.hub_context).join(User, w.owner_id == User.id)
    spaces = spaces.where(User.tenant_id == user.tenant_id)
    contexts = {i: x or {} for i, x in s.execute(spaces)}
    terms = publication.terms_of(policy)
    current = publication.version(terms)
    # Those that stay local whatever is in them do not have to be checked.
    old = [
        (x.id, x.size)
        for x in rows
        if x.sharing != "local" and (x.seen != x.updated_at or x.version != current)
    ]
    checked = publication.missing(s, old, terms, every=bool(one)) if old else {}
    rules, version = (policy.rules, policy.version) if policy else ((), None)
    known: dict[tuple, tuple[str, list[dict]]] = {}  # many entries have the same labels

    def limit(base: str, labels: list[str], found: list[dict]) -> tuple[str, list[dict]]:
        key = base, tuple(labels), tuple(sorted({(x["kind"], x["mode"]) for x in found}))
        if key not in known:
            also = publication.in_labels(labels, terms)
            every = [*found, *also]
            least = max((base, *(x["mode"] for x in every)), key=MODES.index)
            # So a rule can be stricter about what was found: contains=Password
            has = [*labels, *(f"contains={x['kind']}" for x in every)]
            known[key] = effect(least, has, rules), also
        mode, also = known[key]
        return mode, [*found, *also]

    candidates = {}
    for x in rows:
        if (context := contexts.get(x.workspace_id)) is None:
            continue
        kind, shared = x.kind, x.sharing != "local"
        unread, local = x[8], x.workspace_id == space
        labels = list(
            dict.fromkeys(
                [
                    *context.get("labels", []),
                    *x.tags,
                    f"kind={kind}",
                    *([f"domain={x.domain}"] if x.domain else []),
                ]
            )
        )
        base = max(
            x.sharing,
            context.get("mode", "auto"),
            "review" if unread or kind == KnowledgeKind.DOCUMENT else "auto",
            key=MODES.index,
        )
        found = checked[x.id] if x.id in checked else x.found or []
        state, found = limit(base, labels, found if shared else [])
        if state == "local" and not (manage and local):
            continue
        data = [user.tenant_id, x.id, x.updated_at.isoformat(), context, labels, x.sharing, version]
        revision = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
        trust = (
            "Unchecked AI text" if unread else "Reported case" if kind == "case" else "Contributed"
        )
        candidates[x.id] = Item(
            x.id,
            x.title,
            kind,
            labels,
            revision,
            state,
            trust,
            local,
            findings=found if shared else [],
        )
    if not candidates:
        return {}
    mine = of_these(k.id)  # and not their IDs: there can be more than a statement can have
    d = HubDecision
    decisions = select(d.entry_id, d.revision, d.approved).where(d.entry_id.in_(mine))
    for i, revision, approved in s.execute(decisions.order_by(d.decided_at)):
        if not (item := candidates.get(i)):
            continue
        if item.revision == revision and item.state != "local":
            item.state = "published" if approved else "rejected"
        elif not approved and item.state == "auto":
            # Editing a rejected article cannot silently publish it.
            item.state = "review"
    visible = {}
    for item in candidates.values():
        if item.state == "auto":
            item.state = "published"
        if item.state == "published" or (manage and (item.local or roles.is_admin(user))):
            visible[item.id] = item
    for i, recordings in _confirmed(s, mine).items():
        if item := visible.get(i):
            item.confirmed, item.recordings = True, len(recordings)
            how = f"in {len(recordings)} recordings" if len(recordings) > 1 else "cause"
            item.validation = f"Confirmed {how} · {item.validation}"
    v = HubVote
    useful = func.sum(case((v.useful, 1), else_=0))
    votes = select(v.entry_id, v.revision, func.count(), useful).where(v.entry_id.in_(mine))
    for i, revision, n, good in s.execute(votes.group_by(v.entry_id, v.revision)):
        if (item := visible.get(i)) and item.revision == revision:
            item.useful, item.failed = good, n - good
    own = select(v.entry_id, v.revision, v.useful).where(v.user_id == user.id)
    for i, revision, good in s.execute(own.where(v.entry_id.in_(mine))):
        if (item := visible.get(i)) and item.revision == revision:
            item.vote = good
    return visible


def _confirmed(s: Session, entries: Select) -> dict[str, set[str]]:
    """In which recordings people have confirmed the cause of a case. The same file counts once,
    however often it was uploaded, and also when it was deleted since."""
    a, x, m = Analysis, KeptAnalysis, Measurement
    here = select(a.case_id, func.coalesce(m.fingerprint, m.id)).join(m, m.id == a.measurement_id)
    here = here.where(a.outcome == Outcome.CONFIRMED, a.test_id.is_(None), a.case_id.in_(entries))
    gone = select(x.case_id, func.coalesce(x.fingerprint, x.id))
    gone = gone.where(x.outcome == Outcome.CONFIRMED, x.outdated.is_(False), x.case_id.in_(entries))
    found = defaultdict(set)
    for rows in (here, gone):
        for i, recording in s.execute(rows):
            found[i].add(recording)
    return found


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


def _belongs(s: Session, user: User | None, space: str | None) -> bool:
    if not user or not space or not member(user):
        return False
    w = s.get(Workspace, space)
    return bool(w and w.owner.tenant_id == user.tenant_id)


def external(s: Session, user: User | None, space: str | None) -> dict[str, Item]:
    if not _belongs(s, user, space):
        return {}
    return catalog(s, user, space, elsewhere=True)


def may_read(s: Session, user: User | None, space: str | None, entry: str) -> Item | None:
    """One that another team has published, if it still is. Access is checked at each call."""
    if not _belongs(s, user, space):
        return None
    return catalog(s, user, space, one=entry, elsewhere=True).get(entry)


def passages_of(s: Session, entry: str, most: int) -> list[KnowledgePart]:
    """All that others get of an entry: never its recording, its steps or who has written it"""
    p = KnowledgePart
    return list(s.scalars(select(p).where(p.knowledge_id == entry).order_by(p.number).limit(most)))
