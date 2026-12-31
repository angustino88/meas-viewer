"""How good the evidence is that the assistant gives to the AI: python -m app.benchmark_causes

It needs no AI and costs nothing. It makes recordings with a fault whose cause is known, see
benchmark_faults.py, and does the steps that look for causes, with the effect as people notice it.
Then it counts how often the true cause is one of the first three signals that the AI is shown, and
how often the test of a cause can tell it from another effect of the same cause.

A good order of the evidence is no proof that the AI answers better, see benchmark_ai.py for this.
But when the cause is far down in the list, or in none, no AI can find it.

The rules of the steps were made with recordings of --seed 1 and 21. Others say more about them.

It has a database and files of its own, which are deleted at the end.
"""

import argparse
import logging
import os
import sys
import tempfile
import time
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import select

from app import benchmark_ai, benchmark_faults
from app.agent import words
from app.agent.context import Context
from app.agent.forms import Condition
from app.agent.results import Result, Waiting
from app.agent.tools import causes, sensors
from app.benchmark_faults import HARD, USUAL, Made
from app.core.db import get_engine, session_scope
from app.domain.models import Base, ChannelGroup, Measurement, Signal
from app.services import examples
from app.services.errors import ServiceError
from app.storage.local import get_storage

FIRST = 3  # of a list. An AI looks at these
WAIT = 300  # s for the signals of one recording
WHEEL = {name for x in benchmark_faults.FAULTS.values() for name in x.cause if "WheelSpeed" in name}
LISTS = ("before", "together", "others", "numbered")
KINDS = {USUAL: "the cause begins 0.2 to 0.5 s before its effect, three times", **HARD}


@dataclass
class Looked:
    """What the steps have shown of one recording"""

    made: Made
    place: tuple[str, int] | None = None  # of the cause: the list, and where in it, from 1
    changed: int | None = None  # where it is in What changed
    tested: str = ""  # the state of the test of the cause
    order: str = ""
    effects: list[str] = field(default_factory=list)  # the order of the other effects, as a cause
    decoy: str = ""  # the state of the test of the other fault, which is only there once
    text: str = ""
    sensor: bool = False  # Check a sensor says that the speed of a wheel cannot be right

    @property
    def first(self) -> bool:
        return bool(self.place and self.place[0] in LISTS[:2] and self.place[1] <= FIRST)

    @property
    def fits(self) -> bool:
        return self.tested in ("fits", "starts") and self.order in ("before", "together", "")


def look(made: Made) -> Looked:
    """The effect is what the question says, and nothing else is known."""
    fault = benchmark_faults.FAULTS[made.fault]
    effect = [Condition(signal=k, operator="=", value=f"{v:g}") for k, v in fault.effect.items()]
    found, cause = Looked(made), made.source.cause if made.source else {}
    with session_scope() as s:
        m = s.scalars(select(Measurement).where(Measurement.filename == made.name)).one()
        used = {*fault.effect, *fault.cause, *cause, *made.other.cause}
        rows = s.scalars(select(Signal.id).join(ChannelGroup).where(
            ChannelGroup.measurement_id == m.id, Signal.name.in_(used)))  # fmt: skip
        known = {f"S{n}": x for n, x in enumerate(rows, 1)}
        s.commit()

        def step(tool: Callable[..., Result], *given: object) -> Result:
            until = time.monotonic() + WAIT
            while True:
                ctx = Context(s, m, get_storage(), m.workspace_id, "", dict(known), {})
                try:
                    return tool(ctx, *given)
                except Waiting:
                    if time.monotonic() > until:
                        raise RuntimeError(f"{made.name} could not be read.") from None
                    s.rollback()
                    s.expire_all()  # threads have converted the signals
                    time.sleep(1)
                finally:
                    ctx.close()

        def tested(values: dict[str, float]) -> dict:
            text = " and ".join(f"{k} == {v:g}" for k, v in values.items())
            row = step(causes.test_cause, effect[:1], "all", 0, text, 0, words.END).cause
            assert row
            return row

        goes = step(causes.what_goes_with, effect[:1], "all", 0, "", 0, words.END)
        assert goes.goes
        found.text = goes.text
        lists = goes.goes | {"before": [x["name"] for x in goes.goes["before"]]}
        found.place = next(((k, i) for k in LISTS for i, name in enumerate(lists[k], 1)
                            if name in cause), None)  # fmt: skip
        at = round(made.at * 1e9)
        moment = at - 500_000_000, at + 1_000_000_000  # as the first look of the assistant
        ids = step(causes.what_changed, "", *moment).signals
        names = {x: s.get_one(Signal, x).name for x in ids}
        found.changed = next((i for i, x in enumerate(ids, 1) if names[x] in cause), None)
        if cause:
            row = tested(cause)
            found.tested, found.order = row["state"], row["order"]
        for k, v in list(fault.effect.items())[1:]:
            found.effects.append(tested({k: v})["order"])
        found.decoy = tested(made.other.cause)["state"]
        found.sensor = sensors.wrong_sensor(step(sensors.check_sensor, [], 0, words.END).text)
    return found


