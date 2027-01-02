"""The recording of a question, for one step: which signals the AI knows and may see, and their
samples. Everything that several tools need is here.

Instead of a signal, a step can have a formula with signals, such as S2 - S1. It is calculated for
this step only, and is no signal of the recording.
"""

import math
import re
import tempfile
from collections.abc import Collection, Iterable, Sequence
from functools import cached_property
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from sqlalchemy import ColumnElement, case, func, select
from sqlalchemy.orm import Session, joinedload
from sqlalchemy.orm.attributes import set_committed_value

from app.agent.forms import Condition
from app.agent.results import Beside, Waiting
from app.agent.words import seconds, state_of, unit_of
from app.domain.models import (
    ChannelGroup,
    CodeVersion,
    GroupState,
    Measurement,
    Signal,
    Status,
    User,
)
from app.knowledge import skill_texts
from app.knowledge.contract import Scope
from app.knowledge.library import Library
from app.processing.compute import read_series
from app.processing.formula import FUNCTIONS, Formula, FormulaError, Series
from app.processing.names import same_state
from app.query import contrast
from app.query import course as courses
from app.services import ai_signals, code_links, conversion, event_search, folders
from app.services.errors import ServiceError
from app.storage import series_file
from app.storage.local import LocalStorage

MOST_SIGNALS = 10  # in one step
MOST_CONDITIONS = 5
SHORT = 30_000_000_000  # ns. Of a longer time, how a value goes says little about a moment
MOST_RECORDINGS = 10
MOST_SAMPLES = 10_000_000  # that one step holds in the memory
OPERATORS = {"==": "=", "≤": "<=", "≥": ">=", "≠": "!=", "<>": "!=", "=<": "<=", "=>": ">="}


