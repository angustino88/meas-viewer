"""Live tenant catalog. Local Knowledge APIs keep their workspace access checks."""

import hashlib
import json
from collections import defaultdict
from collections.abc import Collection
from copy import copy
from dataclasses import asdict, dataclass, field
from datetime import datetime

from sqlalchemy import Select, Text, case, cast, func, literal_column, select
from sqlalchemy.orm import Session

from app.domain.models import (
    Analysis,
    FixResult,
    HubCheck,
    HubDecision,
    HubOpinion,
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
from app.knowledge import attempts, entries, publication
from app.processing import reranking
from app.services import roles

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
    recordings: int = 0  # in so many different ones, people have confirmed the cause
    level: int = 1  # how well it is proved, see LEVELS
    solved: int = 0  # other teams whose problem the fix has solved, and where it has not
    unsolved: int = 0
    own: str | None = None  # what became of it in the team that has written the case
    back: bool = False  # the problem came back, and nobody has looked at the case since
    right: bool | None = None  # what an expert says about this text, and None without one
    scope: str = ""  # where it is right, or what is wrong
    # What limits the sharing, see publication.py. Only for those who can change or approve it
    findings: list[dict] = field(default_factory=list)
    seen: datetime | None = None  # the date of its text. What people say is about this one
    space: str = ""  # its workspace, which others do not have to know

    def public(self, all_of_it: bool) -> dict:
        """What was found in the text is only for those who can approve or change it."""
        hidden = {"seen", "space"} | (set() if all_of_it or self.local else {"findings"})
        return {k: v for k, v in asdict(self).items() if k not in hidden}

    def priority(self, context):
        """Votes say that a text was useful, not that it is true. So they can bring an entry before
        others with the same evidence, but never one that nobody has confirmed before one with a
        confirmed cause. Whether a fix has helped says more than a vote. When the problem came
        back, it does not count for the case any more."""
        overlap = sum(matches(self.labels, [x]) for x in context)
        votes = _share(self.useful, self.failed)
        own = self.own is not None, self.own == FixResult.WORKED
        fixes = _share(self.solved + all(own), self.unsolved + (own == (True, False)))
        if self.back:
            fixes = min(fixes, 0)
        doubt = WRONG if self.right is False else 0
        return min(overlap, 4) + EVIDENCE[self.level] + FIXES * fixes + VOTES * votes - doubt


def _share(good: int, bad: int) -> float:
    """From -1 to 1. One voice alone says little."""
    return (good - bad) / (2 + good + bad)


# How well an entry is proved. Only the last one is about what a person thinks, and it needs an
# expert who has read this text.
LEVELS = (
    "Unchecked AI text",
    "Written down",
    "Shown by signals",
    "Cause confirmed",
    "Confirmed in several recordings",
    "Checked by an expert",
)
EVIDENCE = (0, 0.4, 0.8, 1.3, 1.8, 2.3)
VOTES = 0.15  # both ends together are less than each step above
FIXES = 0.4  # up to one step more or less, because somebody has tried it
WRONG = 1  # an expert says that it is not right


class Catalog(dict[str, Item]):
    """`stamp`: the same as long as everything is the same that decides who can read what. None: it
    is not known"""

    stamp: str | None = None


def catalog(
    s: Session, user: User, space: str, *, manage=False, one=None, elsewhere=False
) -> Catalog:
    """Filter before indexing, scoring, counting, or traversing related entries. `elsewhere`: not
    those of this workspace."""
    found = Catalog()
    if not member(user):
        return found
    reads = _reads(user.tenant_id, one, manage)
    if manage or one:
        items = _evaluated(s, user.tenant_id, reads, every=bool(one))
    else:
        items, stamp = _kept(s, user.tenant_id, reads)
        found.stamp = stamp and f"{stamp} {space if elsewhere else ''}"
    admin = roles.is_admin(user)
    for x in items.values():
        local = x.space == space
        if x.state == "published" and local and elsewhere:
            continue
        # What stays local is only for its workspace, and what waits also for administrators.
        if x.state == "published" or (manage and (local or (admin and x.state != "local"))):
            found[x.id] = item = copy(x)
            item.local = local
    v = HubVote
    own = select(v.entry_id, v.revision, v.useful).where(v.user_id == user.id)
    for i, revision, good in s.execute(own.where(v.entry_id == one) if one else own):
        if (item := found.get(i)) and item.revision == revision:
            item.vote = good
    return found


# Per tenant: the stamp and what was published then. Only in memory
_published: dict[str, tuple[str, dict[str, Item]]] = {}
MOST_TENANTS = 4


def _kept(s: Session, tenant: str, reads: dict[str, Select]) -> tuple[dict[str, Item], str | None]:
    """To evaluate the rules for all entries takes longer than any search. So PostgreSQL first makes
    a checksum of all rows that would be read, with the same statements, and only if one of them
    has changed since, they are read. So nothing that was withdrawn is found, and no code that
    changes something has to know about this."""
    if s.get_bind().dialect.name != "postgresql":
        return _evaluated(s, tenant, reads), None
    stamp, before = _stamp(s, *reads.values()), _published.get(tenant)
    if before is not None and before[0] == stamp:
        return before[1], stamp
    items = _evaluated(s, tenant, reads)
    items = {i: x for i, x in items.items() if x.state == "published"}
    # Something can have changed meanwhile, and even back again.
    if _stamp(s, *reads.values()) != stamp:
        return items, None
    if tenant not in _published and len(_published) >= MOST_TENANTS:
        _published.clear()
    _published[tenant] = stamp, items
    return items, stamp


def _stamp(s: Session, *reads: Select) -> str:
    """A checksum of all rows of these statements, made by PostgreSQL"""
    sums = []
    for x in reads:
        row = x.order_by(None).subquery("x")
        each = func.hashtextextended(cast(literal_column("x"), Text), 0)
        both = select(func.concat(func.count(), " ", func.sum(each))).select_from(row)
        sums.append(both.scalar_subquery())
    return " ".join(s.execute(select(*sums)).one())


def _reads(tenant: str, one: str | None, manage: bool) -> dict[str, Select]:
    """Everything that decides who can read which entry, and in which order they come"""
    k, w, c, d, v = Knowledge, Workspace, HubCheck, HubDecision, HubVote
    where = [
        User.tenant_id == tenant,
        w.trashed_at.is_(None),
        k.kind != KnowledgeKind.SKILL,
        k.outdated.is_(False),
        k.state == KnowledgeState.READY,
    ]
    if one:
        where.append(k.id == one)
    if not manage:
        where.append(k.sharing.in_(("auto", "review")))

    def of_these(*columns):
        rows = select(*columns).select_from(k).join(w, k.workspace_id == w.id)
        return rows.join(User, w.owner_id == User.id).where(*where)

    mine = of_these(k.id)  # and not their IDs: there can be more than a statement can have
    rows = of_these(
        k.id, k.title, k.kind, k.tags, k.domain, k.sharing, k.updated_at, k.size,
        k.details[entries.UNREAD].as_boolean().label("unread"), k.workspace_id,
        c.seen, c.version, c.found, k.evidence.is_not(None).label("shown"),
    )  # fmt: skip
    p, e = HubPolicy, HubOpinion
    spaces = select(w.id, w.hub_context).join(User, w.owner_id == User.id)
    here, gone = _confirmations(mine)
    useful = func.sum(case((v.useful, 1), else_=0)).label("useful")
    votes = select(v.entry_id, v.revision, func.count().label("n"), useful)
    return {
        "policy": select(p.version, p.rules, p.terms, p.experts).where(p.tenant == tenant),
        "entries": rows.outerjoin(c, c.entry_id == k.id).order_by(k.updated_at.desc(), k.id),
        # After the entries, so that none is there without the limits of its workspace.
        "spaces": spaces.where(User.tenant_id == tenant),
        "decisions": select(d.entry_id, d.revision, d.approved, d.decided_at)
        .where(d.entry_id.in_(mine))
        .order_by(d.decided_at),
        "here": here,
        "gone": gone,
        "votes": votes.where(v.entry_id.in_(mine)).group_by(v.entry_id, v.revision),
        "attempts": attempts.reads(mine),
        "opinions": select(e.entry_id, e.seen, e.right, e.why, e.user_id, e.at)
        .where(e.entry_id.in_(mine))
        .order_by(e.at),
    }


def _evaluated(
    s: Session, tenant: str, reads: dict[str, Select], every: bool = False
) -> dict[str, Item]:
    """All entries with their state: published, review, rejected or local. `every`: also a large
    text is checked now for what is confidential."""
    policy = s.execute(reads["policy"]).one_or_none()
    rows = s.execute(reads["entries"]).all()
    contexts = {i: x or {} for i, x in s.execute(reads["spaces"])}
    terms = publication.terms_of(policy)
    current = publication.version(terms)
    # Those that stay local whatever is in them do not have to be checked.
    old = [
        (x.id, x.size)
        for x in rows
        if x.sharing != "local" and (x.seen != x.updated_at or x.version != current)
    ]
    checked = publication.missing(s, old, terms, every=every) if old else {}
    rules, version = (policy.rules, policy.version) if policy else ((), None)
    known: dict[tuple, tuple[str, list[dict]]] = {}  # many entries have the same labels

    def limit(base: str, labels: list[str], found: list[dict]) -> tuple[str, list[dict]]:
        key = base, tuple(labels), tuple(sorted({(x["kind"], x["mode"]) for x in found}))
        if key not in known:
            also = publication.in_labels(labels, terms)
            limits = [*found, *also]
            least = max((base, *(x["mode"] for x in limits)), key=MODES.index)
            # So a rule can be stricter about what was found: contains=Password
            has = [*labels, *(f"contains={x['kind']}" for x in limits)]
            known[key] = effect(least, has, rules), also
        mode, also = known[key]
        return mode, [*found, *also]

    items: dict[str, Item] = {}
    for x in rows:
        if (context := contexts.get(x.workspace_id)) is None:
            continue
        shared = x.sharing != "local"
        labels = [*context.get("labels", []), *x.tags, f"kind={x.kind}"]
        labels = list(dict.fromkeys(labels + ([f"domain={x.domain}"] if x.domain else [])))
        base = max(
            x.sharing,
            context.get("mode", "auto"),
            "review" if x.unread or x.kind == KnowledgeKind.DOCUMENT else "auto",
            key=MODES.index,
        )
        found = checked[x.id] if x.id in checked else x.found or []
        state, found = limit(base, labels, found if shared else [])
        data = [tenant, x.id, x.updated_at.isoformat(), context, labels, x.sharing, version]
        trust = "Unchecked AI text" if x.unread else "Contributed"
        if x.kind == KnowledgeKind.CASE and not x.unread:
            trust = "Shown by signals" if x.shown else "Reported case"
        items[x.id] = Item(
            x.id,
            x.title,
            x.kind,
            labels,
            hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest(),
            state,
            trust,
            False,
            findings=found if shared else [],
            level=0 if x.unread else 2 if x.shown else 1,
            seen=x.updated_at,
            space=x.workspace_id,
        )
    if not items:
        return items
    for i, revision, approved, _ in s.execute(reads["decisions"]):
        if not (item := items.get(i)) or item.state == "local":
            continue
        if item.revision == revision:
            item.state = "published" if approved else "rejected"
        elif not approved and item.state == "auto":
            # Editing a rejected article cannot silently publish it.
            item.state = "review"
    for item in items.values():
        if item.state == "auto":
            item.state = "published"
    for i, recordings in _by_case(s, reads["here"], reads["gone"]).items():
        if item := items.get(i):
            item.confirmed, item.recordings = True, len(recordings)
            item.level = 4 if len(recordings) > 1 else 3
            how = f"in {len(recordings)} recordings" if len(recordings) > 1 else "cause"
            item.validation = f"Confirmed {how} · {item.validation}"
    for i, revision, n, good in s.execute(reads["votes"]):
        if (item := items.get(i)) and item.revision == revision:
            item.useful, item.failed = good, n - good
    _what_people_say(s, items, reads, policy.experts if policy else ())
    return items


def _what_people_say(
    s: Session, items: dict[str, Item], reads: dict[str, Select], experts: Collection[str]
) -> None:
    """Of the text as it is now: the fixes that others have tried, and those who are experts now"""
    tried = defaultdict(list)
    for x in s.execute(reads["attempts"]):
        tried[x.entry_id].append(x)
    for i, rows in tried.items():
        if item := items.get(i):
            found = attempts.became(rows, item.space, item.seen)
            item.solved, item.unsolved = found.solved, found.unsolved
            item.own, item.back = found.own, found.back
    for i, seen, right, why, by, _ in s.execute(reads["opinions"]):
        # When two experts do not agree, nobody has settled it.
        if by in experts and (item := items.get(i)) and item.seen == seen:
            if item.right is not False:
                item.right, item.scope = right, why
    for item in items.values():
        if item.right:
            item.level, item.validation = 5, f"Checked by an expert · {item.validation}"
        elif item.right is False:
            item.validation = f"An expert says that it is wrong · {item.validation}"


def _confirmations(entries: Select) -> tuple[Select, Select]:
    a, x, m = Analysis, KeptAnalysis, Measurement
    recording = func.coalesce(m.fingerprint, m.id).label("recording")
    here = select(a.case_id, recording).join(m, m.id == a.measurement_id)
    here = here.where(a.outcome == Outcome.CONFIRMED, a.test_id.is_(None), a.case_id.in_(entries))
    gone = select(x.case_id, func.coalesce(x.fingerprint, x.id).label("recording"))
    gone = gone.where(x.outcome == Outcome.CONFIRMED, x.outdated.is_(False), x.case_id.in_(entries))
    return here, gone


def _by_case(s: Session, *reads: Select) -> dict[str, set[str]]:
    found = defaultdict(set)
    for rows in reads:
        for i, recording in s.execute(rows):
            found[i].add(recording)
    return found


def confirmed_in(s: Session, entries: Select) -> dict[str, set[str]]:
    """In which recordings people have confirmed the cause of a case. The same file counts once,
    however often it was uploaded, and also when it was deleted since."""
    return _by_case(s, *_confirmations(entries))


def search(
    s: Session,
    space: str,
    text: str,
    items: dict[str, Item],
    context: Collection[str],
    domain: str | None = None,
    most: int = 20,
    tags: Collection[str] = (),
) -> list[entries.Hit]:
    if not items:
        return []
    key = _key(s, space, text, items, context, domain, most, tags)
    if key and (before := _searched.get(key)):
        found = [_hit(s, *x) for x in before]
        if all(found):
            return found
    missed = reranking.missed
    hits = entries.search(
        s, space, text, most * 3, tags=tags, for_ai=True, domain=domain, eligible=list(items),
        again=True,
    )  # fmt: skip
    ids = entries.named_in(text)

    def score(pair):
        index, hit = pair
        named = hit.part.heading.casefold() in ids and hit.entry.details.get(entries.REQUIREMENTS)
        return (bool(named), items[hit.entry.id].priority(context) * 2 - index)

    best = [hit for _, hit in sorted(enumerate(hits), key=score, reverse=True)[:most]]
    if key and reranking.missed == missed:
        if len(_searched) >= MOST_SEARCHED:
            _searched.clear()
        _searched[key] = [(x.entry.id, x.part.number, x.unsure) for x in best]
    return best


# The passages that were found, by all that decides which ones they are. Only in memory
_searched: dict[tuple, list[tuple[str, int, bool]]] = {}
MOST_SEARCHED = 500


def _key(s: Session, space: str, text: str, items: dict[str, Item], context, domain, most, tags):
    """None: it has to be searched again. That is also so while passages wait for their vectors,
    because they are found by more words later."""
    p = KnowledgePart
    if not (stamp := getattr(items, "stamp", None)):
        return None
    if s.scalar(select(p.number).where(p.embedding.is_(None)).limit(1)) is not None:
        return None
    # Whether a requirement is rejected can change without its entry.
    states = _stamp(s, select(p.knowledge_id, p.number, p.state).where(p.state.is_not(None)))
    return stamp, states, space, text, tuple(context), domain, most, tuple(tags), reranking.there()


def _hit(s: Session, entry: str, number: int, unsure: bool) -> entries.Hit | None:
    x, part = s.get(Knowledge, entry), s.get(KnowledgePart, (entry, number))
    return entries.Hit(x, part, unsure) if x and part else None


def _belongs(s: Session, user: User | None, space: str | None) -> bool:
    if not user or not space or not member(user):
        return False
    w = s.get(Workspace, space)
    return bool(w and w.owner.tenant_id == user.tenant_id)


def external(s: Session, user: User | None, space: str | None) -> Catalog:
    if not _belongs(s, user, space):
        return Catalog()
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
