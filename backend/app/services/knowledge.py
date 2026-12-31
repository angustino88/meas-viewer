"""What a workspace knows about its vehicles, for everybody in it and for the assistant.

There are documents, cases that somebody has confirmed, rules, and terms. Each is cut into
passages, ranked by words and local multilingual embeddings. The file of a document is
not kept, only its text. A document can be a table of requirements: then each one is a passage, with
its ID as the heading, and `details` has how many there are. Skills are entries too, but the
assistant gets them another way, see skills.py.

A worker reads the documents one after the other, because a folder can have a thousand of them. The
rows of the entries are the queue: a message only says that something waits, so a lost one does no
harm (see `send_waiting`).
"""

import hashlib
import logging
import math
import re
import time
from collections import Counter
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from datetime import timedelta
from itertools import islice

from sqlalchemy import delete, func, insert, or_, select, update
from sqlalchemy.orm import Session, joinedload

from app.core.config import get_settings
from app.core.db import among, session_scope
from app.decoders import documents
from app.decoders.documents import InvalidDocument, Piece
from app.decoders.requirements import REJECTED
from app.domain.models import (
    Knowledge,
    KnowledgeKind,
    KnowledgePart,
    KnowledgeState,
    KnowledgeWord,
    Measurement,
    Status,
    utcnow,
)
from app.processing import passages
from app.services import (
    auto_checks,
    domains,
    evidence,
    extraction,
    fixes,
    hybrid,
    kept_analyses,
    requirement_status,
    ticket_export,
    ticket_groups,
)
from app.services.errors import ServiceError
from app.services.folders import clean_tags
from app.storage.local import LocalStorage, get_storage

log = logging.getLogger(__name__)

MOST = 5000  # in a workspace
MOST_LETTERS = 150_000_000  # of all together, about 60,000 pages
MOST_BYTES = 50_000_000  # of a file
MOST_TRIES = 3
READING = timedelta(minutes=20)  # then the worker has stopped, and another one tries it
AT_ONCE = 30  # seconds for documents. Then a worker looks for recordings, which come first
MOST_WORDS = 80  # of a search. A Chinese sentence has more of them than an English one
# How much a passage counts in a search for a domain: of an entry for all of them, and of others
FOR_ALL, OTHER = 0.75, 0.5
NEAR = 30  # of the best passages. Further down, one has little to do with the search
ALIKE = 0.4  # from 0 to 1: how much the words of two entries are the same, see `similar`
MOST_ALIKE = 3
OF_ENTRY = 2  # passages of the same entry that a search finds
OF_REQUIREMENTS = 5  # each one is something else
REQUIREMENTS = "requirements"  # in the details of a document: how many it has
TICKETS = "tickets"  # the same for an export of Jira, see ticket_export.py
MOST_IDS = 20  # of requirements, in one search
MOST_FITTING, MOST_NAMED = 5, 10  # requirements that a question gets at once: by words, and by IDs
# A word in more of the requirements than this part says nothing alone, such as "vehicle". Of only
# a few requirements, all can be about the same.
COMMON, FEW = 0.2, 50
OF_DRAFT = 0.5  # how much one counts for the assistant that nobody has approved yet
# What is typed in, by its kind, and how it is called in the text
FIELDS = {
    KnowledgeKind.CASE: {
        "symptom": "Symptom", "cause": "Cause", "proof": "How it was proved",
        "not_it": "What it was not", "fix": "Fix", "lesson": "Lesson learned",
    },
    KnowledgeKind.RULE: {"text": ""},
    KnowledgeKind.TERM: {"text": ""},
    KnowledgeKind.SKILL: {
        "when": "When to use it", "needs": "What it needs", "steps": "How to do it",
        "decide": "How to decide", "avoid": "What to watch out for",
    },
}  # fmt: skip
UNREAD = "unread"  # in the details: nobody has read the texts, which are not from a person
NEEDED = {
    "symptom": "Describe the symptom.", "cause": "Enter the cause.", "text": "Enter a text.",
    "when": "Say when to use it.", "steps": "Write down how to do it.",
}  # fmt: skip


@dataclass
class Hit:
    entry: Knowledge
    part: KnowledgePart
    # No word of the question is in it, and it only means about the same: it can be something else
    unsure: bool = False


def entries(s: Session, workspace_id: str) -> list[Knowledge]:
    return list(
        s.scalars(
            select(Knowledge)
            .where(Knowledge.workspace_id == workspace_id)
            .options(joinedload(Knowledge.added_by))
            .order_by(Knowledge.updated_at.desc(), Knowledge.id)
        )
    )


def parts(s: Session, x: Knowledge) -> list[KnowledgePart]:
    rows = select(KnowledgePart).where(KnowledgePart.knowledge_id == x.id)
    return list(s.scalars(rows.order_by(KnowledgePart.number)))


def titles(s: Session, workspace_id: str, wanted: Collection[str]) -> set[str]:
    """Which of these an entry has already, in small letters"""
    lower = {x.casefold() for x in wanted}
    rows = s.scalars(select(Knowledge.title).where(Knowledge.workspace_id == workspace_id))
    return {x.casefold() for x in rows} & lower if lower else set()


