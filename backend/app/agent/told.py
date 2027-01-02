"""What the AI is told of a recording, of its steps so far, and of the conversation before"""

from collections.abc import Iterable, Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.agent.context import Context
from app.agent.results import Beside
from app.agent.words import length_of, seconds, told_of
from app.core.config import get_settings
from app.domain.models import (
    Analysis,
    Bookmark,
    ChannelGroup,
    CheckResult,
    KeptAnalysis,
    KnowledgeKind,
    Measurement,
    Signal,
    User,
)
from app.knowledge import contract, skill_texts
from app.knowledge.library import Library
from app.processing import changes as engine
from app.processing.ingest import is_bus_log
from app.services import auto_checks, code_changes, code_in_answers, open_questions, source_code

MOST_SHOWN = 20  # signals of the graph, and bookmarks, that it knows from the start
MOST_KNOWN = 5  # solved cases that it is told, because their pattern is there
MOST_NAMES = 8000  # letters
SHORTENED = 600  # letters of an old result, when all together are too long
KEPT = 0.75  # of the room is still used when old results were shortened
OF_TALK = 5  # so much of the question is for earlier answers, and as much for their steps


def short_names(ctx: Context) -> dict[str, str]:
    by_id = {x.id: x.name for x in signals_of(ctx.s, ctx.ids, ctx.known.values())}
    return {k: by_id[i] for k, i in ctx.known.items() if i in by_id}


def now_told(question: str, names: dict[str, str], steps: list[dict], doubts: str) -> list[str]:
    """What is different in each step. `names`: of all signals that have a short name, also with
    their unit. Most of them are in the results above, but not when these were shortened."""
    parts = []
    told = question.replace("|", " ")  # find_signals has a table
    if left := [x for label, x in names.items() if label not in told]:
        parts.append(f"Signals so far, besides those above: {', '.join(left)[:MOST_NAMES]}")
    if used := [f"{x['id']} ({x['detail']})" for x in steps if skill_texts.used([x])]:
        parts.append(f"Skills in use: {', '.join(used)}. Go on as they say.")
    if steps and (notes := steps[-1].get("notes")):
        parts.append(f"Your notes so far:\n{notes}")
    return [*parts, doubts] if doubts else parts


def about_recording(s: Session, m: Measurement, a: Analysis, ctx: Context) -> str:
    count, groups, _ = ctx.counts([m.id])
    lines = [
        f"Question of the user:\n{a.question}",
        "",
        f"The recording: {m.format.upper()}, {length_of(m)}, "
        f"{count} signals in {groups} groups or messages"
        + (f", {m.frame_count} frames of a bus." if m.frame_count else ", no frames of a bus."),
    ]
    lines += [_about_file(x, ctx) for x in ctx.beside.values()]
    if m.frame_count and not count:
        lines.append("No DBC or ARXML file is attached, so there are no signals.")
    if hidden := ctx.hidden():
        lines.append(hidden)
    if len(ctx.versions) > 1:
        lines.append(
            f"The source code has {len(ctx.versions)} projects, such as those of several control "
            "units. The files of each are in an own folder, which is the first part of each path. "
            "The same name can mean something else in another project."
        )
    for folder, x in ctx.versions:
        lines.append(f"Source code: {x.project}, version {x.version}"
                     f"{f', in the folder {folder}/' if folder else ''}.")  # fmt: skip
        if others := code_changes.before(s, x):
            some = ", ".join(f"{folder} {y.version}".strip() for y in others[:10])
            lines.append(f"Other versions of it, the one right before first: {some}.")
    lines += changes_of(m, names=not a.context["where"])
    view = a.context["start_ns"], a.context["end_ns"]
    if None not in view:
        lines.append(f"The user looks at the time from {seconds(view[0])} to {seconds(view[1])}.")
    shown = signals_of(s, ctx.ids, a.context["shown"])
    if shown:
        lines.append(f"Signals in the graph of the user: {', '.join(map(ctx.named, shown))}")
    checked = s.get(CheckResult, m.id)
    for x in checked.items if checked else ():
        if x["kind"] == "search" and x.get("total") and not a.context["where"]:
            lines.append(f"The automatic check “{x['name']}” was true {x['total']} times.")
    if of_all := contract.told(ctx.domains):
        lines.append(of_all)
    if ctx.workspace_id:
        lines += _known(s, m, a, ctx)
    marks = s.scalars(
        select(Bookmark)
        .where(Bookmark.measurement_id == m.id)
        .order_by(Bookmark.start_ns)
        .limit(MOST_SHOWN)
    ).all()
    # What people have written about this recording can have the answer in it.
    testing = a.test_id is not None
    if marks and not testing:
        lines.append("Bookmarks of people:")
        lines += [
            f"{seconds(b.start_ns)} to {seconds(b.end_ns)}: {' '.join(b.text.split())[:200]}"
            for b in marks
        ]
    if ctx.workspace_id and not testing and (wrong := open_questions.told(s, m, a)):
        lines.append("Causes that people have ruled out for this recording:")
        lines += wrong
    return "\n".join(lines)


