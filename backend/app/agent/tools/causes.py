"""What changed, what goes with something, and whether a cause fits"""

import math
import re
from collections import Counter
from dataclasses import asdict, dataclass
from itertools import groupby

import numpy as np
import pyarrow.parquet as pq
from sqlalchemy import select
from sqlalchemy.orm import joinedload

from app.agent.context import Context, last_time
from app.agent.forms import AnyAction, Condition
from app.agent.results import Result
from app.agent.tools.tool import Given, Tool
from app.agent.words import BEFORE, END, MOST_EVENTS, counted, rounded, seconds, span_of, state_of
from app.domain.models import ChannelGroup, Signal
from app.query import before_during, contrast
from app.query import cause as cause_test
from app.services import event_search, learned
from app.services.errors import ServiceError

MOST_COMPARED = 2000  # signals, for what has changed
MOST_BY_WORDS = 300  # of them, if there are more and it has said what to look for
MOST_CHANGED = 15  # states, and as many values
MOST_ORDERED = 60  # signals that go with something, for which it is looked at how they begin
MOST_BEFORE = 8  # of them that begin before it, and as many at the same time
MOST_OTHERS = 5  # that begin after it, or are less clear
CLEAR = 0.6  # of `Difference.score`. With less, it is more often chance than a cause
MOST_READ = 400_000_000  # values of all signals that are compared, in the whole recording
MOST_NOT_ALWAYS = 0.9  # of the recording. What is true longer cannot be compared with the rest
FEW_EVENTS = 3  # with less, much is there by chance
MOST_OF_MESSAGE = 4
MOST_NUMBERED = 6
OF_A_LIST = 4  # signals that only differ in numbers


_TESTED = {
    "fits": "FITS: it was there each time when the effect began, and as long as the effect. This "
    "is what a cause does, but also what another effect of the same cause does.",
    "starts": "CAN HAVE STARTED IT: it was there each time when the effect began, but the effect "
    "went on without it. It is only the cause if the effect stays by itself once it has begun. "
    "Else it is another cause.",
    "partly": "FITS ONLY PARTLY: the effect was also there without it. Either it is not the cause, "
    "or not the only one, or the conditions for the effect also find another problem. Look at the "
    "effects without it, and test it again with `start_s` and `end_s` if they are something else.",
    "always": "SAYS LITTLE: it was there nearly the whole time, also without the effect, so it "
    "does not say why the effect was there just then.",
    "no": "DOES NOT FIT: it was missing at nearly all of the effects, so it is not their cause.",
}


_ORDERS = {
    "before": " This is clearly before, as a cause does.",
    "together": " The bus sends one after the other, so nobody can tell which was first. It can "
    "also be another effect of the same cause: “What goes with it” lists what begins before the "
    "effect.",
    "after": " This is clearly after, so it is rather an effect too. “What goes with it” lists "
    "what begins before the effect.",
    "mixed": " It is not the same each time, so the order says nothing.",
    "": "",
}


def _cause_told(x: dict) -> str:
    lines = [f"Cause: {x['cause']}", f"Effect: {x['effect']}"]
    if x["state"] == "never":
        return "\n".join([*lines, "NOT TESTED: the effect is never there in this time. Other "
                                  "conditions for it are needed."])  # fmt: skip
    lines.append(_TESTED[x["state"]])
    if not x["causes"]:
        return "\n".join([*lines, "The cause is never there in the whole recording."])
    lines.append(
        f"There at {x['met']} of {counted(x['effects'], 'effect')}, during {x['during']:.0%} of "
        f"their time, and during {x['share']:.0%} of the whole recording."
    )
    if (at := x["begins_ns"]) is not None:
        when = "at the same time as" if abs(at) < contrast.SHORTEST else (
            f"{seconds(abs(at))} {'before' if at < 0 else 'after'}")  # fmt: skip
        lines.append(f"It begins {when} the effect{' (median)' * (x['met'] > 1)}."
                     f"{_ORDERS[x['order']]}")  # fmt: skip
    if x["alone"]:
        lines.append(f"It was there {x['alone']} of {x['causes']} times without the effect. Then "
                     "something else must be needed too.")  # fmt: skip
    if x["missed"]:
        some = ", ".join(span_of(y["start_ns"], y["end_ns"]) for y in x["missed"])
        lines.append(f"Effects without it: {some}.")
    if x["effects"] < FEW_EVENTS:
        lines.append(f"With only {counted(x['effects'], 'effect')}, this can also be chance.")
    return "\n".join(lines)