def similar(
    s: Session, workspace_id: str, title: str, text: str, without: str | None = None
) -> list[Knowledge]:
    """Rules and terms that say nearly the same as this new one, or the opposite, the most similar
    first. For a person, who compares them before one is saved: two that say different things would
    both be told to the AI. What is outdated comes too, because somebody has decided against it.
    `without`: the entry that is changed.

    It compares which words they have, as the search does, and the numbers. How it was measured is
    in docs/design/ai-assistant.md. The same in quite other words is not found."""
    own = f"{title} {text}"
    wanted = {*passages.words_of(own), *passages.signs_of(own)}
    if not wanted:
        return []
    of, count = KnowledgeWord.knowledge_id, func.count()
    # With fewer common words, it cannot be similar, however short the entry is.
    shared = dict(
        s.execute(
            select(of, count)
            .join(Knowledge)
            .where(
                KnowledgeWord.word.in_(wanted),
                Knowledge.workspace_id == workspace_id,
                Knowledge.kind.in_((KnowledgeKind.RULE, KnowledgeKind.TERM)),
                Knowledge.id != (without or ""),
            )
            .group_by(of)
            .having(count >= ALIKE**2 * len(wanted))
        ).all()
    )
    if not shared:
        return []
    words = dict(s.execute(select(of, count).where(of.in_(shared)).group_by(of)).all())
    points = {i: n / math.sqrt(len(wanted) * words[i]) for i, n in shared.items()}
    best = sorted((i for i, x in points.items() if x >= ALIKE), key=lambda i: (-points[i], i))
    rows = select(Knowledge).where(Knowledge.id.in_(best[:MOST_ALIKE]))
    found = s.scalars(rows.options(joinedload(Knowledge.added_by)))
    return sorted(found, key=lambda x: best.index(x.id))


def summary(
    s: Session, workspace_id: str
) -> tuple[int, Counter[tuple[str, ...]], Counter[str | None]]:
    """How many documents are not read yet, which tags are used together, each with the number of
    entries that the assistant can use, and how many entries each domain has. None: those that can
    be sorted"""
    waiting, together, of = 0, Counter[tuple[str, ...]](), Counter[str | None]()
    x = Knowledge
    draft = x.details["draft"].as_boolean()  # of a skill
    rows = select(x.tags, x.state, x.outdated, x.domain, draft)
    for tags, state, outdated, domain, unfinished in s.execute(
        rows.where(x.workspace_id == workspace_id)
    ):
        waiting += state == KnowledgeState.WAITING
        together[tuple(tags)] += state == KnowledgeState.READY and not (outdated or unfinished)
        of[domain] += 1 if domain else state == KnowledgeState.READY
    return waiting, together, of


def _check_count(s: Session, workspace_id: str) -> None:
    here = select(func.count()).where(Knowledge.workspace_id == workspace_id)
    if (s.scalar(here) or 0) >= MOST:
        raise ServiceError(409, f"The knowledge can have {MOST:,} entries. Delete one first.")


def _check_size(s: Session, workspace_id: str, more: int) -> None:
    here = select(func.sum(Knowledge.size)).where(Knowledge.workspace_id == workspace_id)
    if (s.scalar(here) or 0) + more > MOST_LETTERS:
        raise ServiceError(
            409,
            f"The knowledge of a workspace can have {MOST_LETTERS // 1_000_000} million letters, "
            "about 60,000 pages. Delete something first.",
        )


def _put(s: Session, x: Knowledge, pieces: Iterable[Piece]) -> None:
    found = passages.cut(pieces)
    if len(found) > passages.MOST_PASSAGES:
        raise ServiceError(400, "This document is too long. Split it first.")
    s.execute(delete(KnowledgePart).where(KnowledgePart.knowledge_id == x.id))
    if found:
        rows = [
            {"knowledge_id": x.id, "number": i, "page": p.page, "heading": p.heading,
             "text": p.text, "fields": p.fields}
            for i, p in enumerate(found)
        ]  # fmt: skip
        s.execute(insert(KnowledgePart), rows)
    _index(s, x, found)


def _index(s: Session, x: Knowledge, found: Iterable[passages.Passage | KnowledgePart]) -> None:
    # The title counts for each passage: it is often the only place with the name of a part.
    texts = [f"{x.title} {p.heading} {p.text}" for p in found]
    if texts:  # who only knows the name of a signal finds the cases that it has proved
        more = fixes.words(s, x.id) if x.kind == KnowledgeKind.CASE else ""
        texts[0] = f"{texts[0]} {evidence.words(x.evidence)} {more}"
    x.lengths, words = passages.counted(texts)
    s.execute(delete(KnowledgeWord).where(KnowledgeWord.knowledge_id == x.id))
    rows = [{"word": w, "knowledge_id": x.id, "found": at} for w, at in words.items()]
    if rows:
        s.execute(insert(KnowledgeWord), rows)


# ---------------------------------------------------------------- documents


def known(s: Session, workspace_id: str, checksums: Collection[str]) -> list[str]:
    """Which of these files are there already, so that nobody has to send them"""
    rows = select(Knowledge.checksum).where(
        Knowledge.workspace_id == workspace_id,
        Knowledge.checksum.in_(checksums),
        Knowledge.state != KnowledgeState.FAILED,
    )
    return [x for x in s.scalars(rows) if x]


