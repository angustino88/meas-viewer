"""Find signals, and say what their values are"""

import math
from collections import Counter
from pathlib import Path

import pyarrow.parquet as pq
from sqlalchemy import select

from app.agent.context import MOST_SAMPLES, Context
from app.agent.results import Result, Waiting
from app.agent.tools.tool import Tool, the_text
from app.agent.words import END, MOST_EVENTS, counted, rounded, seconds, state_of, unit_of
from app.domain.models import ChannelGroup, Measurement, Signal
from app.processing.compute import read_series
from app.processing.spectrum import SpectrumError, spectrum
from app.query import before_during, series
from app.services import ai_signals, auto_checks, conversion, learned
from app.services.errors import ServiceError

MOST_FOUND = 30  # signals of one search
ENOUGH_ALIKE = 3  # recordings that people have put together. Then others do not count
MOST_CHANGES = 30  # of one state
MOST_FREQUENCIES = 4  # signals


def _values_of(path: Path, x: Signal) -> dict:
    """How a signal is in a whole recording"""
    if x.value_table:
        return {
            "states": {
                state_of(x, v): share for v, share in series.shares(path, x.column, 0, END, 8)
            }
        }
    row = series.statistics(path, [x.column], 0, END)[0]
    return {k: row[k] for k in ("min", "max", "mean")} if row["count"] else {}


def _compared_with_usual(x: Signal, here: dict, others: list[dict], near: bool = False) -> str:
    """`near`: the others are only those that are like this one"""
    others = [y for y in others if y]
    of = " of the same folder or tags" * near
    if not here:
        return "no valid samples here"
    if states := here.get("states"):
        text = f"here {', '.join(f'{k} {share:.1%}' for k, share in states.items())}"
        there = Counter(k for y in others for k in y.get("states", ()))
        if not others:
            return f"{text}. No other recording has it."
        some = ", ".join(f"{k} in {n} of {len(others)}" for k, n in there.most_common(8))
        new = [k for k in states if k not in there]
        text += f". Others{of}: {some or 'no states'}."
        return text + f" Only here: {', '.join(new)}." * bool(new)
    text = f"here {rounded(here['min'])} to {rounded(here['max'])}, mean {rounded(here['mean'])}"
    others = [y for y in others if "mean" in y]
    if not others:
        return f"{text}. No other recording has it."
    told, unusual = [], []
    for name, called in (("min", "minimum"), ("max", "maximum"), ("mean", "mean")):
        each = [y[name] for y in others]
        told.append(f"{called} {rounded(min(each))} to {rounded(max(each))}")
        if not min(each) <= here[name] <= max(each):
            unusual.append(f"the {called} is {'lower' if here[name] < min(each) else 'higher'}")
    text += f". In {counted(len(others), 'other')}{of}: {', '.join(told)}."
    return text + f" Here {' and '.join(unusual)} than in all of them." * bool(unusual)


def find_signals(ctx: Context, text: str) -> Result:
    memory = learned.inputs(ctx.s, ctx.workspace_id)
    found, of = ctx.by_words(text, MOST_FOUND, memory)
    if not found:
        told = (
            f"None of the {of} signals has one of these words in its name, message or comment. "
            "Try other words, abbreviations or another language."
            if of
            else "There are no signals to search, so other words do not help."
        )
        return Result(f"{told} {ctx.hidden()}".strip())
    lines = ["signal|name|message|unit|comment|states|channel"]
    for x, alike, mark in found:
        told = next((e for e in memory if e.known > 0 and e.number(x) is not None), None)
        line = f"{ctx.short(x.id)}|{ai_signals.line_of(x)}"
        line += f" (people have confirmed: this is {told.meaning})" if told else ""
        line += mark
        line += f" (and {alike - 1} that only differ in numbers)" if alike > 1 else ""
        lines.append(line)
    return Result("\n".join(lines), [x.id for x, *_ in found])


def statistics(ctx: Context, texts: list[str], start: int, end: int) -> Result:
    signals = ctx.signals(texts)
    problems = ctx.read(signals)
    lines = []
    for x in signals:
        if x.id in problems:
            lines.append(f"{ctx.named(x)}: {problems[x.id]}")
            continue
        path = ctx.folder / x.file
        row = series.statistics(path, [x.column], start, end)[0]
        if not row["count"]:
            lines.append(f"{ctx.named(x)}: no valid samples in this time")
            continue
        invalid = f", {row['invalid']} invalid samples" if row["invalid"] else ""
        if x.value_table:
            some = series.shares(path, x.column, start, end, 8)
            states = ", ".join(f"{state_of(x, v)} {share:.1%}" for v, share in some)
            lines.append(f"{ctx.named(x)}: share of the samples: {states}{invalid}")
            continue
        low, high = series.extremes(path, x.column, start, end)
        lines.append(
            f"{ctx.named(x)}: min {rounded(row['min'])} at {seconds(low)}, "
            f"max {rounded(row['max'])} at {seconds(high)}, mean {rounded(row['mean'])}, "
            f"standard deviation {rounded(row['deviation'])}, {row['count']} samples{invalid}"
        )
        if way := ctx.course(x, start, end):
            lines[-1] += f"; {way}"
    last = min(end, ctx.m.duration_ns or end)
    ranges = [{"start_ns": start, "end_ns": last}] if (start, end) != (0, END) else []
    return Result("\n".join(lines), [x.id for x in ctx.real(signals)], ranges)


