"""How well the AI of the settings answers questions about recordings: python -m app.benchmark_ai

It asks the assistant questions about the sample recordings, whose answers are known, and counts
the right ones. So models, or versions of the assistant, can be compared. The assistant works as in
the tool, with the same steps and limits. Another AI does not judge the answers: they have to
contain the right numbers and names.

It has a database and files of its own, which are deleted at the end. Nothing of the server is
read or changed, and the questions are not in the report of the administrators.
"""

import argparse
import logging
import os
import re
import sys
import tempfile
import time
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import func, select, update

from app.core.config import get_settings
from app.core.db import get_engine, session_scope
from app.domain.models import (
    AiUsageDay,
    Analysis,
    AnalysisState,
    Base,
    Job,
    JobState,
    Measurement,
    Status,
    SystemRole,
    User,
    new_id,
)
from app.services import agent, ai, examples, jobs
from app.services.errors import ServiceError
from app.storage.local import get_storage

SOON = 0.3  # seconds until a step that waits for signals is looked at again
AT_ONCE = 4  # questions. ai.py sends 8 requests at the same time at most
READING = 300  # seconds for all recordings. Usually it is about 10
MOST_FAILED = 3  # questions without an answer, one after the other. Then the AI is not there


@dataclass(frozen=True)
class Question:
    name: str
    recording: str
    text: str
    numbers: tuple[tuple[float, float], ...] = ()  # each with how far the answer can be away
    words: tuple[str, ...] = ()


# tests/test_benchmark_ai.py finds each of these answers in the recordings.
QUESTIONS = (
    Question("acc-active", "vehicle.blf", "When does the ACC status change from standby to active?",
             ((14.0, 0.2), (43.0, 0.2))),
    Question("wheel-locks", "vehicle.blf",
             "At which times does the front left wheel lock while the car brakes?",
             ((66.5, 0.2), (67.1, 0.2))),
    Question("coolant", "vehicle.blf",
             "How warm is the coolant at the beginning, and how warm does it get at most?",
             ((38, 0.5), (80, 0.5))),
    Question("other-recording", "vehicle.blf",
             "In which other recordings does the AEB brake the car?", words=("city.blf",)),
    Question("aeb", "city.blf", "When does the car begin to brake by itself?", ((59.9, 0.2),)),
    Question("top-speed", "motorway.blf", "What is the highest speed of the car, and when?",
             ((123.1, 0.2), (22.4, 0.2))),
    Question("tyre-lamp", "motorway.blf", "When does the warning for the tyre pressure come on?",
             ((70.0, 0.2),)),
    Question("acc-fault", "country_road.blf", "From when to when does the ACC report a fault?",
             ((60.0, 0.2), (66.0, 0.2))),
    Question("hardest-braking", "country_road.blf",
             "How large is the strongest deceleration of the car, and when is it?",
             ((6.2, 0.1), (56.1, 0.2))),
    Question("hood", "parking.blf", "From when to when is the hood open?",
             ((107.0, 0.2), (117.5, 0.2))),
    Question("german", "parking.blf",
             "Wann bremst das Auto beim Rückwärtsfahren von selbst?", ((7.9, 0.2),)),
    Question("fault-returns", "diagnostics.blf",
             "Which trouble code comes back after it was cleared, and when is it there again?",
             ((27.0, 0.2),), ("P0301",)),
)  # fmt: skip


def is_right(q: Question, answer: str) -> bool:
    """All that is wanted has to be there. "14,004 s" is a number too, but "S14" is none."""
    there = [float(x.replace(",", ".")) for x in re.findall(r"(?<![\w.,])\d+(?:[.,]\d+)?", answer)]
    return all(any(abs(x - n) <= off for x in there) for n, off in q.numbers) and all(
        w.casefold() in answer.casefold() for w in q.words
    )


def wanted(q: Question) -> str:
    return ", ".join([*q.words, *(f"{n:g}" for n, _ in q.numbers)])


