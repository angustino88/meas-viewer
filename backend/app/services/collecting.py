"""Collects what people know about a problem, without asking them to write anything.

Few people fill in a form after their problem is solved. So one click is enough: `case_of` makes a
whole case from the answer of the assistant, and `complete` lets the AI write its texts afterwards.
The report of each answer also proposes rules and terms, which a person keeps or not. And who has
asked something is asked back later, because the real cause is often only known after days.

What a person has clicked is true, and what the AI has written is not checked. So such a case is
marked as `knowledge.UNREAD`, for people and for the assistant, until somebody has read it.
"""

from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, defer

from app.core.db import session_scope
from app.domain.models import (
    Analysis,
    AnalysisState,
    KeptAnalysis,
    Knowledge,
    KnowledgeKind,
    Measurement,
    Outcome,
    Status,
    User,
    utcnow,
)
from app.services import (
    ai,
    auto_checks,
    case_draft,
    domains,
    evidence,
    kept_analyses,
    knowledge,
)
from app.services.errors import ServiceError
from app.services.workspaces import Access

LEAST_WORDS = 4  # of a question that says something without the first one of its conversation
ASK_AFTER = timedelta(hours=12)  # nobody knows it right after the answer, but on the next day
ASK_AGAIN = timedelta(days=7)
ASK_UNTIL = timedelta(days=90)  # then nobody remembers it
MOST_SEARCHED = 100  # of the newest recordings, at once for the pattern of a new case
MOST_LOOKED = 300  # of the newest answers, for rules and terms that nobody has decided on
MOST_LESSONS = 10  # that are shown at once

Answer = Analysis | KeptAnalysis
NOT_CONFIRMED = "Proposed by the assistant, not confirmed:"
# What the lists below do not need, and what is large
_LIGHT = {x: (defer(x.steps), defer(x.signals)) for x in (Analysis, KeptAnalysis)}


# ---------------------------------------------------------------- a case with one click


def case_of(s: Session, x: Answer, cause: int | None, said: str) -> dict:
    """The case for this answer, as the API takes it. `cause`: which one of the answer it was.
    None: something else, which a person has `said`."""
    if x.outcome == Outcome.CONFIRMED:
        raise ServiceError(409, "Somebody has already said what it was. Open the answer again.")
    causes, said = x.result["causes"], said.strip()
    if cause is not None and cause >= len(causes):
        raise ServiceError(404, "This cause does not exist.")
    right = None if cause is None else causes[cause]
    if right is None and not said:
        raise ServiceError(400, "Say what it was.")
    there = domains.listed(s, _workspace(s, x))
    given = {"analysis_id": x.id, "cause_number": cause, "tags": x.context.get("tags", []),
             "domain": domains.known(x.result.get("domain"), there),
             "symptom": _asked(x), "not_it": _safe(x, _not_it(x, cause))}  # fmt: skip
    if right is None:
        return given | {"title": _first(said), "cause": said}
    fixes = [y["text"] for y in x.result["advice"] if y["kind"] == "fix"]
    found = [p["pattern"] for p in patterns(s, x, cause) if p["proved"]]
    return given | {
        "title": _safe(x, right["title"])[:200],
        "cause": "\n".join(filter(None, (_safe(x, right["why"] or right["title"]), said))),
        "proof": _safe(x, _proof(x, right["evidence"])),
        # Nobody has said that it has helped.
        "fix": _safe(x, "\n".join([NOT_CONFIRMED, *fixes])) if fixes else "",
        "pattern": found[0] if found and knowledge.room_for_pattern(s, _workspace(s, x)) else None,
    }


def _workspace(s: Session, x: Answer) -> str:
    if isinstance(x, KeptAnalysis):
        return x.workspace_id
    return s.get_one(Measurement, x.measurement_id).workspace_id


def _safe(x: Answer, text: str) -> str:
    """The AI reads the case later, and the name of a file can say who a customer is."""
    for name in {r["filename"] for y in x.steps for r in y.get("recordings", ())}:
        text = text.replace(name, "another recording")
    return text


def _first(text: str) -> str:
    """The first sentence, for a title"""
    line = text.splitlines()[0]
    return line.split(". ")[0].strip(" .")[:200] or line[:200]


def _asked(x: Answer) -> str:
    """The first question of the conversation, and this one if it adds something. “continue” does
    not."""
    first = x.context.get("begins")
    if not first:
        return x.question
    return f"{first}\n{x.question}" if len(x.question.split()) >= LEAST_WORDS else first