def state_changes(ctx: Context, texts: list[str], start: int, end: int) -> Result:
    """When each state begins. Only of states: the values of others would be the curve."""
    signals = ctx.signals(texts)
    problems = ctx.read(signals)
    lines, ranges = [], []
    for x in signals:
        if x.id in problems or not x.value_table:
            why = problems.get(x.id, "has no states. Use statistics or find_events")
            lines.append(f"{ctx.named(x)}: {why}")
            continue
        path = ctx.folder / x.file
        if pq.read_metadata(path).num_rows > MOST_SAMPLES:
            lines.append(f"{ctx.named(x)}: has too many samples. Use find_events")
            continue
        times, values = before_during.changes(path, x.column, start, end)
        if not len(times):
            lines.append(f"{ctx.named(x)}: no samples in this time")
            continue
        told = [
            f"{state_of(x, float(v)) if math.isfinite(v) else 'invalid'} from {seconds(int(t))}"
            for t, v in zip(times[:MOST_CHANGES], values[:MOST_CHANGES], strict=True)
        ]
        count = len(times) - 1
        text = f"{ctx.named(x)}: changes {count} times: " if count else f"{ctx.named(x)}: only "
        more = f", … (the first {MOST_CHANGES} of {len(times)})" if len(times) > len(told) else ""
        lines.append(f"{text}{', '.join(told)}{more}")
        ranges += [{"start_ns": int(t), "end_ns": int(t)} for t in times[1:]]
    return Result("\n".join(lines), [x.id for x in ctx.real(signals)], ranges[:MOST_EVENTS])


def usual_values(ctx: Context, texts: list[str]) -> Result:
    """The same signals in other recordings, to see whether values are normal. When enough of
    them are like this one, only these count: another vehicle can have other values."""
    if not ctx.workspace_id:
        raise ServiceError(403, "The user cannot open other recordings of this workspace.")
    signals = ctx.signals(texts)
    if any(x.id in ctx.formulas for x in signals):
        raise ServiceError(400, "This action needs signals, not formulas.")
    problems = ctx.read(signals)
    asked = [x for x in signals if x.id not in problems]
    others = ctx.others(
        Measurement.id.in_(
            select(ChannelGroup.measurement_id)
            .join(Signal)
            .where(Signal.name.in_({x.name for x in asked}))
        )
    )
    done, waiting = ctx.memo.setdefault("found", {}), False
    for m in others:
        if m.id not in done:
            values = _values_in(ctx, m, asked)
            waiting |= values is None
            if values is not None:
                done[m.id] = values
    if waiting:
        raise Waiting
    lines = [f"{ctx.named(x)}: {problems[x.id]}" for x in signals if x.id in problems]
    used: set[str] = set()
    near = {m.id for m in others if ctx.like_this(m)}
    for x in asked:
        there = {m.id: v[x.id] for m in others if x.id in (v := done[m.id])}
        some = {i: v for i, v in there.items() if i in near}
        if enough := len(some) >= ENOUGH_ALIKE:
            there = some
        used |= set(there)
        here = _values_of(ctx.folder / x.file, x)
        told = _compared_with_usual(x, here, list(there.values()), enough)
        lines.append(f"{ctx.named(x)}: {told}")
    named = [m for m in others if m.id in used]
    if named:
        lines.append(_compared(ctx, len(named), sum(m.id in near for m in named)))
    return Result(
        "\n".join(lines),
        [x.id for x in asked],
        recordings=[{"name": f"R{i}", "id": m.id, "filename": m.filename}
                    for i, m in enumerate(named, 1)],
    )  # fmt: skip


def _compared(ctx: Context, count: int, near: int) -> str:
    """With which recordings. `near`: how many of them are like this one"""
    have = "has" if count == 1 else "have"
    if not ctx.alike:
        return (
            f"Compared with the {counted(count, 'newest other recording')} that {have} them. "
            "They can be of other vehicles, versions or drives."
        )
    text = f"Compared with {counted(count, 'other recording')} that {have} them"
    if near == count:
        return f"{text}, of the same folder or with all of its tags."
    return (
        f"{text}. {near or 'None'} of them {'are' if near > 1 else 'is'} of the same folder or "
        f"with all of its tags. {'The others' if near else 'They'} can be of other vehicles, "
        "versions or drives."
    )


