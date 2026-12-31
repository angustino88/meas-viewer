"""How well the knowledge works: numbers for a workspace, or for the whole organization.

They count problems, and never people: who has asked, confirmed or voted is not in them, because
nobody would say any more that an answer was wrong. Each share comes with what it was counted of. A
conversation is one problem, however many questions it has.
"""

import re
from collections import defaultdict
from collections.abc import Collection, Iterable
from datetime import datetime, timedelta
from statistics import median

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session, aliased

from app.domain.models import (
    Analysis,
    AnalysisState,
    Conflict,
    Gap,
    HubOutcome,
    HubVote,
    KeptAnalysis,
    Knowledge,
    KnowledgeKind,
    KnowledgeState,
    Measurement,
    Outcome,
    User,
    Workspace,
    utcnow,
)
from app.knowledge import conflicts, entries, hub
from app.knowledge.contract import GENERAL

OLD = timedelta(days=730)  # an entry that nobody has changed since should be read again
FIRST = 3  # causes of an answer that people really look at
_GERMAN = re.compile(
    r"[äöüß]|\b(?:der|das|und|oder|kein|mit|nicht|warum|wieso|wann|ist|beim|wird)\b", re.I
)
_VIETNAMESE = re.compile(r"[ăđơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ]", re.I)


def language(text: str) -> str:
    """Only what is certain by its letters or its most usual words"""
    if re.search("[\u3040-\u30ff]", text):
        return "Japanese"
    if re.search("[\u4e00-\u9fff]", text):
        return "Chinese"
    if _VIETNAMESE.search(text):
        return "Vietnamese"
    return "German" if _GERMAN.search(text) else "English and others"


def spaces_of(s: Session, tenant: str) -> list[str]:
    """All workspaces of the organization"""
    w = Workspace
    rows = select(w.id).join(User, User.id == w.owner_id)
    return list(s.scalars(rows.where(User.tenant_id == tenant, w.trashed_at.is_(None))))


def of(s: Session, spaces: Collection[str]) -> dict:
    problems = _problems(s, spaces)
    by_domain, by_language = defaultdict(list), defaultdict(list)
    for x in problems:
        by_domain[x["domain"]].append(x)
        by_language[x["language"]].append(x)
    entries, together = _entries(s, spaces)
    names = sorted(by_domain.keys() | entries.keys(), key=lambda x: (x == GENERAL, x))
    empty = dict.fromkeys(together, 0)
    return {
        "all": _counted(problems) | together,
        "domains": [
            {"name": x} | _counted(by_domain[x]) | entries.get(x, empty) for x in names
        ],
        "languages": [
            {"name": x} | _counted(some)
            for x, some in sorted(by_language.items(), key=lambda y: (-len(y[1]), y[0]))
        ],
        "contradictions": _contradictions(s, spaces),
    }  # fmt: skip


def _problems(s: Session, spaces: Collection[str]) -> list[dict]:
    """One for each conversation: what people have said, or else how it is after its last answer"""
    a, m, k = Analysis, Measurement, KeptAnalysis

    def columns(x: type[Analysis] | type[KeptAnalysis]) -> tuple:
        return (
            x.id, x.context["thread"].as_string().label("thread"), x.question, x.outcome, x.cause,
            x.created_at, x.confirmed_at, x.result["domain"].as_string().label("domain"),
        )  # fmt: skip

    live = (
        select(*columns(a), a.gap)
        .join(m, m.id == a.measurement_id)
        .where(
            m.workspace_id.in_(spaces), a.state == AnalysisState.DONE, a.test_id.is_(None),
            a.result.is_not(None),
        )
    )  # fmt: skip
    kept = select(*columns(k)).where(k.workspace_id.in_(spaces), k.outdated.is_(False))
    talks: dict[str, list] = defaultdict(list)
    for rows in (live, kept):
        for x in s.execute(rows):
            talks[x.thread or x.id].append(x)
    found = []
    for talk in talks.values():
        talk.sort(key=lambda x: x.created_at)
        right = next((x for x in talk if x.outcome == Outcome.CONFIRMED), None)
        last = right or talk[-1]
        found.append({
            "domain": next((x.domain for x in reversed(talk) if x.domain), GENERAL),
            "language": language(talk[0].question),
            "outcome": last.outcome or Outcome.OPEN,
            "cause": right.cause if right else None,
            "took": _hours(talk[0].created_at, right.confirmed_at) if right else None,
            "gap": any(getattr(x, "gap", None) in (Gap.NOTHING, Gap.WRONG) for x in talk),
        })  # fmt: skip
    return found


