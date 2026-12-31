"""The report of the AI, checked. What it says is never trusted: evidence has to exist, proposals
have to work, and nothing of it happens until a person clicks it."""

import logging
import re
from collections.abc import Collection, Iterable
from typing import Any

from app.agent import asking, report_check
from app.agent.context import Context
from app.agent.forms import AREAS, CodeCause, CodeReport, Lesson, Offer, Report
from app.agent.prompts import MOST_LEARNED
from app.agent.results import Waiting
from app.agent.steps import READ_TICKET
from app.agent.told import short_names
from app.agent.tools.code import line_that_was_read
from app.agent.words import END, to_ns
from app.domain.models import Measurement
from app.processing.formula import FormulaError
from app.services import domains, knowledge
from app.services.errors import ServiceError

log = logging.getLogger(__name__)

MOST_PLACES = 5  # in the source code, of a cause
# These show nothing about the recording
_NO_PROOF = ("use_skill", READ_TICKET, asking.ACTION)


def relied_on(result: dict, earlier: list[dict]) -> list[dict]:
    """Kept with the answer, so that it can be checked when the earlier question was deleted"""
    parts = [*result["causes"], *result["advice"], *result["learned"]]
    used = {e for x in parts for e in x["evidence"]}
    return [x | {"earlier": True} for x in earlier if x["id"] in used]


def clean(text: str, names: dict[str, str], most: int = 4000) -> str:
    """For the knowledge. The short names of signals, recordings and steps are only for the AI."""
    text = re.sub(r"\s*[(\[]\s*(?:E\d+(?:\s*(?:,|and|und)\s*)?)+[)\]]", "", text)
    for short, name in names.items():  # "S1 VehicleSpeed"
        text = re.sub(rf"\b{short}[ |](?={re.escape(name)})", "", text)
    text = re.sub(r"\b[SR]\d+\b", lambda x: names.get(x[0], x[0]), text)
    return text.strip()[:most]


def steps_in(given: Iterable[str], known: Collection[str]) -> list[str]:
    """The numbers of steps that the AI has named, if there are such steps"""
    found = (e for text in given for e in re.findall(r"E\d+", text.upper()))
    return [e for e in dict.fromkeys(found) if e in known]


def lessons(
    given: Iterable[Lesson],
    names: dict[str, str],
    known: Collection[str],
    most: int,
    there: Collection[str],
) -> list[dict]:
    """Rules and terms that the AI proposes, for a person to decide. `there`: the domains"""
    found = [
        {"kind": x.kind if x.kind == "term" else "rule", "title": clean(x.title, names, 200),
         "text": clean(x.text, names), "domain": domains.pick(x.domain, there),
         "evidence": steps_in(x.evidence, known)}
        for x in given
    ]  # fmt: skip
    return [x for x in found if x["title"] and x["text"]][:most]


def _learned(r: Report, ctx: Context, safe: dict[str, str], known: Collection[str]) -> list[dict]:
    """What nobody has asked for has to be good: a step shows it, and the knowledge has no entry
    with this title. `answer`: what a person has said to it, see agent/collecting.py."""
    if ctx.without or not ctx.workspace_id:  # in a test, people have nothing to decide
        return []
    given = lessons(r.learned, safe, known, len(r.learned), ctx.domains)
    found = [x for x in given if x["evidence"]]
    there = knowledge.titles(ctx.s, ctx.workspace_id, [x["title"] for x in found])
    new: dict[str, dict] = {}
    for x in found:
        if (title := x["title"].casefold()) not in there:
            new.setdefault(title, x | {"answer": None})
    return list(new.values())[:MOST_LEARNED]


