"""Search for events, here and in other recordings"""

from sqlalchemy import func, select

from app.agent.context import Context
from app.agent.forms import Condition
from app.agent.results import Result, Waiting
from app.agent.tools.tool import Tool
from app.agent.words import MOST_EVENTS, length_of, seconds, span_of, state_of
from app.domain.models import ChannelGroup, Measurement, Signal
from app.query import hits
from app.services import auto_checks, conversion, event_search
from app.services.errors import ServiceError

MOST_MEASURED = 10  # events for which the values of other signals are told
MOST_COURSES = 4  # events for which it is also told how the values go
LEAST_MOVE = 0.05  # of its whole range a value has to move, else it is only noise
AROUND_IT = 300_000_000, 1_000_000_000  # ns before and after an event: at least and at most


def _around(start: int, end: int) -> tuple[int, int]:
    """An event with a bit of the time before and after it, where a cause can be"""
    more = min(max(end - start, AROUND_IT[0]), AROUND_IT[1])
    return max(start - more, 0), end + more


def find_events(
    ctx: Context, given: list[Condition], match: str, least_ns: int, measured: list[str]
) -> Result:
    conditions = ctx.conditions(given)
    others = ctx.signals(measured) if measured else []
    problems = ctx.read(others) if others else {}
    found = ctx.search(ctx.m, conditions, match, least_ns)
    used = [x.id for x in ctx.real([c.signal for c in conditions if c.signal])]
    lines = [f"Searched: {ctx.told(conditions, match)}"]
    if not len(found.starts):
        return Result(f"{lines[0]}\nThis is never true in the recording.", used)
    rows = found.listed(MOST_EVENTS)
    lines.append(f"True {rows['total']} times, {seconds(rows['total_ns'])} in total.")
    if rows["total"] > MOST_EVENTS:
        lines.append(f"The first {MOST_EVENTS}:")
    events = [
        f"{i}. {span_of(e['start_ns'], e['end_ns'])}" for i, e in enumerate(rows["events"], 1)
    ]
    first = slice(MOST_MEASURED)
    ways = False
    for x in others:
        if x.id in problems:
            lines.insert(1, f"{ctx.named(x)}: {problems[x.id]}")
            continue
        v = hits.measure(ctx.folder / x.file, x.column, found.starts[first], found.stops[first])
        for i, (low, high) in enumerate(zip(v.lows, v.highs, strict=True)):
            a, b = state_of(x, float(low)), state_of(x, float(high))
            events[i] += f"; {ctx.label(x)} " + (a if a == b else f"{a} to {b}")
            if i < MOST_COURSES:
                e = rows["events"][i]
                least = LEAST_MOVE * (v.high - v.low)
                way = ctx.course(x, *_around(e["start_ns"], e["end_ns"]), least=least)
                events[i] += f" ({way})" if way else ""
                ways = ways or bool(way)
    if ways:
        lines.append("In brackets: how the value goes, from shortly before to shortly after.")
    # Only what others can search for too can become the pattern of a case.
    searched = [c.signal for c in conditions if c.signal]
    only_here = any(x.id in ctx.formulas or ctx.mark(x) for x in searched)
    search = None if only_here else {
        "conditions": [
            {"signal": c.signal.id, "operator": c.operator, "value": c.value}
            for c in conditions
            if c.signal
        ],
        "match": match, "least_ns": least_ns, "total": rows["total"],
    }  # fmt: skip
    return Result(
        "\n".join([*lines, *events]),
        list(dict.fromkeys(used + [x.id for x in ctx.real(others)])),
        rows["events"],
        search,
    )