def _rule_of_values(x: Signal, rule: contrast.Rule) -> str:
    if rule.invalid:
        return "invalid"
    if rule.value is not None:
        return state_of(x, rule.value)
    low, high = rule.low > -math.inf, rule.high < math.inf
    if low and high:
        return f"between {rule.low:.4g} and {rule.high:.4g}"
    return f"above {rule.low:.4g}" if low else f"below {rule.high:.4g}"


@dataclass
class _Goes:
    """A signal that goes with something, and when it begins"""

    x: Signal
    d: contrast.Difference
    alike: str
    order: contrast.Order
    place: contrast.Place

    def score(self, events: int) -> float:
        """How well it goes with them. What begins first can also end first, so of a cause only
        counts whether it is there each time, and how seldom without them."""
        if self.place != "before":
            return self.d.score
        return (self.order.count / events - self.order.alone) * (1 - (self.d.usual or 0))


# In this order: what the AI reads first, it looks at first. Each with its title and how many
_GO_WITH = {
    "before": ("Begins clearly before it, so one of these can be the cause. First what is there "
               "most seldom without it:",
               MOST_BEFORE),
    "together": ("Begins at the same time. The bus sends one after the other, so nobody can tell "
                 "which was first:", MOST_BEFORE),
    "others": ("Begins after it, not each time in the same order, or is less clear:", MOST_OTHERS),
    "numbered": ("Of numbered signals, such as a list of objects:", MOST_NUMBERED),
}  # fmt: skip


def _goes_with(g: _Goes, events: int) -> str:
    x, d = g.x, g.d
    text = f"{_rule_of_values(x, d.rule)} {d.inside:.0%} of the time during it, {d.outside:.0%}"
    text += " else"
    if d.rule.value is None and not d.rule.invalid:
        low, high = (f"{rounded(a)} to {rounded(b)}" if a != b else rounded(a)
                     for a, b in d.usually)  # fmt: skip
        text += f" (mostly {low}, else {high})"
    if events > 1:
        text += f"; in {g.order.count} of {events} events"
    if after := g.order.after:
        middle = int(np.median(after))
        when = "at the same time" if abs(middle) < contrast.SHORTEST else (
            f"{seconds(abs(middle))} {'before' if middle < 0 else 'after'} it"
        )  # fmt: skip
        text += f"; begins {when}" + " (median)" * (len(after) > 1)
    return text


def _first_of_each[T](rows: list[tuple[float, Signal, T]]) -> list[tuple[Signal, T, str]]:
    """The best ones, but only one of signals that only differ in numbers, and few of a message."""
    rows = sorted(rows, key=lambda x: (x[0], x[1].name))
    alike = Counter(_without_numbers(x) for _, x, _ in rows)
    of_message: Counter[str] = Counter()
    chosen, seen = [], set()
    for _, x, c in rows:
        shape = _without_numbers(x)
        if shape in seen or of_message[shape[1]] >= MOST_OF_MESSAGE:
            continue
        seen.add(shape)
        of_message[shape[1]] += 1
        others = alike[shape] - 1
        chosen.append((x, c, f" (and {others} that only differ in numbers)" if others else ""))
    return chosen


def _without_numbers(x: Signal) -> tuple[str, str]:
    return re.sub(r"\d+", "0", x.name), re.sub(r"\d+", "0", x.group.name)


