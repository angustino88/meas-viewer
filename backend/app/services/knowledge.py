"""What a workspace knows about its vehicles, for everybody in it and for the assistant.

There are documents, cases that somebody has confirmed, and rules. Each is cut into passages, and a
search finds those with the same words. That needs no AI. The file of a document is not kept, only
its text.
"""

import hashlib
import re
from collections.abc import Iterable
from dataclasses import dataclass

from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.decoders import documents
from app.decoders.documents import InvalidDocument, Piece
from app.domain.models import Knowledge, KnowledgeKind, KnowledgePart, utcnow
from app.processing import passages
from app.services.errors import ServiceError

MOST = 2000  # in a workspace
MOST_LETTERS = 10_000_000  # of all together, about 4,000 pages
MOST_BYTES = 20_000_000  # of a file
MOST_WORDS = 40  # of a search
# What is typed in, by its kind, and how it is called in the text
FIELDS = {
    KnowledgeKind.CASE: {"symptom": "Symptom", "cause": "Cause", "fix": "Fix"},
    KnowledgeKind.RULE: {"text": ""},
}
NEEDED = {"symptom": "Describe the symptom.", "cause": "Enter the cause.", "text": "Enter a text."}


@dataclass
class Hit:
    entry: Knowledge
    part: KnowledgePart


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


def _check_room(s: Session, workspace_id: str, size: int, new: bool = True) -> None:
    count, letters = s.execute(
        select(func.count(), func.coalesce(func.sum(Knowledge.size), 0)).where(
            Knowledge.workspace_id == workspace_id
        )
    ).one()
    if new and count >= MOST:
        raise ServiceError(409, f"The knowledge can have {MOST:,} entries. Delete one first.")
    if letters + size > MOST_LETTERS:
        raise ServiceError(
            409,
            f"The knowledge of a workspace can have {MOST_LETTERS // 1_000_000} million letters, "
            "about 4,000 pages. Delete something first.",
        )


def _put(s: Session, x: Knowledge, pieces: Iterable[Piece]) -> None:
    s.execute(delete(KnowledgePart).where(KnowledgePart.knowledge_id == x.id))
    for i, p in enumerate(passages.cut(pieces)):
        # The title counts for each passage: it is often the only place with the name of a part.
        words = passages.stored(f"{x.title} {p.heading} {p.text}")
        s.add(
            KnowledgePart(
                knowledge_id=x.id, number=i, page=p.page, heading=p.heading, text=p.text,
                words=words,
            )
        )  # fmt: skip


def add_document(
    s: Session, workspace_id: str, user_id: str, filename: str, content: bytes
) -> Knowledge:
    checksum = hashlib.sha256(content).hexdigest()
    here = Knowledge.workspace_id == workspace_id
    if same := s.scalar(select(Knowledge).where(here, Knowledge.checksum == checksum).limit(1)):
        raise ServiceError(409, f"This document is already there, as “{same.title}”.")
    try:
        found = documents.read(filename, content)
    except InvalidDocument as e:
        raise ServiceError(400, str(e)) from e
    size = sum(len(p.text) for p in found.pieces)
    _check_room(s, workspace_id, size)
    x = Knowledge(
        workspace_id=workspace_id,
        kind=KnowledgeKind.DOCUMENT,
        title=re.sub(r"\.\w+$", "", filename)[:200] or filename[:200],
        filename=filename[:255],
        checksum=checksum,
        pages=found.pages,
        size=size,
        details={},
        added_by_id=user_id,
    )
    s.add(x)
    s.flush()
    _put(s, x, found.pieces)
    s.flush()
    return x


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


def save(
    s: Session,
    workspace_id: str,
    user_id: str,
    kind: KnowledgeKind,
    title: str,
    given: dict[str, str],
    recording: dict | None = None,
    x: Knowledge | None = None,
) -> Knowledge:
    """A case or a rule: a new one, or `x` with other texts. `recording`: where the case was found,
    which only people see."""
    title, texts = _typed(kind, title, given)
    size = sum(map(len, texts.values()))
    if x is None:
        _check_room(s, workspace_id, size)
        x = Knowledge(workspace_id=workspace_id, kind=kind, added_by_id=user_id)
        s.add(x)
    else:
        if x.kind != kind:
            raise ServiceError(400, "The kind of an entry cannot be changed.")
        _check_room(s, workspace_id, size - x.size, new=False)
        recording = recording or x.details.get("recording")
    x.title, x.size, x.updated_at = title, size, utcnow()
    x.details = texts | ({"recording": recording} if recording else {})
    s.flush()
    _put(s, x, _pieces(kind, texts))
    s.flush()
    return x


def rename(s: Session, x: Knowledge, title: str) -> None:
    """A document. Its words are searched with its title, so they are stored again."""
    title = " ".join(title.split())
    if not title:
        raise ServiceError(400, "Enter a title.")
    x.title = title
    for p in parts(s, x):
        p.words = passages.stored(f"{title} {p.heading} {p.text}")


def search(s: Session, workspace_id: str | None, text: str, most: int) -> list[Hit]:
    """The passages that fit best, at most two of each entry."""
    wanted = list(dict.fromkeys(passages.words_of(text)))[:MOST_WORDS]
    if not workspace_id or not wanted:
        return []
    here = select(KnowledgePart).join(Knowledge).where(Knowledge.workspace_id == workspace_id)
    count, usual = s.execute(
        here.with_only_columns(func.count(), func.avg(func.length(KnowledgePart.words)))
    ).one()
    has = [KnowledgePart.words.contains(f" {w} ", autoescape=True) for w in wanted]
    rows = s.execute(
        here.with_only_columns(
            KnowledgePart.knowledge_id, KnowledgePart.number, KnowledgePart.words
        )
        .where(or_(*has))
        .order_by(KnowledgePart.knowledge_id, KnowledgePart.number)
    ).all()
    chosen: list[tuple[str, int]] = []
    for i in passages.ranked(wanted, [x.words for x in rows], count, float(usual or 0)):
        key = rows[i].knowledge_id, rows[i].number
        if sum(x[0] == key[0] for x in chosen) < 2:
            chosen.append(key)
        if len(chosen) == most:
            break
    return [Hit(s.get_one(Knowledge, i), s.get_one(KnowledgePart, (i, n))) for i, n in chosen]