def _hours(begin: datetime, end: datetime | None) -> float | None:
    return None if end is None else max((end - begin).total_seconds(), 0) / 3600


def _counted(some: Iterable[dict]) -> dict:
    some = list(some)
    known = [x for x in some if x["outcome"] in (Outcome.CONFIRMED, Outcome.WRONG)]
    named = [x["cause"] for x in known if x["cause"] is not None]
    took = [x["took"] for x in some if x["took"] is not None]
    return {
        "problems": len(some),
        "known": len(known),  # people have said what it was, or that all causes were wrong
        "first": sum(n == 0 for n in named),
        "among_first": sum(n < FIRST for n in named),
        "gaps": sum(x["gap"] for x in some),
        "timed": len(took),
        "hours": round(median(took), 1) if took else None,
    }


def _entries(s: Session, spaces: Collection[str]) -> tuple[dict[str, dict], dict]:
    """By domain and together: how many there are, how well they are proved, and what they are
    good for"""
    k = Knowledge
    here = select(k.id).where(
        k.workspace_id.in_(spaces), k.state == KnowledgeState.READY, k.outdated.is_(False),
        k.kind != KnowledgeKind.SKILL,
    )  # fmt: skip
    rows = s.execute(
        select(
            k.id, k.kind, k.domain, k.sharing, k.updated_at, k.evidence.is_not(None).label("shown"),
            k.details[entries.UNREAD].as_boolean().label("unread"),
        ).where(k.id.in_(here))
    ).all()  # fmt: skip
    recordings = hub.confirmed_in(s, here)
    tried: dict[str, list[bool]] = defaultdict(list)
    o, v = HubOutcome, HubVote
    now = select(o.entry_id, o.solved).join(k, and_(k.id == o.entry_id, k.updated_at == o.seen))
    for i, solved in s.execute(now.where(o.entry_id.in_(here))):
        tried[i].append(solved)
    # A vote of the own team is no reuse, but nobody can tell from a vote where it came from.
    voted = set(s.scalars(select(v.entry_id).where(v.entry_id.in_(here), v.useful).distinct()))
    names = ("entries", "cases", "proved", "reproduced", "unread", "old", "shared", "used",
             "solved", "unsolved")  # fmt: skip
    found: dict[str, dict] = {}
    whole = dict.fromkeys(names, 0)
    old = utcnow() - OLD
    for x in rows:
        n = len(recordings.get(x.id, ()))
        one = {
            "entries": 1, "cases": x.kind == KnowledgeKind.CASE, "proved": bool(x.shown or n),
            "reproduced": n > 1, "unread": bool(x.unread), "old": x.updated_at < old,
            "shared": x.sharing != "local", "used": x.id in tried or x.id in voted,
            "solved": sum(tried[x.id]) if x.id in tried else 0,
            "unsolved": sum(not y for y in tried[x.id]) if x.id in tried else 0,
        }  # fmt: skip
        for of in (whole, found.setdefault(x.domain or GENERAL, dict.fromkeys(names, 0))):
            for name, value in one.items():
                of[name] += value
    return found, whole


def _contradictions(s: Session, spaces: Collection[str]) -> int:
    """That nobody has decided, between texts that are still the same"""
    c, a, b = Conflict, aliased(Knowledge), aliased(Knowledge)
    count = select(func.count()).select_from(c).join(a, a.id == c.a_id).join(b, b.id == c.b_id)
    return s.scalar(
        count.where(
            c.workspace_id.in_(spaces), c.note.is_(None), c.kind != conflicts.FITS,
            a.outdated.is_(False), b.outdated.is_(False),
            a.updated_at <= c.checked_at, b.updated_at <= c.checked_at,
        )
    ) or 0  # fmt: skip