def changes_of(m: Measurement, names: bool) -> list[str]:
    """What people have changed on purpose is no fault of a vehicle."""
    if not m.changed:
        return []
    about = "This recording is not real: people have made it from another one, with changes"
    if not names:
        return [f"{about}. What looks like a fault can be one of them."]
    every = [f"- {engine.describe(engine.Change(**x))}" for x in m.changed.changes]
    more = [f"- and {len(every) - MOST_SHOWN} more"] if len(every) > MOST_SHOWN else []
    return [f"{about}. These are no faults of the vehicle:", *every[:MOST_SHOWN], *more]


def _about_file(x: Beside, ctx: Context) -> str:
    kind = "a bus log" if is_bus_log(x.m.format) else "a measurement file"
    if kind != "a bus log" and x.m.frame_count:
        kind += " with frames of a bus"
    count, groups, _ = ctx.counts([x.m.id])
    begins = f"{seconds(abs(x.offset_ns))} {'before' if x.offset_ns < 0 else 'after'} the start of"
    if not x.offset_ns:
        begins = "at the same time as"
    return (
        f"Also in the window, [{x.letter}]: {kind}, {x.m.format.upper()}, "
        f"{length_of(x.m)}, {count} signals in {groups} groups or messages. The user "
        f"has placed it so that it begins {begins} A, which can be not exact."
    )


def _known(s: Session, m: Measurement, a: Analysis, ctx: Context) -> list[str]:
    """Solved cases whose pattern is in this recording"""
    wanted = {x.casefold() for x in a.context.get("tags", ())}
    lines = []
    problems = [(x.id, found) for x, found in auto_checks.known_problems(s, m)]
    cases = ctx.library.cases([i for i, _ in problems])
    for x, found in ((cases[i], found) for i, found in problems if i in cases):
        if x.tags and not wanted <= {t.casefold() for t in x.tags}:
            continue
        if not told_of(x.pattern, a.context["where"], ctx.may_see):
            continue
        names = contract.FIELDS[KnowledgeKind.CASE]
        texts = (f"{names[k]}: {' '.join(y.split())[:600]}" for k, y in x.texts.items())
        lines.append(
            f"- “{x.title}”{x.trust}. Its pattern “{found['pattern']}” is true "
            f"{found['total']} times here, first at {seconds(found['first_ns'])}. {' '.join(texts)}"
        )
    if lines:
        lines = lines[:MOST_KNOWN]
        lines.insert(0, "Solved cases of the team whose pattern is in this recording. read_case "
                        "says how each was proved:")  # fmt: skip
    return lines


def signals_of(s: Session, files: list[str], ids: Iterable[str]) -> list[Signal]:
    order = {i: n for n, i in enumerate(ids)}
    rows = s.scalars(
        select(Signal)
        .join(ChannelGroup)
        .where(ChannelGroup.measurement_id.in_(files), Signal.id.in_(order))
        .options(joinedload(Signal.group))
    )
    return sorted(rows, key=lambda x: order[x.id])


def steps_of(s: Session, user: User, a: Analysis, talk: list[Analysis]) -> list[dict]:
    """The earlier steps of a conversation, each once: an answer also keeps those of others that it
    relies on. Without the code if the question may not use the same."""

    def versions(x: Analysis) -> list:
        return [(y["id"], y.get("folder", "")) for y in code_in_answers.chosen(x.context)]

    found: dict[str, dict] = {}
    for x in talk:
        steps = [y for y in x.steps if y["state"] == "done" and not y.get("repeated")]
        steps = contract.without_code(steps, Library(s, user, None).may_send_code)
        if source_code.hidden(s, user, x) or versions(x) != versions(a):
            why = "This step has used source code that this question cannot use."
            steps = [y | {"places": []} for y in code_in_answers.without_code(steps, why)]
        for y in steps:
            found.setdefault(y["id"], y)
    return list(found.values())