def what_changed(ctx: Context, text: str, start: int, end: int) -> Result:
    """Compares a moment with the time before it, for all signals, or for those with these words
    if there are too many."""
    if not start:
        raise ServiceError(400, "This action needs `start_s`, with some time before it.")
    before = max(start - max(end - start, BEFORE), 0)
    signals = _to_compare(ctx, text)
    problems = ctx.read(signals)
    states: list[tuple[float, Signal, before_during.Change]] = []
    values: list[tuple[float, Signal, before_during.Change]] = []
    good = sorted((x for x in signals if x.id not in problems), key=lambda x: x.file or "")
    for file, some in groupby(good, key=lambda x: x.file or ""):
        by_column = {x.column: x for x in some}
        found = before_during.compare(ctx.folder / file, list(by_column), before, start, end)
        for column, c in found.items():
            x = by_column[column]
            known = {float(k) for k in x.value_table or ()}
            if known and set(c.before) | set(c.during) <= known:
                if c.new and c.new_usual <= before_during.USUAL:
                    states.append((c.new_usual, x, c))
            elif c.score >= before_during.LEAST:
                values.append((-c.score, x, c))
    lines = [f"{span_of(start, end)}, compared with {span_of(before, start)}. {len(good)} signals."]
    listed = []

    def tell(title: str, rows: list[tuple[float, Signal, before_during.Change]], most: int):
        best = _first_of_each(rows)
        if best:
            lines.append(title)
        shown = best[:most]
        if rows is states:
            shown.sort(key=lambda x: x[1].new_at)
        for x, c, alike in shown:
            if new := c.new if x.value_table and c.new_at else []:
                old, new = (", ".join(state_of(x, v) for v in y[:4]) for y in (c.before, new))
                text = f"before {old}; {new} from {seconds(c.new_at)}"
            else:
                text = f"before {c.told(0)}; then {c.told(1)}"
                # Only if it turns. Else both ranges already say whether it rises or falls.
                way = ctx.course(x, before, end, parts=2) if rows is values else ""
                text += f"; {way}" if way else ""
            lines.append(f"{ctx.named(x)} ({x.group.name}): {text}{alike}")
            listed.append(x)
        if len(best) > most:
            lines.append(f"… and {len(best) - most} more")

    # The objects of a camera come and go all the time. Else they take all places.
    slots = Counter(_without_numbers(x) for x in signals)
    numbered = [x for x in states + values if slots[_without_numbers(x[1])] >= OF_A_LIST]
    states[:] = [x for x in states if slots[_without_numbers(x[1])] < OF_A_LIST]
    values[:] = [x for x in values if slots[_without_numbers(x[1])] < OF_A_LIST]
    # From the clearest to the usual one, as with the values
    numbered = [(x[2].new_usual - 1 if x[2].new else x[0], *x[1:]) for x in numbered]
    tell("New states, the first one first:", states, MOST_CHANGED)
    tell("Values that have moved in an unusual way, the clearest first:", values, MOST_CHANGED)
    tell("Of numbered signals, such as a list of objects:", numbered, MOST_NUMBERED)
    if not listed:
        lines.append("Nothing unusual has changed.")
    return Result("\n".join(lines), [x.id for x in listed], [{"start_ns": start, "end_ns": end}])


def _to_compare(ctx: Context, text: str) -> list[Signal]:
    count = ctx.signal_counts[2]
    there = (
        select(Signal)
        .join(ChannelGroup)
        .where(
            ChannelGroup.measurement_id.in_(ctx.ids),
            ChannelGroup.sample_count > 0,
            Signal.kind == "numeric",
        )
        .options(joinedload(Signal.group))
    )
    if text.strip():
        memory = learned.inputs(ctx.s, ctx.workspace_id)
        rows, _ = ctx.by_words(text, MOST_BY_WORDS, memory)
        found = ctx.s.scalars(there.where(Signal.id.in_([x.id for x, *_ in rows]))).all()
    elif count > MOST_COMPARED:
        raise ServiceError(
            400,
            f"There are {count} signals, which are too many to compare. Say in `text` which "
            "ones, such as “brake pressure”.",
        )
    else:
        found = ctx.s.scalars(there).all()
    signals = [x for x in found if ctx.may_see(x.group.name, x.group.source, x.origin)]
    if not signals:
        raise ServiceError(404, f"There are no signals to compare. {ctx.hidden()}".strip())
    return signals


