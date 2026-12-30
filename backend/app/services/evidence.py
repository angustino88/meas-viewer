"""What has proved a solved case: the steps of the assistant, and the signals in them.

The texts of a case say what a person has understood. How it was found, with which signals and
values, is in the conversation with the assistant. The assistant never reads that for another
question, because nobody has checked it. So when a person writes a case for an answer, the steps
behind it are copied into the case: they belong to what this person has confirmed.

The steps are kept as texts with the names of the signals, and without lines of source code.
"""

import re
from collections.abc import Callable, Collection, Iterable

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, joinedload

from app.domain.models import (
    Analysis,
    AnalysisState,
    ChannelGroup,
    KeptAnalysis,
    Knowledge,
    KnowledgeKind,
    Signal,
)
from app.services import source_code

MOST_STEPS = 12
MOST_OFFERED = 60  # steps of a conversation, to choose from
MOST_LETTERS = 2000  # of a step
MOST_SIGNALS = 20
MOST_PLACES = 10  # in the source code
SEARCHES = ("find_signals", "Find signals")  # they also list what does not matter
NO_CODE = "Source code is not kept with a case."

Answer = Analysis | KeptAnalysis


def talk_of(s: Session, x: Answer) -> list[Answer]:
    """All finished questions of the conversation of this answer, the oldest first"""
    table, thread = type(x), x.context.get("thread") or x.id
    here = [or_(table.id == thread, table.context["thread"].as_string() == thread)]
    if isinstance(x, Analysis):
        here += [
            Analysis.measurement_id == x.measurement_id,
            Analysis.test_id.is_(None),
            Analysis.state == AnalysisState.DONE,
        ]
    else:
        here.append(KeptAnalysis.workspace_id == x.workspace_id)
    return list(s.scalars(select(table).where(*here).order_by(table.created_at, table.id)))


def usable(talk: Iterable[Answer]) -> list[dict]:
    """The steps that show something about the recording. The knowledge is about others, a ticket is
    what people say, and the check of an answer, which only older ones have, is what the AI has
    thought."""
    found = {}
    for x in talk:
        for y in x.steps:
            again = y.get("repeated") or y["text"].startswith("You have done this before")
            other = y.get("sources") or y.get("ticket") or y.get("check")
            if y["state"] == "done" and not other and not again:
                found.setdefault(y["id"], y)
    return sorted(found.values(), key=lambda y: int(y["id"][1:]))


def of_answer(
    s: Session, x: Answer, cause: int | None, wanted: Collection[str] | None = None
) -> dict:
    """`wanted`: the numbers of the steps that a person has chosen, such as E4. Without them, those
    that the cause names."""
    causes = x.result["causes"] if x.result else []
    right = causes[cause] if cause is not None and cause < len(causes) else None
    if wanted is None:
        wanted = right["evidence"] if right else ()
    talk = talk_of(s, x)
    steps = [y for y in usable(talk) if y["id"] in wanted][:MOST_STEPS]
    return _kept(s, talk, steps, (right or {}).get("places", ()))


def offered(s: Session, x: Answer) -> dict:
    """All steps of the conversation, so that a person can choose"""
    talk = talk_of(s, x)
    return _kept(s, talk, usable(talk)[-MOST_OFFERED:], ())


def _kept(s: Session, talk: list[Answer], steps: list[dict], more: Iterable[dict]) -> dict:
    code = [y for x in talk for y in source_code.chosen(x.context)]
    if code:
        steps = source_code.without_code(steps, NO_CODE)
    signals = signals_of(s, talk)

    def of(y: dict) -> list[str]:
        search = y.get("action") in SEARCHES or y["title"] in SEARCHES
        return [] if search else [i for i in y["signals"] if i in signals]

    # A step with few signals says more about each of them than one with thirty.
    used = dict.fromkeys(i for y in sorted(steps, key=lambda y: len(y["signals"])) for i in of(y))
    places = [*more, *(p for y in steps for p in y.get("places", ()))]
    return {
        "steps": [
            {
                "id": y["id"],
                "title": y["title"],
                "detail": y.get("detail", ""),
                "text": _shortened(_with_names(y["text"], signals.values())),
                "signals": list(dict.fromkeys(signals[i]["name"] for i in of(y))),
            }
            for y in steps
        ],
        "signals": [
            {k: signals[i][k] for k in ("name", "unit", "group", "source", "origin")}
            for i in list(used)[:MOST_SIGNALS]
        ],
        "places": _places(places),
        "code": list({(y["project"], y["version"]): {k: y[k] for k in ("project", "version")}
                      for y in code}.values()) if places else [],
    }  # fmt: skip


