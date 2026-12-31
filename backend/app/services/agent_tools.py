"""What the assistant can do in a recording. See agent.py for how it uses these tools.

Instead of a signal, a step can have a formula with signals, such as S2 - S1. It is calculated for
this step only, and is no signal of the recording.

Each tool calculates something from the original samples and writes the result as a text. The AI and
the user get the same text, so everybody can see what the AI has seen. Samples and frames are never
in it, nor the names of files: other recordings are R1, R2 and so on.

A tool never waits: if signals have to be converted first, or a job has to run, it raises
`Waiting`, and is started again some time later.
"""

import json
import math
import re
import tempfile
from collections import Counter
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from functools import cached_property
from itertools import groupby
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from sqlalchemy import ColumnElement, case, func, select
from sqlalchemy.orm import Session, joinedload
from sqlalchemy.orm.attributes import set_committed_value

from app.domain import buses
from app.domain.models import (
    ChannelGroup,
    Check,
    CodeVersion,
    GroupState,
    Knowledge,
    KnowledgeKind,
    Measurement,
    Signal,
    Status,
    User,
    Workspace,
)
from app.llm import ai
from app.llm.answers import Text
from app.processing import agreement, code_rule, findings, requirement, sensor_check, units, wheels
from app.processing.compute import read_series
from app.processing.formula import FUNCTIONS, Formula, FormulaError, Series, held
from app.processing.names import same_state
from app.processing.passages import words_of
from app.processing.spectrum import SpectrumError, spectrum
from app.query import before_during, contrast, hits, series
from app.query import cause as cause_test
from app.query import course as courses
from app.services import (
    ai_signals,
    alignment,
    auto_checks,
    bus_health,
    code_changes,
    code_links,
    conflicts,
    conversion,
    diagnostics,
    domains,
    event_search,
    evidence,
    fixes,
    folders,
    graph,
    hub,
    issues,
    jobs,
    knowledge,
    learned,
    names,
    requirement_status,
    skills,
    source_code,
    ticket_groups,
    vehicle,
)
from app.services.code_files import Code, Several
from app.services.errors import ServiceError
from app.storage.local import LocalStorage

MOST_SIGNALS = 10  # in one step
MOST_FOUND = 30  # signals of one search
MOST_CONDITIONS = 5
MOST_EVENTS = 20
MOST_TIMES = 5  # of a sensor that does not fit
MOST_MEASURED = 10  # events for which the values of other signals are told
MOST_COURSES = 4  # events for which it is also told how the values go
SHORT = 30_000_000_000  # ns. Of a longer time, how a value goes says little about a moment
LEAST_MOVE = 0.05  # of its whole range a value has to move, else it is only noise
AROUND_IT = 300_000_000, 1_000_000_000  # ns before and after an event: at least and at most
MOST_LINES = 40  # findings or trouble codes
MOST_PASSAGES = 6
MOST_SHARED = 20  # passages of a case of another team
MOST_RECORDINGS = 10
ENOUGH_ALIKE = 3  # recordings that people have put together. Then others do not count
MOST_PAIRS = 20  # signals that are in two files
MOST_DIFFERENCES = 5  # times that are told of a pair
SAME_DELAY = 30_000_000  # ns. So close to each other, several delays have one reason
LONG_DELAY = 100_000_000  # ns. A bus needs less
MOST_CHECKS = 5
MOST_CHECKS_OF_CODE = 10
MOST_CHECKS_OF_PLACES = 60
MOST_LINKS = 20  # variables that are signals
MOST_GUARDS = 10  # conditions of a place that are told
MOST_NEAR = 200_000_000  # ns
LEAST_DELAY = 100_000_000  # ns, from a decision of the software to the bus
MOST_TRUE = 5  # times that are told of a condition
MOST_CHANGES = 30  # of one state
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
MOST_FREQUENCIES = 4  # signals
MOST_SAMPLES = 10_000_000  # that one step holds in the memory
MOST_OF_MESSAGE = 4
MOST_NUMBERED = 6
OF_A_LIST = 4  # signals that only differ in numbers
BEFORE = 1_000_000_000  # at least so long is looked at before a moment
END = 2**62
OPERATORS = {"==": "=", "≤": "<=", "≥": ">=", "≠": "!=", "<>": "!=", "=<": "<=", "=>": ">="}


class Waiting(Exception):
    """Something has to be read or calculated first."""


class CodeCheck(ai.Answer):
    """A condition in the source code, as a formula with signals. Without one, the recording does
    not have what it needs."""

    place: Text = ""
    formula: Text = ""
    missing: Text = ""


class Condition(ai.Answer):
    signal: Text = ""
    operator: Text = ""
    value: Text = ""


@dataclass
class Result:
    text: str
    signals: list[str] = field(default_factory=list)  # IDs, for the graph
    ranges: list[dict] = field(default_factory=list)  # times to look at
    search: dict | None = None  # that found them, which can become the pattern of a case
    sources: list[dict] = field(default_factory=list)  # passages of the knowledge
    recordings: list[dict] = field(default_factory=list)  # what R1 and R2 are
    places: list[dict] = field(default_factory=list)  # lines of the source code
    logic: list[dict] = field(default_factory=list)  # conditions of it, calculated here
    setters: dict | None = None  # who can have set something, see `who_set`
    rule: dict | None = None  # the code and the whole recording, see `check_rule`
    requirement: dict | None = None  # and whether it is met, see `check_requirement`
    compared: dict | None = None  # the other version of the source code
    cause: dict | None = None  # and how it goes together with its effect, see `test_cause`
    goes: dict | None = None  # what begins before something, see `what_goes_with`
    fix: str | None = None  # the case whose code is at the end of the text, see services/fixes.py


@dataclass
class Beside:
    """Another file in the same window, such as what a control unit has recorded inside during the
    drive of a bus log. Its signals get the times of the open recording."""

    letter: str  # as in the window, where the open recording is A
    m: Measurement
    offset_ns: int  # when it begins in the open recording


def seconds(ns: int) -> str:
    return f"{ns / 1e9:.3f}".rstrip("0").rstrip(".") + " s"


def length_of(m: Measurement) -> str:
    return f"{seconds(m.duration_ns)} long" if m.duration_ns else "of unknown length"


def _number(x: float | None) -> str:
    return "none" if x is None or not math.isfinite(x) else f"{x:.6g}"


def _span(start: int, end: int) -> str:
    return f"{seconds(start)} to {seconds(end)}" if end > start else f"at {seconds(start)}"


def _around(start: int, end: int) -> tuple[int, int]:
    """An event with a bit of the time before and after it, where a cause can be"""
    more = min(max(end - start, AROUND_IT[0]), AROUND_IT[1])
    return max(start - more, 0), end + more


def to_ns(value: float | None, usual: int) -> int:
    return usual if value is None else min(max(round(value * 1e9), 0), END)