def what_goes_with(
    ctx: Context, given: list[Condition], match: str, least_ns: int, text: str, start: int, end: int
) -> Result:
    """Which other signals are different while the conditions are true, or in this time, than in
    the rest of the recording"""
    own: set[str] = set()
    if given:
        conditions = ctx.conditions(given)
        own = {x.id for x in ctx.real([c.signal for c in conditions if c.signal])}
        found = ctx.search(ctx.m, conditions, match, least_ns)
        about = ctx.told(conditions, match)
        if not len(found.starts):
            return Result(f"Searched: {about}\nThis is never true in the recording.", [*own])
        starts, ends = found.starts, found.ends
    elif start or end < END:
        about = f"the time {span_of(start, min(end, ctx.m.duration_ns or end))}"
        starts, ends = np.array([start]), np.array([end])
    else:
        raise ServiceError(400, "This action needs `conditions`, or `start_s` and `end_s`.")
    signals = [x for x in _to_compare(ctx, text) if x.id not in own]
    problems = ctx.read(signals)
    good = sorted((x for x in signals if x.id not in problems), key=lambda x: x.file or "")
    files = {file: list(some) for file, some in groupby(good, key=lambda x: x.file or "")}
    length = ctx.m.duration_ns or max((last_time(ctx.folder / f) for f in files), default=0)
    starts, ends = contrast.events(starts, ends, length)
    during = int((ends - starts).sum())
    if not during:
        raise ServiceError(400, "This time is not in the recording.")
    if during > MOST_NOT_ALWAYS * length:
        return Result(f"{about}: this is nearly the whole recording, so there is no rest to "
                      "compare it with.", [*own])  # fmt: skip
    size = sum(pq.read_metadata(ctx.folder / f).num_rows * len(x) for f, x in files.items())
    if size > MOST_READ:
        raise ServiceError(400, "These signals have too many samples to compare. Say in `text` "
                                "which ones, such as “brake pressure”.")  # fmt: skip
    at = contrast.moments(starts, ends, length)
    rows: list[tuple[float, Signal, contrast.Difference]] = []
    for file, some in files.items():
        by_column = {x.column: x for x in some}
        states = {x.column for x in some if x.value_table}
        different = contrast.compare(ctx.folder / file, list(by_column), states, at)
        rows += [(-d.score, by_column[c], d) for c, d in different.items()]
    parts, first_seen = len(starts), int(starts[0])
    starts, ends = contrast.joined(starts, ends)
    count = len(starts)
    near = f" (those less than {seconds(contrast.JOINED)} apart count as one)"
    noise = "" if count == parts else near
    lines = [
        f"During it: {about}. {counted(count, 'event')}{noise}, {seconds(during)} in total, "
        f"compared with the other {seconds(length - during)} of the recording. "
        f"{len(good)} signals."
    ]
    best = _first_of_each(rows)
    cycle = ctx.cycle(ctx.real([c.signal for c in conditions if c.signal]) if given else [])
    found_at: dict[str, list[_Goes]] = {k: [] for k in _GO_WITH}
    slots = Counter(_without_numbers(x) for x in signals)
    for x, d, alike in best[:MOST_ORDERED]:
        order = contrast.order(ctx.folder / (x.file or ""), x.column, d.rule, starts, ends, length)
        place = contrast.place(order.after, cycle, order.cycle)
        goes = _Goes(x, d, alike, order, place)
        # The objects of a camera come and go all the time. Else they take all places.
        in_list = slots[_without_numbers(x)] >= OF_A_LIST
        clear = place in ("before", "together") and goes.score(count) >= CLEAR
        found_at["numbered" if in_list else place if clear else "others"].append(goes)
    for some in found_at.values():
        # At one moment, each value that moves slowly is in a band of its own. A state, or a
        # value above a limit, says more.
        some.sort(key=lambda g: (count < FEW_EVENTS and g.d.rule.band, -g.score(count)))
    told = []
    for kind, (title, most) in _GO_WITH.items():
        if some := found_at[kind]:
            lines.append(title)
            lines += [f"{ctx.named(g.x)} ({g.x.group.name}): {_goes_with(g, count)}{g.alike}"
                      for g in some[:most]]  # fmt: skip
            told += some[:most]
    if left := len(best) - len(told):
        lines.append(f"… and {left} more, which are less clear")
    if not best:
        lines.append("No other signal is clearly different during it.")
    elif count < FEW_EVENTS:
        lines.append(f"With only {counted(count, 'event')}, some of this can be chance.")
    if best:
        lines.append("What goes with it is no proof. What begins before it can be a cause, and "
                     "what begins after it is rather an effect.")  # fmt: skip
    if best and not given:
        lines.append(f"The time was given and not measured: what begins shortly before "
                     f"{seconds(first_seen)} can also be an effect. `conditions` are more "
                     "exact.")  # fmt: skip
    first = zip(starts[:MOST_EVENTS].tolist(), ends[:MOST_EVENTS].tolist(), strict=True)
    ranges = [{"start_ns": a, "end_ns": b} for a, b in first]
    earlier = [{"id": g.x.id, "name": g.x.name, "before_ns": -int(np.median(g.order.after)),
                "events": g.order.count} for g in found_at["before"]]  # fmt: skip
    goes_row = {"effect": about, "events": count, "before": earlier[:MOST_BEFORE]}
    goes_row |= {k: [g.x.name for g in found_at[k][: _GO_WITH[k][1]]] for k in _GO_WITH
                 if k != "before"}  # fmt: skip
    return Result("\n".join(lines), [g.x.id for g in told], ranges,
                  goes=goes_row if given else None)  # fmt: skip