def add_document(
    s: Session,
    storage: LocalStorage,
    workspace_id: str,
    user_id: str,
    filename: str,
    content: bytes,
    tags: Iterable[str] = (),
    domain: str | None = None,
) -> tuple[Knowledge, bool]:
    """The entry, and whether it is new. Then the file is kept until a worker has read it. Call
    `send` after the transaction."""
    checksum = hashlib.sha256(content).hexdigest()
    here = Knowledge.workspace_id == workspace_id
    for same in s.scalars(select(Knowledge).where(here, Knowledge.checksum == checksum)):
        if same.state != KnowledgeState.FAILED:
            return same, False
        s.delete(same)  # it gets another chance
    s.flush()
    _check_count(s, workspace_id)
    _check_size(s, workspace_id, 0)
    total, free = storage.disk_usage()
    if 100 * (1 - free / total) > get_settings().disk_block_percent:
        raise ServiceError(507, "There is not enough free disk space on the server.")
    x = Knowledge(
        workspace_id=workspace_id,
        kind=KnowledgeKind.DOCUMENT,
        sharing="local",
        title=re.sub(r"\.\w+$", "", filename)[:200] or filename[:200],
        filename=filename[:255],
        checksum=checksum,
        size=0,
        details={},
        tags=clean_tags(tags),
        state=KnowledgeState.WAITING,
        added_by_id=user_id,
    )
    x.domain = _domain(s, x, domain)
    s.add(x)
    s.flush()
    storage.document_path(x.id).write_bytes(content)
    return x, True


def send() -> None:
    """Asks a worker to read what waits."""
    try:
        if get_settings().job_backend == "thread":
            from app.services.jobs import run_in_background

            run_in_background("checks", read_waiting)
        else:
            from app.workers.celery_app import read_documents_task

            # Can wait: the worker first takes the recordings.
            read_documents_task.apply_async(queue="checks", retry=False)
    except Exception:
        log.exception("Could not ask for a document to be read")  # send_waiting does it later


def _free():
    """Those that wait, and that nobody reads"""
    now = utcnow()
    return (
        Knowledge.state == KnowledgeState.WAITING,
        or_(Knowledge.busy_until.is_(None), Knowledge.busy_until < now),
    )


def send_waiting() -> None:
    """When messages were lost: something waits, and nobody reads anything."""
    with session_scope() as s:
        busy = Knowledge.state == KnowledgeState.WAITING, Knowledge.busy_until > utcnow()
        if s.scalar(select(Knowledge.id).where(*busy).limit(1)):
            return
        found = s.scalar(select(Knowledge.id).where(*_free()).limit(1))
    if found:
        send()


def read_waiting() -> None:
    """Reads one after the other. When it takes long, another message goes on with the rest."""
    from app.services.sorting import sort_read

    end, read = time.monotonic() + AT_ONCE, []
    while entry_id := read_next():
        read.append(entry_id)
        if time.monotonic() > end:
            send()
            break
    sort_read(read)


def read_next() -> str | None:
    """Reads one document. Returns its ID if there was one."""
    if (entry_id := _claim()) is None:
        return None
    path = get_storage().document_path(entry_id)
    try:
        with session_scope() as s:
            x = s.get_one(Knowledge, entry_id)
            filename, tries = x.filename or "", x.tries
        if tries > MOST_TRIES:
            raise ServiceError(400, "The worker stopped several times while reading this file.")
        found = documents.read(filename, path.read_bytes(), ticket_export.read)
        with session_scope() as s:
            # Someone can have deleted it, or given it another title meanwhile.
            if x := s.get(Knowledge, entry_id, with_for_update=True):
                size = sum(len(p.text) for p in found.pieces)
                _check_size(s, x.workspace_id, size)
                _put(s, x, found.pieces)
                x.size, x.pages = size, found.pages
                if t := found.table:
                    x.details = {REQUIREMENTS: len(t.requirements)}
                    requirement_status.begin(s, x, t.columns, t.header)
                    x.details = x.details | _newer(s, x)
                elif found.tickets:
                    x.details = {TICKETS: found.tickets, "solved": found.solved}
                    x.details = x.details | _newer(s, x)
                    x.details = x.details | {"left_out": ticket_groups.make(s, x)}
                x.state, x.busy_until = KnowledgeState.READY, None
    except (InvalidDocument, ServiceError) as e:
        _fail(entry_id, str(e))
    except Exception:
        log.exception("Document %s could not be read", entry_id)
        _fail(entry_id, "Something went wrong while reading this file.")
    path.unlink(missing_ok=True)
    return entry_id


def _by_id(s: Session, entry_id: str, what: str) -> dict[str, str]:
    """The texts by their IDs. A long one has several passages."""
    found: dict[str, str] = {}
    rows = select(KnowledgePart.heading, KnowledgePart.text)
    rows = rows.where(KnowledgePart.knowledge_id == entry_id).order_by(KnowledgePart.number)
    for name, text in s.execute(rows):
        if what == TICKETS:
            name = name.split(": ")[0]  # its title is behind the key
        found[name] = f"{found[name]}\n{text}" if name in found else text
    return found