def other_recordings(ctx: Context, given: list[Condition], match: str, least_ns: int) -> Result:
    """The same search in other recordings of the workspace that have signals with the same name
    and unit."""
    if not ctx.workspace_id:
        raise ServiceError(403, "The user cannot open other recordings of this workspace.")
    conditions = ctx.conditions(given)
    used = ctx.real([c.signal for c in conditions if c.signal])
    there = ctx.there()
    have = [
        Measurement.id.in_(
            select(ChannelGroup.measurement_id).join(Signal).where(Signal.name == name)
        )
        for name in {x.name for x in used}
    ]
    count = select(func.count()).select_from(Measurement)
    among = ctx.s.scalar(count.where(*there)) or 0
    fitting = ctx.s.scalar(count.where(*there, *have)) or 0
    others = ctx.others(*have)
    if not among:
        return Result("There are no other recordings in this workspace.")
    done, waiting = ctx.memo.setdefault("found", {}), False
    for m in others:
        if m.id in done:
            continue
        try:
            done[m.id] = _in_other(ctx, m, conditions, match, least_ns)
        except Waiting:
            waiting = True
    if waiting:
        raise Waiting
    lines = [f"Searched: {ctx.told(conditions, match)}"]
    lines.append(f"{fitting} of {among} other recordings have signals with these names.")
    if fitting > len(others):
        which = f"{len(others)} of them were searched, those most like this one first:"
        newest = f"the newest {len(others)} of them were searched:"
        lines.append(f"Only {which if ctx.alike else newest}")
    for i, m in enumerate(others, 1):
        why = f", {like}" if (like := ctx.like_this(m)) else ""
        lines.append(f"R{i} ({length_of(m)}{why}): {done[m.id]}")
    return Result(
        "\n".join(lines),
        [x.id for x in used],
        recordings=[
            {"name": f"R{i}", "id": m.id, "filename": m.filename} for i, m in enumerate(others, 1)
        ],
    )


def _in_other(
    ctx: Context,
    m: Measurement,
    conditions: list[event_search.Condition],
    match: str,
    least_ns: int,
) -> str:
    there, same = [], {}
    for x in ctx.real([c.signal for c in conditions if c.signal]):
        ref = {"name": x.name, "group": x.group.name, "source": x.group.source}
        other = auto_checks.find_signal(ctx.s, m.id, ref)
        if other is None or other.unit.strip() != x.unit.strip():
            return f"does not have the signal {x.name}"
        same[x.id] = other
    for c in conditions:
        assert c.signal
        other = same.get(c.signal.id) or _calculated_in(ctx, m, c.signal, same)
        if isinstance(other, str):
            return other
        there.append(event_search.Condition(other, c.operator, c.value))
    try:
        found = ctx.search(m, there, match, least_ns)
    except ServiceError as e:
        ctx.s.rollback()
        return e.message
    for c, other in zip(conditions, there, strict=True):
        assert c.signal and other.signal
        if c.signal.value_table and state_of(c.signal, c.value) != state_of(other.signal, c.value):
            return f"{c.signal.name} has other states there, so it was not searched"
    if not len(found.starts):
        return "never true"
    total = int((found.ends - found.starts).sum())
    return (
        f"true {len(found.starts)} times, {seconds(total)} in total, "
        f"first at {seconds(int(found.starts[0]))}"
    )


def _calculated_in(
    ctx: Context, m: Measurement, x: Signal, same: dict[str, Signal]
) -> Signal | str:
    """The same formula in another recording, or why this is not possible"""
    formula, inputs = ctx.formulas[x.id]
    others = {n: same[i.id] for n, i in inputs.items()}
    conversion.request(ctx.s, list(others.values()))
    for other in others.values():
        if conversion.state_of(other) == "pending":
            raise Waiting
        if problem := event_search.problem_of(other):
            return problem
    result = ctx.result_of(formula, others, x.name)
    try:
        ctx.calculate(result, ctx.storage.processed_dir(m.id))
    except ServiceError as e:
        return e.message
    return result if result.group.sample_count else "its signals are never there together"


FIND_EVENTS = Tool(
    "find_events",
    "Search events",
    tells="""\
- find_events: `conditions`, each with `signal`, `operator` (<, <=, =, !=, >=, > or invalid) and \
`value`: a number, the text of a state, or another signal such as "S1" or "0.8 * S1". `match` says \
whether all or any of them must be true, \
and `least_s` for how long. With `signals`, it also tells the values of these during each event, \
and how they rise and fall around the first ones.""",
    run=lambda ctx, x, given: find_events(ctx, x.conditions, x.match, given.least, x.signals),
)


OTHER_RECORDINGS = Tool(
    "other_recordings",
    "Search other recordings",
    tells="""\
- other_recordings: the same `conditions`, `match` and `least_s` in other recordings of the team, \
to see whether something is new or always there. Those of the same folder or tags come first, \
which are often of the same vehicle.""",
    run=lambda ctx, x, given: other_recordings(ctx, x.conditions, x.match, given.least),
)