def _not_it(x: Answer, cause: int | None) -> str:
    """If it was something else, all causes of the answer were wrong. Without names of people."""
    lines = []
    for n, y in enumerate(x.result["causes"]):
        wrong = x.ruled_out.get(str(n))
        if n != cause and (wrong or cause is None):
            note = wrong["note"] if wrong else ""
            lines.append(f"{y['title']}: {note}" if note else y["title"])
    return "\n".join(lines)


def _proof(x: Answer, wanted: list[str]) -> str:
    """What the knowledge says about other vehicles is no proof for this one."""
    lines = []
    for y in x.steps:
        if y["id"] in wanted and not y.get("sources"):
            total = (y.get("search") or {}).get("total")
            count = f" (found {total:,} time{'s' * (total != 1)})" if total is not None else ""
            lines.append(
                f"{y['title']}{': ' if y.get('detail') else ''}{y.get('detail', '')}{count}"
            )
    return "\n".join(lines)


def patterns(s: Session, x: Answer, cause: int | None) -> list[dict]:
    """Searches that can become the pattern of a case: first those that are evidence of this cause,
    and then what the assistant has proposed to search. Each says where it is from."""
    signals = evidence.signals_of(s, [x])
    causes = x.result["causes"]
    right = causes[cause]["evidence"] if cause is not None and cause < len(causes) else ()
    given = []
    for y in x.steps:
        if y["id"] in right and (of := y.get("search")) and of["total"]:
            times = f"{of['total']:,} time{'s' * (of['total'] != 1)}"
            given.append((f"Step {y['id']} of the assistant, found {times}", of, True))
    given += [("A search that the assistant proposes", y, False)
              for y in x.result["offers"] if y["kind"] == "events"]  # fmt: skip
    found: dict[str, dict] = {}
    for why, of, proved in given:
        if (search := _named(of, signals)) is not None:
            text = auto_checks.described(search)
            found.setdefault(text, {"why": why, "pattern": search, "proved": proved})
    return list(found.values())


def _named(search: dict, signals: dict[str, dict]) -> dict | None:
    """With the names of the signals instead of their IDs. A computed signal is only in this
    recording."""
    conditions = []
    for c in search["conditions"]:
        of = signals.get(c["signal"])
        if of is None or of.get("computed"):
            return None
        signal = {k: of[k] for k in ("name", "group", "source")}
        value = 0.0 if c["operator"] == "invalid" else c["value"]
        conditions.append({"signal": signal, "operator": c["operator"], "value": value,
                           "pattern": None, "text": None})  # fmt: skip
    return {"conditions": conditions, "match": search["match"],
            "min_duration_ns": search["least_ns"], "computed": []}  # fmt: skip


def complete(
    case_id: str, analysis_id: str, cause: int | None, said: str, user_id: str, cookie: str
) -> None:
    """After the click, when the person has gone on: the AI writes the texts of the case from the
    whole conversation. If it cannot, or if somebody has changed the case, it stays as it is."""
    ai.patiently(
        lambda: _complete(case_id, analysis_id, cause, said, user_id, cookie),
        f"complete case {case_id}",
    )


def _complete(
    case_id: str, analysis_id: str, cause: int | None, said: str, user_id: str, cookie: str
) -> None:
    with session_scope() as s:
        user, x = s.get_one(User, user_id), s.get(Knowledge, case_id)
        a = x and kept_analyses.answer(s, x.workspace_id, analysis_id)
        if not a:
            return
        user.cookie = cookie  # opens the own token, if this person uses one
        workspace_id, before, domain = x.workspace_id, x.updated_at, x.domain
        given = {"cause": said} if said else {}
        written = case_draft.write(s, user, a, workspace_id, cause, given)["case"]
        s.expire_all()
        x = s.get(Knowledge, case_id, with_for_update=True)
        if x is None or x.updated_at != before or not x.details.get(knowledge.UNREAD):
            return
        texts = {k: written[k] or x.details.get(k, "") for k in case_draft.CASE}
        new = None
        if x.domain == domain:  # else a person has chosen another one meanwhile
            sure = written["domain"] not in (None, domains.GENERAL)
            new = written["domain"] if sure else domain or domains.GENERAL
        has = [y["id"] for y in x.evidence["steps"]] if x.evidence else []
        proof = evidence.of_answer(s, a, cause, [*has, *written["evidence"]])
        knowledge.save(
            s, workspace_id, user_id, KnowledgeKind.CASE, written["title"] or x.title, texts, None,
            x, x.tags, x.outdated, x.pattern, x.start_here, proof, True, new,
        )  # fmt: skip
        s.commit()


# ---------------------------------------------------------------- rules and terms