def _newer(s: Session, x: Knowledge) -> dict:
    """When a file of the same name and with the same tags is there already, this is its next
    version. The older one becomes outdated, so that the assistant never mixes both. Two files that
    only have the same name have other IDs in them. An export of only the newest tickets does not
    replace the one with all of them. Returns what is different."""
    now, what = None, REQUIREMENTS if x.details.get(REQUIREMENTS) else TICKETS
    rows = select(Knowledge).where(
        Knowledge.workspace_id == x.workspace_id, Knowledge.kind == KnowledgeKind.DOCUMENT,
        Knowledge.state == KnowledgeState.READY, Knowledge.outdated.is_(False),
        Knowledge.id != x.id,
    )  # fmt: skip
    change: dict = {}
    most = 0
    for old in s.scalars(rows.order_by(Knowledge.updated_at.desc())):
        if not old.details.get(what) or old.title.casefold() != x.title.casefold():
            continue
        if not (fits(old.tags, x.tags) and fits(x.tags, old.tags)):
            continue
        now = now or _by_id(s, x.id, what)
        before = _by_id(s, old.id, what)
        same = now.keys() & before.keys()
        least = len(before) if what == TICKETS else min(len(now), len(before))
        if 2 * len(same) < least:
            continue
        old.outdated = True
        # Of several exports of tickets, the one with the most of them is the one before.
        if not change or (what == TICKETS and len(before) > most):
            most = len(before)
            change = {
                "replaces": {
                    "new": len(now) - len(same),
                    "changed": sum(now[i] != before[i] for i in same),
                    "removed": len(before) - len(same),
                }
            }
        x.domain = x.domain or old.domain
    return change


def _claim() -> str | None:
    with session_scope() as s:
        while entry_id := s.scalar(
            select(Knowledge.id).where(*_free()).order_by(Knowledge.updated_at).limit(1)
        ):
            mine = s.execute(
                update(Knowledge)
                .where(Knowledge.id == entry_id, *_free())
                .values(
                    busy_until=utcnow() + READING,
                    tries=Knowledge.tries + 1,
                    updated_at=Knowledge.updated_at,
                )
                .execution_options(synchronize_session=False)
            ).rowcount
            s.commit()
            if mine:
                return entry_id
    return None


def _fail(entry_id: str, why: str) -> None:
    with session_scope() as s:
        s.execute(
            update(Knowledge)
            .where(Knowledge.id == entry_id)
            .values(state=KnowledgeState.FAILED, error=why, busy_until=None)
        )


# ---------------------------------------------------------------- cases, rules, terms and skills


def _typed(kind: KnowledgeKind, title: str, given: dict[str, str]) -> tuple[str, dict[str, str]]:
    title = " ".join(title.split())
    if not title:
        raise ServiceError(400, "Enter a title.")
    texts = {name: given.get(name, "").strip() for name in FIELDS[kind]}
    for name, problem in NEEDED.items():
        if name in texts and not texts[name]:
            raise ServiceError(400, problem)
    return title, texts


def _pieces(kind: KnowledgeKind, texts: dict[str, str]) -> list[Piece]:
    names = FIELDS[kind]
    return [
        Piece(f"{names[name]}: {text}" if names[name] else text)
        for name, text in texts.items()
        if text
    ]


def room_for_pattern(s: Session, workspace_id: str) -> bool:
    here = Knowledge.workspace_id == workspace_id
    have = select(func.count()).where(here, Knowledge.pattern.is_not(None))
    return s.scalar(have) < auto_checks.MOST_PATTERNS


def save(
    s: Session,
    workspace_id: str,
    user_id: str,
    kind: KnowledgeKind,
    title: str,
    given: dict[str, str],
    recording: dict | None = None,
    x: Knowledge | None = None,
    tags: Iterable[str] = (),
    outdated: bool = False,
    pattern: dict | None = None,
    start_here: bool = False,
    proof: dict | None = None,
    unread: bool = False,
    domain: str | None = None,
    more: dict | None = None,
) -> Knowledge:
    """A case, a rule, a term or a skill: a new one, or `x` with other texts. `recording`: where the
    case was found, which only people see. `pattern`: the search that finds a case in new
    recordings. `proof`: the steps that have proved a case, see services/evidence.py. `unread`: a
    person has only said what the cause was, see services/collecting.py. `domain`: None leaves it as
    it is. `more`: of a skill, see `skills.details`, or from which tickets a case is."""
    if pattern and kind != KnowledgeKind.CASE:
        raise ServiceError(400, "Only a case can have a pattern.")
    if proof and kind != KnowledgeKind.CASE:
        raise ServiceError(400, "Only a case can have steps that prove it.")
    before, was = x and _searched(x), x and x.pattern
    if pattern and not (x and x.pattern) and not room_for_pattern(s, workspace_id):
        raise ServiceError(
            409, f"{auto_checks.MOST_PATTERNS} cases have a pattern. Remove another one first."
        )
    title, texts = _typed(kind, title, given)
    size = sum(map(len, texts.values())) + evidence.size(proof)
    if x is None:
        _check_count(s, workspace_id)
        _check_size(s, workspace_id, size)
        # Nobody outside of the workspace gets it before a person has chosen that, see hub.py.
        x = Knowledge(workspace_id=workspace_id, kind=kind, added_by_id=user_id, sharing="local")
        s.add(x)
    else:
        if x.kind != kind:
            raise ServiceError(400, "The kind of an entry cannot be changed.")
        _check_size(s, workspace_id, size - x.size)
        recording = recording or x.details.get("recording")
        if tickets := x.details.get(ticket_groups.FROM):
            more = (more or {}) | {ticket_groups.FROM: tickets}
    x.title, x.size, x.updated_at = title, size, utcnow()
    x.tags, x.outdated, x.start_here = clean_tags(tags), outdated, start_here
    x.domain = _domain(s, x, domain)
    x.details = texts | (more or {}) | ({"recording": recording} if recording else {})
    if unread:
        x.details |= {UNREAD: True}
    x.pattern, x.evidence = pattern, proof
    s.flush()
    write(s, x)
    if _searched(x) != before:
        auto_checks.mark_stale(s, workspace_id)
    if was != pattern:
        auto_checks.forget_sightings(s, x.id)
    s.flush()
    return x


