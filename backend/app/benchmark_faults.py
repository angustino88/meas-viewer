"""Made recordings for app/benchmark_ai.py: sample recordings with a fault whose cause is known.

Each fault happens three times: first its cause, and a moment later what people notice. Next to one
of the three, another part has a problem too, a moment before. Who only looks at this moment takes
the wrong one, and who compares it with the other two does not. The question is about this moment.

The same number always makes the same recordings, so that two models get the same questions.
"""

import random
from collections.abc import Callable, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import can
import cantools

ENGINE, ELECTRIC = "motorway.blf", "city.blf"  # these have none of the faults below
WINDOWS = (12, 34), (46, 68), (80, 104)  # s, each with one of the three times
MOST = 60
AT_ONCE = 4  # recordings that are written


@dataclass(frozen=True)
class Fault:
    noticed: str  # as people say it, without the cause
    effect: dict[str, float]
    cause: dict[str, float]
    words: str  # one of them has to be in the first cause of the answer, see `Question.cause`
    beside: str  # the fault that is there too, by its name
    bases: tuple[str, ...] = (ENGINE, ELECTRIC)  # an electric car has no coolant of the engine


FAULTS = {
    "radar": Fault(
        "the ACC and the FCW report a fault",
        {"ACC_Status": 5, "FCW_Status": 5, "AEB_Status": 5}, {"Radar_Blind": 1},
        "radar", "camera",
    ),
    "camera": Fault(
        "the lane keeping assist reports a fault",
        {"LKA_Status": 5, "LDW_Status": 5}, {"Cam_SensorState": 3, "Cam_Blocked": 1},
        "camera|cam_|kamera", "radar",
    ),
    "battery": Fault(
        "the power of the car is limited", {"PowerLimited": 1, "EV_SystemWarning": 1},
        {"BatteryTemp": 64}, "battery|BatteryTemp|batterie", "wheel", (ELECTRIC,),
    ),
    "coolant": Fault(
        "the engine warning lamp comes on", {"EngineWarningLamp": 1}, {"CoolantTemp": 121},
        "coolant|overheat|engine temp|engine is too hot|kühl", "wheel", (ENGINE,),
    ),
    "wheel": Fault(
        "the warnings of ABS and ESC come on", {"ABS_Warning": 1, "ESC_Warning": 1},
        {"WheelSpeedRL": 0}, "wheel|radsensor|raddrehzahl", "trunk",
    ),
    "trunk": Fault(
        "the rear collision warning reports a fault", {"RCW_Status": 5, "RearAEB_Status": 5},
        {"TrunkOpen": 1}, "trunk|tailgate|boot|heckklappe|kofferraum", "wheel",
    ),
}  # fmt: skip


@dataclass
class Made:
    name: str  # of the recording
    base: str
    fault: str
    changes: list[tuple[float, float, dict[str, float]]]  # from and to in s, and the values
    at: float  # when the effect of the question begins

    @property
    def text(self) -> str:
        return f"At {self.at:.1f} s, {FAULTS[self.fault].noticed}. What is the cause?"


def plan(count: int, seed: int = 1) -> list[Made]:
    every = []
    for n in range(count):
        # Not one source for all, so that more recordings do not change the first ones
        rng = random.Random(seed * 1000 + n)  # noqa: S311
        name = list(FAULTS)[n % len(FAULTS)]
        fault, asked = FAULTS[name], rng.randrange(len(WINDOWS))
        changes, at = [], 0.0
        for k, (first, last) in enumerate(WINDOWS):
            start, long = round(rng.uniform(first, last), 1), rng.uniform(3, 6)
            late = rng.uniform(0.2, 0.5)
            changes += [(start, start + long, fault.cause),
                        (start + late, start + long + late, fault.effect)]  # fmt: skip
            if k == asked:
                at, before = start + late, rng.uniform(0.2, 0.9)
                also = FAULTS[fault.beside].cause
                changes.append((start - before, start + long + 1, also))
        base = fault.bases[(n // len(FAULTS)) % len(fault.bases)]
        every.append(Made(f"made_{n + 1:02}.blf", base, name, changes, at))
    return every


def write(every: Sequence[Made], database: Path, source: Path, target: Path) -> None:
    given = [(x, database, source / x.base, target / x.name) for x in every]
    if len(given) < 2:
        return [_write(x) for x in given] and None
    with ProcessPoolExecutor(min(AT_ONCE, len(given))) as processes:
        list(processes.map(_write, given))


def _write(given: tuple[Made, Path, Path, Path]) -> None:
    made, database, source, target = given
    messages = {}
    for x in cantools.database.load_file(database).messages:
        names = {s.name for s in x.signals}
        of = [(a, b, {k: v for k, v in some.items() if k in names}) for a, b, some in made.changes]
        if any(some for *_, some in of):
            messages[x.frame_id] = x, [y for y in of if y[2]]
    _copy(source, target, lambda i, at, data: _changed(messages, i, at, data))


def _changed(messages: dict, frame_id: int, at: float, data: bytes) -> bytes:
    if frame_id not in messages:
        return data
    message, changes = messages[frame_id]
    values: dict[str, float] = {}
    for start, end, some in changes:
        if start <= at < end:
            values |= some
    return message.encode(message.decode(data, decode_choices=False) | values) if values else data


def _copy(source: Path, target: Path, change: Callable[[int, float, bytes], bytes]) -> None:
    with can.Logger(target) as log, can.LogReader(source) as frames:
        start = None
        for x in frames:
            start = x.timestamp if start is None else start
            x.data = change(x.arbitration_id, x.timestamp - start, x.data)
            log.on_message_received(x)