@dataclass
class Tried:
    right: bool
    answer: str = ""
    problem: str = ""  # why there is no answer
    steps: tuple[str, ...] = ()
    seconds: float = 0
    asked: int = 0  # tokens
    answered: int = 0


def _add_user() -> str:
    """One for each question, because the tokens are counted by person"""
    with session_scope() as s:
        about = {"tenant_id": "", "object_id": new_id(), "username": "benchmark"}
        user = User(id=new_id(), display_name="Benchmark", role=SystemRole.MEMBER, **about)
        s.add(user)
        return user.id


def ask(q: Question) -> Tried:
    """As the browser does it, one step after the other"""
    user_id, start = _add_user(), time.monotonic()
    with session_scope() as s:
        user = s.get_one(User, user_id)
        m = s.scalars(select(Measurement).where(Measurement.filename == q.recording)).one()
        a = agent.start(s, user, m, q.text, "", [], [], None, None)
        s.commit()
        analysis_id = a.id
        while a.state == AnalysisState.RUNNING:
            if agent.advance(s, user, m, a, get_storage()):
                time.sleep(SOON)
            a = s.get_one(Analysis, analysis_id, populate_existing=True)
        # As for the standard questions: the summary or the first cause
        said = a.result or {"summary": "", "causes": []}
        parts = [said["summary"], *(f"{c['title']}\n{c['why']}" for c in said["causes"][:1])]
        answer = "\n".join(parts).strip()
        steps = tuple(f"{x['id']} {x['title']}: {x['detail']}".strip(": ") for x in a.steps)
        problem = a.error or ""
        sums = func.sum(AiUsageDay.prompt_tokens), func.sum(AiUsageDay.answer_tokens)
        tokens = s.execute(select(*sums).where(AiUsageDay.user_id == user_id)).one()
    right = not problem and is_right(q, answer)
    seconds = time.monotonic() - start
    return Tried(right, answer, problem, steps, seconds, *(int(x or 0) for x in tokens))


def prepare(folder: Path) -> None:
    """Reads the sample recordings"""
    files = folder / "examples"
    files.mkdir()
    for x in examples.FOLDER.iterdir():
        if x.suffix in (".blf", ".dbc", *examples.NAMES):  # the videos would only take time
            (files / x.name).symlink_to(x.resolve())
    examples.FOLDER = files
    examples.fill()
    names, until = {x.name for x in files.glob("*.blf")}, time.monotonic() + READING
    while True:
        with session_scope() as s:
            rows = s.execute(select(Measurement.filename, Measurement.status, Measurement.error))
            states = {name: (status, error) for name, status, error in rows}
        for name, (status, error) in states.items():
            if status == Status.FAILED:
                raise RuntimeError(f"{name} could not be read: {error}")
        if names and {n for n, x in states.items() if x[0] == Status.READY} == names:
            return
        if not names or not states or time.monotonic() > until:
            raise RuntimeError("The sample recordings could not be read.")
        time.sleep(SOON)


def _stop_jobs() -> None:
    """The automatic checks can still be running, and need the files that are deleted next."""
    logging.disable()  # that they are canceled is no news
    with session_scope() as s:
        s.execute(update(Job).values(state=JobState.CANCELED))
    jobs.stop_background()


def _cost(of: Iterable[Tried]) -> str:
    of = list(of)
    asked, answered = sum(x.asked for x in of), sum(x.answered for x in of)
    tokens = f", {asked:,} + {answered:,} tokens" if asked or answered else ""
    return f"{sum(len(x.steps) for x in of)} steps{tokens}"


def _show(q: Question, x: Tried) -> None:
    word = "FAILED" if x.problem else "RIGHT" if x.right else "WRONG"
    print(f"{q.name:<16} {word:<7} {x.seconds:.0f} s, {_cost([x])}", flush=True)
    if x.right:
        return
    print(f"    Question: {q.text} ({q.recording})")
    if x.problem:
        print(f"    {x.problem}", flush=True)
        return
    print(f"    Wanted:   {wanted(q)}")
    print(f"    Answer:   {' '.join(x.answer.split())[:1000]}")
    for step in x.steps:
        print(f"      {step[:200]}")
    sys.stdout.flush()