def write(s: Session, x: Knowledge) -> None:
    """The passages of a case or a rule, after it was changed. With the pattern, a search for one
    of its signals finds the case too."""
    kind = KnowledgeKind(x.kind)
    pieces = _pieces(kind, {name: x.details.get(name, "") for name in FIELDS[kind]})
    if x.pattern:
        pieces.append(Piece(f"Pattern in the recording: {auto_checks.described(x.pattern)}"))
    if tickets := x.details.get(ticket_groups.FROM):
        # Not their links: another team can read this when the case is shared.
        pieces.append(Piece(f"From the tickets: {', '.join(tickets['keys'])}"))
    _put(s, x, pieces)


def trust(x: Knowledge) -> str:
    """What the AI is told about a case that was made with one click, or from tickets"""
    if x.details.get(ticket_groups.FROM):
        return " (From old tickets. A person has read it, but no recording here has proved it.)"
    if not x.details.get(UNREAD):
        return ""
    return " (People have confirmed the cause. An AI has written the texts, nobody has read them.)"


def made_for(x: Knowledge) -> str:
    """What the AI is told behind the title: the domain and the tags"""
    of = [*([x.domain] if x.domain and x.domain != domains.GENERAL else []), *x.tags]
    return f" ({', '.join(of)})" if of else ""


def _domain(s: Session, x: Knowledge, wanted: str | None) -> str | None:
    if wanted is None:
        return x.domain
    if found := domains.known(wanted, domains.listed(s, x.workspace_id)):
        return found
    raise ServiceError(409, f"There is no domain “{wanted}” any more. Choose another one.")


def _searched(x: Knowledge) -> dict | None:
    """What is searched in new recordings because of this entry"""
    return None if x.outdated else x.pattern


def describe(
    s: Session,
    x: Knowledge,
    title: str,
    tags: Iterable[str],
    outdated: bool,
    start_here: bool = False,
    domain: str | None = None,
) -> None:
    """A document, whose text stays as it is"""
    title = " ".join(title.split())
    if not title:
        raise ServiceError(400, "Enter a title.")
    x.tags, x.outdated, x.start_here = clean_tags(tags), outdated, start_here
    x.domain = _domain(s, x, domain)
    if title != x.title:
        x.title = title
        if x.state == KnowledgeState.READY:
            _index(s, x, parts(s, x))
            # They have the title in them, see services/hybrid.py
            own = update(KnowledgePart).where(KnowledgePart.knowledge_id == x.id)
            s.execute(own.values(embedding=None))


def still_there(s: Session, recordings: Iterable[str | None]) -> set[str]:
    """Of the recordings that an entry names. One that was moved is still there, and whether
    somebody can open it is checked when they do."""
    rows = select(Measurement.id).where(
        Measurement.id.in_(set(filter(None, recordings))), Measurement.status == Status.READY
    )
    return set(s.scalars(rows))


# ---------------------------------------------------------------- many at once


def _chosen(s: Session, workspace_id: str, ids: Collection[str]) -> list[Knowledge]:
    rows = select(Knowledge).where(Knowledge.workspace_id == workspace_id, Knowledge.id.in_(ids))
    return list(s.scalars(rows))


def mark(
    s: Session,
    workspace_id: str,
    ids: Collection[str],
    add: Iterable[str],
    remove: Iterable[str],
    outdated: bool | None,
    read: bool = False,
    domain: str | None = None,
    draft: bool | None = None,
) -> None:
    """`read`: a person has read the texts of a case, and they are right. `draft`: only of skills"""
    if domain is not None:
        _set_domain(s, workspace_id, ids, domain)
    if not (add or remove or read) and outdated is None and draft is None:
        return
    gone = {x.casefold() for x in clean_tags(remove)}
    more = clean_tags(add)
    chosen = _chosen(s, workspace_id, ids)
    if outdated is not None and any(x.pattern and x.outdated != outdated for x in chosen):
        auto_checks.mark_stale(s, workspace_id)
    for x in chosen:
        x.tags = clean_tags([*(t for t in x.tags if t.casefold() not in gone), *more])
        if outdated is not None:
            x.outdated = outdated
        if read:
            x.details = {k: y for k, y in x.details.items() if k != UNREAD}
        if draft is not None and x.kind == KnowledgeKind.SKILL:
            x.details = x.details | {"draft": draft}