def checked_report(
    r: Report, steps: list[dict], ctx: Context, m: Measurement, earlier: list[dict]
) -> dict[str, Any]:
    """What of the report is right in itself: evidence that exists, and proposals that work.
    `earlier`: steps of the conversation before."""
    every = [*earlier, *steps]
    done = {x["id"] for x in every if not x.get("repeated") and x["action"] not in _NO_PROOF}
    recordings = {y["name"]: y["filename"] for x in every for y in x["recordings"]}
    names = short_names(ctx)

    def written(text: str) -> str:
        """S1 and R1 are only for the AI."""
        known = names | recordings
        return re.sub(r"\b[SR]\d+\b", lambda x: known.get(x[0], x[0]), text.strip())[:4000]

    # For the knowledge: the name of a file can say who a customer is.
    safe = names | dict.fromkeys(recordings, "another recording")

    def proof(given: list[str]) -> list[str]:
        return steps_in(given, done)

    causes = []
    for x in r.causes[:5]:
        if not x.title.strip():
            continue
        evidence = proof(x.evidence)
        likely = x.likelihood if x.likelihood in ("high", "medium") and evidence else "low"
        tested = {y["id"]: y["cause"] for y in every if y.get("cause")}
        test = next((y for y in proof([x.test]) if y in tested), "")
        if test:
            likely = report_check.at_most(likely, tested[test]["state"])
            evidence = list(dict.fromkeys([*evidence, test]))
        cause = {"title": written(x.title), "why": written(x.why), "likelihood": likely,
                 "evidence": evidence, "test": test,
                 "tested": tested[test]["state"] if test else "",
                 "order": tested[test]["order"] if test else ""}  # fmt: skip
        if isinstance(x, CodeCause):
            places = _places(x.places, ctx)
            area = x.area if x.area in AREAS else ""
            if area == "software" and not places:  # nobody can check it
                cause["likelihood"] = "low"
            cause |= {"area": area, "places": places}
        causes.append(cause)
    logic = {}
    if isinstance(r, CodeReport):
        for key in ("logic", "setters", "rule"):
            there = [x for x in steps if x.get(key)]
            named = (x for x in every if x.get(key) and x["id"] in proof([r.logic]))
            best = next(named, there and there[-1])
            logic[key] = best[key] if best else ([] if key == "logic" else None)
    # The last check of each one counts, because the AI can have corrected its formulas.
    requirements = {x["requirement"]["id"]: x["requirement"] | {"step": x["id"]}
                    for x in steps if x.get("requirement")}  # fmt: skip
    offers = []
    for x in r.offers[:5]:
        try:
            offers.append({"title": written(x.title)[:200], **_offer(x, ctx, m)})
        except (ServiceError, FormulaError, Waiting) as e:
            log.info("A proposal of the assistant was left out: %s", e)
    return {
        "summary": written(r.summary),
        "causes": causes,
        "advice": [
            {"kind": "test" if x.kind == "test" else "fix", "text": written(x.text),
             "why": written(x.why), "evidence": proof(x.evidence)}
            for x in r.advice[:6]
            if x.text.strip()
        ],
        "offers": offers,
        "open": [written(x) for x in r.open[:5] if x.strip()],
        # The AI can forget it, but people have to know that their answer was missing.
        "assumed": [written(x) for x in r.assumed[:5] if x.strip()] or [
            f"Nobody has answered: “{x}”" for x in asking.open_ones(steps)],
        "domain": domains.pick(r.domain, ctx.domains) if ctx.domains else None,
        "learned": _learned(r, ctx, safe, done),
        "requirements": list(requirements.values()),
        "said": clean(r.said, safe, 1000),
        **logic,
    }  # fmt: skip


def _places(given: list[str], ctx: Context) -> list[dict]:
    """Only lines that the AI has read"""
    found = []
    for text in given[:MOST_PLACES]:
        try:
            path, line = line_that_was_read(ctx, text)
        except ServiceError as e:
            log.info("A place in the code was left out: %s", e)
            continue
        if (x := {"path": path, "line": line}) not in found:
            found.append(x)
    return found


def _offer(x: Offer, ctx: Context, m: Measurement) -> dict[str, Any]:
    length = m.duration_ns or END  # of an MF4 file, it can be unknown until it is read
    start, end = to_ns(x.start_s, 0), min(to_ns(x.end_s, length), length)
    has_time = x.start_s is not None or x.end_s is not None
    if has_time and (start > end or end == END):
        raise ServiceError(400, "This time is not in the recording.")
    time = {"start_ns": start, "end_ns": end} if has_time else {}
    match x.kind:
        case "signals":
            return {"kind": x.kind, "signals": [y.id for y in ctx.signals(x.signals)], **time}
        case "events":
            conditions = ctx.conditions(x.conditions, read=False)
            if ctx.formulas:
                raise ServiceError(400, "The event search has no formulas.")
            ctx.only_open(c.signal for c in conditions if c.signal)
            return {
                "kind": x.kind,
                "conditions": [
                    {"signal": c.signal.id, "operator": c.operator, "value": c.value}
                    for c in conditions
                    if c.signal
                ],
                "match": x.match,
                "least_ns": to_ns(x.least_s, 0),
            }
        case "bookmark" if x.start_s is not None:
            return {"kind": x.kind, "start_ns": start, "end_ns": start if x.end_s is None else end}
        case "formula":
            inputs = ctx.formula(x.formula)
            text = {"formula": x.formula.strip(), "unit": x.unit.strip()[:64]}
            return {"kind": x.kind, "inputs": inputs, **text}
    raise ServiceError(400, f"There is no proposal of the kind “{x.kind}”.")