def lesson(s: Session, x: Answer, number: int) -> dict:
    """One that nobody has decided on. Two people can do it at the same time."""
    s.refresh(x, with_for_update=True)
    given = x.result.get("learned", [])
    if number >= len(given):
        raise ServiceError(404, "This proposal does not exist.")
    if given[number]["answer"] == "kept":
        raise ServiceError(409, "Somebody has already kept it.")
    return given[number]


def decide(x: Answer, number: int, answer: str | None) -> None:
    """`answer`: kept, no, or None when somebody takes it back"""
    given = [dict(y) for y in x.result["learned"]]
    given[number]["answer"] = answer
    x.result = {**x.result, "learned": given}


def open_lessons(s: Session, workspace_id: str) -> tuple[list[dict], int]:
    """What the newest answers have proposed and nobody has decided on, each title once"""
    live = (
        select(Analysis)
        .join(Measurement, Measurement.id == Analysis.measurement_id)
        .where(
            Measurement.workspace_id == workspace_id,
            Measurement.status == Status.READY,
            Analysis.state == AnalysisState.DONE,
            Analysis.test_id.is_(None),
        )
        .order_by(Analysis.created_at.desc())
    )
    kept = (
        select(KeptAnalysis)
        .where(KeptAnalysis.workspace_id == workspace_id, KeptAnalysis.outdated.is_(False))
        .order_by(KeptAnalysis.created_at.desc())
    )
    answers = [
        x
        for table, rows in ((Analysis, live), (KeptAnalysis, kept))
        for x in s.scalars(rows.options(*_LIGHT[table]).limit(MOST_LOOKED))
    ]
    found: dict[str, dict] = {}
    of = domains.listed(s, workspace_id)
    for x in sorted(answers, key=lambda x: x.created_at, reverse=True):
        for n, y in enumerate((x.result or {}).get("learned", ())):
            if y["answer"] is None:
                given = {k: y[k] for k in ("kind", "title", "text")}
                given["domain"] = domains.known(y.get("domain"), of)
                here = {"analysis_id": x.id, "number": n, "question": kept_analyses.asked(x)}
                found.setdefault(y["title"].casefold(), given | here)
    there = knowledge.titles(s, workspace_id, found)
    new = [x for title, x in found.items() if title not in there]
    return new[:MOST_LESSONS], len(new)


# ---------------------------------------------------------------- asking back


def ask_back(s: Session, user: User) -> dict | None:
    """The newest answer of this person whose real cause nobody has said. One at a time: a long
    list would be left alone."""
    now = utcnow()
    places = Access(s, user).editable()
    live = s.execute(
        select(Analysis, Measurement)
        .join(Measurement, Measurement.id == Analysis.measurement_id)
        .where(
            Analysis.user_id == user.id,
            Measurement.workspace_id.in_(places),
            Measurement.status == Status.READY,
            Analysis.outcome == Outcome.OPEN,
            Analysis.state == AnalysisState.DONE,
            Analysis.test_id.is_(None),
            Analysis.updated_at < now - ASK_AFTER,
            Analysis.created_at > now - ASK_UNTIL,
        )
        .options(*_LIGHT[Analysis])
    ).all()
    kept = s.scalars(
        select(KeptAnalysis)
        .where(
            KeptAnalysis.user_id == user.id,
            KeptAnalysis.workspace_id.in_(places),
            KeptAnalysis.outcome == Outcome.OPEN,
            KeptAnalysis.outdated.is_(False),
            KeptAnalysis.created_at.between(now - ASK_UNTIL, now - ASK_AFTER),
        )
        .options(*_LIGHT[KeptAnalysis])
    )
    rows = [(a, m.workspace_id, m.id, m.filename) for a, m in live]
    rows += [(a, a.workspace_id, None, a.recording["filename"]) for a in kept]
    for a, workspace_id, m, filename in sorted(rows, key=lambda x: x[0].created_at, reverse=True):
        if (later := a.context.get("later")) and datetime.fromisoformat(later) > now:
            continue
        causes = [{"number": n, "title": c["title"]} for n, c in enumerate(a.result["causes"])
                  if str(n) not in a.ruled_out]  # fmt: skip
        return {
            "id": a.id, "workspace_id": workspace_id, "measurement_id": m, "filename": filename,
            "question": kept_analyses.asked(a), "created_at": a.created_at, "causes": causes,
            "said": a.result.get("said", ""),
        }  # fmt: skip
    return None


def ask_later(s: Session, x: Answer, never: bool) -> None:
    """For the whole conversation, which is about one problem"""
    for y in evidence.talk_of(s, x):
        if never and y.outcome == Outcome.OPEN:
            kept_analyses.settle(y, True)
        y.context = {**y.context, "later": (utcnow() + ASK_AGAIN).isoformat()}