def _set_domain(s: Session, workspace_id: str, ids: Collection[str], wanted: str) -> None:
    """The date of the entries stays: nothing that they say has changed."""
    if not (found := domains.known(wanted, domains.listed(s, workspace_id))):
        raise ServiceError(409, f"There is no domain “{wanted}” any more. Choose another one.")
    s.execute(
        update(Knowledge)
        .where(Knowledge.workspace_id == workspace_id, Knowledge.id.in_(ids))
        .values(domain=found, updated_at=Knowledge.updated_at)
        .execution_options(synchronize_session=False)
    )
    extraction.again(s, ids)


def remove(s: Session, storage: LocalStorage, workspace_id: str, ids: Collection[str]) -> None:
    here = Knowledge.workspace_id == workspace_id, Knowledge.id.in_(ids)
    gone = list(s.scalars(select(Knowledge.id).where(*here)))
    if s.scalar(select(Knowledge.id).where(*here, Knowledge.pattern.is_not(None)).limit(1)):
        auto_checks.mark_stale(s, workspace_id)
    kept_analyses.forget_cases(s, gone)
    s.flush()
    s.execute(delete(Knowledge).where(*here).execution_options(synchronize_session=False))
    s.commit()
    for i in gone:
        storage.document_path(i).unlink(missing_ok=True)


# ---------------------------------------------------------------- the search


def search(
    s: Session,
    workspace_id: str | None,
    text: str,
    most: int,
    tags: Collection[str] = (),
    for_ai: bool = False,
    without: str | None = None,
    domain: str | None = None,
    only: bool = False,
    *,
    eligible: Collection[str] | None = None,
    again: bool = False,
) -> list[Hit]:
    """The passages that fit best, at most two of each entry. The requirements whose IDs are in the
    text come first. With `tags` only entries that have all of them: with a vehicle and a version,
    nothing of its other versions. For the AI also those without any tag, because they are for
    everything, but nothing that is outdated and no skills, whose steps are no facts. It gets a
    rejected requirement only when the text has its ID, and drafts count less. `without`: not the
    cases that were found in this recording. `domain`: its entries come first, or `only` they are
    found. `again`: the best ones are read again together with the question, which takes about a
    second, see hybrid.read_again."""
    wanted = list(dict.fromkeys(passages.words_of(text)))[:MOST_WORDS]
    if not workspace_id or not wanted:
        return []
    x = Knowledge
    scope = x.workspace_id == workspace_id if eligible is None else among(s, x.id, eligible)
    rows = s.execute(
        select(
            x.id,
            x.kind,
            x.tags,
            x.outdated,
            x.lengths,
            x.domain,
            _count_of(x).label("table"),
            x.details[TICKETS].as_integer().label("tickets"),
        )  # fmt: skip
        .where(scope, Knowledge.state == KnowledgeState.READY)
        .order_by(Knowledge.updated_at.desc(), Knowledge.id)
    ).all()
    entries = [
        x
        for x in rows
        if (fits(x.tags, tags) or (for_ai and not x.tags))
        and not (for_ai and (x.outdated or x.kind == KnowledgeKind.SKILL))
        and not (only and x.domain != domain)
    ]
    if without:
        details = select(Knowledge.id, Knowledge.details).where(
            scope, Knowledge.kind == KnowledgeKind.CASE
        )
        own = {i for i, x in s.execute(details) if found_in(x) == without}
        entries = [x for x in entries if x.id not in own]
    place = {x.id: i for i, x in enumerate(entries)}
    found: dict[str, list[tuple[int, bytes]]] = {w: [] for w in wanted}
    for word, entry_id, at in s.execute(
        select(KnowledgeWord.word, KnowledgeWord.knowledge_id, KnowledgeWord.found)
        .join(Knowledge)
        .where(KnowledgeWord.word.in_(wanted), scope)
    ):
        if (i := place.get(entry_id)) is not None:
            found[word].append((i, at))
    weights = None
    if domain and domain != domains.GENERAL and not only:
        weights = [_weight(x.domain, domain) for x in entries]
    named = named_in(text)
    # A newer version first, for people who also find what is outdated
    of = [x.id for x in sorted(entries, key=lambda x: x.outdated) if x.table]
    less = _less(s, of, place) if for_ai and of else None
    best = passages.ranked([x.lengths or b"" for x in entries], found, weights, less)
    best, unsure = hybrid.ranked(s, text, best, place, weights, less, nearest=True)
    hits = _with_ids(s, of, named, most, live=for_ai) if named else []
    sure = len(hits)  # what has the ID stays first
    wanted_now = max(most, hybrid.AGAIN) if again else most
    there = {(x.entry.id, x.part.number) for x in hits}
    tables = {i for i, x in enumerate(entries) if x.table or x.tickets}
    for i, number in _first(best, wanted_now, weights, tables):
        if len(hits) == wanted_now:
            break
        if (entries[i].id, number) in there:
            continue
        # It can have been deleted just now.
        entry = s.get(Knowledge, entries[i].id)
        if entry and (part := s.get(KnowledgePart, (entry.id, number))):
            hits.append(Hit(entry, part, unsure))
    if again:
        read = [(x.entry.title, x.part.heading, x.part.text) for x in hits[sure:]]
        order, unsure = hybrid.read_again(text, read, sure > 0)
        found = [hits[sure + i] for i in order]
        hits = hits[:sure] + [Hit(x.entry, x.part, x.unsure or unsure) for x in found]
    return hits[:most]