def test_cause(
    ctx: Context,
    given: list[Condition],
    match: str,
    least_ns: int,
    cause: str,
    start: int,
    end: int,
) -> Result:
    """Whether something was there each time when its effect began, and how often it was there
    without it. `cause`: a formula. `start` and `end`: only for the effects in this time"""
    if not cause.strip():
        raise ServiceError(400, "`text` needs a formula for the cause, such as S3 == 1.")
    conditions = ctx.conditions(given)
    shown = ctx.condition(cause)
    if problem := ctx.read([shown]).get(shown.id):
        raise ServiceError(409, f"{shown.name} {problem}.")
    effect = [c.signal for c in conditions if c.signal]
    if {x.id for x in ctx.real([shown])} == {x.id for x in ctx.real(effect)}:
        raise ServiceError(400, "The cause and the effect have the same signals, so this would "
                                "only compare them with themselves.")  # fmt: skip
    effects = ctx.search(ctx.m, conditions, match, least_ns)
    # A formula that is no condition would be true for each value that is not 0
    true = event_search.Condition(shown, "!=", 0.0)
    causes = ctx.search(ctx.m, [true], "all", 0)
    used = [*effect, shown]
    length = ctx.m.duration_ns or max(
        (last_time(ctx.folder / x.file) for x in ctx.real(used) if x.file), default=0
    )
    found = cause_test.test(
        (effects.starts, effects.ends), (causes.starts, causes.ends), length, start,
        None if end >= END else end, (ctx.cycle(ctx.real(effect)),
                                      ctx.cycle(ctx.real([shown]))),
    )  # fmt: skip
    row = asdict(found) | {
        "cause": shown.name, "effect": ctx.told(conditions, match),
        "missed": [{"start_ns": a, "end_ns": b} for a, b in found.missed],
    }  # fmt: skip
    signals = list(dict.fromkeys(x.id for x in ctx.real(used)))
    return Result(_cause_told(row), signals, row["missed"], cause=row)


def _what_changed(ctx: Context, x: AnyAction, given: Given) -> Result:
    end = given.start + 10**9 if x.end_s is None else given.end
    return what_changed(ctx, x.text, given.start, end)


WHAT_CHANGED = Tool(
    "what_changed",
    "What changed",
    tells="""\
- what_changed: `start_s` and `end_s` of the moment when something went wrong. Compares all \
signals with the time right before it, and lists new states and the values that moved most, also \
those that you did not think of. In a recording with very many signals, `text` says which ones to \
compare.""",
    run=_what_changed,
    of_a_time=True,
    with_text=True,
)


TEST_CAUSE = Tool(
    "test_cause",
    "Test a cause",
    tells="""\
- test_cause: `conditions`, `match` and `least_s` for the effect, as in find_events, and `text` \
with a formula for the possible cause, such as "S3 == 1" or "S2 > 90 and S4 == 0". `start_s` and \
`end_s` if only the effects in this time count. The server counts whether the cause was there each \
time when the effect began, how long, which of both began first and whether this is clear, and how \
often it was there without the effect.""",
    run=lambda ctx, x, given: test_cause(
        ctx, x.conditions, x.match, given.least, x.text, given.start, given.end
    ),
    of_a_time=True,
    cause=True,
)


WHAT_GOES_WITH = Tool(
    "what_goes_with",
    "What goes with it",
    tells="""\
- what_goes_with: the same `conditions`, `match` and `least_s`, or `start_s` and `end_s` of one \
time. Compares all signals during it with the rest of the recording, and lists those that are \
clearly different, also the ones that you did not think of: first those that begin clearly \
before it, then those so close to it that the bus cannot tell which was first, then the others. \
In a recording with very many signals, `text` says which ones to compare.""",
    run=lambda ctx, x, given: what_goes_with(
        ctx, x.conditions, x.match, given.least, x.text, given.start, given.end
    ),
    of_a_time=True,
    with_text=True,
)
