"""Takes the facts out of every entry of the knowledge and every finished answer of the assistant:
which causes, signals, trouble codes, requirements and repairs it is about. The graph is made of
them, see graph.py.

That needs no AI. An answer already names its causes, and the steps that show each of them, so the
server only has to read it. Nobody has to click anything for it, and it costs no tokens.

An answer is not knowledge. What the assistant has only proposed is marked as `Trust.PROPOSED`
until a person has said what it was. People see it in the graph, but the assistant never gets it:
it could take its own mistakes for facts, see kept_analyses.py.

The rows of `Extraction` are the queue. One that is missing, or that is older than its source, is
done next, so nothing is lost when the server stops.
"""

import logging
import re
import time
from collections import Counter
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from datetime import timedelta
from enum import StrEnum

from sqlalchemy import delete, insert, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.db import session_scope
from app.domain.models import (
    Analysis,
    AnalysisState,
    Conflict,
    Extraction,
    Fact,
    KeptAnalysis,
    Knowledge,
    KnowledgeKind,
    KnowledgePart,
    KnowledgeState,
    Measurement,
    Outcome,
    utcnow,
)
from app.processing import passages
from app.services import ticket_groups

log = logging.getLogger(__name__)

AT_ONCE = 50  # sources that are looked up together
MOST_FACTS = 200  # of one source
MOST_READ = 300_000  # letters of a document
LONGEST = 200  # letters of a name
# The AI only compares what was written lately. Else it would be asked again
# about an old entry whose text is the same, for example when only its answer has changed.
NEW = timedelta(days=1)
_CODE = re.compile(r"\b[PCBU][0-3][0-9A-F]{3}(?:-?[0-9A-F]{2})?\b")
# What can be the name of a signal or the ID of a requirement: BrakePressure, BMS_Volt, BRK-12
_NAME = re.compile(r"[^\W_][\w.\-]{2,}[^\W_]")
_LIKE_A_NAME = re.compile(r"_|\d|[a-zäöü][A-ZÄÖÜ]")
_LETTER = re.compile(r"[^\W\d_]")
SEARCH = "find_signals"  # they also list what does not matter
COMPARED = (KnowledgeKind.CASE, KnowledgeKind.RULE, KnowledgeKind.TERM)


class Trust(StrEnum):
    CONFIRMED = "confirmed"  # a person has said that it was so
    WRITTEN = "written"  # an entry says it
    PROPOSED = "proposed"  # only the assistant has said it
    RULED_OUT = "ruled_out"  # people say that it was not so


class Thing(StrEnum):
    CAUSE = "cause"
    SYMPTOM = "symptom"
    FIX = "fix"
    METHOD = "method"  # a step that has shown a cause
    VERSION = "version"  # of the software of a control unit
    SIGNAL = "signal"
    CODE = "code"
    REQUIREMENT = "requirement"
    TICKET = "ticket"
    DOMAIN = "domain"
    TAG = "tag"
    NAME = "name"  # a word that is a signal or a requirement if another source says so


@dataclass(frozen=True)
class Found:
    kind: Thing
    name: str
    trust: Trust
    cause: str | None = None


def key_of(kind: str, name: str) -> str:
    """The same for all ways to write it. For a sentence, the order of its words does not count, and
    “Bremse” is “brake” as in the search."""
    if kind in (Thing.CAUSE, Thing.FIX, Thing.SYMPTOM):
        words = sorted(set(passages.words_of(name)))
        if words:
            return " ".join(words)[:LONGEST]
    return " ".join(name.split()).casefold()[:LONGEST]


def first(text: str) -> str:
    """The first sentence, which is short enough for a name"""
    line = next((x.strip(" -•\t") for x in text.splitlines() if x.strip(" -•\t")), "")
    return re.split(r"(?<=[.!?])\s|(?<=[。！？])", line)[0].strip(" .。")[:LONGEST]


def again(s: Session, sources: Iterable[str]) -> None:
    """What was said about them has changed, but not their own date."""
    if ids := set(sources):
        s.execute(
            update(Extraction)
            .where(Extraction.source.in_(ids))
            .values(stale=True)
            .execution_options(synchronize_session=False)
        )


# ---------------------------------------------------------------- the facts of one source


def _codes(text: str) -> list[Found]:
    codes = dict.fromkeys(_CODE.findall(text))
    return [Found(Thing.CODE, x, Trust.WRITTEN) for x in codes]


