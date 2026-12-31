"""Compare two files of the same window"""

import numpy as np
import pyarrow.parquet as pq
from sqlalchemy import select
from sqlalchemy.orm import joinedload

from app.agent.context import MOST_SAMPLES, Context
from app.agent.results import Result
from app.agent.tools.tool import Needs, Tool
from app.agent.words import MOST_EVENTS, rounded, seconds, span_of, state_of
from app.domain.models import Signal
from app.processing import agreement, units
from app.processing.compute import read_series
from app.processing.formula import Series, held
from app.processing.names import same_state
from app.services import alignment
from app.services.errors import ServiceError

MOST_PAIRS = 20  # signals that are in two files
MOST_DIFFERENCES = 5  # times that are told of a pair
SAME_DELAY = 30_000_000  # ns. So close to each other, several delays have one reason
LONG_DELAY = 100_000_000  # ns. A bus needs less


def _as_states_of(v: np.ndarray, table: dict | None, wanted: dict | None) -> np.ndarray:
    """The numbers that the same states have in another table. The files can count differently."""
    if not table or not wanted:
        return v
    found, numbers = v.copy(), {text: float(k) for k, text in reversed(wanted.items())}
    for k, text in table.items():
        if (same := same_state(text, wanted)) is not None:
            found[v == float(k)] = numbers[same]
    return found


def compare_files(ctx: Context, texts: list[str], text: str) -> Result:
    """Whether two files of the window say the same, such as a control unit and the bus. For two
    signals, or for all with the same name in the open recording and in another file."""
    if not ctx.beside:
        raise ServiceError(400, "Only one file is open in the window.")
    lines = []
    if texts:
        given = ctx.signals(texts)
        if len(given) != 2 or given[0].group.measurement_id == given[1].group.measurement_id:
            raise ServiceError(400, "Give two signals, each of another file.")
        pairs = [tuple(sorted(given, key=ctx.mark))]
    else:
        pairs = [x for other in ctx.beside for x in _in_both(ctx, text, other)]
        if len(pairs) > MOST_PAIRS:
            lines.append(
                f"{len(pairs)} signals are in several files. The first {MOST_PAIRS} were "
                "compared. Say in `text` which other ones."
            )
            pairs = pairs[:MOST_PAIRS]
        if not pairs:
            return Result(
                "No signal of another file has the name of one in A. Find both, and give them "
                f"as `signals`. {ctx.hidden()}".strip()
            )
    pairs = _loaded(ctx, pairs) if not texts else pairs
    used = [x for pair in pairs for x in pair]
    problems, ranges, delays = ctx.read(used), [], []
    for a, b in pairs:
        both = f"{ctx.named(a)} and {ctx.named(b)}"
        if bad := next((x for x in (a, b) if x.id in problems), None):
            lines.append(f"{both}: {bad.name} {problems[bad.id]}")
            continue
        told, found = _agree(ctx, a, b)
        lines.append(f"{both}: {told}")
        if found:
            ranges += [{"start_ns": i, "end_ns": j} for i, j in found.differ[:MOST_DIFFERENCES]]
            delays += [found.delay_ns] if found.delay_ns else []
    middle = sorted(delays)[len(delays) // 2] if delays else 0
    same = [x for x in delays if abs(x - middle) <= SAME_DELAY]
    if len(same) > 1 and len(same) > len(pairs) / 2 and abs(middle) >= LONG_DELAY:
        lines.append(
            f"Most of them are apart by about {seconds(abs(middle))}. So the files are "
            "probably not exactly aligned in time, and this is no fault of the vehicle."
        )
    used = list(dict.fromkeys(x.id for x in used))
    return Result("\n".join(lines), used, ranges[:MOST_EVENTS])


def _in_both(ctx: Context, text: str, other: str) -> list[tuple[str, str]]:
    """The signals of this recording that the other file has with the same name, however it is
    written. Of several with one name, the one with the most samples."""
    wanted = text.casefold().split()
    return [
        (a, b)
        for a, b, names, _ in alignment.in_both(ctx.s, ctx.m.id, other, ctx.may_see)
        if not wanted or any(w in names.casefold() for w in wanted)
    ]


def _loaded(ctx: Context, pairs: list[tuple[str, str]]) -> list[tuple[Signal, Signal]]:
    ids = {i for pair in pairs for i in pair}
    rows = select(Signal).where(Signal.id.in_(ids)).options(joinedload(Signal.group))
    found = {x.id: x for x in ctx.s.scalars(rows)}
    return [(found[a], found[b]) for a, b in pairs]


def _agree(ctx: Context, x: Signal, y: Signal) -> tuple[str, agreement.Agreement | None]:
    paths = [ctx.folder / z.file for z in (x, y)]
    if sum(pq.read_metadata(p).num_rows for p in paths) > MOST_SAMPLES:
        return "have too many samples to compare them", None
    a, b = (read_series(p, z.column) for p, z in zip(paths, (x, y), strict=True))
    first, second = (ctx.mark(z).strip(" []") or "A" for z in (x, y))
    state = bool(x.value_table or y.value_table)
    if state:
        b = Series(b.t, _as_states_of(b.v, y.value_table, x.value_table))
    elif scale := units.convert(y.unit, x.unit):
        b = Series(b.t, b.v * scale[0] + scale[1])
    elif x.unit.strip() and y.unit.strip():
        return f"cannot be compared, {y.unit} is not {x.unit}", None
    found = agreement.compare(a, b, state)
    if found is None:
        return "are never there at the same time", None
    length = max(found.end_ns - found.start_ns, 1)
    told = [f"compared from {span_of(found.start_ns, found.end_ns)}"]
    if found.delay_ns:
        late = first if found.delay_ns > 0 else second
        told.append(f"{late} is {seconds(abs(found.delay_ns))} later, which is left out here")
    if found.differ:
        told.append(f"different for {found.differ_ns / length:.1%} of the time")
    else:
        told.append("the same all the time" if state else "never clearly different")
    if state and found.differ:
        at = found.differ[0][0]
        one = state_of(x, float(held(a, np.array([at]))[0]))
        other = state_of(x, float(held(b, np.array([at - found.delay_ns]))[0]))
        told.append(f"at first {first} says {one} and {second} {other}")
    elif not state:
        unit = f" {x.unit}" if x.unit else ""
        told.append(
            f"largest difference {rounded(found.largest)}{unit} at {seconds(found.at_ns)} "
            f"({first} minus {second}), on average {rounded(found.mean)}{unit}"
        )
    if found.differ:
        some = ", ".join(span_of(*z) for z in found.differ[:MOST_DIFFERENCES])
        more = len(found.differ) - MOST_DIFFERENCES
        told.append(f"different {some}" + (f" and {more} more times" if more > 0 else ""))
    return "; ".join(told), found


COMPARE_FILES = Tool(
    "compare_files",
    "Compare the files",
    tells="""\
- compare_files: whether two files say the same, with units and delays taken into account. \
`signals` with two signals of different files, which can have other names, or leave it empty to \
compare all signals that have the same name in A and in another file. Then `text` can say which \
ones.""",
    run=lambda ctx, x, given: compare_files(ctx, x.signals, x.text),
    needs=Needs.FILES,
    with_text=True,
)