def _count_of(x: type[Knowledge]):
    return x.details[REQUIREMENTS].as_integer()


def _less(s: Session, of: Sequence[str], place: dict[str, int]) -> dict[tuple[int, int], float]:
    """How much the requirements count that are rejected or only a draft"""
    p = KnowledgePart
    rows = select(p.knowledge_id, p.number, p.state)
    rows = rows.where(p.knowledge_id.in_(of), p.state.is_not(None))
    return {(place[i], n): 0 if state == REJECTED else OF_DRAFT for i, n, state in s.execute(rows)}


def named_in(text: str, most: int = MOST_IDS) -> list[str]:
    """What can be the ID of a requirement, in small letters: a word with a number in it, such as
    AEB-REQ-12, also right beside Chinese or Japanese ones. A number alone only counts if there is
    nothing else."""
    text = passages.usual_width(text)
    # An ID can have these signs too, so the whole word also counts.
    parts = [
        z for x in re.split(r"[\s,;，；、]+", text)
        for z in (x, *(z for y in x.split("/") for z in (y, *re.split(f"[{passages.ASIAN}]+", y))))
    ]  # fmt: skip
    words = [x.strip("()[]{}<>\"'“”„‘’.,;:!?。、，；：（）「」") for x in parts]
    whole = " ".join(text.split()).casefold()
    ids = [x.casefold() for x in words if re.search(r"\d", x) and re.search(r"[^\W\d]", x)]
    return list(dict.fromkeys([*([whole] if len(whole) <= 100 else []), *ids]))[:most]


def _with_ids(
    s: Session, entry_ids: Sequence[str], ids: Sequence[str], most: int, live: bool = False
) -> list[Hit]:
    """The requirements with these IDs, in the order of the IDs and then of the entries. `live`: a
    rejected one only if no other has its ID, because some files keep the older texts too."""
    if not entry_ids:
        return []
    p, place = KnowledgePart, {x: i for i, x in enumerate(ids)}
    order = {x: i for i, x in enumerate(entry_ids)}
    wanted = {*ids, *(x.upper() for x in ids)}  # SQLite only knows the small letters of English
    rows = select(p).where(p.knowledge_id.in_(entry_ids))
    rows = rows.where(or_(func.lower(p.heading).in_(ids), p.heading.in_(wanted)))
    found = [x for x in s.scalars(rows) if x.heading.casefold() in place]
    if live:
        kept = {x.heading.casefold() for x in found if x.state != REJECTED}
        found = [x for x in found if x.state != REJECTED or x.heading.casefold() not in kept]
    found.sort(key=lambda x: (place[x.heading.casefold()], order[x.knowledge_id], x.number))
    return [Hit(s.get_one(Knowledge, x.knowledge_id), x) for x in found[:most]]


def _tables(s: Session, workspace_id: str | None, tags: Collection[str]) -> list[str]:
    """The documents with requirements that the assistant may use"""
    x = Knowledge
    rows = select(x.id, x.tags).where(
        x.workspace_id == workspace_id, x.kind == KnowledgeKind.DOCUMENT,
        x.state == KnowledgeState.READY, x.outdated.is_(False), _count_of(x) > 0,
    )  # fmt: skip
    rows = rows.order_by(x.updated_at.desc(), x.id)
    return [i for i, has in s.execute(rows) if fits(has, tags) or not has]


def has_requirements(s: Session, workspace_id: str | None, tags: Collection[str] = ()) -> bool:
    return bool(workspace_id and _tables(s, workspace_id, tags))


