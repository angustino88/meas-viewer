"""Whether a requirement is met"""

import numpy as np

from app.agent.context import Context
from app.agent.results import Result
from app.agent.tools.rules import LEAST_DELAY, end_of, on_bus, steps_on_bus, values_during
from app.agent.tools.tool import Needs, Tool, the_text
from app.agent.words import BEFORE, MOST_EVENTS, counted, seconds, span_of, standing
from app.processing import requirement
from app.services import knowledge
from app.services.errors import ServiceError

_MET = {
    "met": "MET in this recording: whenever it applied, it was true.",
    "not_met": "NOT MET.",
    "untested": "NOT TESTED: the situation in which it applies was never there, or not for long "
                "enough, so this recording says nothing about it.",
    "unknown": "CANNOT BE CHECKED with this recording.",
}  # fmt: skip


def _met(x: requirement.Checked) -> str:
    if len(x.starts):
        return "not_met"
    if x.applied:
        return "met"
    return "unknown" if x.unclear or not x.known_ns else "untested"


def _requirement_told(x: dict) -> str:
    lines = [f"Requirement {x['id']} from “{x['title']}”{standing(x['standing'], x['valid'])}:"]
    lines += [x["text"], ""]
    if x["must"]:
        lines.append(f"When: {x['when'] or 'always'}. Then must be true: {x['must']}")
    lines.append(f"Result: {_MET[x['state']]}{' ' * bool(x['why'])}{x['why']}")
    if x["state"] == "unknown":
        return "\n".join(lines)
    if x["when"] and x["applied"]:
        lines.append(f"It applied {counted(x['applied'], 'time')}.")
    if x["short"]:
        lines.append(f"{counted(x['short'], 'other time')}, the situation ended before it had to "
                     "be true.")  # fmt: skip
    if x["total"]:
        lines.append(f"It was wrong {counted(x['total'], 'time')}, {seconds(x['different_ns'])} in "
                     "total.")  # fmt: skip
        if x["total"] > len(x["times"]):
            lines.append(f"The {len(x['times'])} longest ones:")
        for n, d in enumerate(x["times"], 1):
            values = ", ".join(f"{v['name']} is {v['value']}" for v in d["values"])
            lines.append(f"{n}. {span_of(d['start_ns'], d['end_ns'])}"
                         + (f" ({values})" if values else ""))  # fmt: skip
    if x["when"]:
        lines.append(f"Up to {seconds(x['delay_ns'])} were allowed until it is true.")
    elif x["delay_ns"]:
        lines.append(f"It was allowed to be untrue for up to {seconds(x['delay_ns'])} at a time.")
    if x["unknown_ns"] > max(x["delay_ns"], LEAST_DELAY):
        lines.append(f"Not known for {seconds(x['unknown_ns'])}, because something is missing.")
    return "\n".join(lines)


def check_requirement(
    ctx: Context, name: str, when: str, must: str, start: int, end: int, delay: int, why: str = ""
) -> Result:
    """Whether the whole recording meets a requirement of the knowledge: each time when `when`
    is true, `must` has to be true too, after `delay` at the latest. Without `when`, it has to
    be true always, or untrue only for `delay` at a time. The text is always the one of the
    knowledge, so that people can compare it with the formulas. Without `must`, it cannot be
    checked, because of `why`."""
    wanted = knowledge.requirements(ctx.s, ctx.workspace_id, name, ctx.tags)
    if not wanted:
        raise ServiceError(400, f"The knowledge has no requirement “{name.strip()[:100]}”. "
                                "Search for it first, and use its whole ID.")  # fmt: skip
    of = wanted[0]
    row: dict = {
        "id": of.id, "text": of.text, "entry": of.entry.id, "title": of.entry.title,
        "part": of.part, "standing": of.state, "valid": of.valid, "when": "",
        "must": "", "state": "unknown", "why": "", "signals": [],
        "delay_ns": delay, "applied": 0, "short": 0, "total": 0, "different_ns": 0,
        "unknown_ns": 0, "start_ns": start, "end_ns": end_of(ctx, start, end), "times": [],
    }  # fmt: skip
    if not must.strip():
        row["why"] = why.strip()[:300] or "The recording does not have the signals for it."
        return _requirement(ctx, row, wanted)
    shown = ctx.condition(must)
    given = ctx.condition(when) if when.strip() else None
    both = [x for x in (given, shown) if x]
    row |= {"when": given.name if given else "", "must": shown.name,
            "signals": [y.id for y in ctx.real(both)]}  # fmt: skip
    problems = ctx.read(both)
    if bad := next((x for x in both if x.id in problems), None):
        row["why"] = f"{bad.name} {problems[bad.id]}."
        return _requirement(ctx, row, wanted)
    there, cycle = on_bus(ctx, both, problems)
    slack = min(max(2 * cycle, LEAST_DELAY), BEFORE)
    if given:  # the bus also needs time
        delay = max(delay, slack)
    applies = steps_on_bus(ctx, given, there) if given else None
    met = steps_on_bus(ctx, shown, there)
    found = requirement.check(applies, met, start, row["end_ns"], delay, slack)
    long = found.ends - found.starts
    times = [{"start_ns": int(found.starts[i]), "end_ns": int(found.ends[i]), "values": []}
             for i in np.sort(np.argsort(-long, kind="stable")[:MOST_EVENTS])]  # fmt: skip
    values_during(ctx, times, ctx.real(both), there)
    row |= {
        "state": _met(found), "delay_ns": delay, "applied": found.applied,
        "short": found.short, "total": len(long), "different_ns": int(long.sum()),
        "unknown_ns": found.unknown_ns, "times": times,
    }  # fmt: skip
    if row["state"] == "unknown":
        row["why"] = "Its signals are missing at the times when it applies."
    return _requirement(ctx, row, wanted)


def _requirement(ctx: Context, row: dict, wanted: list[knowledge.Requirement]) -> Result:
    others = [f"“{x.entry.title}”" for x in wanted[1:4] if x.text != wanted[0].text]
    text = _requirement_told(row)
    if others:
        text += (f"\nAnother text for this ID is in {', '.join(others)}. This is the one of "
                 "the newest file.")  # fmt: skip
    source = {"name": row["id"], "id": row["entry"], "kind": "document", "title": row["title"],
              "page": None, "part": row["part"]}  # fmt: skip
    times = [{k: x[k] for k in ("start_ns", "end_ns")} for x in row["times"][:3]]
    return Result(text, row["signals"], times, sources=[source], requirement=row)


CHECK_REQUIREMENT = Tool(
    "check_requirement",
    "Check a requirement",
    tells="""\
- check_requirement: `text` with the ID of one requirement that you have read, `when` with a \
formula for the situation in which it applies, such as "S1 > 5 and S2 == 1", or empty if it always \
applies, and `must` with a formula for what has to be true then, such as "S3 == 2". `least_s` is \
the time that the requirement allows after the situation has begun. If `when` is empty, it is how \
long `must` may be untrue at a time, such as 0.3 for "for 0.3 s at most", and 0 for "never". The \
server compares both over the whole recording, or from `start_s` to `end_s`, and lists every time \
when it was not met.""",
    run=lambda ctx, x, given: check_requirement(
        ctx, x.text, x.when, x.must, given.start, given.end, given.least, x.why
    ),
    needs=Needs.REQUIREMENTS,
    detail=the_text,
)