def _values_in(ctx: Context, m: Measurement, signals: list[Signal]) -> dict[str, dict] | None:
    """By the ID of the signal here. None: they have to be converted first."""
    same = {}
    for x in signals:
        ref = {"name": x.name, "group": x.group.name, "source": x.group.source}
        other = auto_checks.find_signal(ctx.s, m.id, ref)
        if other and other.unit.strip() == x.unit.strip():
            same[x.id] = other
    if not same:
        return {}
    conversion.request(ctx.s, list(same.values()))
    if any(conversion.state_of(y) == "pending" for y in same.values()):
        return None
    folder = ctx.storage.processed_dir(m.id)
    return {i: _values_of(folder / y.file, y) for i, y in same.items()
            if y.file and conversion.state_of(y) == "ready"}  # fmt: skip


def frequencies(ctx: Context, texts: list[str], start: int, end: int) -> Result:
    """Whether something vibrates or comes again and again, and how often"""
    signals = ctx.signals(texts[:MOST_FREQUENCIES])
    problems = ctx.read(signals)
    lines = []
    for x in signals:
        if x.id in problems or x.value_table:
            why = problems.get(x.id, "has states, which have no frequencies")
            lines.append(f"{ctx.named(x)}: {why}")
            continue
        path = ctx.folder / x.file
        if pq.read_metadata(path).num_rows > MOST_SAMPLES:
            lines.append(f"{ctx.named(x)}: has too many samples. Use a part of the recording")
            continue
        try:
            found = spectrum(read_series(path, x.column, start, end), smooth=False)
        except SpectrumError as e:
            lines.append(f"{ctx.named(x)}: {e}")
            continue
        some = ", ".join(f"{p['hz']:.4g} Hz with the amplitude {p['amplitude']:.3g}{unit_of(x)}"
                         for p in found["peaks"])  # fmt: skip
        gaps = ", and much of the time has no samples" if found["bridged"] > 0.1 else ""
        lines.append(
            f"{ctx.named(x)}: {some or 'no frequency stands out'}. Up to "
            f"{found['highest_hz']:.4g} Hz can be seen, in steps of "
            f"{found['resolution_hz']:.2g} Hz{gaps}."
        )
    last = min(end, ctx.m.duration_ns or end)
    ranges = [{"start_ns": start, "end_ns": last}] if (start, end) != (0, END) else []
    return Result("\n".join(lines), [x.id for x in ctx.real(signals)], ranges)


FIND_SIGNALS = Tool(
    "find_signals",
    "Find signals",
    tells="""\
- find_signals: `text` with words that the names, messages or comments of the wanted signals could \
contain, also abbreviations and other languages, such as "brake brems pressure druck". One \
topic at a time. The signals get short names such as S1, which the other actions need.
Of signals that only differ in a number, one is listed for all. Search for the full name with the \
other number to get another one.""",
    run=lambda ctx, x, given: find_signals(ctx, x.text),
    detail=the_text,
)


STATISTICS = Tool(
    "statistics",
    "Statistics",
    tells="""\
- statistics: `signals`, and `start_s` and `end_s` for a part of the recording. Minimum and \
maximum with their times, mean and standard deviation, or how often each state was there. For a \
part of up to 30 s, also how the value rises and falls. This shows best what it does at a \
moment.""",
    run=lambda ctx, x, given: statistics(ctx, x.signals, given.start, given.end),
    of_a_time=True,
)


STATE_CHANGES = Tool(
    "state_changes",
    "Changes of states",
    tells="""\
- state_changes: `signals` with states, and `start_s` and `end_s` for a part. When each state \
began, such as from standby to active.""",
    run=lambda ctx, x, given: state_changes(ctx, x.signals, given.start, given.end),
    of_a_time=True,
)


USUAL_VALUES = Tool(
    "usual_values",
    "Usual values",
    tells="""\
- usual_values: `signals`. The range of each in other recordings of the team, to see whether the \
values here are normal. With enough recordings of the same folder or tags, only these count.""",
    run=lambda ctx, x, given: usual_values(ctx, x.signals),
)


FREQUENCIES = Tool(
    "frequencies",
    "Frequencies",
    tells="""\
- frequencies: `signals`, and `start_s` and `end_s` for a part. Whether something vibrates or \
swings, how fast and how strong.""",
    run=lambda ctx, x, given: frequencies(ctx, x.signals, given.start, given.end),
    of_a_time=True,
)