def fitting(
    s: Session, workspace_id: str | None, question: str, tickets: str = "",
    tags: Collection[str] = (),
) -> list[Hit]:  # fmt: skip
    """The requirements for a question, before the AI has looked for anything: those whose IDs are
    in it or in the text of its tickets, or else those with its words, the best ones first."""
    tables = _tables(s, workspace_id, tags) if workspace_id else []
    ids = list(dict.fromkeys([*named_in(question), *named_in(tickets, 10 * MOST_IDS)]))
    if hits := _with_ids(s, tables, ids, 10 * MOST_NAMED, live=True):
        return _each_once(hits)[:MOST_NAMED]
    # A number is mostly a time in the recording.
    words = [x for x in dict.fromkeys(passages.words_of(question)) if not x.isdigit()][:MOST_WORDS]
    if not tables or not words:
        return []
    place = {x: i for i, x in enumerate(tables)}
    rows = s.execute(select(Knowledge.id, Knowledge.lengths).where(Knowledge.id.in_(tables)))
    lengths = {i: x or b"" for i, x in rows}
    w = KnowledgeWord
    found: dict[str, list[tuple[int, bytes]]] = {x: [] for x in words}
    for word, entry_id, at in s.execute(
        select(w.word, w.knowledge_id, w.found).where(w.word.in_(words), w.knowledge_id.in_(tables))
    ):
        found[word].append((place[entry_id], at))
    every = sum(len(x) for x in lengths.values()) // 2  # two bytes for each passage
    there = [sum(len(at) for _, at in x) // 4 for x in found.values() if x]  # four for each
    if len(there) == 1 and every >= FEW and there[0] > every * COMMON:
        return []
    of = [lengths.get(x, b"") for x in tables]
    less = _less(s, tables, place)
    best = passages.ranked(of, found, None, less, near=0.5)
    best, _ = hybrid.ranked(s, question, best, place, None, less, hybrid.CLEARLY)
    parts = (s.get(KnowledgePart, (tables[i], n)) for i, n in islice(best, 4 * MOST_FITTING))
    hits = _each_once(Hit(s.get_one(Knowledge, x.knowledge_id), x) for x in parts if x)
    return hits[:MOST_FITTING]


def _each_once(hits: Iterable[Hit]) -> list[Hit]:
    """A long requirement has several passages."""
    found: dict[tuple[str, str], Hit] = {}
    for x in hits:
        found.setdefault((x.entry.id, x.part.heading), x)
    return list(found.values())


@dataclass
class Requirement:
    entry: Knowledge
    part: int  # its first passage
    id: str
    text: str
    state: str | None  # rejected, draft or None
    valid: bool  # its status does not sound so, but people have said it


def requirements(
    s: Session, workspace_id: str | None, name: str, tags: Collection[str] = ()
) -> list[Requirement]:
    """Those with exactly this ID, that of the newest file first. Several files can have it."""
    name = " ".join(name.split()).strip("“”\"'").casefold()
    if not workspace_id or not name:
        return []
    order = _tables(s, workspace_id, tags)
    found: dict[str, Requirement] = {}
    for x in _with_ids(s, order, [name], passages.MOST_PASSAGES, live=True):
        if x.entry.id in found:
            found[x.entry.id].text += f"\n{x.part.text}"
        else:
            p = x.part
            valid = requirement_status.said_valid(x.entry, p)
            found[x.entry.id] = Requirement(x.entry, p.number, p.heading, p.text, p.state, valid)
    return sorted(found.values(), key=lambda x: order.index(x.entry.id))


def is_empty(s: Session, workspace_id: str, tags: Collection[str] = ()) -> bool:
    """Whether `search` cannot find anything for the AI, whatever the words are"""
    rows = s.execute(
        select(Knowledge.tags, Knowledge.outdated).where(
            Knowledge.workspace_id == workspace_id,
            Knowledge.state == KnowledgeState.READY,
            Knowledge.kind != KnowledgeKind.SKILL,
        )
    )
    return not any(not x.outdated and (fits(x.tags, tags) or not x.tags) for x in rows)


def _weight(has: str | None, wanted: str) -> float:
    if has == wanted:
        return 1
    return FOR_ALL if has in (None, domains.GENERAL) else OTHER


def _first(
    best: Iterable[tuple[int, int]], most: int, weights: Sequence[float] | None,
    tables: Collection[int] = (),
) -> list[tuple[int, int]]:  # fmt: skip
    """Of the best passages, at most two of each entry, or more of one with requirements. The last
    place is for another domain if none of its own has come so far and a good one is there: a cause
    is often in another part of the vehicle than the problem."""
    of_entry: Counter[int] = Counter()
    found: list[tuple[int, int]] = []
    for x in best:
        if of_entry[x[0]] < (OF_REQUIREMENTS if x[0] in tables else OF_ENTRY):
            of_entry[x[0]] += 1
            found.append(x)
            if len(found) == (max(most, NEAR) if weights else most):
                break
    first = found[:most]
    if weights and all(weights[i] != OTHER for i, _ in first):
        if other := next((x for x in found[most:] if weights[x[0]] == OTHER), None):
            first[-1] = other
    return first


def fits(has: Iterable[str], wanted: Iterable[str]) -> bool:
    """Whether an entry with these tags has all that are wanted"""
    return {x.casefold() for x in wanted} <= {x.casefold() for x in has}


def found_in(details: dict) -> str | None:
    return (details.get("recording") or {}).get("id")


def as_title(text: str) -> str:
    """To compare it with others"""
    return " ".join(text.split()).strip(" “”\"'").casefold()


def case_called(
    s: Session, workspace_id: str, title: str, tags: Collection[str], without: str | None
) -> Knowledge | None:
    """For the AI: the solved case with this title. It gets none that `search` would not give it."""
    wanted = as_title(title)
    if not wanted:
        return None
    rows = s.scalars(
        select(Knowledge)
        .where(
            Knowledge.workspace_id == workspace_id,
            Knowledge.kind == KnowledgeKind.CASE,
            Knowledge.outdated.is_(False),
        )
        .order_by(Knowledge.updated_at.desc(), Knowledge.id)
    )
    for x in rows:
        if (
            x.title.casefold() == wanted
            and (fits(x.tags, tags) or not x.tags)
            and not (without and found_in(x.details) == without)
        ):
            return x
    return None


def case_like(
    s: Session, workspace_id: str, title: str, tags: Collection[str], without: str | None
) -> Knowledge | None:
    """When none has this title: the one that a search finds first. Not one that is only the closest
    that there is, because the whole case would be read, and it can be about something else."""
    found = search(s, workspace_id, title, 20, tags, True, without, again=True)
    cases = (x.entry for x in found if x.entry.kind == KnowledgeKind.CASE and not x.unsure)
    return next(cases, None)