class Tools:
    """For one step. `known`: the signals by their short names, which can become more. `memo`: what
    is already there of a result that needs several tries."""

    def __init__(
        self,
        s: Session,
        m: Measurement,
        storage: LocalStorage,
        workspace_id: str | None,
        where: str,
        known: dict[str, str],
        memo: dict,
        tags: Collection[str] = (),
        testing: bool = False,
        versions: Sequence[tuple[str, CodeVersion]] = (),
        read: Collection[tuple[str, int, int]] = (),
        listed: Collection[str] = (),
        beside: Collection[Beside] = (),
        offered: Sequence[skills.Skill] = (),
        methods: Sequence[dict] = (),
        hub_user: User | None = None,
    ):
        self.s, self.m, self.storage, self.memo = s, m, storage, memo
        self.hub_user = hub_user
        self.workspace_id = workspace_id  # None: this user cannot see what else is in it
        self.tags = tags  # of the knowledge that may be used
        self.domains = domains.listed(s, workspace_id)
        # The source code, each with its folder. One alone has none.
        self.versions = versions
        self.has_read = read  # which lines of it the AI has seen
        self.listed = listed  # names whose places it knows
        self._links: list[code_links.Link] | None = None  # of its variables
        self.offered = offered  # skills that the AI can choose
        self.methods = {y["id"]: x for x in methods for y in x["sources"]}  # steps with a skill
        # In a test, a case from this recording would tell the answer
        self.without = m.id if testing else None
        self.where, self.may_see, self.known = where, ai_signals.allowed(where), known
        self.folder = storage.processed_dir(m.id)
        self.beside = {x.m.id: x for x in beside}
        self.ids = [m.id, *self.beside]
        self._moved: dict[str, str] = {}  # files of signals with the times of this recording
        self._originals: list[tuple[Signal, str | None]] = []
        self.formulas: dict[str, tuple[Formula, dict[str, Signal]]] = {}  # by the ID of a result
        self._tmp: tempfile.TemporaryDirectory | None = None

    def close(self) -> None:
        for x, file in self._originals:  # the session can still use them
            set_committed_value(x, "file", file)
        self._originals, self._moved = [], {}
        if self._tmp:
            self._tmp.cleanup()
            self._tmp = None

    # ------------------------------------------------------------ other recordings

    @cached_property
    def alike(self) -> dict[str, int]:
        return folders.alike(self.s, self.m)

    def _others(self, *where: ColumnElement[bool]) -> list[Measurement]:
        """Those of the workspace that are most like this one by their folders, and of these the
        newest: what is normal for one vehicle can be a fault of another one."""
        order = [Measurement.created_at.desc(), Measurement.id]
        if self.alike:
            place = case(self.alike, value=Measurement.folder_id, else_=folders.FAR)
            order.insert(0, place)
        rows = select(Measurement).where(*self._there(), *where)
        return list(self.s.scalars(rows.order_by(*order).limit(MOST_RECORDINGS)))

    def _there(self) -> list[ColumnElement[bool]]:
        return [
            Measurement.workspace_id == self.workspace_id,
            Measurement.status == Status.READY,
            Measurement.id.not_in(self.ids),
            ~Measurement.changed.has(),  # nobody has recorded it like this
        ]

    def _like_this(self, m: Measurement) -> str:
        """Why it belongs to this one, without the names that people have given: they can say who a
        customer is. Empty: nobody has said that it does."""
        place = self.alike.get(m.folder_id or "", folders.FAR)
        return {folders.SAME: "same folder", folders.ALL_TAGS: "same tags"}.get(place, "")

    # ------------------------------------------------------------ signals

    @cached_property
    def signal_counts(self) -> tuple[int, int, int]:
        return self.counts(self.ids)

    def counts(self, ids: list[str]) -> tuple[int, int, int]:
        """All signals with samples, their groups, and how many of them the AI may see"""
        rows = self.s.execute(
            select(
                ChannelGroup.id,
                ChannelGroup.name,
                ChannelGroup.source,
                Signal.origin,
                func.count(),
            )
            .join(Signal)
            .where(ChannelGroup.measurement_id.in_(ids), ChannelGroup.sample_count > 0)
            .group_by(ChannelGroup.id, ChannelGroup.name, ChannelGroup.source, Signal.origin)
        ).all()
        seen = sum(n for _, *place, n in rows if self.may_see(*place))
        return sum(n for *_, n in rows), len({x[0] for x in rows}), seen

    def hidden(self) -> str:
        """Else the AI says that signals or the DBC file are missing, which is wrong."""
        count, _, seen = self.signal_counts
        if seen == count:
            return ""
        some = f"only {seen}" if seen else "none"
        return (
            f"With “Look only in”, the user lets you see {some} of the {count} signals of this "
            "recording. What you do not find can be among the hidden ones. Then say that “Look "
            "only in” has to be changed, not that signals or a DBC file are missing."
        )

    def short(self, signal_id: str) -> str:
        """S1 for the first signal that the AI gets to know"""
        for name, i in self.known.items():
            if i == signal_id:
                return name
        self.known[name := f"S{len(self.known) + 1}"] = signal_id
        return name

    def signal(self, text: str) -> Signal:
        """Small models sometimes write the name instead of the short one."""
        name = text.strip().split("|")[0].strip("[](),;: ")
        said = name.split(" ")[0]
        there = {i: k for k, i in self.known.items()}
        found = {
            x.id: x
            for x in self.s.scalars(
                select(Signal)
                .join(ChannelGroup)
                .where(ChannelGroup.measurement_id.in_(self.ids), Signal.id.in_(there))
                .options(joinedload(Signal.group))
            )
        }
        by_name = [x for x in found.values() if x.name.casefold() == name.casefold()]
        if len(by_name) == 1:  # before a formula: a name can have a minus in it
            return by_name[0]
        if name.upper() not in self.known and (x := self._calculated(text.strip())):
            return x
        if x := found.get(self.known.get(said.upper(), "")):
            return x
        wanted = {name.casefold(), said.casefold(), name.partition(" ")[2].casefold()}
        same = [x for x in found.values() if x.name.casefold() in wanted]
        if len(same) > 1:
            some = ", ".join(self.named(x) for x in same[:5])
            raise ServiceError(400, f"“{name}” can be {some}. Use the short name.")
        if not same:
            raise ServiceError(404, f"There is no signal “{name}”. Use find_signals first.")
        return same[0]

    def _calculated(self, text: str) -> Signal | None:
        """The result of a formula with signals, or None if it is none."""
        several = len(set(re.findall(r"\bS\d+\b", text))) > 1
        try:
            formula = Formula(text)
        except FormulaError as e:
            if (
                several
                or re.match(r"\w+\(", text)
                and "S" in text
                and text.split("(")[0] in FUNCTIONS
            ):
                raise ServiceError(400, f"“{text[:200]}”: {e}") from e
            return None
        if text.isidentifier() or not formula.names:
            return None
        inputs = {n: self.signal(n) for n in sorted(formula.names)}
        if len(inputs) > len({x.id for x in inputs.values()}):
            return None  # "S1 - VehicleSpeed" is only S1 with its name
        for x in inputs.values():
            if x.id in self.formulas:
                raise ServiceError(400, "Write the whole formula with the short names of signals.")
        return self._result_of(formula, inputs, text)

    def _result_of(self, formula: Formula, inputs: dict[str, Signal], text: str) -> Signal:
        """It is never added to the database."""
        name = re.sub(r"[^\W\d]\w*", lambda x: inputs[x[0]].name if x[0] in inputs else x[0], text)
        x = Signal(
            id=f"formula {len(self.formulas)}", name=name, unit="", kind="numeric",
            value_table={"0": "false", "1": "true"} if formula.is_state else None,
        )  # fmt: skip
        x.group = ChannelGroup(name="", source="", state=GroupState.READY, sample_count=1)
        self.formulas[x.id] = formula, inputs
        return x

    def _calculate(self, x: Signal, folder: Path) -> None:
        """Into a file, because everything here reads files."""
        formula, inputs = self.formulas[x.id]
        paths = {n: folder / i.file for n, i in inputs.items() if i.file}
        if sum(pq.read_metadata(p).num_rows for p in paths.values()) > MOST_SAMPLES:
            raise ServiceError(
                400, f"The signals of “{x.name}” have too many samples to calculate."
            )
        try:
            result = formula.evaluate(
                {n: read_series(p, inputs[n].column) for n, p in paths.items()}
            )
        except FormulaError as e:
            raise ServiceError(400, f"“{x.name}”: {e}") from e
        if self._tmp is None:
            self._tmp = tempfile.TemporaryDirectory(dir=self.storage.tmp, prefix="assistant-")
        path = Path(self._tmp.name) / f"{x.id.replace(' ', '-')}.parquet"
        values = pa.array(result.v, mask=~np.isfinite(result.v))
        pq.write_table(pa.table({"t_ns": pa.array(result.t, pa.int64()), "value": values}), path)
        x.file, x.column = str(path), "value"
        x.group.sample_count = len(result.t)

    def _real(self, signals: list[Signal]) -> list[Signal]:
        """The signals of the recording, also those in formulas"""
        each = [self.formulas[x.id][1].values() if x.id in self.formulas else [x] for x in signals]
        return list({x.id: x for some in each for x in some}.values())

    def signals(self, texts: list[str]) -> list[Signal]:
        found = {x.id: x for x in map(self.signal, texts[:MOST_SIGNALS])}
        if not found:
            raise ServiceError(400, "This action needs at least one signal, such as S1.")
        return list(found.values())

    def _read(self, signals: list[Signal]) -> dict[str, str]:
        """Waits until they are converted. Returns why some of them have no values."""
        real = self._real(signals)
        conversion.request(self.s, real)
        states = {x.id: conversion.state_of(x) for x in real}
        if "pending" in states.values():
            raise Waiting
        why = {"failed": "could not be read", "empty": "has no samples in this recording"}
        problems = {i: why.get(x, "has no numbers") for i, x in states.items() if x != "ready"}
        problems |= {x.id: "has no numbers" for x in real if x.kind == "text"}
        self._move([x for x in real if x.id not in problems])
        for x in signals:
            if x.id not in self.formulas:
                continue
            bad = next((i for i in self.formulas[x.id][1].values() if i.id in problems), None)
            if bad:
                problems[x.id] = f"cannot be calculated, {bad.name} {problems[bad.id]}"
            elif x.file is None:
                self._calculate(x, self.folder)
                if not x.group.sample_count:
                    problems[x.id] = "has no values, its signals are never there at the same time"
        return problems

    def _move(self, signals: list[Signal]) -> None:
        """Signals of the files beside this one get files with the times of this recording, where
        everything begins at 0. Nothing of it goes to the database."""
        files: dict[tuple[str, str], list[Signal]] = {}
        for x in signals:
            if x.id in self._moved:
                set_committed_value(x, "file", self._moved[x.id])
            elif x.group.measurement_id in self.beside:
                files.setdefault((x.group.measurement_id, x.file), []).append(x)
        for (i, file), some in files.items():
            path, offset = self.storage.processed_dir(i) / file, self.beside[i].offset_ns
            if offset:
                path = _with_offset(path, [x.column for x in some], offset, self._new_file())
            for x in some:
                self._originals.append((x, file))
                self._moved[x.id] = str(path)
                set_committed_value(x, "file", str(path))

    def _new_file(self) -> Path:
        if self._tmp is None:
            self._tmp = tempfile.TemporaryDirectory(dir=self.storage.tmp, prefix="assistant-")
        return Path(self._tmp.name) / f"moved-{len(self._moved)}.parquet"

    def label(self, x: Signal) -> str:
        return x.name if x.id in self.formulas else f"{self.short(x.id)} {x.name}"

    def named(self, x: Signal) -> str:
        return self.label(x) + _unit(x) + self.mark(x)

    def mark(self, x: Signal) -> str:
        """[B] for a signal of the file B in the window, nothing for one of the open recording"""
        other = self.beside.get(x.group.measurement_id)
        return f" [{other.letter}]" if other else ""

    def _by_words(self, text: str, most: int, memory: list) -> tuple[list[tuple], int]:
        """In all files of the window: each signal with how many are like it and its mark"""
        found, of, each = [], 0, max(most // len(self.ids), 10)
        for i in self.ids:
            rows, count = ai_signals.by_words(self.s, i, text, self.where, each, memory)
            mark = f" [{self.beside[i].letter}]" if i in self.beside else ""
            found += [(x, alike, mark) for x, alike in rows]
            of += count
        return found, of

    def find_signals(self, text: str) -> Result:
        memory = learned.inputs(self.s, self.workspace_id)
        found, of = self._by_words(text, MOST_FOUND, memory)
        if not found:
            told = (
                f"None of the {of} signals has one of these words in its name, message or comment. "
                "Try other words, abbreviations or another language."
                if of
                else "There are no signals to search, so other words do not help."
            )
            return Result(f"{told} {self.hidden()}".strip())
        lines = ["signal|name|message|unit|comment|states|channel"]
        for x, alike, mark in found:
            told = next((e for e in memory if e.known > 0 and e.number(x) is not None), None)
            line = f"{self.short(x.id)}|{ai_signals.line_of(x)}"
            line += f" (people have confirmed: this is {told.meaning})" if told else ""
            line += mark
            line += f" (and {alike - 1} that only differ in numbers)" if alike > 1 else ""
            lines.append(line)
        return Result("\n".join(lines), [x.id for x, *_ in found])

    # ------------------------------------------------------------ values

    def statistics(self, texts: list[str], start: int, end: int) -> Result:
        signals = self.signals(texts)
        problems = self._read(signals)
        lines = []
        for x in signals:
            if x.id in problems:
                lines.append(f"{self.named(x)}: {problems[x.id]}")
                continue
            path = self.folder / x.file
            row = series.statistics(path, [x.column], start, end)[0]
            if not row["count"]:
                lines.append(f"{self.named(x)}: no valid samples in this time")
                continue
            invalid = f", {row['invalid']} invalid samples" if row["invalid"] else ""
            if x.value_table:
                some = series.shares(path, x.column, start, end, 8)
                states = ", ".join(f"{_state(x, v)} {share:.1%}" for v, share in some)
                lines.append(f"{self.named(x)}: share of the samples: {states}{invalid}")
                continue
            low, high = series.extremes(path, x.column, start, end)
            lines.append(
                f"{self.named(x)}: min {_number(row['min'])} at {seconds(low)}, "
                f"max {_number(row['max'])} at {seconds(high)}, mean {_number(row['mean'])}, "
                f"standard deviation {_number(row['deviation'])}, {row['count']} samples{invalid}"
            )
            if way := self._course(x, start, end):
                lines[-1] += f"; {way}"
        last = min(end, self.m.duration_ns or end)
        ranges = [{"start_ns": start, "end_ns": last}] if (start, end) != (0, END) else []
        return Result("\n".join(lines), [x.id for x in self._real(signals)], ranges)

    def state_changes(self, texts: list[str], start: int, end: int) -> Result:
        """When each state begins. Only of states: the values of others would be the curve."""
        signals = self.signals(texts)
        problems = self._read(signals)
        lines, ranges = [], []
        for x in signals:
            if x.id in problems or not x.value_table:
                why = problems.get(x.id, "has no states. Use statistics or find_events")
                lines.append(f"{self.named(x)}: {why}")
                continue
            path = self.folder / x.file
            if pq.read_metadata(path).num_rows > MOST_SAMPLES:
                lines.append(f"{self.named(x)}: has too many samples. Use find_events")
                continue
            times, values = before_during.changes(path, x.column, start, end)
            if not len(times):
                lines.append(f"{self.named(x)}: no samples in this time")
                continue
            told = [
                f"{_state(x, float(v)) if math.isfinite(v) else 'invalid'} from {seconds(int(t))}"
                for t, v in zip(times[:MOST_CHANGES], values[:MOST_CHANGES], strict=True)
            ]
            count = len(times) - 1
            text = (
                f"{self.named(x)}: changes {count} times: " if count else f"{self.named(x)}: only "
            )
            more = (
                f", … (the first {MOST_CHANGES} of {len(times)})" if len(times) > len(told) else ""
            )
            lines.append(f"{text}{', '.join(told)}{more}")
            ranges += [{"start_ns": int(t), "end_ns": int(t)} for t in times[1:]]
        return Result("\n".join(lines), [x.id for x in self._real(signals)], ranges[:MOST_EVENTS])

    def what_changed(self, text: str, start: int, end: int) -> Result:
        """Compares a moment with the time before it, for all signals, or for those with these words
        if there are too many."""
        if not start:
            raise ServiceError(400, "This action needs `start_s`, with some time before it.")
        before = max(start - max(end - start, BEFORE), 0)
        signals = self._to_compare(text)
        problems = self._read(signals)
        states: list[tuple[float, Signal, before_during.Change]] = []
        values: list[tuple[float, Signal, before_during.Change]] = []
        good = sorted((x for x in signals if x.id not in problems), key=lambda x: x.file or "")
        for file, some in groupby(good, key=lambda x: x.file or ""):
            by_column = {x.column: x for x in some}
            found = before_during.compare(self.folder / file, list(by_column), before, start, end)
            for column, c in found.items():
                x = by_column[column]
                known = {float(k) for k in x.value_table or ()}
                if known and set(c.before) | set(c.during) <= known:
                    if c.new and c.new_usual <= before_during.USUAL:
                        states.append((c.new_usual, x, c))
                elif c.score >= before_during.LEAST:
                    values.append((-c.score, x, c))
        lines = [f"{_span(start, end)}, compared with {_span(before, start)}. {len(good)} signals."]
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
                    old, new = (", ".join(_state(x, v) for v in y[:4]) for y in (c.before, new))
                    text = f"before {old}; {new} from {seconds(c.new_at)}"
                else:
                    text = f"before {c.told(0)}; then {c.told(1)}"
                    # Only if it turns. Else both ranges already say whether it rises or falls.
                    way = self._course(x, before, end, parts=2) if rows is values else ""
                    text += f"; {way}" if way else ""
                lines.append(f"{self.named(x)} ({x.group.name}): {text}{alike}")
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
        return Result(
            "\n".join(lines), [x.id for x in listed], [{"start_ns": start, "end_ns": end}]
        )

    def _to_compare(self, text: str) -> list[Signal]:
        count = self.signal_counts[2]
        there = (
            select(Signal)
            .join(ChannelGroup)
            .where(
                ChannelGroup.measurement_id.in_(self.ids),
                ChannelGroup.sample_count > 0,
                Signal.kind == "numeric",
            )
            .options(joinedload(Signal.group))
        )
        if text.strip():
            memory = learned.inputs(self.s, self.workspace_id)
            rows, _ = self._by_words(text, MOST_BY_WORDS, memory)
            found = self.s.scalars(there.where(Signal.id.in_([x.id for x, *_ in rows]))).all()
        elif count > MOST_COMPARED:
            raise ServiceError(
                400,
                f"There are {count} signals, which are too many to compare. Say in `text` which "
                "ones, such as “brake pressure”.",
            )
        else:
            found = self.s.scalars(there).all()
        signals = [x for x in found if self.may_see(x.group.name, x.group.source, x.origin)]
        if not signals:
            raise ServiceError(404, f"There are no signals to compare. {self.hidden()}".strip())
        return signals

    def what_goes_with(
        self, given: list[Condition], match: str, least_ns: int, text: str, start: int, end: int
    ) -> Result:
        """Which other signals are different while the conditions are true, or in this time, than in
        the rest of the recording"""
        own: set[str] = set()
        if given:
            conditions = self.conditions(given)
            own = {x.id for x in self._real([c.signal for c in conditions if c.signal])}
            found = self._search(self.m, conditions, match, least_ns)
            about = self.told(conditions, match)
            if not len(found.starts):
                return Result(f"Searched: {about}\nThis is never true in the recording.", [*own])
            starts, ends = found.starts, found.ends
        elif start or end < END:
            about = f"the time {_span(start, min(end, self.m.duration_ns or end))}"
            starts, ends = np.array([start]), np.array([end])
        else:
            raise ServiceError(400, "This action needs `conditions`, or `start_s` and `end_s`.")
        signals = [x for x in self._to_compare(text) if x.id not in own]
        problems = self._read(signals)
        good = sorted((x for x in signals if x.id not in problems), key=lambda x: x.file or "")
        files = {file: list(some) for file, some in groupby(good, key=lambda x: x.file or "")}
        length = self.m.duration_ns or max((_last_time(self.folder / f) for f in files), default=0)
        starts, ends = contrast.events(starts, ends, length)
        during = int((ends - starts).sum())
        if not during:
            raise ServiceError(400, "This time is not in the recording.")
        if during > MOST_NOT_ALWAYS * length:
            return Result(f"{about}: this is nearly the whole recording, so there is no rest to "
                          "compare it with.", [*own])  # fmt: skip
        size = sum(pq.read_metadata(self.folder / f).num_rows * len(x) for f, x in files.items())
        if size > MOST_READ:
            raise ServiceError(400, "These signals have too many samples to compare. Say in `text` "
                                    "which ones, such as “brake pressure”.")  # fmt: skip
        at = contrast.moments(starts, ends, length)
        rows: list[tuple[float, Signal, contrast.Difference]] = []
        for file, some in files.items():
            by_column = {x.column: x for x in some}
            states = {x.column for x in some if x.value_table}
            different = contrast.compare(self.folder / file, list(by_column), states, at)
            rows += [(-d.score, by_column[c], d) for c, d in different.items()]
        parts, first_seen = len(starts), int(starts[0])
        starts, ends = contrast.joined(starts, ends)
        count = len(starts)
        near = f" (those less than {seconds(contrast.JOINED)} apart count as one)"
        noise = "" if count == parts else near
        lines = [
            f"During it: {about}. {_count(count, 'event')}{noise}, {seconds(during)} in total, "
            f"compared with the other {seconds(length - during)} of the recording. "
            f"{len(good)} signals."
        ]
        best = _first_of_each(rows)
        cycle = self._cycle(self._real([c.signal for c in conditions if c.signal]) if given else [])
        found_at: dict[str, list[_Goes]] = {k: [] for k in _GO_WITH}
        slots = Counter(_without_numbers(x) for x in signals)
        for x, d, alike in best[:MOST_ORDERED]:
            order = contrast.order(
                self.folder / (x.file or ""), x.column, d.rule, starts, ends, length
            )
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
                lines += [f"{self.named(g.x)} ({g.x.group.name}): {_goes_with(g, count)}{g.alike}"
                          for g in some[:most]]  # fmt: skip
                told += some[:most]
        if left := len(best) - len(told):
            lines.append(f"… and {left} more, which are less clear")
        if not best:
            lines.append("No other signal is clearly different during it.")
        elif count < FEW_EVENTS:
            lines.append(f"With only {_count(count, 'event')}, some of this can be chance.")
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

    def _cycle(self, signals: list[Signal]) -> int:
        """Of the one that is sent most seldom"""
        files = {x.file for x in signals if x.file}
        return max((contrast.cycle(_times(self.folder / f)) for f in files), default=0)

    def test_cause(
        self, given: list[Condition], match: str, least_ns: int, cause: str, start: int, end: int
    ) -> Result:
        """Whether something was there each time when its effect began, and how often it was there
        without it. `cause`: a formula. `start` and `end`: only for the effects in this time"""
        if not cause.strip():
            raise ServiceError(400, "`text` needs a formula for the cause, such as S3 == 1.")
        conditions = self.conditions(given)
        shown = self._condition(cause)
        if problem := self._read([shown]).get(shown.id):
            raise ServiceError(409, f"{shown.name} {problem}.")
        effect = [c.signal for c in conditions if c.signal]
        if {x.id for x in self._real([shown])} == {x.id for x in self._real(effect)}:
            raise ServiceError(400, "The cause and the effect have the same signals, so this would "
                                    "only compare them with themselves.")  # fmt: skip
        effects = self._search(self.m, conditions, match, least_ns)
        # A formula that is no condition would be true for each value that is not 0
        true = event_search.Condition(shown, "!=", 0.0)
        causes = self._search(self.m, [true], "all", 0)
        used = [*effect, shown]
        length = self.m.duration_ns or max(
            (_last_time(self.folder / x.file) for x in self._real(used) if x.file), default=0
        )
        found = cause_test.test(
            (effects.starts, effects.ends), (causes.starts, causes.ends), length, start,
            None if end >= END else end, (self._cycle(self._real(effect)),
                                          self._cycle(self._real([shown]))),
        )  # fmt: skip
        row = asdict(found) | {
            "cause": shown.name, "effect": self.told(conditions, match),
            "missed": [{"start_ns": a, "end_ns": b} for a, b in found.missed],
        }  # fmt: skip
        signals = list(dict.fromkeys(x.id for x in self._real(used)))
        return Result(_cause_told(row), signals, row["missed"], cause=row)

    def usual_values(self, texts: list[str]) -> Result:
        """The same signals in other recordings, to see whether values are normal. When enough of
        them are like this one, only these count: another vehicle can have other values."""
        if not self.workspace_id:
            raise ServiceError(403, "The user cannot open other recordings of this workspace.")
        signals = self.signals(texts)
        if any(x.id in self.formulas for x in signals):
            raise ServiceError(400, "This action needs signals, not formulas.")
        problems = self._read(signals)
        asked = [x for x in signals if x.id not in problems]
        others = self._others(
            Measurement.id.in_(
                select(ChannelGroup.measurement_id)
                .join(Signal)
                .where(Signal.name.in_({x.name for x in asked}))
            )
        )
        done, waiting = self.memo.setdefault("found", {}), False
        for m in others:
            if m.id not in done:
                values = self._values_in(m, asked)
                waiting |= values is None
                if values is not None:
                    done[m.id] = values
        if waiting:
            raise Waiting
        lines = [f"{self.named(x)}: {problems[x.id]}" for x in signals if x.id in problems]
        used: set[str] = set()
        near = {m.id for m in others if self._like_this(m)}
        for x in asked:
            there = {m.id: v[x.id] for m in others if x.id in (v := done[m.id])}
            some = {i: v for i, v in there.items() if i in near}
            if enough := len(some) >= ENOUGH_ALIKE:
                there = some
            used |= set(there)
            here = _values_of(self.folder / x.file, x)
            told = _compared_with_usual(x, here, list(there.values()), enough)
            lines.append(f"{self.named(x)}: {told}")
        named = [m for m in others if m.id in used]
        if named:
            lines.append(self._compared(len(named), sum(m.id in near for m in named)))
        return Result(
            "\n".join(lines),
            [x.id for x in asked],
            recordings=[{"name": f"R{i}", "id": m.id, "filename": m.filename}
                        for i, m in enumerate(named, 1)],
        )  # fmt: skip

    def _compared(self, count: int, near: int) -> str:
        """With which recordings. `near`: how many of them are like this one"""
        have = "has" if count == 1 else "have"
        if not self.alike:
            return (
                f"Compared with the {_count(count, 'newest other recording')} that {have} them. "
                "They can be of other vehicles, versions or drives."
            )
        text = f"Compared with {_count(count, 'other recording')} that {have} them"
        if near == count:
            return f"{text}, of the same folder or with all of its tags."
        return (
            f"{text}. {near or 'None'} of them {'are' if near > 1 else 'is'} of the same folder or "
            f"with all of its tags. {'The others' if near else 'They'} can be of other vehicles, "
            "versions or drives."
        )

    def _values_in(self, m: Measurement, signals: list[Signal]) -> dict[str, dict] | None:
        """By the ID of the signal here. None: they have to be converted first."""
        same = {}
        for x in signals:
            ref = {"name": x.name, "group": x.group.name, "source": x.group.source}
            other = auto_checks.find_signal(self.s, m.id, ref)
            if other and other.unit.strip() == x.unit.strip():
                same[x.id] = other
        if not same:
            return {}
        conversion.request(self.s, list(same.values()))
        if any(conversion.state_of(y) == "pending" for y in same.values()):
            return None
        folder = self.storage.processed_dir(m.id)
        return {i: _values_of(folder / y.file, y) for i, y in same.items()
                if y.file and conversion.state_of(y) == "ready"}  # fmt: skip

    def frequencies(self, texts: list[str], start: int, end: int) -> Result:
        """Whether something vibrates or comes again and again, and how often"""
        signals = self.signals(texts[:MOST_FREQUENCIES])
        problems = self._read(signals)
        lines = []
        for x in signals:
            if x.id in problems or x.value_table:
                why = problems.get(x.id, "has states, which have no frequencies")
                lines.append(f"{self.named(x)}: {why}")
                continue
            path = self.folder / x.file
            if pq.read_metadata(path).num_rows > MOST_SAMPLES:
                lines.append(f"{self.named(x)}: has too many samples. Use a part of the recording")
                continue
            try:
                found = spectrum(read_series(path, x.column, start, end), smooth=False)
            except SpectrumError as e:
                lines.append(f"{self.named(x)}: {e}")
                continue
            some = ", ".join(f"{p['hz']:.4g} Hz with the amplitude {p['amplitude']:.3g}{_unit(x)}"
                             for p in found["peaks"])  # fmt: skip
            gaps = ", and much of the time has no samples" if found["bridged"] > 0.1 else ""
            lines.append(
                f"{self.named(x)}: {some or 'no frequency stands out'}. Up to "
                f"{found['highest_hz']:.4g} Hz can be seen, in steps of "
                f"{found['resolution_hz']:.2g} Hz{gaps}."
            )
        last = min(end, self.m.duration_ns or end)
        ranges = [{"start_ns": start, "end_ns": last}] if (start, end) != (0, END) else []
        return Result("\n".join(lines), [x.id for x in self._real(signals)], ranges)

    def check_sensor(self, texts: list[str], start: int, end: int) -> Result:
        """Physics and the other sensors of the movement say whether one can be right. Without
        `texts`, all of them."""
        roles = {
            r: i for r, i in vehicle.suggest(self.s, self.m.id, self.workspace_id).signals.items()
            if r in _MOVES or r == "brake"
        }  # fmt: skip
        rows = self.s.scalars(
            select(Signal).where(Signal.id.in_(roles.values())).options(joinedload(Signal.group))
        )
        by_id = {x.id: x for x in rows if self.may_see(x.group.name, x.group.source, x.origin)}
        there = {r: by_id[i] for r, i in roles.items() if i in by_id}
        asked = {x.id: x for x in self.signals(texts)} if texts else {}
        others = [x for i, x in asked.items() if i not in {y.id for y in there.values()}]
        if not {*there} - {"brake"}:
            raise ServiceError(404, f"There are no sensors of the movement here. {_ONLY_MOVES}")
        if others and len(others) == len(asked):
            some = ", ".join(map(self.named, others))
            raise ServiceError(400, f"This cannot be checked of {some}. {_ONLY_MOVES}")
        problems = self._read(list(there.values()))
        braked = None
        read, scales = {}, {}
        for role, x in there.items():
            if x.id in problems:
                continue
            series = read_series(self.folder / x.file, x.column, start, end)
            if role == "brake":
                # A sensor for the pressure never says exactly 0.
                bar = units.convert(x.unit, "bar")
                braked = Series(series.t, (series.v * bar[0] > PRESSED).astype(float)
                                if bar else (series.v > 0).astype(float))  # fmt: skip
            elif scale := _to_si(role, x.unit):
                scales[role] = scale
                read[role] = Series(series.t, series.v * scale[0] + scale[1])
        found = sensor_check.check(read, braked)
        called = {r: self.named(x) for r, x in there.items()}

        def value(role: str, si: float) -> str:
            factor, offset = scales[role]
            return f"{(si - offset) / factor:.4g}{f' {x}' if (x := there[role].unit) else ''}"

        lines, ranges, wrong = [], [], []
        for x in found:
            if asked and there[x.role].id not in asked:
                continue
            line = f"{called[x.role]}: {_sensor_told(x, called, value)}"
            lines.insert(len(wrong), line) if x.parts else lines.append(line)
            if x.parts:
                wrong.append(there[x.role].id)
                ranges += [{"start_ns": p.start_ns, "end_ns": p.end_ns} for p in x.parts]
        if left := [called[r] for r in there if r not in {x.role for x in found} and r != "brake"]:
            lines.append(f"Nothing to compare with: {', '.join(left)}")
        lines += [f"{self.named(x)}: cannot be checked here. {_ONLY_MOVES}" for x in others]
        used = [x.id for r, x in there.items() if x.id not in problems and r != "brake"]
        ids = list(dict.fromkeys([*wrong, *used]))
        ranges.sort(key=lambda x: x["start_ns"])
        return Result("\n".join(lines), ids, ranges[:MOST_EVENTS])

    # ------------------------------------------------------------ the files of the window

    def _no_frames(self) -> str:
        log = next((x for x in self.beside.values() if x.m.frame_count), None)
        more = f" {log.letter} has some. For this, open that file first." if log else ""
        return f"This recording has no frames of a bus.{more}"

    def compare_files(self, texts: list[str], text: str) -> Result:
        """Whether two files of the window say the same, such as a control unit and the bus. For two
        signals, or for all with the same name in the open recording and in another file."""
        if not self.beside:
            raise ServiceError(400, "Only one file is open in the window.")
        lines = []
        if texts:
            given = self.signals(texts)
            if len(given) != 2 or given[0].group.measurement_id == given[1].group.measurement_id:
                raise ServiceError(400, "Give two signals, each of another file.")
            pairs = [tuple(sorted(given, key=self.mark))]
        else:
            pairs = [x for other in self.beside for x in self._in_both(text, other)]
            if len(pairs) > MOST_PAIRS:
                lines.append(
                    f"{len(pairs)} signals are in several files. The first {MOST_PAIRS} were "
                    "compared. Say in `text` which other ones."
                )
                pairs = pairs[:MOST_PAIRS]
            if not pairs:
                return Result(
                    "No signal of another file has the name of one in A. Find both, and give them "
                    f"as `signals`. {self.hidden()}".strip()
                )
        pairs = self._loaded(pairs) if not texts else pairs
        used = [x for pair in pairs for x in pair]
        problems, ranges, delays = self._read(used), [], []
        for a, b in pairs:
            both = f"{self.named(a)} and {self.named(b)}"
            if bad := next((x for x in (a, b) if x.id in problems), None):
                lines.append(f"{both}: {bad.name} {problems[bad.id]}")
                continue
            told, found = self._agree(a, b)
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

    def _in_both(self, text: str, other: str) -> list[tuple[str, str]]:
        """The signals of this recording that the other file has with the same name, however it is
        written. Of several with one name, the one with the most samples."""
        wanted = text.casefold().split()
        return [
            (a, b)
            for a, b, names, _ in alignment.in_both(self.s, self.m.id, other, self.may_see)
            if not wanted or any(w in names.casefold() for w in wanted)
        ]

    def _loaded(self, pairs: list[tuple[str, str]]) -> list[tuple[Signal, Signal]]:
        ids = {i for pair in pairs for i in pair}
        rows = select(Signal).where(Signal.id.in_(ids)).options(joinedload(Signal.group))
        found = {x.id: x for x in self.s.scalars(rows)}
        return [(found[a], found[b]) for a, b in pairs]

    def _agree(self, x: Signal, y: Signal) -> tuple[str, agreement.Agreement | None]:
        paths = [self.folder / z.file for z in (x, y)]
        if sum(pq.read_metadata(p).num_rows for p in paths) > MOST_SAMPLES:
            return "have too many samples to compare them", None
        a, b = (read_series(p, z.column) for p, z in zip(paths, (x, y), strict=True))
        first, second = (self.mark(z).strip(" []") or "A" for z in (x, y))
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
        told = [f"compared from {_span(found.start_ns, found.end_ns)}"]
        if found.delay_ns:
            late = first if found.delay_ns > 0 else second
            told.append(f"{late} is {seconds(abs(found.delay_ns))} later, which is left out here")
        if found.differ:
            told.append(f"different for {found.differ_ns / length:.1%} of the time")
        else:
            told.append("the same all the time" if state else "never clearly different")
        if state and found.differ:
            at = found.differ[0][0]
            one = _state(x, float(held(a, np.array([at]))[0]))
            other = _state(x, float(held(b, np.array([at - found.delay_ns]))[0]))
            told.append(f"at first {first} says {one} and {second} {other}")
        elif not state:
            unit = f" {x.unit}" if x.unit else ""
            told.append(
                f"largest difference {_number(found.largest)}{unit} at {seconds(found.at_ns)} "
                f"({first} minus {second}), on average {_number(found.mean)}{unit}"
            )
        if found.differ:
            some = ", ".join(_span(*z) for z in found.differ[:MOST_DIFFERENCES])
            more = len(found.differ) - MOST_DIFFERENCES
            told.append(f"different {some}" + (f" and {more} more times" if more > 0 else ""))
        return "; ".join(told), found

    # ------------------------------------------------------------ events

    def conditions(self, given: list[Condition], read: bool = True) -> list[event_search.Condition]:
        """Without reading the signals, the texts of the states of an MF4 file may be unknown."""
        if not given:
            raise ServiceError(400, "This action needs at least one condition.")
        if len(given) > MOST_CONDITIONS:
            raise ServiceError(400, f"Use at most {MOST_CONDITIONS} conditions.")
        signals = [self.signal(c.signal) for c in given]
        problems = self._read(signals) if read else {}
        for x in signals:
            if x.id in problems:
                raise ServiceError(409, f"{x.name} {problems[x.id]}.")
        found = []
        for x, c in zip(signals, given, strict=True):
            if other := self._compared_with(x, c):
                if read and (bad := self._read([other])):
                    raise ServiceError(409, f"{other.name} {next(iter(bad.values()))}.")
                found.append(event_search.Condition(other, _operator(c.operator), 0.0))
            else:
                found.append(event_search.Condition(x, _operator(c.operator), _value(x, c)))
        return found

    def _compared_with(self, x: Signal, c: Condition) -> Signal | None:
        """The difference, if the value is another signal or a formula with some"""
        if _operator(c.operator) == "invalid" or _number_of(x, c.value) is not None:
            return None
        try:
            names = Formula(c.value).names
            inputs = {n: self.signal(n) for n in names}
        except FormulaError, ServiceError:
            return None  # then it is a state that does not exist
        if not inputs:
            return None
        left = c.signal.strip() if x.id in self.formulas else self.short(x.id)
        if x.id in self.formulas:
            inputs |= self.formulas[x.id][1]
            left = f"({left})"
        else:
            inputs[left] = x
        text = f"{left} - ({c.value.strip()})"
        return self._result_of(Formula(text), inputs, text)

    def told(self, conditions: list[event_search.Condition], match: str) -> str:
        parts = []
        for c in conditions:
            assert c.signal
            name = c.signal.name + _unit(c.signal) + self.mark(c.signal)
            parts.append(
                f"{name} is invalid" if c.operator == "invalid"
                else f"{name} {c.operator} {_state(c.signal, c.value)}"
            )  # fmt: skip
        return (" and " if match == "all" else " or ").join(parts)

    def _search(
        self, m: Measurement, conditions: list[event_search.Condition], match: str, least_ns: int
    ) -> event_search.Found:
        found = event_search.search(
            self.s, m.id, self.storage, conditions, match == "all", least_ns
        )
        if found is None:
            raise Waiting
        return found

    def find_events(
        self, given: list[Condition], match: str, least_ns: int, measured: list[str]
    ) -> Result:
        conditions = self.conditions(given)
        others = self.signals(measured) if measured else []
        problems = self._read(others) if others else {}
        found = self._search(self.m, conditions, match, least_ns)
        used = [x.id for x in self._real([c.signal for c in conditions if c.signal])]
        lines = [f"Searched: {self.told(conditions, match)}"]
        if not len(found.starts):
            return Result(f"{lines[0]}\nThis is never true in the recording.", used)
        rows = found.listed(MOST_EVENTS)
        lines.append(f"True {rows['total']} times, {seconds(rows['total_ns'])} in total.")
        if rows["total"] > MOST_EVENTS:
            lines.append(f"The first {MOST_EVENTS}:")
        events = [
            f"{i}. {_span(e['start_ns'], e['end_ns'])}" for i, e in enumerate(rows["events"], 1)
        ]
        first = slice(MOST_MEASURED)
        ways = False
        for x in others:
            if x.id in problems:
                lines.insert(1, f"{self.named(x)}: {problems[x.id]}")
                continue
            v = hits.measure(
                self.folder / x.file, x.column, found.starts[first], found.stops[first]
            )
            for i, (low, high) in enumerate(zip(v.lows, v.highs, strict=True)):
                a, b = _state(x, float(low)), _state(x, float(high))
                events[i] += f"; {self.label(x)} " + (a if a == b else f"{a} to {b}")
                if i < MOST_COURSES:
                    e = rows["events"][i]
                    least = LEAST_MOVE * (v.high - v.low)
                    way = self._course(x, *_around(e["start_ns"], e["end_ns"]), least=least)
                    events[i] += f" ({way})" if way else ""
                    ways = ways or bool(way)
        if ways:
            lines.append("In brackets: how the value goes, from shortly before to shortly after.")
        # Only what others can search for too can become the pattern of a case.
        searched = [c.signal for c in conditions if c.signal]
        only_here = any(x.id in self.formulas or self.mark(x) for x in searched)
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
            list(dict.fromkeys(used + [x.id for x in self._real(others)])),
            rows["events"],
            search,
        )

    def _course(self, x: Signal, start: int, end: int, least: float = 0, parts: int = 1) -> str:
        """How a value rises and falls in a short time. Nothing if it moves less than `least`, or
        in less parts. When a state changes is told by `state_changes`."""
        if x.value_table or not x.file or min(end, self.m.duration_ns or end) - start > SHORT:
            return ""
        points = courses.course(self.folder / x.file, x.column, start, end)
        values = [v for _, v in points]
        if len(points) <= parts or max(values) - min(values) < least:
            return ""
        return courses.told(points, seconds)

    def other_recordings(self, given: list[Condition], match: str, least_ns: int) -> Result:
        """The same search in other recordings of the workspace that have signals with the same name
        and unit."""
        if not self.workspace_id:
            raise ServiceError(403, "The user cannot open other recordings of this workspace.")
        conditions = self.conditions(given)
        used = self._real([c.signal for c in conditions if c.signal])
        there = self._there()
        have = [
            Measurement.id.in_(
                select(ChannelGroup.measurement_id).join(Signal).where(Signal.name == name)
            )
            for name in {x.name for x in used}
        ]
        count = select(func.count()).select_from(Measurement)
        among = self.s.scalar(count.where(*there)) or 0
        fitting = self.s.scalar(count.where(*there, *have)) or 0
        others = self._others(*have)
        if not among:
            return Result("There are no other recordings in this workspace.")
        done, waiting = self.memo.setdefault("found", {}), False
        for m in others:
            if m.id in done:
                continue
            try:
                done[m.id] = self._in_other(m, conditions, match, least_ns)
            except Waiting:
                waiting = True
        if waiting:
            raise Waiting
        lines = [f"Searched: {self.told(conditions, match)}"]
        lines.append(f"{fitting} of {among} other recordings have signals with these names.")
        if fitting > len(others):
            which = f"{len(others)} of them were searched, those most like this one first:"
            newest = f"the newest {len(others)} of them were searched:"
            lines.append(f"Only {which if self.alike else newest}")
        for i, m in enumerate(others, 1):
            why = f", {like}" if (like := self._like_this(m)) else ""
            lines.append(f"R{i} ({length_of(m)}{why}): {done[m.id]}")
        return Result(
            "\n".join(lines),
            [x.id for x in used],
            recordings=[
                {"name": f"R{i}", "id": m.id, "filename": m.filename}
                for i, m in enumerate(others, 1)
            ],
        )

    def _in_other(
        self, m: Measurement, conditions: list[event_search.Condition], match: str, least_ns: int
    ) -> str:
        there, same = [], {}
        for x in self._real([c.signal for c in conditions if c.signal]):
            ref = {"name": x.name, "group": x.group.name, "source": x.group.source}
            other = auto_checks.find_signal(self.s, m.id, ref)
            if other is None or other.unit.strip() != x.unit.strip():
                return f"does not have the signal {x.name}"
            same[x.id] = other
        for c in conditions:
            assert c.signal
            other = same.get(c.signal.id) or self._calculated_in(m, c.signal, same)
            if isinstance(other, str):
                return other
            there.append(event_search.Condition(other, c.operator, c.value))
        try:
            found = self._search(m, there, match, least_ns)
        except ServiceError as e:
            self.s.rollback()
            return e.message
        for c, other in zip(conditions, there, strict=True):
            assert c.signal and other.signal
            if c.signal.value_table and _state(c.signal, c.value) != _state(other.signal, c.value):
                return f"{c.signal.name} has other states there, so it was not searched"
        if not len(found.starts):
            return "never true"
        total = int((found.ends - found.starts).sum())
        return (
            f"true {len(found.starts)} times, {seconds(total)} in total, "
            f"first at {seconds(int(found.starts[0]))}"
        )

    def _calculated_in(self, m: Measurement, x: Signal, same: dict[str, Signal]) -> Signal | str:
        """The same formula in another recording, or why this is not possible"""
        formula, inputs = self.formulas[x.id]
        others = {n: same[i.id] for n, i in inputs.items()}
        conversion.request(self.s, list(others.values()))
        for other in others.values():
            if conversion.state_of(other) == "pending":
                raise Waiting
            if problem := event_search.problem_of(other):
                return problem
        result = self._result_of(formula, others, x.name)
        try:
            self._calculate(result, self.storage.processed_dir(m.id))
        except ServiceError as e:
            return e.message
        return result if result.group.sample_count else "its signals are never there together"

    # ------------------------------------------------------------ the bus and the diagnostics

    def bus_findings(self) -> Result:
        if not self.m.frame_count:
            raise ServiceError(409, self._no_frames())
        bus = bus_health.load(self.s, self.m.id, self.storage)
        if bus is None:
            if error := jobs.ensure(self.s, self.m.id, "bus"):
                raise ServiceError(409, f"The bus health could not be calculated: {error}")
            raise Waiting
        everything, bus = bus, _allowed(bus, self.may_see)
        rows = sorted(_bus_lines(bus), key=lambda x: x[0])
        counts = ", ".join(f"{kind} {n}" for kind, n in findings.count(bus, 2).items())
        lines = [f"Findings by kind: {counts or 'none'}"]
        if any(len(bus[x]) < len(everything[x]) for x in _BUS_PARTS):
            lines.append("With “Look only in”, the user hides other messages or channels from you.")
        if len(rows) > MOST_LINES:
            lines.append(f"The first {MOST_LINES} of {len(rows)} lines:")
        lines += [text for _, _, text in rows[:MOST_LINES]]
        return Result(
            "\n".join(lines),
            ranges=[{"start_ns": a, "end_ns": b} for a, b, _ in rows[:MOST_EVENTS]],
        )

    def trouble_codes(self) -> Result:
        if not self.m.frame_count:
            raise ServiceError(409, self._no_frames())
        files = names.numbers(self.s, self.m.id)
        saved = diagnostics.load(self.m.id, (), files, self.storage)
        if saved is None:
            if error := jobs.ensure(self.s, self.m.id, "diagnostics", links="", names=files):
                raise ServiceError(409, f"The diagnostics could not be read: {error}")
            raise Waiting
        found = json.loads(saved)
        if not found["rows"]:
            return Result("The recording has no diagnostic messages, so nothing about DTCs.")
        ecus = [buses.ecu_name(x["channel"], x["can_id"], x["extended"]) for x in found["ids"]]
        codes = [d for d in found["dtcs"] if d["fault"]]
        lines = [
            f"{len(found['rows'])} diagnostic messages, {len(found['dtcs'])} DTCs were read, "
            f"{len(codes)} of them had a fault."
        ]
        ranges, at_first = [], False
        for d in codes[:MOST_LINES]:
            at = d["history"][0]["at_ns"]
            text = f"{d['text']} {d['name'] or '(no description)'}, ECU {ecus[d['ecu']]}, "
            text += f"first read at {seconds(at)} with status {_dtc_status(d['first_status'])}"
            at_first |= bool(d["first_status"] & _FAULTS)
            if later := _later_status(d["history"]):
                text += f", then {later}"
            if d["cleared_ns"] is not None:
                text += f", cleared at {seconds(d['cleared_ns'])}"
            if d["back_ns"] is not None:
                text += f", there again at {seconds(d['back_ns'])}"
            lines.append(text)
            ranges.append({"start_ns": at, "end_ns": at})
        if at_first:
            lines.append(
                "A code that is set when it is read first was set at some time before, perhaps "
                "before this recording. The time of the reading is not the time of the fault, so "
                "look for the moment when its condition was true."
            )
        return Result("\n".join(lines), ranges=ranges[:MOST_EVENTS])

    # ------------------------------------------------------------ the knowledge

    def use_skill(self, text: str, actions: Mapping[str, str], room: int) -> Result:
        """All of the skill with this title. `actions`: that the AI has, by their titles. `room`:
        letters for all skills of the question"""
        x = skills.called(self.offered, text)
        if x is None:
            raise ServiceError(400, "There is no such skill. Use a title of the list, or work "
                                    "without one.")  # fmt: skip
        if x.id in self.methods:
            return Result(f"You have this skill already, see {self.methods[x.id]['id']}.")
        told = skills.whole(x, actions)
        room -= sum(len(y["text"]) for y in self.methods.values())
        if self.methods and (len(self.methods) >= skills.MOST_AT_ONCE or len(told) > room):
            return Result("There is no room for another skill. Go on with those that you have.")
        if len(told) > room:
            told = f"{told[:room]}\n… (cut off, because it is too long)"
        source = {"name": "Skill", "id": x.id, "kind": KnowledgeKind.SKILL, "title": x.title,
                  "page": None, "part": 0, "builtin": x.entry is None}  # fmt: skip
        return Result(told, sources=[source])

    def knows_nothing(self) -> bool:
        """Whether a search in the knowledge can find nothing at all"""
        return not self.workspace_id or (
            knowledge.is_empty(self.s, self.workspace_id, self.tags)
            and not auto_checks.searches(self.s, self.workspace_id)
            and not hub.external(self.s, self.hub_user, self.workspace_id)
        )

    def search_knowledge(self, text: str, domain: str = "") -> Result:
        """`domain`: whose passages come first"""
        if not self.workspace_id:
            raise ServiceError(403, "The user cannot open the knowledge of this workspace.")
        lines, sources, tickets, unsure = [], [], False, False
        for hit in knowledge.search(
            self.s, self.workspace_id, text, MOST_PASSAGES, self.tags, True, self.without,
            domains.known(domain, self.domains), again=True,
        ):  # fmt: skip
            tickets |= bool(hit.entry.details.get(knowledge.TICKETS))
            unsure |= hit.unsure
            line, source = _passage(len(lines) + 1, hit)
            lines.append(line)
            sources.append(source)
        shared = hub.external(self.s, self.hub_user, self.workspace_id)
        if shared:
            context = self.s.get_one(Workspace, self.workspace_id).hub_context or {}
            labels = [*context.get("labels", []), *self.tags]
            for hit in hub.search(
                self.s, self.workspace_id, text, shared, labels, domain, most=3, tags=self.tags
            ):
                item = shared[hit.entry.id]
                line, source = _passage(len(lines) + 1, hit)
                more = (
                    f" read_case with {hub.PREFIX}{item.id} gives all of it."
                    if item.kind == KnowledgeKind.CASE
                    else ""
                )
                lines.append(
                    f"Organization reference ({item.validation}, {', '.join(item.labels)}). "
                    f"Verify applicability to this recording.{more} {line}"
                )
                sources.append(source | {"id": hub.PREFIX + item.id})
                unsure |= hit.unsure
        ids = {x["id"].removeprefix(hub.PREFIX) for x in sources}
        doubts = conflicts.told(self.s, self.workspace_id, shared, ids)
        for n, x in enumerate(sources):
            for said in doubts.get(x["id"].removeprefix(hub.PREFIX), ()):
                lines[n] += f"\nAttention: {said}"
        known = graph.View(self.s, self.hub_user, self.workspace_id, shared)
        if causes := known.told(text, self.tags, self.without):
            lines.append("Causes that people have confirmed in solved cases with these signals or "
                         "codes. Read the case before you rely on one:")  # fmt: skip
            lines += causes
        checks = _fitting_checks(
            auto_checks.searches(self.s, self.workspace_id), text, self.where, self.may_see
        )
        if checks:
            lines.append("Event searches that people have saved as automatic checks:")
            lines += [f"“{x.name}”: {auto_checks.described(x.content)}" for x in checks]
        if unsure:
            lines.append("Some of these passages are only the closest that there is. They can be "
                         "about something else: use one only if it is really about the "
                         "question.")  # fmt: skip
        if tickets:
            lines.append("A ticket tells what people have written about another case. Check with "
                         "this recording whether it is the same problem. One without a resolution "
                         "was not solved.")  # fmt: skip
        if not lines and self.knows_nothing():
            return Result("The knowledge of the team is still empty, so other words do not help. "
                          "Go on with the signals.")  # fmt: skip
        if not lines:
            return Result("Nothing in the knowledge has these words. Try other ones, also in "
                          "the language in which the team writes.")  # fmt: skip
        return Result("\n\n".join(lines), sources=sources)

    def requirements_for(
        self, question: str, tickets: str, known: Collection[tuple[str, int]] = ()
    ) -> tuple[Result, list[str]]:
        """What the server looks for by itself, and the IDs of what it has found. `known`: the entry
        and the passage of those that the conversation has already."""
        hits = knowledge.fitting(self.s, self.workspace_id, question, tickets, self.tags)
        hits = [x for x in hits if (x.entry.id, x.part.number) not in known]
        if not hits:
            return Result("No requirement has the words of the question. There can still be one "
                          "for it with other words, or in another language."), []  # fmt: skip
        told = [_passage(n, x) for n, x in enumerate(hits, 1)]
        text = "\n\n".join(line for line, _ in told)
        return Result(text, sources=[x for _, x in told]), [x.part.heading for x in hits]

    def read_case(self, title: str) -> Result:
        """All that a solved case says, with the steps and signals that have proved it. Of each
        signal, whether this recording has it too."""
        if not self.workspace_id:
            raise ServiceError(403, "The user cannot open the knowledge of this workspace.")
        if m := re.search(rf"{hub.PREFIX}(\w+)", title):
            return self._shared_case(m[1])
        given = self.s, self.workspace_id, title, self.tags, self.without
        x, others = knowledge.case_called(*given), self._published(title)
        if x is None and len(others) == 1:
            return self._shared_case(others[0])
        if x is None and others:
            return Result("Several teams have published a case with this title. Read the one that "
                          "fits, by its ID:\n" + self._listed(others))  # fmt: skip
        if x is None:
            x = knowledge.case_like(*given)
        if x is None:
            return Result(f"There is no solved case “{title.strip()[:200]}”. Use its title as "
                          "search_knowledge gives it.")  # fmt: skip
        lines = [f"The solved case “{x.title}”{knowledge.made_for(x)}{knowledge.trust(x)}:"]
        for name, called in knowledge.FIELDS[KnowledgeKind.CASE].items():
            if text := x.details.get(name):
                lines.append(f"{called}: {text}")
        if of := x.details.get(ticket_groups.FROM):
            lines.append(f"Its tickets: {', '.join(of['keys'])}")
            if changes := [y["url"] for y in of["links"] if y["code"]]:
                lines.append(f"The change in the source code: {' '.join(changes)}")
        if x.pattern and told_of(x.pattern, self.where, self.may_see):
            count = len(auto_checks.sightings(self.s, x.id))
            lines.append(f"Its pattern: {auto_checks.described(x.pattern)}. "
                         f"{_count(count, 'recording')} of the team had it so far.")  # fmt: skip
        signals = []
        if proof := x.evidence:
            told = evidence.seen_by(proof, self.may_see) if self.where.strip() else proof
            signals = self._proved_with(told, lines)
            if len(told["steps"]) < len(proof["steps"]):
                lines.append("Some steps are left out, because of “Look only in”.")
        shared = hub.external(self.s, self.hub_user, self.workspace_id)
        doubts = conflicts.told(self.s, self.workspace_id, shared, [x.id])
        lines += [f"Attention: {said}" for said in doubts.get(x.id, ())]
        lines += issues.told(self.s, x.id, shared, self.workspace_id, self.tags, self.without)
        if others:
            lines.append("This is the case of this workspace. Other teams have published one with "
                         f"the same title:\n{self._listed(others)}")  # fmt: skip
        source = {"name": "K1", "id": x.id, "kind": x.kind, "title": x.title, "page": None,
                  "part": 0}  # fmt: skip
        # Last, because others see the step without it.
        if code := fixes.told(self.s, self.hub_user, x):
            lines += ["", code]
        return Result("\n".join(lines), signals, sources=[source], fix=x.id if code else None)

    def _published(self, title: str) -> list[str]:
        """The cases of other teams with this title, which the assistant may use"""
        wanted = knowledge.as_title(title)
        shared = hub.external(self.s, self.hub_user, self.workspace_id)
        found = [i for i, x in shared.items() if knowledge.as_title(x.title) == wanted]
        return [i for i in found if self._shared(i)]

    def _shared(self, entry: str) -> tuple[hub.Item, Knowledge] | None:
        """Checked again each time: it can have been withdrawn since the search."""
        item = hub.may_read(self.s, self.hub_user, self.workspace_id, entry)
        if not item or item.kind != KnowledgeKind.CASE:
            return None
        x = self.s.get_one(Knowledge, entry)
        return (item, x) if knowledge.fits(x.tags, self.tags) or not x.tags else None

    def _listed(self, entries: Iterable[str]) -> str:
        found = ((i, self._shared(i)) for i in entries)
        return "\n".join(f"- {hub.PREFIX}{i} ({x[0].validation}, {', '.join(x[0].labels)})"
                         for i, x in found if x)  # fmt: skip

    def _shared_case(self, entry: str) -> Result:
        """Only its published passages. Its recording and its steps stay with its team."""
        if not (found := self._shared(entry)):
            return Result("This case of another team cannot be read, or not any more. Search "
                          "again, and do not use what it said.")  # fmt: skip
        item, x = found
        lines = [f"The solved case “{x.title}” of another team ({item.validation}, "
                 f"{', '.join(item.labels)}):"]  # fmt: skip
        lines += [p.text for p in hub.passages_of(self.s, entry, MOST_SHARED)]
        if item.scope:
            said = "checked it. It is right for" if item.right else "says that it is wrong"
            lines.append(f"An expert {said}: {item.scope}")
        if item.solved or item.unsolved:
            lines.append(f"The fix has solved the problem of {_count(item.solved, 'other team')}, "
                         f"and not that of {item.unsolved}.")  # fmt: skip
        if item.useful or item.failed:
            lines.append(f"Votes of readers: useful {item.useful}, did not help {item.failed}. "
                         "They prove nothing.")  # fmt: skip
        lines.append("It is about another recording, and maybe about another vehicle or version. "
                     "Its cause is only an idea until this recording shows it. When a "
                     "requirement of this workspace says something else, it counts: "
                     "name both.")  # fmt: skip
        shared = hub.external(self.s, self.hub_user, self.workspace_id)
        doubts = conflicts.told(self.s, self.workspace_id, shared, [entry])
        lines += [f"Attention: {said}" for said in doubts.get(entry, ())]
        lines += issues.told(self.s, entry, shared, self.workspace_id, self.tags, self.without)
        source = {"name": "K1", "id": hub.PREFIX + entry, "kind": x.kind, "title": x.title,
                  "page": None, "part": 0}  # fmt: skip
        return Result("\n".join(lines), sources=[source])

    def _proved_with(self, proof: dict, lines: list[str]) -> list[str]:
        here = []
        if proof["signals"]:
            lines += ["", "The signals that have proved it, and what they are in this recording:"]
        for y in proof["signals"]:
            x = auto_checks.find_signal(self.s, self.m.id, y)
            if x and self.may_see(x.group.name, x.group.source, x.origin):
                here.append(x.id)
                lines.append(f"- {y['name']} of {y['group']}: {self.named(x)}")
            else:
                lines.append(f"- {y['name']} of {y['group']}: not here")
        if proof["places"]:
            of = ", ".join(f"{y['project']} {y['version']}" for y in proof["code"])
            lines += ["", f"Lines of the source code{f' of {of}' if of else ''} that it was about:"]
            lines += [f"- {y['path']}:{y['line']} {y['function']}".rstrip()
                      for y in proof["places"]]  # fmt: skip
        if proof["steps"]:
            lines += ["", "The steps that have proved it. Their values and times are from the "
                          "recording of this case, not from this one:"]  # fmt: skip
        for n, y in enumerate(proof["steps"], 1):
            detail = f" ({y['detail']})" if y["detail"] else ""
            lines.append(f"{n}. {y['title']}{detail}:\n{y['text']}")
        return here

    # ------------------------------------------------------------ the source code

    def _code(self) -> Code:
        if not self.versions:
            raise ServiceError(400, "No source code was chosen for this question.")
        parts = tuple((folder, self.storage.code_path(x.id)) for folder, x in self.versions)
        return Several(parts) if len(parts) > 1 else parts[0][1]

    def _linked(self, lines: list[tuple[str, str, str]]) -> list[str]:
        """Which signals the variables in these lines are: of each its file, function and text"""
        if not self.versions:
            return []
        if self._links is None:
            self._links = []
            for folder, version in self.versions:
                path = self.storage.code_path(version.id)
                every = code_links.of_recording(self.s, version, path, self.ids)
                every = code_links.within(folder, every) if folder else every
                self._links += [x for x in every if x.signal]
        found: dict[str, None] = {}
        known = {x.name for x in self._links}
        for path, function, text in lines:
            for name in re.findall(r"[A-Za-z_]\w*", text):
                if name in known and (x := code_links.of(self._links, name, path, function)):
                    where = f" in {x.function or x.path}" if x.function or x.path else ""
                    signal = f"{self.short(x.signal)} {x.signal_name}"
                    found[f"{name}{where} is {signal} ({_HOW_KNOWN[x.how]})"] = None
                if len(found) == MOST_LINKS:
                    break
        return ["Signals of the recording:", *found] if found else []

    def find_in_code(self, text: str) -> Result:
        found = source_code.search(self._code(), text)
        if not found.places:
            return Result(
                "Nothing in the source code has these names or words, also not in another "
                "spelling. Try the name or the ID of the message, or a part of the name with *."
            )
        lines = [
            f"There is no “{name}”. Names with the same words, which can be something else: "
            + ", ".join(others)
            for name, others in found.similar.items()
        ]
        for x in found.places:
            lines.append(f"{x.path}{f', in {x.function}' if x.function else ''}"
                         f"{' (something is written here)' if x.writes else ''}:")  # fmt: skip
            lines += [f"{n}: {code}" for n, code in x.lines]
            if x.more:
                lines.append(f"… and {x.more} more lines of it have these names.")
        if found.more:
            lines.append(f"… and {found.more} more places. More exact names give fewer.")
        # First, because the rest can be too long.
        lines = self._linked([(x.path, x.function, code) for x in found.places
                              for _, code in x.lines]) + lines  # fmt: skip
        return Result("\n".join(lines), places=[_place(x.path, x.line, x.line, x.function)
                                                for x in found.places])  # fmt: skip

    def read_code(self, what: str, letters: int) -> Result:
        # Constants and callers need some room too.
        x = source_code.read(self._code(), what, letters * 3 // 4)
        lines = [f"{x.path}, lines {x.start} to {x.end}"
                 + (f", function {x.function}" if x.function else "")]  # fmt: skip
        lines += [f"{n}: {text}" for n, text in enumerate(x.lines, x.start)]
        if x.goes_on:
            lines.append(f"The function goes on: read {x.path}:{x.end + 1}.")
        if x.others:
            lines.append(f"Functions with the same name are at {', '.join(x.others)}.")
        if x.callers:
            lines.append("Called by " + ", ".join(f"{f} ({at})" for f, at in x.callers))
        if x.constants:
            lines.append("Constants in it, as they are in the code:")
            lines += [f"{name} = {value} ({at})" for name, value, at in x.constants]
        lines += self._linked([(x.path, x.function, text) for text in x.lines])
        return Result("\n".join(lines), places=[_place(x.path, x.start, x.end, x.function)])

    def compare_code(self, text: str, version: str, letters: int) -> Result:
        """What has changed since another version of the project, first in a list, and then the
        lines, as long as there is room for them"""
        folder, own, other = self._two_versions(version)
        old, new = self.storage.code_path(other.id), self.storage.code_path(own.id)
        compared = {"id": other.id, "version": other.version, "of": own.id}
        found = code_changes.compare(old, new, text)
        what = f"from version {other.version} to {own.version}"
        if folder:
            what = f"in {folder} {what}"
        if not found.rows:
            about = f" with “{text.strip()[:100]}”" if text.strip() else ""
            return Result(f"Nothing{about} has changed {what}.", compared=compared)
        count = len(found.rows) + found.more
        lines = [f"{_count(count, 'change')} {what}. Comments and spaces do not count:"]
        room = letters - 500
        # Constants and functions can have an effect that is measured.
        rows = sorted(found.rows, key=lambda x: (x.what == "file", x.what == "function"))
        for x in rows:
            told = _change_told(_in_folder(x, folder))
            if room - len(told) < letters // 3 and x is not rows[0]:
                left = count - len(lines) + 1
                lines.append(f"… and {left} more. Ask for a part with names in `text`.")
                break
            room -= len(told) + 1
            lines.append(told)
        links = self._linked([
            (_in_folder(x, folder).path, x.name * (x.what == "function"), " ".join(x.names))
            for x in rows if x.path
        ])  # fmt: skip
        room -= sum(map(len, links))
        places, left_out = [], 0
        for x in rows:
            if x.what == "constant" or (x.what == "file" and x.kind != "changed"):
                continue
            told = self._difference(old, new, x, folder)
            if len(told) > room:
                left_out += 1
                continue
            room -= len(told) + 1
            lines.append(told)
            if x.path and x.what == "function":
                end = max(int(n) for n in re.findall(r"^[ +] (\d+):", told, re.MULTILINE))
                places.append(_place(_in_folder(x, folder).path, x.line, end, x.name))
        if left_out:
            lines.append(f"There was no room for the lines of {left_out} of them. "
                         "Ask for one with its name in `text`.")  # fmt: skip
        return Result("\n".join([*lines, *links]), places=places, compared=compared)

    def _two_versions(self, wanted: str) -> tuple[str, CodeVersion, CodeVersion]:
        """The folder and the version that was chosen, and the other one of the same project.
        `wanted`: its number, with the project before it if several were chosen, or nothing"""
        self._code()
        every = [(folder, own, code_changes.before(self.s, own)) for folder, own in self.versions]
        every = [x for x in every if x[2]]
        if not every:
            projects = " or ".join(own.project for _, own in self.versions)
            raise ServiceError(400, f"There is no other version of {projects}.")
        name = " ".join(wanted.split()).casefold()
        if not name and len(every) == 1:
            folder, own, others = every[0]
            return folder, own, others[0]
        found = [
            (folder, own, x) for folder, own, others in every for x in others
            if name in [f"{before}{x.version}".casefold()
                        for before in ("", f"{own.project} ", f"{folder} ", f"{folder}/")]
        ]  # fmt: skip
        if len(found) == 1:
            return found[0]
        there = ", ".join(f"{folder} {x.version}".strip() for folder, _, some in every
                          for x in some)  # fmt: skip
        if not name or found:
            raise ServiceError(400, f"Which one? Give one of these as `value`: {there}.")
        raise ServiceError(400, f"There is no version “{wanted[:50]}”, only {there}.")

    def _difference(self, old: Path, new: Path, x: code_changes.Change, folder: str) -> str:
        """The lines of a change, those of the old version with -, of the new one with +"""
        shown = _in_folder(x, folder)
        try:
            rows = code_changes.difference(
                old, new, x.old_path, x.old_line, x.path, x.line, x.what == "file"
            )
        except ServiceError as e:
            return f"{shown.path or shown.old_path}: {e.message}"
        lines = (f"{r.mark} {r.new if r.new is not None else r.old}: {r.text}" for r in rows)
        return "\n".join([f"{x.name}, {shown.path or shown.old_path}:", *lines])

    def line_that_was_read(self, text: str) -> tuple[str, int]:
        """The file and the line of a place. The AI can only speak of what it has seen."""
        at = re.search(r"([^\s,;()]+):(\d+)", text)
        if not at:
            raise ServiceError(400, f"“{text[:100]}” is no place such as Brake/Abs.c:120.")
        name, line = at[1].casefold(), int(at[2])
        for path, start, end in self.has_read:
            if start <= line <= end and f"/{path}".casefold().endswith(f"/{name}"):
                return path, line
        raise ServiceError(400, f"Read the code at {at[0]} first, then check its conditions.")

    def check_logic(self, checks: list[CodeCheck], match: str, at: int) -> Result:
        """Whether conditions of the code were true at a moment, from the recorded samples"""
        if not checks:
            raise ServiceError(400, "This action needs at least one entry in `checks`.")
        rows = []
        for c in checks[:MOST_CHECKS_OF_CODE]:
            path, line = self.line_that_was_read(c.place)
            rows.append(_row(path, line, source_code.line_of(self._code(), path, line), c, at))
        usable, near = self._calculate_checks(rows, checks, at)
        usable = [x for x in usable if x]
        lines = [f"At {seconds(at)}:"]
        lines += [_told_of(n, row) for n, row in enumerate(rows, 1)]
        if len(usable) > 1:
            word = " and " if match == "all" else " or "
            together = self.signal(word.join(f"({x})" for x in usable))
            row = {"state": "unknown", "ranges": [], "why": ""}
            if not self._read([together]):
                self._judge(row, together, at, near)
            less = " that can be calculated" if len(usable) < len(rows) else ""
            what = f"{'All' if match == 'all' else 'At least one'} of the conditions{less}"
            lines.append(f"{what}: {_state_told(row)}")
        used = list(dict.fromkeys(i for r in rows for i in r["signals"]))
        return Result(
            "\n".join(lines), used, [{"start_ns": at, "end_ns": at}],
            places=[{k: r[k] for k in ("path", "line", "end", "function")} for r in rows],
            logic=rows,
        )  # fmt: skip

    def check_rule(
        self,
        checks: list[CodeCheck],
        match: str,
        seen: str,
        start: int,
        end: int,
        delay: int,
        origin: str = "",
    ) -> Result:
        """Whether the whole recording does what conditions of the code say. `seen`: a formula for
        what must be true with them. `origin`: the code, a requirement, or the version before"""
        if not checks:
            raise ServiceError(400, "This action needs at least one entry in `checks`.")
        if not seen.strip():
            raise ServiceError(400, "`text` needs a formula for what was recorded, as S1 == 2.")
        rows, given = [], []
        for c in checks[:MOST_CHECKS_OF_CODE]:
            path, line = self.line_that_was_read(c.place)
            code = source_code.line_of(self._code(), path, line)
            rows.append(_place(path, line, line, "") | {
                "code": code, "formula": "", "why": c.missing.strip()[:200], "signals": []
            })  # fmt: skip
            given.append(self._condition(c.formula) if c.formula.strip() else None)
        shown = self._condition(seen)
        problems = self._read([x for x in (*given, shown) if x])
        if shown.id in problems:
            raise ServiceError(400, f"{shown.name} {problems[shown.id]}")
        there, cycle = self._on_bus([x for x in (*given, shown) if x], problems)
        each = []
        for row, x in zip(rows, given, strict=True):
            if x:
                row["formula"], row["signals"] = x.name, [y.id for y in self._real([x])]
            if x and x.id in problems:
                row["why"] = f"{x.name} {problems[x.id]}"
            known = x and x.id not in problems
            each.append(self._steps(x, there) if known else code_rule.NOT_KNOWN)
        delay = max(delay, min(max(2 * cycle, LEAST_DELAY), BEFORE))
        end = self._end(start, end)
        found = code_rule.compare(
            code_rule.joined(each, match == "all"), self._steps(shown, there), start, end, delay
        )
        rule = _rule_of(found, rows, match, shown.name, delay)
        rule["origin"] = next(
            (x for x in ("code", "requirement", "before") if x in origin.casefold()), ""
        )
        self._values_during(rule["differences"], self._real([x for x in (*given, shown) if x]),
                            there)  # fmt: skip
        used = list(dict.fromkeys(
            [y.id for y in self._real([shown])] + [i for r in rows for i in r["signals"]]
        ))  # fmt: skip
        return Result(
            _rule_told(rule), used,
            [{k: d[k] for k in ("start_ns", "end_ns")} for d in rule["differences"][:3]],
            places=[{k: r[k] for k in ("path", "line", "end", "function")} for r in rows],
            rule=rule,
        )  # fmt: skip

    def _on_bus(self, signals: list[Signal], problems: dict[str, str]) -> tuple[dict, int]:
        """When each of them is on the bus, and the longest cycle"""
        there, cycle = {}, 0
        for x in self._real(signals):
            if x.id not in problems:
                t = self._series(x).t
                there[x.id], cycle = code_rule.there(t), max(cycle, code_rule.cycle_of(t))
        return there, cycle

    def _steps(self, x: Signal, there: dict) -> code_rule.Steps:
        """When a condition was true"""
        own = [there[y.id] for y in self._real([x])]
        return code_rule.known_with(code_rule.steps_of(self._series(x)), own)

    def _end(self, start: int, end: int) -> int:
        end = min(end, self.m.duration_ns or END)
        if end <= start:
            raise ServiceError(400, "This time is not in the recording.")
        return end

    def check_requirement(
        self, name: str, when: str, must: str, start: int, end: int, delay: int, why: str = ""
    ) -> Result:
        """Whether the whole recording meets a requirement of the knowledge: each time when `when`
        is true, `must` has to be true too, after `delay` at the latest. Without `when`, it has to
        be true always, or untrue only for `delay` at a time. The text is always the one of the
        knowledge, so that people can compare it with the formulas. Without `must`, it cannot be
        checked, because of `why`."""
        wanted = knowledge.requirements(self.s, self.workspace_id, name, self.tags)
        if not wanted:
            raise ServiceError(400, f"The knowledge has no requirement “{name.strip()[:100]}”. "
                                    "Search for it first, and use its whole ID.")  # fmt: skip
        of = wanted[0]
        row: dict = {
            "id": of.id, "text": of.text, "entry": of.entry.id, "title": of.entry.title,
            "part": of.part, "standing": of.state, "valid": of.valid, "when": "",
            "must": "", "state": "unknown", "why": "", "signals": [],
            "delay_ns": delay, "applied": 0, "short": 0, "total": 0, "different_ns": 0,
            "unknown_ns": 0, "start_ns": start, "end_ns": self._end(start, end), "times": [],
        }  # fmt: skip
        if not must.strip():
            row["why"] = why.strip()[:300] or "The recording does not have the signals for it."
            return self._requirement(row, wanted)
        shown = self._condition(must)
        given = self._condition(when) if when.strip() else None
        both = [x for x in (given, shown) if x]
        row |= {"when": given.name if given else "", "must": shown.name,
                "signals": [y.id for y in self._real(both)]}  # fmt: skip
        problems = self._read(both)
        if bad := next((x for x in both if x.id in problems), None):
            row["why"] = f"{bad.name} {problems[bad.id]}."
            return self._requirement(row, wanted)
        there, cycle = self._on_bus(both, problems)
        slack = min(max(2 * cycle, LEAST_DELAY), BEFORE)
        if given:  # the bus also needs time
            delay = max(delay, slack)
        applies = self._steps(given, there) if given else None
        met = self._steps(shown, there)
        found = requirement.check(applies, met, start, row["end_ns"], delay, slack)
        long = found.ends - found.starts
        times = [{"start_ns": int(found.starts[i]), "end_ns": int(found.ends[i]), "values": []}
                 for i in np.sort(np.argsort(-long, kind="stable")[:MOST_EVENTS])]  # fmt: skip
        self._values_during(times, self._real(both), there)
        row |= {
            "state": _met(found), "delay_ns": delay, "applied": found.applied,
            "short": found.short, "total": len(long), "different_ns": int(long.sum()),
            "unknown_ns": found.unknown_ns, "times": times,
        }  # fmt: skip
        if row["state"] == "unknown":
            row["why"] = "Its signals are missing at the times when it applies."
        return self._requirement(row, wanted)

    def _requirement(self, row: dict, wanted: list[knowledge.Requirement]) -> Result:
        others = [f"“{x.entry.title}”" for x in wanted[1:4] if x.text != wanted[0].text]
        text = _requirement_told(row)
        if others:
            text += (f"\nAnother text for this ID is in {', '.join(others)}. This is the one of "
                     "the newest file.")  # fmt: skip
        source = {"name": row["id"], "id": row["entry"], "kind": "document", "title": row["title"],
                  "page": None, "part": row["part"]}  # fmt: skip
        times = [{k: x[k] for k in ("start_ns", "end_ns")} for x in row["times"][:3]]
        return Result(text, row["signals"], times, sources=[source], requirement=row)

    def _series(self, x: Signal) -> Series:
        path = self.folder / x.file
        if pq.read_metadata(path).num_rows > MOST_SAMPLES:
            raise ServiceError(400, f"{x.name} has too many samples for this action.")
        return read_series(path, x.column)

    def _values_during(self, times: list[dict], signals: list[Signal], usable: dict) -> None:
        """What the signals were in the middle of each of these times"""
        middle = np.array([(x["start_ns"] + x["end_ns"]) // 2 for x in times], np.int64)
        for x in signals:
            if x.id not in usable or not times:
                continue
            values = held(self._series(x), middle)
            for row, v in zip(times, values, strict=True):
                if math.isfinite(v):
                    value = _state(x, float(v)) + _unit(x)
                    row["values"].append({"signal": x.id, "name": x.name, "value": value})

    def _calculate_checks(
        self, rows: list[dict], checks: list[CodeCheck], at: int, cycle: int = 0
    ) -> tuple[list[str], int]:
        """Fills the rows of these checks. Returns the formulas that can be used, or nothing at
        their place, and how old a value can be."""
        known = [(row, self._condition(text), text, n) for n, (row, c) in enumerate(
            zip(rows, checks, strict=False)) if (text := c.formula.strip())]  # fmt: skip
        problems = self._read([x for _, x, _, _ in known]) if known else {}
        usable, near = [""] * len(rows), cycle
        for row, x, text, n in known:
            real = self._real([x])
            row["formula"], row["signals"] = x.name, [y.id for y in real]
            if x.id in problems:
                row["why"] = f"{x.name} {problems[x.id]}"
            else:
                own = max(self._values_at(row, real, at), cycle)
                near = max(near, own)
                self._judge(row, x, at, own)
                usable[n] = text
        return usable, near

    def where_set(self, text: str, value: str, letters: int) -> Result:
        """Every place that sets a name, with the conditions to get there"""
        found = source_code.setters(self._code(), text, value)
        if not found.rows:
            return Result(_not_set(found))
        fitting = [x for x in found.rows if x.fits]
        value = value.strip()
        lines = [f"{found.name} is set at {_count(len(found.rows) + found.more, 'place')}"
                 + (f", {len(fitting)} of them can give it {value}" if value else "")
                 + ". One is only reached when all its conditions are true:"]  # fmt: skip
        room = letters * 2 // 3 - len(lines[0])
        shown = []
        for x in fitting:
            told = _setter_told(x)
            room -= len(told)
            if room < 0:
                break
            shown.append(x)
            lines.append(told)
        if left := len(fitting) - len(shown):
            lines.append(
                f"… and {left} more places, from P{fitting[len(shown)].number} on. There is no "
                f"room for them. Ask for one file: “{found.name} in "
                f"{fitting[len(shown)].path}”."
            )
        if found.more:
            lines.append(f"{found.more} further places were not looked at.")
        if others := [x for x in found.rows if not x.fits]:
            some = ", ".join(f"P{x.number} {x.path}:{x.write.line} ({x.write.value})"
                             for x in others[:20])  # fmt: skip
            more = f" and {len(others) - 20} more" if len(others) > 20 else ""
            lines.append(f"These give it another value: {some}{more}")
        for x in found.first[:5]:
            lines.append(f"From the start: {x.path}:{x.write.line} {x.write.value}")
        for path, c in found.calls:
            when = "; ".join(g.told() for g in c.guards[-MOST_GUARDS:]) or "without a condition"
            lines.append(f"{c.name} is called at {path}:{c.line} in {c.function}: {when}")
        if found.constants:
            some = ", ".join(f"{n} = {v} ({at})" for n, v, at in found.constants)
            lines.append(f"Constants, as they are in the code: {some}")
        lines += self._linked(
            [(x.path, x.write.function, f"{found.name} {g.text}") for x in shown
             for g in x.write.guards]
            + [(path, c.function, g.text) for path, c in found.calls for g in c.guards]
        )  # fmt: skip
        lines.append("Not in this list: what is written through a pointer or as a part of a copy.")
        return Result("\n".join(lines), places=[
            _place(x.path, x.write.line, x.write.line, x.write.function) for x in shown
        ])  # fmt: skip

    def who_set(
        self, text: str, value: str, checks: list[CodeCheck], at: int, signals: list[str]
    ) -> Result:
        """Which of all places can have set a name at a moment. Those that the AI has not checked
        are in the result too, so that none of them is forgotten."""
        if " ".join(text.split()) not in self.listed:
            raise ServiceError(400, f"Use where_set with `text` “{text[:100]}” first.")
        found = source_code.setters(self._code(), text, value, calls=False)
        if not found.rows:
            raise ServiceError(400, _not_set(found))
        rows, of = [], []
        for c in checks[:MOST_CHECKS_OF_PLACES]:
            x = _setter_of(found, c.place)
            rows.append(_row(x.path, x.write.line, x.code, c, at) | {"function": x.write.function})
            of.append(x.number)
        # The bus tells of a change later than it was decided, up to one cycle.
        shown = self._real(self.signals(signals)) if signals else []
        problems = self._read(shown) if shown else {}
        cycle = max((self._cycle_of(x) for x in shown if x.id not in problems), default=0)
        usable, near = self._calculate_checks(rows, checks, at, min(cycle, MOST_NEAR))
        places = [
            self._verdict(x, [(rows[n], usable[n]) for n in range(len(rows)) if of[n] == x.number],
                          at, near) for x in found.rows
        ]  # fmt: skip
        value = value.strip()[:100]
        lines = [f"{found.name} is set at {_count(len(places) + found.more, 'place')}. "
                 f"At {seconds(at)}{f', for {value}' if value else ''}:"]  # fmt: skip
        for x, p in zip(found.rows, places, strict=True):
            if p["state"] != "other":
                lines += _verdict_told(x, p)
        if others := [f"P{x.number}" for x in found.rows if not x.fits]:
            lines.append(f"Another value: {', '.join(others)}")
        if found.more:
            lines.append(f"{found.more} further places were not looked at.")
        lines.append(_left_told(places))
        used = list(dict.fromkeys(i for r in rows for i in r["signals"]))
        # Those that are left first, and those with another value last
        order = sorted(range(len(places)), key=lambda n: _ORDER.index(places[n]["state"]))
        return Result(
            "\n".join(lines), used, [{"start_ns": at, "end_ns": at}],
            places=[{k: p[k] for k in ("path", "line", "end", "function")} for p in places],
            setters={"name": found.name, "value": value, "at_ns": at,
                     "more": found.more, "places": [places[n] for n in order]},
        )  # fmt: skip

    def _verdict(
        self, x: source_code.Setter, checks: list[tuple[dict, str]], at: int, near: int
    ) -> dict:
        """`near`: a condition that was true shortly before or after this moment counts too."""
        place = _place(x.path, x.write.line, x.write.line, x.write.function) | {
            "code": x.code, "sets": x.write.value[:100], "why": "",
            "checks": [r for r, _ in checks],
        }  # fmt: skip
        states = [r["state"] for r, _ in checks]
        usable = [text for _, text in checks if text]
        if not x.fits:
            return place | {"state": "other"}
        if "false" in states:
            return place | {"state": "out"}
        if len(usable) > 1:
            together = self.signal(" and ".join(f"({text})" for text in usable))
            row = {"state": "unknown", "ranges": [], "why": ""}
            if not self._read([together]):
                self._judge(row, together, at, near)
            if row["state"] == "false":
                return place | {"state": "out", "why": "Its conditions were not true together."}
        if "unknown" in states:
            return place | {"state": "unknown"}
        if x.write.how in ("macro", "branch") and not checks:
            where = "a macro" if x.write.how == "macro" else "another branch of an #if"
            return place | {"state": "unchecked", "why": f"It is in {where}."}
        if x.write.guards and not checks:
            return place | {"state": "unchecked"}
        if len(checks) < (all_of_them := len(x.write.guards)):
            why = f"Only {len(checks)} of its {all_of_them} conditions in the code were checked."
            return place | {"state": "can", "why": why}
        return place | {"state": "can"}

    def _condition(self, text: str) -> Signal:
        """Stricter than elsewhere: "S1 !=" must not become the signal S1, which would be true."""
        try:
            Formula(text)
        except FormulaError as e:
            raise ServiceError(
                400, f"“{text[:200]}”: {e} Use the short names of signals, such as S1 == 2."
            ) from e
        return self.signal(text)

    def _values_at(self, row: dict, signals: list[Signal], at: int) -> int:
        """What people and the AI want to see next to "false". Returns the longest cycle."""
        longest = 0
        for x in signals:
            path = self.folder / x.file
            if pq.read_metadata(path).num_rows > MOST_SAMPLES:
                continue
            s = read_series(path, x.column)
            longest = max(longest, code_rule.cycle_of(s.t))
            if i := int(np.searchsorted(s.t, at, side="right")):
                value = _state(x, float(s.v[i - 1])) + _unit(x)
                row["values"].append({"signal": x.id, "name": x.name, "value": value})
        return min(longest, MOST_NEAR)

    def _cycle_of(self, x: Signal) -> int:
        path = self.folder / x.file
        if pq.read_metadata(path).num_rows > MOST_SAMPLES:
            return 0
        return code_rule.cycle_of(read_series(path, x.column).t)

    def _judge(self, row: dict, x: Signal, at: int, cycle: int) -> None:
        """`cycle`: how old a value on the bus can be"""
        path = self.folder / x.file
        if pq.read_metadata(path).num_rows > MOST_SAMPLES:
            row["why"] = "it has too many samples"
            return
        s = read_series(path, x.column)
        i = int(np.searchsorted(s.t, at, side="right")) - 1
        if (
            i < 0
            or at > s.t[-1] + max(BEFORE, code_rule.cycle_of(s.t))
            or not math.isfinite(s.v[i])
        ):
            row["why"] = "there is no valid value at this time"
            return
        true = np.nan_to_num(s.v) != 0
        # The control unit has calculated with values that are a bit older than those on the bus,
        # so a change right here can be before or after its decision.
        near = slice(
            max(min(i - 1, int(np.searchsorted(s.t, at - cycle))), 0),
            max(i + 2, int(np.searchsorted(s.t, at + cycle, side="right"))),
        )
        row["state"] = "unclear" if true[near].any() and not true[near].all() else (
            "true" if true[i] else "false"
        )  # fmt: skip
        edges = np.flatnonzero(np.diff(np.concatenate([[False], true, [False]]).astype(np.int8)))
        starts, ends = s.t[edges[::2]], s.t[np.minimum(edges[1::2], len(s.t) - 1)]
        # Those around this moment say more than the first ones.
        order = np.sort(np.argsort(np.maximum(starts - at, at - ends), kind="stable")[:MOST_TRUE])
        row["ranges"] = [{"start_ns": int(starts[k]), "end_ns": int(ends[k])} for k in order]

    # ------------------------------------------------------------ what the assistant proposes

    def only_open(self, signals: Iterable[Signal]) -> None:
        """The search of events and the calculated signals of the window only have these."""
        if any(self.mark(x) for x in signals):
            raise ServiceError(400, "This is only possible with signals of the open recording.")

    def formula(self, text: str) -> dict[str, str]:
        """The signals in a formula, by the names in it"""
        signals = {name: self.signal(name) for name in Formula(text).names}  # only real signals
        self.only_open(signals.values())
        found = {name: x.id for name, x in signals.items()}
        if not found:
            raise FormulaError("The formula needs at least one signal.")
        return found


FUNCTION_NAMES = ", ".join(sorted(FUNCTIONS))


def _place(path: str, line: int, end: int, function: str) -> dict:
    return {"path": path, "line": line, "end": end, "function": function}


def _state_told(row: dict) -> str:
    if row["state"] == "unknown":
        return f"unknown, {row['why'] or 'the recording does not have it'}"
    state = "changes right here, so it is unclear" if row["state"] == "unclear" else row["state"]
    times = ", ".join(_span(x["start_ns"], x["end_ns"]) for x in row["ranges"])
    return f"{state}. {f'It is true: {times}' if times else 'It is never true in the recording'}"


def _row(path: str, line: int, code: str, c: CodeCheck, at: int) -> dict:
    """A condition of the code, before it is calculated"""
    return _place(path, line, line, "") | {
        "code": code, "formula": "", "state": "unknown", "why": c.missing.strip()[:200],
        "signals": [], "at_ns": at, "ranges": [], "values": [],
    }  # fmt: skip


def _rule_of(x: code_rule.Compared, rows: list[dict], match: str, seen: str, delay: int) -> dict:
    # The long ones say more than the first ones.
    longest = np.argsort(x.starts - x.ends, kind="stable")[:MOST_EVENTS]
    if not x.same_ns + x.different_ns:
        state = "unknown"
    elif len(x.starts):
        state = "differs"
    else:
        state = "fits" if x.expected or x.seen else "untested"
    return {
        "state": state, "seen": seen, "match": match, "checks": rows, "delay_ns": delay,
        "same_ns": x.same_ns, "different_ns": x.different_ns, "unknown_ns": x.unknown_ns,
        "expected": x.expected, "recorded": x.seen, "short": x.short, "total": len(x.starts),
        "differences": [
            {"start_ns": int(x.starts[i]), "end_ns": int(x.ends[i]),
             "kind": "more" if x.more[i] else "less", "values": []}
            for i in np.sort(longest)
        ],
    }  # fmt: skip


_RULES = {
    "fits": "The recording always follows the rule.",
    "untested": "Neither of them was ever true, so this recording says nothing about the rule.",
    "unknown": "Nothing could be compared, because conditions that decide are not recorded.",
}
_KINDS = {"less": "the rule says yes, but it was not recorded",
          "more": "it was recorded, but the rule says no"}  # fmt: skip


_ORIGINS = {"": "", "code": ", as in the code", "requirement": ", as in the requirement",
            "before": ", as it was in the version before"}  # fmt: skip


def _in_folder(x: code_changes.Change, folder: str) -> code_changes.Change:
    """With the paths that it has next to other versions"""
    if not folder:
        return x
    return replace(x, path=x.path and f"{folder}/{x.path}",
                   old_path=x.old_path and f"{folder}/{x.old_path}")  # fmt: skip


def _change_told(x: code_changes.Change) -> str:
    at = f"{x.path}:{x.line}" if x.path else f"it was at {x.old_path}:{x.old_line}"
    if x.what == "constant":
        values = {"changed": f"{x.old_value} → {x.value}", "added": x.value, "removed": x.old_value}
        return f"constant {x.name} {x.kind}: {values[x.kind]} ({at})"
    what = "outside of functions" if (x.what, x.kind) == ("file", "changed") else x.what
    return f"{what} {x.name} {x.kind} ({at}), +{x.added} -{x.removed} lines"


def _rule_told(x: dict) -> str:
    word = " and " if x["match"] == "all" else " or "
    code = word.join(r["formula"] or f"[{r['why'] or 'not recorded'}]" for r in x["checks"])
    lines = [f"The rule{_ORIGINS[x['origin']]}: {code}", f"Recorded: {x['seen']}"]
    if x["state"] == "differs":
        lines.append(f"They differ {_count(x['total'], 'time')}, {seconds(x['different_ns'])} in "
                     f"total, and are the same for {seconds(x['same_ns'])}.")  # fmt: skip
        if x["total"] > len(x["differences"]):
            lines.append(f"The {len(x['differences'])} longest ones:")
        for n, d in enumerate(x["differences"], 1):
            values = ", ".join(f"{v['name']} is {v['value']}" for v in d["values"])
            lines.append(f"{n}. {_span(d['start_ns'], d['end_ns'])}: {_KINDS[d['kind']]}"
                         + (f" ({values})" if values else ""))  # fmt: skip
        if x["different_ns"] > x["same_ns"]:
            lines.append("They differ most of the time, so a formula is probably wrong, or the "
                         "state is also set somewhere else.")  # fmt: skip
    else:
        lines.append(_RULES[x["state"]])
    lines.append(f"The rule says yes {_count(x['expected'], 'time')}, and it was recorded "
                 f"{_count(x['recorded'], 'time')}.")  # fmt: skip
    if x["unknown_ns"] > x["delay_ns"]:  # at the start and the end, there is always a bit
        lines.append(f"Not known for {seconds(x['unknown_ns'])}, because something is missing.")
    if x["short"]:
        lines.append(f"{_count(x['short'], 'difference')} of up to {seconds(x['delay_ns'])} "
                     "left out, because the bus tells of a decision later.")  # fmt: skip
    return "\n".join(lines)


_STANDING = {
    "rejected": ", REJECTED: it does not count any more",
    "draft": ", only a draft that nobody has approved",
}


def _passage(number: int, hit: knowledge.Hit) -> tuple[str, dict]:
    """For the AI, and as a source of the step"""
    x, p = hit.entry, hit.part
    place = knowledge.made_for(x)
    place += f", page {p.page}" if p.page else ""
    required = bool(x.details.get(knowledge.REQUIREMENTS)) and bool(p.heading)
    ticket = bool(x.details.get(knowledge.TICKETS))
    chapter = "requirement" if required else "ticket" if ticket else "chapter"
    place += f", {chapter} “{p.heading}”" if p.heading else ""
    place += _standing(p.state, requirement_status.said_valid(x, p))
    place += knowledge.trust(x)
    source = {
        "name": f"K{number}", "id": x.id, "kind": x.kind, "title": x.title,
        "page": p.page, "part": p.number,
    } | ({"requirement": p.heading} if required else {})  # fmt: skip
    return f"K{number} {x.kind} “{x.title}”{place}:\n{p.text}", source


def _standing(state: str | None, valid: bool) -> str:
    said = ", valid: the team has said so for its status" if valid else ""
    return _STANDING.get(state or "", said)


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
        f"There at {x['met']} of {_count(x['effects'], 'effect')}, during {x['during']:.0%} of "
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
        some = ", ".join(_span(y["start_ns"], y["end_ns"]) for y in x["missed"])
        lines.append(f"Effects without it: {some}.")
    if x["effects"] < FEW_EVENTS:
        lines.append(f"With only {_count(x['effects'], 'effect')}, this can also be chance.")
    return "\n".join(lines)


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
    lines = [f"Requirement {x['id']} from “{x['title']}”{_standing(x['standing'], x['valid'])}:"]
    lines += [x["text"], ""]
    if x["must"]:
        lines.append(f"When: {x['when'] or 'always'}. Then must be true: {x['must']}")
    lines.append(f"Result: {_MET[x['state']]}{' ' * bool(x['why'])}{x['why']}")
    if x["state"] == "unknown":
        return "\n".join(lines)
    if x["when"] and x["applied"]:
        lines.append(f"It applied {_count(x['applied'], 'time')}.")
    if x["short"]:
        lines.append(f"{_count(x['short'], 'other time')}, the situation ended before it had to be "
                     "true.")  # fmt: skip
    if x["total"]:
        lines.append(f"It was wrong {_count(x['total'], 'time')}, {seconds(x['different_ns'])} in "
                     "total.")  # fmt: skip
        if x["total"] > len(x["times"]):
            lines.append(f"The {len(x['times'])} longest ones:")
        for n, d in enumerate(x["times"], 1):
            values = ", ".join(f"{v['name']} is {v['value']}" for v in d["values"])
            lines.append(f"{n}. {_span(d['start_ns'], d['end_ns'])}"
                         + (f" ({values})" if values else ""))  # fmt: skip
    if x["when"]:
        lines.append(f"Up to {seconds(x['delay_ns'])} were allowed until it is true.")
    elif x["delay_ns"]:
        lines.append(f"It was allowed to be untrue for up to {seconds(x['delay_ns'])} at a time.")
    if x["unknown_ns"] > max(x["delay_ns"], LEAST_DELAY):
        lines.append(f"Not known for {seconds(x['unknown_ns'])}, because something is missing.")
    return "\n".join(lines)


def _count(n: int, what: str) -> str:
    return f"{n} {what}{'s' * (n != 1)}"


def _not_set(found: source_code.Setters) -> str:
    text = f"Nothing in the source code sets “{found.name}” directly. "
    if found.first:
        text += f"It only has a value from the start: {found.first[0].write.value}. "
    if found.similar:
        text += f"Names with the same words: {', '.join(found.similar)}. "
    return text + "Look for its other names with find_in_code. It can also be set by a pointer."


_HOW_KNOWN = {"people": "people have confirmed it", "code": "the code says it",
              "name": "it has the same name"}  # fmt: skip
_HOW = {"sent": "sends it on, with", "passed": "can be set by", "set": "="}


def _setter_told(x: source_code.Setter) -> str:
    w = x.write
    if w.how == "macro":
        what = "in a macro: see who uses it"
    elif w.how == "branch":
        what = f"= {w.value}, in another branch of an #if, so its conditions are not known"
    else:
        what = f"{_HOW[w.how]} {w.value}"
    function = f" in {w.function}" if w.function else ""
    lines = [f"P{x.number} {x.path}:{w.line}{function}: {what}"]
    if (left := len(w.guards) - MOST_GUARDS) > 0:
        lines.append(f"  … {_count(left, 'condition')} before these, see the code")
    lines += [f"  {g.line}: {g.told()}" for g in w.guards[-MOST_GUARDS:]]
    if not w.guards and w.how not in ("macro", "branch"):
        lines.append("  always, when the function runs")
    return "\n".join(lines)


def _setter_of(found: source_code.Setters, text: str) -> source_code.Setter:
    if (m := re.search(r"\bP(\d+)\b", text)) and 0 < int(m[1]) <= len(found.rows):
        return found.rows[int(m[1]) - 1]
    raise ServiceError(
        400, f"“{text[:100]}” is none of the places that where_set has listed, such as P1."
    )


_ORDER = ("can", "unknown", "unchecked", "out", "other")
_VERDICTS = {"can": "can have set it", "unknown": "not known", "unchecked": "NOT CHECKED",
             "out": "ruled out"}  # fmt: skip


def _verdict_told(x: source_code.Setter, p: dict) -> list[str]:
    lines = [f"P{x.number} {x.path}:{x.write.line} `{x.code}`: {_VERDICTS[p['state']]}"
             + (f". {p['why']}" if p["why"] else "")]  # fmt: skip
    for r in p["checks"]:
        values = ", ".join(f"{v['name']} is {v['value']}" for v in r["values"])
        if r["formula"]:
            lines.append(f"  {r['formula']}{f' ({values})' if values else ''}: {_state_told(r)}")
        else:
            lines.append(f"  {r['why'] or 'A condition'}: unknown, not in the recording")
    if p["state"] == "unchecked":
        lines += [f"  {g.line}: {g.told()}" for g in x.write.guards[-MOST_GUARDS:]]
    return lines


def _left_told(places: list[dict]) -> str:
    count = Counter(p["state"] for p in places)
    if count["unchecked"]:
        return (f"{_count(count['unchecked'], 'place')} not checked, so this is not complete. Use "
                "who_set again with the conditions of all places.")  # fmt: skip
    if not count["can"] and not count["unknown"]:
        return ("All places are ruled out, so something does not fit: a formula, the moment, the "
                "version of the software, or it is set through a pointer.")  # fmt: skip
    if count["can"] + count["unknown"] == 1:
        left = next(f"P{n}" for n, p in enumerate(places, 1) if p["state"] in ("can", "unknown"))
        if count["can"]:
            return f"Only {left} is left."
        return (f"Only {left} is left, because the others are ruled out. But not all of its own "
                "conditions are known, so say what has to be recorded to be sure.")  # fmt: skip
    return ("More than one place is left. If they run one after the other, the last one counts. "
            "One whose conditions have become true right here fits better than one where they were "
            "true long before.")  # fmt: skip


def _told_of(number: int, row: dict) -> str:
    values = ", ".join(f"{x['name']} is {x['value']}" for x in row["values"])
    formula = f" as {row['formula']}" if row["formula"] else ""
    formula += f" ({values})" if values else ""
    return f"{number}. {row['path']}:{row['line']} `{row['code']}`{formula}: {_state_told(row)}"


def _operator(text: str) -> event_search.events.Operator:
    text = text.strip().lower()
    text = OPERATORS.get(text, text)
    if text not in ("<", "<=", "=", "!=", ">=", ">", "invalid"):
        raise ServiceError(
            400, f"There is no operator “{text}”. Use <, <=, =, !=, >=, > or invalid."
        )
    return text


def _value(x: Signal, c: Condition) -> float:
    if _operator(c.operator) == "invalid":
        return 0.0
    value = _number_of(x, c.value)
    if value is None:
        raise ServiceError(400, f"{x.name} has no state “{c.value}”. Use a number.")
    return value


def _number_of(x: Signal, text: str) -> float | None:
    """Of a number, or of the text of a state"""
    table = x.value_table or {}
    same = next((k for k, v in table.items() if v.casefold() == text.strip().casefold()), None)
    if same is None and (state := same_state(text, table)) is not None:
        same = next(k for k, v in table.items() if v == state)
    try:
        value = float(text.replace(",", ".") if same is None else same)
    except ValueError:
        return None
    return value if math.isfinite(value) else None


# What is calculated with, and what a signal without a unit is taken for
_MOVES = {
    **dict.fromkeys(("speed", *wheels.WHEELS), ("m/s", "km/h")), "yaw_rate": ("rad/s", "deg/s"),
    **dict.fromkeys(("acceleration_x", "acceleration_y"), ("m/s2", "m/s2")),
    "steering": ("rad", "deg"),
}  # fmt: skip
RADIUS = 0.32  # m, of a wheel that is sent in turns
PRESSED = 2  # bar
_ONLY_MOVES = (
    "Only the speeds of the wheels and the car, the accelerations, the yaw rate and the steering "
    "can be checked with each other. For others, compare two that must fit, with a formula in "
    "find_events."
)


def _to_si(role: str, unit: str) -> tuple[float, float] | None:
    wanted, usual = _MOVES[role]
    if role in wheels.WHEELS:
        for turns, factor in (("rpm", 2 * math.pi / 60 * RADIUS), ("rad/s", RADIUS)):
            if found := units.convert(unit.strip(), turns):
                return found[0] * factor, found[1] * factor
    return units.convert(unit.strip() or usual, wanted)


def wrong_sensor(told: str) -> bool:
    """Whether a check of the sensors has found one that cannot be right"""
    return "IMPOSSIBLE for" in told or "DOES NOT FIT" in told


def _sensor_told(
    x: sensor_check.Checked, names: Mapping[str, str], value: Callable[[str, float], str]
) -> str:
    of_wheels = "the other wheels" if x.role in wheels.WHEELS else "the wheels"
    by = of_wheels if {*x.by} <= {*wheels.WHEELS} else " and ".join(names[y] for y in x.by)
    if x.state == "unknown":
        return "not known, the car has not moved enough here, or not all of them have values"
    if x.state == "fits":
        return f"fits to {by}"
    if x.state == "turned":
        return (f"fits to {by}, but with the other sign. It is defined like this, or the sign in "
                "the DBC file is wrong")  # fmt: skip
    if x.state == "size":
        return (f"moves like {by}, but is {x.scale:.2f} times as large as it must be, the whole "
                "time. A factor or a unit can be wrong, of one of them")  # fmt: skip
    worst = max(x.parts, key=lambda p: abs(p.own - p.others))
    # Those for how the car turns were compared as an acceleration to the side.
    turns = x.role in ("yaw_rate", "steering", "acceleration_y")
    own, others = (f"{y:.3g} m/s2 to the side" if turns else value(x.role, y)
                   for y in (worst.own, worst.others))  # fmt: skip
    some = ", ".join(_span(p.start_ns, p.end_ns) for p in x.parts[:MOST_TIMES])
    more = f" and {len(x.parts) - MOST_TIMES} more" if len(x.parts) > MOST_TIMES else ""
    when = f"{_count(len(x.parts), 'time')}, {x.share:.0%} of the drive: {some}{more}."
    apart = f"Where they are most apart, it says {own} and they say {others}."
    if x.state == "impossible":
        before, after, took = x.of_jump
        why = (
            "The brake was not used, and nothing else can stop a wheel so fast."
            if x.braked is False and x.jump <= sensor_check.IMPOSSIBLE
            else "Not even a brake on ice can do this, which is up to about 50 g."
        )
        return (
            f"IMPOSSIBLE for a real wheel. At {seconds(x.jump_ns)} it goes from "
            f"{value(x.role, before)} to {value(x.role, after)} within {took * 1000:.3g} ms, which "
            f"is {x.jump / sensor_check.G:.0f} g. {why} So the sensor, its wiring or its message "
            f"is wrong there, and not the wheel. Different from {by}: {when} {apart}"
        )
    if x.role in wheels.WHEELS:
        return (
            f"DIFFERENT from {by}: {when} {apart} Its fastest change is "
            f"{x.jump / sensor_check.G:.0f} g, which a wheel can do. So it can be real, such as a "
            "wheel that locks or spins: look at the brake, ABS and ESC then."
        )
    if x.state == "one_of":
        return (f"DOES NOT FIT to {by}: {when} {apart} One of both is wrong, and nothing else here "
                "says which one.")  # fmt: skip
    return f"DOES NOT FIT to {by}, which agree with each other: {when} {apart}"


def _unit(x: Signal) -> str:
    return f" [{x.unit}]" if x.unit.strip() else ""


def _state(x: Signal, value: float) -> str:
    """The number, with its text if it has one"""
    if not math.isfinite(value):
        return "none"
    text = (x.value_table or {}).get(str(int(value)) if value.is_integer() else repr(value))
    return f"{_number(value)} ({text})" if text else _number(value)


_FAULTS = 0x2F  # the bits of a status that say something about a fault
MOST_READINGS = 5  # with another status that are told


def _dtc_status(status: int) -> str:
    """In words, because the bits decide whether a fault is there now or was there once"""
    if status & 0x01:
        said = ["the test fails now"]
    elif status & 0x08:
        said = ["only stored, the test does not fail now"]
    elif status & 0x04:
        said = ["pending, not confirmed"]
    else:
        said = ["no fault now"]
    if status & 0x01 and not status & 0x08:
        said.append("not confirmed yet")
    if status & 0x40:
        said.append("not tested yet since the start")
    if status & 0x80:
        said.append("warning lamp on")
    return f"0x{status:02X} ({', '.join(said)})"


def _later_status(history: list[dict]) -> str:
    """When a later reading had another status"""
    told, last = [], None
    for x in history:
        if x["status"] is None or x["kind"] != "read" or x["status"] == last:
            continue
        if last is not None:
            told.append(f"{_dtc_status(x['status'])} at {seconds(x['at_ns'])}")
        last = x["status"]
    more = f" and {len(told) - MOST_READINGS} more" if len(told) > MOST_READINGS else ""
    return ", ".join(told[:MOST_READINGS]) + more


def _rule_of_values(x: Signal, rule: contrast.Rule) -> str:
    if rule.invalid:
        return "invalid"
    if rule.value is not None:
        return _state(x, rule.value)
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
        low, high = (f"{_number(a)} to {_number(b)}" if a != b else _number(a)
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


def _times(path: Path) -> np.ndarray:
    return pq.read_table(path, columns=["t_ns"])["t_ns"].to_numpy()


def _last_time(path: Path) -> int:
    t = _times(path)
    return int(t[-1]) if len(t) else 0


def _values_of(path: Path, x: Signal) -> dict:
    """How a signal is in a whole recording"""
    if x.value_table:
        return {
            "states": {_state(x, v): share for v, share in series.shares(path, x.column, 0, END, 8)}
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
    text = f"here {_number(here['min'])} to {_number(here['max'])}, mean {_number(here['mean'])}"
    others = [y for y in others if "mean" in y]
    if not others:
        return f"{text}. No other recording has it."
    told, unusual = [], []
    for name, called in (("min", "minimum"), ("max", "maximum"), ("mean", "mean")):
        each = [y[name] for y in others]
        told.append(f"{called} {_number(min(each))} to {_number(max(each))}")
        if not min(each) <= here[name] <= max(each):
            unusual.append(f"the {called} is {'lower' if here[name] < min(each) else 'higher'}")
    text += f". In {_count(len(others), 'other')}{of}: {', '.join(told)}."
    return text + f" Here {' and '.join(unusual)} than in all of them." * bool(unusual)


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


_BUS_PARTS = ("channels", "messages", "pdus")


def _as_states_of(v: np.ndarray, table: dict | None, wanted: dict | None) -> np.ndarray:
    """The numbers that the same states have in another table. The files can count differently."""
    if not table or not wanted:
        return v
    found, numbers = v.copy(), {text: float(k) for k, text in reversed(wanted.items())}
    for k, text in table.items():
        if (same := same_state(text, wanted)) is not None:
            found[v == float(k)] = numbers[same]
    return found


def _with_offset(path: Path, columns: list[str], offset: int, to: Path) -> Path:
    """A copy with other times, without what is before 0 then. In parts, because it can be large."""
    source = pq.ParquetFile(path)
    wanted = ["t_ns", *dict.fromkeys(columns)]
    schema = pa.schema([source.schema_arrow.field(x) for x in wanted])
    with pq.ParquetWriter(to, schema) as writer:
        for batch in source.iter_batches(1_000_000, columns=wanted):
            t = batch.column("t_ns").to_numpy() + offset
            first = int(np.searchsorted(t, 0))
            values = [batch.column(x)[first:] for x in wanted[1:]]
            t = pa.array(t[first:], schema.field("t_ns").type)
            writer.write_batch(pa.record_batch([t, *values], schema=schema))
    return to


def _allowed(bus: dict, may_see: Callable[[str, str], bool]) -> dict:
    """Only the channels and messages that the AI may see, so that it is not told of others"""

    def seen(x: dict, name: str) -> bool:
        return may_see(name, buses.channel_name(x["channel"]))

    return bus | {
        "channels": [x for x in bus["channels"] if seen(x, "")],
        "messages": [x for x in bus["messages"] if seen(x, x["name"] or f"0x{x['can_id']:X}")],
        "pdus": [x for x in bus["pdus"] if seen(x, x["name"])],
    }


def _bus_lines(bus: dict) -> list[tuple[int, int, str]]:
    """One line for each kind of finding of a message, with the first and the last time of it."""
    rows: list[tuple[int, int, str]] = []

    def add(about: str, what: str, places: list[dict], count: int | None = None) -> None:
        if places:
            start, end = places[0]["start_ns"], max(x["end_ns"] for x in places)
            n = len(places) if count is None else count
            rows.append((start, end, f"{about}: {what}, {n} times, {_span(start, end)}"))

    for c in bus["channels"]:
        name = buses.channel_name(c["channel"])
        add(name, "no frames from any message", c["silences"])
        for x in c["errors"]["list"]:
            types = ", ".join(t["type"] for t in x["types"])
            ids = ", ".join(i["name"] or f"0x{i['can_id']:X}" for i in x["ids"][:5])
            add(name, f"error frames ({types}{', of ' if ids else ''}{ids})", [x], x["count"])
        states = [x for x in c["states"]["list"] if x["state"] != "unknown"]
        for state in dict.fromkeys(x["state"] for x in states):
            add(name, f"controller {state}", [x for x in states if x["state"] == state])
    contents = [(m["name"] or f"0x{m['can_id']:X}", m) for m in bus["messages"]]
    for name, m in [*contents, *((m["name"], m) for m in bus["pdus"])]:
        about = f"{name} on {buses.channel_name(m['channel'])}"
        gaps = [x for x in m.get("gaps", ()) if x["missing"] >= 2]
        add(about, f"gaps, up to {max((x['missing'] for x in gaps), default=0)} frames missing",
            gaps)  # fmt: skip
        if m.get("starts_late"):
            rows.append((0, m["first_ns"], f"{about}: first frame only {_span(m['first_ns'], 0)}"))
        if m.get("stops_early"):
            rows.append((m["last_ns"], bus["duration_ns"],
                         f"{about}: no more frames {_span(m['last_ns'], 0)}"))  # fmt: skip
        for x in m["counters"]:
            for key, what in (("stuck", "does not change"), ("jumps", "jumps"),
                              ("lost", "says that frames are lost")):  # fmt: skip
                add(about, f"live counter {x['signal']} {what}", x[key]["list"], x[key]["frames"])
        for x in m["checksums"]:
            wrong = x["wrong"]
            add(about, f"checksum {x['signal']} is wrong", wrong["list"], wrong["frames"])
        for x in m["invalid"]:
            add(about, f"{x['signal']} is invalid", x["list"], x["frames"])
    return rows


def told_of(content: dict, where: str, may_see: Callable[[str, str], bool]) -> bool:
    """Whether the AI may know the signals of this search"""
    return all(
        # Of a pattern, nobody knows in which messages the signals are
        not where if c["pattern"] else may_see(c["signal"]["group"], c["signal"]["source"])
        for c in content["conditions"]
    )


def _fitting_checks(
    checks: list[Check], text: str, where: str, may_see: Callable[[str, str], bool]
) -> list[Check]:
    wanted = set(words_of(text))
    return [
        x
        for x in checks
        if told_of(x.content, where, may_see)
        and wanted & set(words_of(f"{x.name} {auto_checks.described(x.content)}"))
    ][:MOST_CHECKS]