def signals_of(s: Session, talk: Iterable[Answer]) -> dict[str, dict]:
    """All signals of these answers with their short names, by their IDs"""
    found: dict[str, dict] = {}
    files, ids, short = set(), set(), {}
    for x in talk:
        if isinstance(x, KeptAnalysis):  # nobody knows any more which control unit sent them
            found |= {y["id"]: {**y, "origin": y.get("origin", "")} for y in x.signals}
            continue
        files |= {x.measurement_id, *(y["id"] for y in x.context.get("beside", ()))}
        short |= {i: name for name, i in x.signals.items()}
        ids |= {i for y in x.steps for i in y["signals"]}
    if files:
        rows = s.scalars(
            select(Signal)
            .join(ChannelGroup)
            .where(ChannelGroup.measurement_id.in_(files), Signal.id.in_({*short, *ids}))
            .options(joinedload(Signal.group))
        )
        found |= {
            y.id: {
                "short": short.get(y.id, ""), "name": y.name, "unit": y.unit,
                "group": y.group.name, "source": y.group.source, "origin": y.origin,
                "computed": y.formula is not None,
            }
            for y in rows
        }  # fmt: skip
    return found


def _with_names(text: str, signals: Iterable[dict]) -> str:
    """S1 was only short for a signal in that conversation, and is another one in the next."""
    for x in signals:
        if x["short"]:
            text = re.sub(rf"\b{x['short']}[ |](?={re.escape(x['name'])})", "", text)
    return text


def _shortened(text: str) -> str:
    return text if len(text) <= MOST_LETTERS else f"{text[:MOST_LETTERS]}\n… (shortened)"


def _places(given: Iterable[dict]) -> list[dict]:
    found: dict[tuple[str, int], str] = {}
    for x in given:
        key = x["path"], x["line"]
        found[key] = found.get(key) or x.get("function", "")
    return [
        {"path": path, "line": line, "function": function}
        for (path, line), function in list(found.items())[:MOST_PLACES]
    ]


def of_case(s: Session, x: Knowledge) -> dict | None:
    """Of a case from before the steps were kept, they come from its answer, if that is there."""
    if x.kind != KnowledgeKind.CASE or x.evidence is not None:
        return x.evidence
    for table in (Analysis, KeptAnalysis):
        rows = select(table).where(table.case_id == x.id).order_by(table.created_at.desc())
        a = s.scalar(rows.limit(1))
        if a and a.result:
            return of_answer(s, a, a.cause)
    return None


def only(x: dict | None, wanted: Collection[str]) -> dict | None:
    """What stays when a person takes steps out of a case"""
    if x is None:
        return None
    steps = [y for y in x["steps"] if y["id"] in wanted]
    if len(steps) == len(x["steps"]):
        return x
    names = {n for y in steps for n in y["signals"]}
    return x | {"steps": steps, "signals": [y for y in x["signals"] if y["name"] in names]}


def size(x: dict | None) -> int:
    return sum(len(y["text"]) for y in x["steps"]) if x else 0


def words(x: dict | None) -> str:
    """With which a search finds the case, besides its texts"""
    if not x:
        return ""
    each = [n for y in x["signals"] for n in (y["name"], y["group"])]
    each += [n for y in x["places"] for n in (y["path"].rsplit("/", 1)[-1], y["function"])]
    return " ".join(dict.fromkeys(filter(None, each)))


def seen_by(x: dict, may_see: Callable[..., bool]) -> dict:
    """What the AI may know when the user has limited the signals. A step without signals, such as
    trouble codes, can still name what is hidden."""
    seen = [y for y in x["signals"] if may_see(y["group"], y["source"], y["origin"] or "")]
    names = {y["name"] for y in seen}
    steps = [y for y in x["steps"] if y["signals"] and names.issuperset(y["signals"])]
    return x | {"signals": seen, "steps": steps}
