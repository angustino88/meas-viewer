"""Looks for confidential text in what somebody wants to share with other teams.

It reads what they would get: the title, the tags, and all passages. What it finds never deletes or
changes anything, it only limits the sharing: an administrator has to look at it first, or it stays
in its workspace. See processing/sensitive.py for what it knows.

The result is kept with the time of the text and the version of the rules, because a document can
have thousands of passages. As long as a text was not checked, nobody else gets it without a person
who has read it. So a change is never visible before its check, and no code that changes an entry
has to think of it.
"""

import hashlib
import json
import logging
import time
from collections import defaultdict
from collections.abc import Collection, Iterable, Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import session_scope
from app.domain.models import (
    HubCheck,
    HubPolicy,
    Knowledge,
    KnowledgeKind,
    KnowledgePart,
    KnowledgeState,
    User,
    Workspace,
)
from app.processing import sensitive

log = logging.getLogger(__name__)

AT_ONCE = 300_000  # letters that a request checks itself. The rest waits for the worker
MOST_KEPT = 30  # of an entry: a person has to read it anyway
READ = 50  # entries of one transaction
WAITS = {"kind": "Not checked yet", "mode": sensitive.REVIEW, "text": "", "part": None}

Terms = tuple[tuple[str, str], ...]


def terms_of(policy: HubPolicy | None) -> Terms:
    return tuple((x["text"], x["mode"]) for x in policy.terms) if policy else ()


def version(terms: Terms) -> str:
    given = json.dumps([sensitive.VERSION, sorted(terms)])
    return hashlib.sha256(given.encode()).hexdigest()


def in_labels(labels: Iterable[str], terms: Terms) -> list[dict]:
    """Of the workspace or the domain. They can change without the entry."""
    return [_told(x, None) for x in sensitive.find("\n".join(labels), terms)]


def check(s: Session, ids: Collection[str], terms: Terms) -> dict[str, list[dict]]:
    """What is in these entries, and in which passage. What limits most comes first."""
    found: dict[str, dict[sensitive.Found, int | None]] = defaultdict(dict)
    about = select(Knowledge.id, Knowledge.title, Knowledge.tags).where(Knowledge.id.in_(ids))
    for i, title, tags in s.execute(about):
        found[i] = dict.fromkeys(sensitive.find("\n".join([title, *tags]), terms))
    p = KnowledgePart
    texts = select(p.knowledge_id, p.number, p.heading, p.text).where(p.knowledge_id.in_(ids))
    texts = texts.order_by(p.knowledge_id, p.number).execution_options(yield_per=500)
    for i, number, heading, text in s.execute(texts):
        for x in sensitive.find(f"{heading}\n{text}", terms):
            found[i].setdefault(x, number)
    return {
        i: [
            _told(x, part)
            for x, part in sorted(of.items(), key=lambda y: y[0].mode != sensitive.LOCAL)
        ][:MOST_KEPT]
        for i, of in found.items()
    }


def _told(x: sensitive.Found, part: int | None) -> dict:
    return {"kind": x.kind, "mode": x.mode, "text": x.text, "part": part}


def missing(
    s: Session, waiting: Sequence[tuple[str, int]], terms: Terms, every: bool = False
) -> dict[str, list[dict]]:
    """For a request: of entries without a check, with their number of letters. The small ones are
    checked now. Of the others, only that nobody has checked them."""
    now, room = [], AT_ONCE
    for i, size in waiting:
        if every or size <= room:
            now.append(i)
            room -= size
    found = check(s, now, terms) if now else {}
    return {i: found.get(i, [WAITS]) for i, _ in waiting}


def fill(seconds: float = 20) -> None:
    """The worker: checks what is shared and has changed, or for which there are other rules."""
    deadline = time.monotonic() + seconds
    with session_scope() as s:
        known = {x.tenant: terms_of(x) for x in s.scalars(select(HubPolicy))}
        shared = select(User.tenant_id).join(Workspace, Workspace.owner_id == User.id).distinct()
        tenants = list(s.scalars(shared))
    for tenant in tenants:
        while time.monotonic() < deadline and _some(tenant, known.get(tenant, ())):
            pass


def _some(tenant: str, terms: Terms) -> bool:
    k, now = Knowledge, version(terms)
    with session_scope() as s:
        rows = s.execute(
            select(k.id, k.updated_at)
            .join(Workspace, k.workspace_id == Workspace.id)
            .join(User, Workspace.owner_id == User.id)
            .outerjoin(HubCheck, HubCheck.entry_id == k.id)
            .where(
                User.tenant_id == tenant,
                k.sharing != "local",
                k.kind != KnowledgeKind.SKILL,
                k.state == KnowledgeState.READY,
                k.outdated.is_(False),
                HubCheck.entry_id.is_(None)
                | (HubCheck.seen != k.updated_at)
                | (HubCheck.version != now),
            )
            .order_by(k.id)
            .limit(READ)
        ).all()
        if not rows:
            return False
        # The time was read before the texts: if one changes meanwhile, it is checked again.
        found = check(s, [i for i, _ in rows], terms)
        for i, at in rows:
            if i in found:
                s.merge(HubCheck(entry_id=i, seen=at, version=now, found=found[i] or None))
    return True