def told_before(talk: list[Analysis], steps: list[dict]) -> str:
    room = get_settings().ai_list_chars // OF_TALK
    before = conversation(talk, steps, room, room)
    return f"{before}\n\nThat was before. Now the new question, as above."


_A_SKILL = "How to look for such a problem. It says nothing about the recording."


def conversation(
    talk: Sequence[Analysis | KeptAnalysis], steps: list[dict], room: int, of_steps: int
) -> str:
    """The conversation so far. The newest parts are complete, as far as there is room."""
    turns = []
    for n, x in reversed(list(enumerate(talk, 1))):
        said = f"Question {n}: {x.question}\nAnswer {n}: {_said(x)}"
        if len(said) > room and turns:
            said = f"{said[:SHORTENED]}\n… (shortened)"
        turns.append(said)
        if (room := room - len(said)) <= 0 and n > 1:
            turns.append("Older questions are left out.")
            break
    room, results = of_steps, []
    for x in reversed(steps):
        text = _A_SKILL if skill_texts.used([x]) else x["text"]
        text = text if len(text) <= room else f"{text[:SHORTENED]}\n… (shortened)"
        if len(text) > room:
            results.append("Older steps are left out.")
            break
        room -= len(text)
        results.append(f"{x['id']}: {x.get('title', '')} ({x.get('detail', '')})\nResult:\n{text}")
    return "\n\n".join([
        "The conversation so far:", *reversed(turns), "Its steps:", *reversed(results),
    ])  # fmt: skip


def _said(a: Analysis | KeptAnalysis) -> str:
    if not a.result:
        return "None, because it was stopped or could not be finished."
    lines = [a.result["summary"]]
    for n, x in enumerate(a.result["causes"]):
        by = f" ({', '.join(x['evidence'])})" if x["evidence"] else ""
        wrong = " People have ruled this out." if str(n) in a.ruled_out else ""
        true = " People have confirmed this." if a.case_id and a.cause == n else ""
        title = f"- Cause {n + 1}, {x['likelihood']}: {x['title']}."
        lines.append(f"{title} {x['why']}{by}{wrong}{true}")
    lines += [f"- {x['kind']}: {x['text']} {x['why']}".rstrip() for x in a.result["advice"]]
    lines += [f"- Still open: {x}" for x in a.result["open"]]
    lines += [f"- Taken for granted: {x}" for x in a.result.get("assumed", ())]
    return "\n".join(lines)


def told_steps(steps: list[dict], room: int) -> str:
    """Each step once, in its order. Of older ones only the beginning if there is no room. What a
    skill says always stays complete, because the AI still has to follow it, and so does the ticket,
    because it says what the problem is."""
    short = to_shorten(steps, room)
    parts = []
    for x in steps:
        text = f"{x['text'][:SHORTENED]}\n… (shortened)" if x["id"] in short else x["text"]
        asked = f"{x['action']} ({x.get('detail', '')})" if x.get("detail") else x["action"]
        parts.append(f"{x['id']}: {asked}\nWhy: {x['why']}\nResult:\n{text}")
    return "\n\n".join(["Steps so far:", *(parts or ["None."])])


def to_shorten(steps: list[dict], room: int) -> set[str]:
    """The IDs of the steps that have no room any more. When there is too little, several are
    shortened at once: else each new step would change an old one, and the server of the AI would
    have to read everything after it again. For the same reason, one that was shortened stays so."""
    short: set[str] = set()
    whole = {x["id"] for x in steps if skill_texts.used([x]) or x.get("ticket")}
    letters = {x["id"]: len(x["text"]) for x in steps}
    for n in range(1, len(steps) + 1):
        there = [x["id"] for x in steps[:n]]
        most = max(room - sum(letters[i] for i in there if i in whole), room // 2)
        left = sum(SHORTENED if i in short else letters[i] for i in there if i not in whole)
        if left <= most:
            continue
        for i in there:
            if i in whole or i in short or letters[i] <= SHORTENED:
                continue
            # The newest one is what the AI has asked for.
            if left <= (most if i == there[-1] else most * KEPT):
                break
            short.add(i)
            left += SHORTENED - letters[i]
    return short