def run(questions: list[Question], repeat: int, at_once: int) -> int:
    print(f"Asking {len(questions)} questions{f' {repeat} times' if repeat > 1 else ''}\n")
    tried: dict[str, list[Tried]] = {q.name: [] for q in questions}
    start, in_a_row, every_question = time.monotonic(), 0, questions * repeat
    with ThreadPoolExecutor(at_once) as threads:
        for q, x in zip(every_question, threads.map(ask, every_question), strict=True):
            tried[q.name].append(x)
            _show(q, x)
            in_a_row = in_a_row + 1 if x.problem else 0
            if in_a_row == MOST_FAILED:
                threads.shutdown(wait=False, cancel_futures=True)
                print(f"\nStopped, because {MOST_FAILED} questions in a row had no answer.")
                return 1
    every = [x for of in tried.values() for x in of]
    if repeat > 1:
        print("\nRight answers of each question:")
        for name, of in tried.items():
            print(f"{name:<16} {sum(x.right for x in of)} of {len(of)}")
    right, failed = sum(x.right for x in every), sum(bool(x.problem) for x in every)
    print(f"\nRight: {right} of {len(every)} ({right / len(every):.0%})", end="")
    print(f", without an answer: {failed}" if failed else "")
    print(f"In all: {time.monotonic() - start:.0f} s, {_cost(every)}")
    return 0


def main(given: list[str] | None = None) -> int:
    names = [q.name for q in QUESTIONS]
    p = argparse.ArgumentParser(
        prog="python -m app.benchmark_ai",
        description="Asks the AI questions about the sample recordings, and counts the right "
        "answers. This costs tokens: up to 13 requests to the AI for each question.",
    )
    p.add_argument("--list", action="store_true", help="show the questions and ask nothing")
    p.add_argument("--only", nargs="+", choices=names, metavar="NAME", help="ask only these")
    p.add_argument(
        "--repeat",
        type=int,
        default=1,
        metavar="N",
        help="ask everything N times, because the answers differ each time",
    )
    p.add_argument("--at-once", type=int, default=AT_ONCE, metavar="N", choices=range(1, 9),
                   help=f"questions at the same time, 1 to 8. Usually {AT_ONCE}")  # fmt: skip
    p.add_argument("--model", help="another model at the same address, instead of AI_MODEL")
    x = p.parse_args(given)
    if x.repeat < 1:
        p.error("--repeat must be at least 1")
    questions = [q for q in QUESTIONS if not x.only or q.name in x.only]
    if x.list:
        for q in questions:
            print(f"{q.name:<16} {q.recording:<18} {q.text} Wanted: {wanted(q)}")
        return 0
    with tempfile.TemporaryDirectory(prefix="meadas-", ignore_cleanup_errors=True) as name:
        folder = Path(name)
        # Before anything reads the settings, so that the data of the server is never opened.
        os.environ |= {"DATA_DIR": name, "DATABASE_URL": f"sqlite:///{name}/benchmark.db",
                       "JOB_BACKEND": "thread", "EXAMPLES": "true"}  # fmt: skip
        if x.model:
            os.environ["AI_MODEL"] = x.model
        s = get_settings()
        if s.data_dir != folder:
            raise RuntimeError("The settings were read too early.")
        try:
            s.check_ai()
            if not ai.available():
                raise RuntimeError("No AI is set up: AI_BASE_URL and AI_MODEL are empty.")
            print(f"Model: {s.ai_model}\nReading the sample recordings", flush=True)
            Base.metadata.create_all(get_engine())
            try:
                prepare(folder)
                return run(questions, x.repeat, x.at_once)
            finally:
                _stop_jobs()
        except (RuntimeError, ServiceError) as e:
            print(f"FAILED: {e}")
            return 1


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING, format="  %(message)s", stream=sys.stdout)
    sys.exit(main())