def alone(made: Made) -> Looked:
    """With a database of its own"""
    logging.disable()
    with tempfile.TemporaryDirectory(prefix="meadas-", ignore_cleanup_errors=True) as name:
        folder, source = Path(name), examples.FOLDER
        benchmark_ai.own_place(folder)
        files = folder / "examples"
        files.mkdir()
        (files / "vehicle.dbc").symlink_to((source / "vehicle.dbc").resolve())
        benchmark_faults.write([made], files / "vehicle.dbc", source, files)
        Base.metadata.create_all(get_engine())
        try:
            benchmark_ai.read(files, WAIT)
            return look(made)
        finally:
            benchmark_ai.stop_jobs()


def _line(what: str, of: Sequence[bool]) -> str:
    low, high = benchmark_ai.between(sum(of), len(of))
    return f"  {what:<55} {sum(of):>3} of {len(of):<3} ({low:.0%} to {high:.0%})"


def told(every: Sequence[Looked]) -> Iterator[str]:
    for kind, about in KINDS.items():
        if not (of := [x for x in every if x.made.kind == kind]):
            continue
        yield f"\n{kind}: {about}"
        if kind != "hidden":
            top = [x.first and x.place is not None and x.place[1] == 1 for x in of]
            changed = [x.changed is not None and x.changed <= FIRST for x in of]
            yield _line("What goes with it, the cause is the first of its list", top)
            yield _line(f"… or one of the first {FIRST}", [x.first for x in of])
            yield _line(f"What changed, the cause is one of the first {FIRST}", changed)
            yield _line("Test a cause, the true one fits", [x.fits for x in of])
        if others := [y != "before" for x in of for y in x.effects]:
            yield _line("… and another effect is not told to begin before it", others)
        if kind != "once":  # then it is always there too
            wrong = [x.decoy not in ("fits", "starts") for x in of]
            yield _line("… and the fault that is only there once does not fit", wrong)


def told_of_sensors(every: Sequence[Looked]) -> Iterator[str]:
    def broken(x: Looked) -> bool:
        return any(name in WHEEL for *_, values in x.made.changes for name in values)

    yield "\nCheck a sensor, in all of these recordings:"
    if of := [x.sensor for x in every if broken(x)]:
        yield _line("The broken sensor of a wheel is found", of)
    if of := [not x.sensor for x in every if not broken(x)]:
        yield _line("… and nothing is said when no sensor is broken", of)


def missed(every: Sequence[Looked]) -> Iterator[str]:
    for x in every:
        if x.made.source and not (x.first and x.fits):
            where = f"{x.place[0]} {x.place[1]}" if x.place else "in no list"
            cause = ", ".join(x.made.source.cause)
            found = ". But Check a sensor finds it" if x.sensor and cause in WHEEL else ""
            yield (f"  {x.made.name} ({x.made.kind}): {cause} is {where}, and its test says "
                   f"{x.tested}, {x.order or 'order not known'}{found}")  # fmt: skip


def main(given: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        prog="python -m app.benchmark_causes",
        description="Makes recordings with known faults, and counts how often the steps of the "
        "assistant show their cause. It asks no AI.",
    )
    p.add_argument("--each", type=int, default=6, metavar="N", choices=range(1, 61),
                   help="recordings of each kind of fault. Usually 6, about 7 s for each "
                   "recording")  # fmt: skip
    p.add_argument("--kind", choices=KINDS, nargs="+", help="only these kinds")
    p.add_argument("--seed", type=int, default=3, help="another number makes other recordings")
    p.add_argument("--least", type=float, default=0, metavar="SHARE",
                   help="fail if the cause is less often one of the first three, or a sensor that "
                   "cannot be right, such as 0.8. Those that the recording does not show do not "
                   "count")  # fmt: skip
    p.add_argument("--show", action="store_true", help="also what the AI reads of each one")
    x = p.parse_args(given)
    kinds = x.kind or list(KINDS)
    # Each kind has the same recordings, whichever others are asked for.
    made = [y for y in benchmark_faults.hard(x.each * len(HARD), x.seed) if y.kind in kinds]
    made += benchmark_faults.plan(x.each if USUAL in kinds else 0, x.seed)
    print(f"Making {len(made)} recordings, and looking for their causes", flush=True)
    try:
        # Each has a process of its own: the threads of one would wait for each other.
        with ProcessPoolExecutor(os.cpu_count() or 1, max_tasks_per_child=1) as processes:
            every = list(processes.map(alone, made))
    except (RuntimeError, ServiceError) as e:
        print(f"FAILED: {e}")
        return 1
    print("\n".join([*told(every), *told_of_sensors(every)]))
    if lines := list(missed(every)):
        print("\nNot shown well:", *lines, sep="\n")
    if x.show:
        for y in every:
            print(f"\n{y.made.name} ({y.made.kind}, {y.made.fault})\n{y.text}")
    could = [y.first or y.sensor and not WHEEL.isdisjoint(y.made.source.cause)
             for y in every if y.made.source]  # fmt: skip
    if could and sum(could) / len(could) < x.least:
        print(f"\nFAILED: less than {x.least:.0%}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