def _names(text: str) -> list[Found]:
    """Words that look like the name of a signal or the ID of a requirement"""
    words = Counter(
        x for x in _NAME.findall(text)
        if _LIKE_A_NAME.search(x) and _LETTER.search(x) and not _CODE.fullmatch(x)
    )  # fmt: skip
    return [Found(Thing.NAME, x, Trust.WRITTEN) for x, _ in words.most_common(MOST_FACTS // 2)]


def _named(signals: Iterable[str], text: str) -> list[str]:
    words = {x.casefold() for x in re.findall(r"[\w.\-]+\b", text)}
    return [x for x in signals if x.casefold() in words]


def _telling(signals: Collection[str], text: str) -> list[str]:
    """A step can compare many signals, and most of them have nothing to do with the cause. So those
    that the text names count, or all if it names none."""
    return _named(signals, text) or list(signals)


def _versions(chosen: Iterable[dict]) -> list[Found]:
    return [
        Found(Thing.VERSION, f"{y['project']} {y['version']}", Trust.WRITTEN)
        for y in chosen
        if y.get("project") and y.get("version")
    ]


def _of_entry(s: Session, x: Knowledge) -> tuple[list[Found], str]:
    """Its facts, and the text that others can read when it is published"""
    from app.services.collecting import NOT_CONFIRMED

    parts = select(KnowledgePart.heading, KnowledgePart.text)
    rows = s.execute(parts.where(KnowledgePart.knowledge_id == x.id).order_by(KnowledgePart.number))
    texts, size = [x.title], 0
    for heading, text in rows:
        texts += [heading, text]
        size += len(text)
        if size > MOST_READ:
            break
    text = "\n".join(texts)
    found: list[Found] = []
    if x.kind == KnowledgeKind.CASE:
        cause = None
        if name := first(x.details.get("cause", "")):
            cause = key_of(Thing.CAUSE, name)
            found.append(Found(Thing.CAUSE, name, Trust.CONFIRMED))
        for line in x.details.get("not_it", "").splitlines():
            if name := first(line.split(": ")[0]):
                found.append(Found(Thing.CAUSE, name, Trust.RULED_OUT))
        if name := first(x.details.get("symptom", "")):
            found.append(Found(Thing.SYMPTOM, name, Trust.WRITTEN, cause))
        fix = x.details.get("fix", "")
        trust = Trust.PROPOSED if fix.startswith(NOT_CONFIRMED) else Trust.CONFIRMED
        if name := first(fix.removeprefix(NOT_CONFIRMED)):
            found.append(Found(Thing.FIX, name, trust, cause))
        pattern = [
            c["signal"]["name"] for c in (x.pattern or {}).get("conditions", ()) if c.get("signal")
        ]
        shown = [y["name"] for y in (x.evidence or {}).get("signals", ())]
        signals = [*pattern, *(_telling(shown, text) if not pattern else _named(shown, text))]
        found += [Found(Thing.SIGNAL, y, Trust.CONFIRMED, cause) for y in dict.fromkeys(signals)]
        proof = x.evidence or {}
        found += [
            Found(Thing.METHOD, y["title"], Trust.CONFIRMED, cause) for y in proof.get("steps", ())
        ]
        found += _versions(proof.get("code", ()))
        keys = x.details.get(ticket_groups.FROM, {}).get("keys", ())
        found += [Found(Thing.TICKET, y, Trust.WRITTEN) for y in keys]
    if x.domain:
        found.append(Found(Thing.DOMAIN, x.domain, Trust.WRITTEN))
    found += [Found(Thing.TAG, y, Trust.WRITTEN) for y in x.tags]
    if x.details.get("tickets"):  # thousands of problems in one file, which have nothing in common
        return found, text
    return [*found, *_codes(text), *_names(text)], text


def _of_session(s: Session, x: Analysis | KeptAnalysis) -> list[Found]:
    """Of an answer: each cause with the signals of the steps that show it, also those of earlier
    questions of the conversation. All answers of it are about one problem, so it counts once: with
    what people have said, or else with the last one."""
    from app.services import evidence, source_code

    talk = evidence.talk_of(s, x)
    if x.outcome != Outcome.CONFIRMED and not x.ruled_out:
        if any(y.outcome == Outcome.CONFIRMED for y in talk) or (talk and talk[-1].id != x.id):
            return []
    causes, found = x.result["causes"], []
    signals = evidence.signals_of(s, talk)
    steps = {y["id"]: y for y in evidence.usable(talk)}
    case = s.get(Knowledge, x.case_id) if x.outcome == Outcome.CONFIRMED and x.case_id else None
    for n, cause in enumerate(causes):
        right = x.outcome == Outcome.CONFIRMED and x.cause == n
        wrong = str(n) in x.ruled_out or (x.outcome == Outcome.CONFIRMED and x.cause is None)
        trust = Trust.CONFIRMED if right else Trust.RULED_OUT if wrong else Trust.PROPOSED
        if not (name := cause["title"].strip()[:LONGEST]):
            continue
        key = key_of(Thing.CAUSE, name)
        found.append(Found(Thing.CAUSE, name, trust))
        shown = dict.fromkeys(
            i for e in cause["evidence"] if (y := steps.get(e))
            and y["action"] != SEARCH
            for i in y["signals"] if i in signals
        )  # fmt: skip
        said = "\n".join([cause["title"], cause["why"], x.result["summary"], x.question])
        names = _telling([signals[i]["name"] for i in shown], said)
        found += [Found(Thing.SIGNAL, y, trust, key) for y in names]
        found += [
            Found(Thing.METHOD, y["title"], trust, key)
            for e in cause["evidence"]
            if (y := steps.get(e)) and y["action"] != SEARCH and y.get("title")
        ]
    if case and (name := first(case.details.get("cause", ""))):  # as people have written it
        found.append(Found(Thing.CAUSE, name, Trust.CONFIRMED))
    found += [
        Found(Thing.FIX, name, Trust.PROPOSED)
        for y in x.result["advice"] if y["kind"] == "fix" and (name := first(y["text"]))
    ]  # fmt: skip
    found += [
        Found(Thing.REQUIREMENT, y["id"], Trust.WRITTEN)
        for y in x.result.get("requirements", ()) if y.get("id")
    ]  # fmt: skip
    found += [Found(Thing.TICKET, y["key"], Trust.WRITTEN) for y in x.context.get("tickets", ())]
    found += _versions(source_code.chosen(x.context))
    if x.result.get("domain"):
        found.append(Found(Thing.DOMAIN, x.result["domain"], Trust.WRITTEN))
    found += [Found(Thing.TAG, y, Trust.WRITTEN) for y in x.context.get("tags", ())]
    text = [x.context.get("begins") or "", x.question, x.result["summary"]]
    text += [t for y in causes for t in (y["title"], y["why"])]
    return [*found, *_codes("\n".join(text))]


def _rows(source: str, found: Iterable[Found], text: str | None) -> list[dict]:
    """Each thing once. A signal can show several causes. `text`: None for an answer, which is never
    published"""
    rows: dict[tuple, dict] = {}
    said = None if text is None else text.casefold()
    for x in found:
        name = " ".join(x.name.split())[:LONGEST]
        if not name:
            continue
        key = key_of(x.kind, name)
        of = (x.kind, key, x.cause)
        if of in rows or (x.kind == Thing.NAME and (Thing.SIGNAL, key) in {k[:2] for k in rows}):
            continue
        public = said is None or x.kind in (Thing.DOMAIN, Thing.TAG) or name.casefold() in said
        rows[of] = {
            "source": source, "number": len(rows), "kind": x.kind, "key": key, "name": name,
            "trust": x.trust, "cause": x.cause, "in_text": public,
        }  # fmt: skip
        if len(rows) == MOST_FACTS:
            break
    return list(rows.values())


# ---------------------------------------------------------------- the queue


def fill(seconds: float = 20) -> int:
    """Reads what is new, one after the other. Returns how many it has read."""
    end, done = time.monotonic() + seconds, 0
    _forget()
    while time.monotonic() < end:
        with session_scope() as s:
            waiting = _waiting(s)
        if not waiting:
            break
        for source, origin in waiting:
            done += _read(source, origin)
            if time.monotonic() > end:
                break
    return done


def _waiting(s: Session) -> list[tuple[str, str]]:
    e = Extraction
    old = or_(e.source.is_(None), e.stale)
    entries = (
        select(Knowledge.id)
        .outerjoin(e, e.source == Knowledge.id)
        .where(
            Knowledge.state == KnowledgeState.READY,
            Knowledge.kind != KnowledgeKind.SKILL,
            or_(old, e.seen.is_(None), e.seen != Knowledge.updated_at),
        )
        .limit(AT_ONCE)
    )
    found = [(i, "entry") for i in s.scalars(entries)]
    live = (
        select(Analysis.id)
        .join(Measurement, Measurement.id == Analysis.measurement_id)
        .outerjoin(e, e.source == Analysis.id)
        .where(*_finished(), or_(old, e.workspace_id != Measurement.workspace_id))
    )
    kept = select(KeptAnalysis.id).outerjoin(e, e.source == KeptAnalysis.id).where(old)
    for rows in (live, kept):
        found += [(i, "session") for i in s.scalars(rows.limit(AT_ONCE))]
    return found


def _finished() -> tuple:
    from app.services.workspaces import EXAMPLES

    return (
        Analysis.state == AnalysisState.DONE,
        Analysis.result.is_not(None),
        Analysis.test_id.is_(None),
        Measurement.workspace_id.is_not(None),
        Measurement.workspace_id != EXAMPLES,
    )


def _read(source: str, origin: str) -> bool:
    try:
        with session_scope() as s:
            _extract(s, source, origin)
        return True
    except IntegrityError:  # another worker was faster, or it was deleted meanwhile
        return False
    except Exception:
        # Nothing of it is in the graph, and the others do not have to wait for it forever.
        log.exception("The facts of %s could not be read", source)
        with session_scope() as s:
            if of := _source(s, source, origin):
                _begin(s, source, origin, *of)
        return False


def _source(s: Session, source: str, origin: str) -> tuple | None:
    """Its workspace and its date"""
    if origin == "entry":
        x = s.get(Knowledge, source)
        return x and (x.workspace_id, x.updated_at)
    if x := s.get(KeptAnalysis, source):
        return x.workspace_id, None
    of = select(Measurement.workspace_id).join(Analysis, Analysis.measurement_id == Measurement.id)
    space = s.scalar(of.where(Analysis.id == source))
    return space and (space, None)


def _begin(s: Session, source: str, origin: str, space: str, at) -> Extraction:
    """Its row, without facts"""
    x = s.get(Extraction, source, with_for_update=True)
    if x is None:
        x = Extraction(source=source, origin=origin, workspace_id=space)
        s.add(x)
    x.workspace_id, x.seen, x.stale = space, at, False
    s.execute(delete(Fact).where(Fact.source == source))
    s.flush()
    return x


def _extract(s: Session, source: str, origin: str) -> None:
    if (of := _source(s, source, origin)) is None:
        return
    row = s.get(Extraction, source)
    changed = row is None or row.seen != of[1]
    if origin == "entry":
        x = s.get_one(Knowledge, source)
        found, text = _of_entry(s, x)
    else:
        x = s.get(KeptAnalysis, source) or s.get_one(Analysis, source)
        found, text = _of_session(s, x), None
        if row is None:  # those before it do not count any more
            from app.services.evidence import talk_of

            again(s, (y.id for y in talk_of(s, x) if y.id != source))
    row = _begin(s, source, origin, *of)
    if rows := _rows(source, found, text):
        s.execute(insert(Fact), rows)
    if origin == "session" or not changed:
        return
    if x.kind == KnowledgeKind.CASE:  # the answer names the cause as its case does
        for table in (Analysis, KeptAnalysis):
            again(s, s.scalars(select(table.id).where(table.case_id == source)))
    if x.kind in COMPARED:
        row.compare, row.asked_by = "ai" if x.updated_at > utcnow() - NEW else "rules", None
    _compare_partners(s, source)


def _compare_partners(s: Session, source: str) -> None:
    """Those that did not fit together with it before can do it now."""
    c = Conflict
    pairs = s.execute(select(c.a_id, c.b_id).where(or_(c.a_id == source, c.b_id == source)))
    others = {i for pair in pairs for i in pair} - {source}
    if others:
        s.execute(
            update(Extraction)
            .where(Extraction.source.in_(others), Extraction.compare.is_(None))
            .values(compare="rules")
            .execution_options(synchronize_session=False)
        )


def _forget() -> None:
    """Those whose entry or answer was deleted. Until then, nobody sees them, see graph.py."""
    with session_scope() as s:
        there = or_(
            select(Knowledge.id).where(Knowledge.id == Extraction.source).exists(),
            select(Analysis.id).where(Analysis.id == Extraction.source).exists(),
            select(KeptAnalysis.id).where(KeptAnalysis.id == Extraction.source).exists(),
        )
        gone = list(s.scalars(select(Extraction.source).where(~there).limit(1000)))
        if gone:
            remove(s, gone)


def remove(s: Session, sources: Collection[str]) -> None:
    """The facts first: a test database can be without foreign keys."""
    s.execute(delete(Fact).where(Fact.source.in_(sources)))
    s.execute(delete(Extraction).where(Extraction.source.in_(sources)))