class Context:
    """`known`: the signals by their short names, which can become more. `memo`: what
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
        offered: Sequence[skill_texts.Skill] = (),
        methods: Sequence[dict] = (),
        hub_user: User | None = None,
    ):
        self.s, self.m, self.storage, self.memo = s, m, storage, memo
        self.hub_user = hub_user
        self.workspace_id = workspace_id  # None: this user cannot see what else is in it
        self.tags = tags  # of the knowledge that may be used
        self.domains = self.library.domains()
        # The source code, each with its folder. One alone has none.
        self.versions = versions
        self.has_read = read  # which lines of it the AI has seen
        self.listed = listed  # names whose places it knows
        self.links: list[code_links.Link] | None = None  # of its variables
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

    @cached_property
    def library(self) -> Library:
        """What this person may know"""
        return Library(self.s, self.hub_user, self.workspace_id)

    def scope(self, domain: str = "") -> Scope:
        """Of the knowledge that may be used. `domain`: whose passages come first"""
        return Scope(self.tags, domain, self.without)

    @cached_property
    def alike(self) -> dict[str, int]:
        return folders.alike(self.s, self.m)

    def others(self, *where: ColumnElement[bool]) -> list[Measurement]:
        """Those of the workspace that are most like this one by their folders, and of these the
        newest: what is normal for one vehicle can be a fault of another one."""
        order = [Measurement.created_at.desc(), Measurement.id]
        if self.alike:
            place = case(self.alike, value=Measurement.folder_id, else_=folders.FAR)
            order.insert(0, place)
        rows = select(Measurement).where(*self.there(), *where)
        return list(self.s.scalars(rows.order_by(*order).limit(MOST_RECORDINGS)))

    def there(self) -> list[ColumnElement[bool]]:
        return [
            Measurement.workspace_id == self.workspace_id,
            Measurement.status == Status.READY,
            Measurement.id.not_in(self.ids),
            ~Measurement.changed.has(),  # nobody has recorded it like this
        ]

    def like_this(self, m: Measurement) -> str:
        """Why it belongs to this one, without the names that people have given: they can say who a
        customer is. Empty: nobody has said that it does."""
        place = self.alike.get(m.folder_id or "", folders.FAR)
        return {folders.SAME: "same folder", folders.ALL_TAGS: "same tags"}.get(place, "")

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
        return self.result_of(formula, inputs, text)

    def result_of(self, formula: Formula, inputs: dict[str, Signal], text: str) -> Signal:
        """It is never added to the database."""
        name = re.sub(r"[^\W\d]\w*", lambda x: inputs[x[0]].name if x[0] in inputs else x[0], text)
        x = Signal(
            id=f"formula {len(self.formulas)}", name=name, unit="", kind="numeric",
            value_table={"0": "false", "1": "true"} if formula.is_state else None,
        )  # fmt: skip
        x.group = ChannelGroup(name="", source="", state=GroupState.READY, sample_count=1)
        self.formulas[x.id] = formula, inputs
        return x

    def calculate(self, x: Signal, folder: Path) -> None:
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
            self._tmp = tempfile.TemporaryDirectory(dir=self.storage.local_tmp, prefix="assistant-")
        path = Path(self._tmp.name) / f"{x.id.replace(' ', '-')}.parquet"
        values = pa.array(result.v, mask=~np.isfinite(result.v))
        pq.write_table(pa.table({"t_ns": pa.array(result.t, pa.int64()), "value": values}), path)
        x.file, x.column = str(path), "value"
        x.group.sample_count = len(result.t)

    def real(self, signals: list[Signal]) -> list[Signal]:
        """The signals of the recording, also those in formulas"""
        each = [self.formulas[x.id][1].values() if x.id in self.formulas else [x] for x in signals]
        return list({x.id: x for some in each for x in some}.values())

    def signals(self, texts: list[str]) -> list[Signal]:
        found = {x.id: x for x in map(self.signal, texts[:MOST_SIGNALS])}
        if not found:
            raise ServiceError(400, "This action needs at least one signal, such as S1.")
        return list(found.values())

    def read(self, signals: list[Signal]) -> dict[str, str]:
        """Waits until they are converted. Returns why some of them have no values."""
        real = self.real(signals)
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
                self.calculate(x, self.folder)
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
                path = with_offset(path, [x.column for x in some], offset, self._new_file())
            for x in some:
                self._originals.append((x, file))
                self._moved[x.id] = str(path)
                set_committed_value(x, "file", str(path))

    def _new_file(self) -> Path:
        if self._tmp is None:
            self._tmp = tempfile.TemporaryDirectory(dir=self.storage.local_tmp, prefix="assistant-")
        return Path(self._tmp.name) / f"moved-{len(self._moved)}.parquet"

    def label(self, x: Signal) -> str:
        return x.name if x.id in self.formulas else f"{self.short(x.id)} {x.name}"

    def named(self, x: Signal) -> str:
        return self.label(x) + unit_of(x) + self.mark(x)

    def mark(self, x: Signal) -> str:
        """[B] for a signal of the file B in the window, nothing for one of the open recording"""
        other = self.beside.get(x.group.measurement_id)
        return f" [{other.letter}]" if other else ""

    def by_words(self, text: str, most: int, memory: list) -> tuple[list[tuple], int]:
        """In all files of the window: each signal with how many are like it and its mark"""
        found, of, each = [], 0, max(most // len(self.ids), 10)
        for i in self.ids:
            rows, count = ai_signals.by_words(self.s, i, text, self.where, each, memory)
            mark = f" [{self.beside[i].letter}]" if i in self.beside else ""
            found += [(x, alike, mark) for x, alike in rows]
            of += count
        return found, of

    def cycle(self, signals: list[Signal]) -> int:
        """Of the one that is sent most seldom"""
        files = {x.file for x in signals if x.file}
        return max((contrast.cycle(times_of(self.folder / f)) for f in files), default=0)

    def conditions(self, given: list[Condition], read: bool = True) -> list[event_search.Condition]:
        """Without reading the signals, the texts of the states of an MF4 file may be unknown."""
        if not given:
            raise ServiceError(400, "This action needs at least one condition.")
        if len(given) > MOST_CONDITIONS:
            raise ServiceError(400, f"Use at most {MOST_CONDITIONS} conditions.")
        signals = [self.signal(c.signal) for c in given]
        problems = self.read(signals) if read else {}
        for x in signals:
            if x.id in problems:
                raise ServiceError(409, f"{x.name} {problems[x.id]}.")
        found = []
        for x, c in zip(signals, given, strict=True):
            if other := self._compared_with(x, c):
                if read and (bad := self.read([other])):
                    raise ServiceError(409, f"{other.name} {next(iter(bad.values()))}.")
                found.append(event_search.Condition(other, operator_of(c.operator), 0.0))
            else:
                found.append(event_search.Condition(x, operator_of(c.operator), value_of(x, c)))
        return found

    def _compared_with(self, x: Signal, c: Condition) -> Signal | None:
        """The difference, if the value is another signal or a formula with some"""
        if operator_of(c.operator) == "invalid" or number_of(x, c.value) is not None:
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
        return self.result_of(Formula(text), inputs, text)

    def told(self, conditions: list[event_search.Condition], match: str) -> str:
        parts = []
        for c in conditions:
            assert c.signal
            name = c.signal.name + unit_of(c.signal) + self.mark(c.signal)
            parts.append(
                f"{name} is invalid" if c.operator == "invalid"
                else f"{name} {c.operator} {state_of(c.signal, c.value)}"
            )  # fmt: skip
        return (" and " if match == "all" else " or ").join(parts)

    def search(
        self, m: Measurement, conditions: list[event_search.Condition], match: str, least_ns: int
    ) -> event_search.Found:
        found = event_search.search(
            self.s, m.id, self.storage, conditions, match == "all", least_ns
        )
        if found is None:
            raise Waiting
        return found

    def course(self, x: Signal, start: int, end: int, least: float = 0, parts: int = 1) -> str:
        """How a value rises and falls in a short time. Nothing if it moves less than `least`, or
        in less parts. When a state changes is told by `state_changes`."""
        if x.value_table or not x.file or min(end, self.m.duration_ns or end) - start > SHORT:
            return ""
        points = courses.course(self.folder / x.file, x.column, start, end)
        values = [v for _, v in points]
        if len(points) <= parts or max(values) - min(values) < least:
            return ""
        return courses.told(points, seconds)

    def series(self, x: Signal) -> Series:
        path = self.folder / x.file
        if pq.read_metadata(path).num_rows > MOST_SAMPLES:
            raise ServiceError(400, f"{x.name} has too many samples for this action.")
        return read_series(path, x.column)

    def condition(self, text: str) -> Signal:
        """Stricter than elsewhere: "S1 !=" must not become the signal S1, which would be true."""
        try:
            Formula(text)
        except FormulaError as e:
            raise ServiceError(
                400, f"“{text[:200]}”: {e} Use the short names of signals, such as S1 == 2."
            ) from e
        return self.signal(text)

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


def operator_of(text: str) -> event_search.events.Operator:
    text = text.strip().lower()
    text = OPERATORS.get(text, text)
    if text not in ("<", "<=", "=", "!=", ">=", ">", "invalid"):
        raise ServiceError(
            400, f"There is no operator “{text}”. Use <, <=, =, !=, >=, > or invalid."
        )
    return text


def value_of(x: Signal, c: Condition) -> float:
    if operator_of(c.operator) == "invalid":
        return 0.0
    value = number_of(x, c.value)
    if value is None:
        raise ServiceError(400, f"{x.name} has no state “{c.value}”. Use a number.")
    return value


def number_of(x: Signal, text: str) -> float | None:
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


def times_of(path: Path) -> np.ndarray:
    return pq.read_table(path, columns=["t_ns"])["t_ns"].to_numpy()


def last_time(path: Path) -> int:
    t = times_of(path)
    return int(t[-1]) if len(t) else 0


def with_offset(path: Path, columns: list[str], offset: int, to: Path) -> Path:
    """A copy with other times, without what is before 0 then. In parts, because it can be large."""
    source = series_file.SeriesFile(path)
    wanted = ["t_ns", *dict.fromkeys(columns)]
    stored = pq.read_schema(path)
    schema = pa.schema([(x, series_file.type_of(path, stored, x)) for x in wanted])
    with pq.ParquetWriter(to, schema) as writer:
        for batch in source.batches(1_000_000, wanted):
            t = batch["t_ns"].to_numpy() + offset
            first = int(np.searchsorted(t, 0))
            values = [batch[x].combine_chunks()[first:] for x in wanted[1:]]
            t = pa.array(t[first:], schema.field("t_ns").type)
            writer.write_batch(pa.record_batch([t, *values], schema=schema))
    return to
