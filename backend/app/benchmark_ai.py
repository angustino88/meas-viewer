"""How well the AI of the settings answers questions about recordings: python -m app.benchmark_ai

It asks the assistant questions about the sample recordings, whose answers are known, and counts
the right ones. So models, or versions of the assistant, can be compared. The assistant works as in
the tool, with the same steps and limits. There are three kinds of questions:

- "find": when something happens, or how large it is. The answer needs the right numbers and names.
- "why": the question only tells what somebody has noticed. The cause is in other signals, and the
  first cause of the report has to be the right one. Once, the recording does not show the cause.
  Then no cause may be called likely.
- "code": the same with the source code in docs/example/software. The first cause also has to name a
  line of the right file. With --without-code the AI does not get the code, which shows how much it
  helps.

- "made": only with --made. The same as "why" for recordings with a made fault, as many as you want,
  because 31 questions are too few to compare two versions. See app/benchmark_faults.py. Those of
  --hard are traps: a cause that is told too late, that happens once, that nobody has recorded, or
  that is not the one that everybody thinks of.

- "ask": only with --asks, which lets the AI ask back. These questions are not clear on purpose:
  they fit to several events, and the person means one that a guess would hardly find. The benchmark
  answers for this person. All other questions are clear, so nobody should be asked. There, the
  person does not know anything more, and it is counted how often the AI asks although.

--save keeps the results, and --compare tells whether another run was really better, or only lucky.

The AI has the skills that come with the tool. --without-skills shows how much they help.
--without-first-look and --without-corrections do the same for what the server does besides the AI.

Another AI does not judge the answers.

It has a database and files of its own, which are deleted at the end. Nothing of the server is
read or changed, and the questions are not in the report of the administrators.
"""

import argparse
import json
import logging
import math
import os
import re
import sys
import tempfile
import time
from collections.abc import Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path

import can
import cantools
from sqlalchemy import func, select, update

from app import benchmark_faults
from app.agent import asking, loop, runs
from app.core.config import get_settings
from app.core.db import get_engine, session_scope
from app.domain.models import (
    AiUsageDay,
    AiWay,
    Analysis,
    AnalysisState,
    Base,
    CodeVersion,
    Job,
    JobState,
    Measurement,
    Status,
    Team,
    TeamAccess,
    TeamMember,
    User,
    Workspace,
    new_id,
)
from app.knowledge import skills
from app.llm import ai_tokens
from app.services import ai_payer, examples, jobs, source_code  # noqa: F401, ai_payer: who pays
from app.services.errors import ServiceError
from app.storage.local import get_storage

SOON = 0.3  # seconds until a step that waits for signals is looked at again
AT_ONCE = 4  # questions. ai.py sends 8 requests at the same time at most
READING = 300  # seconds for all recordings. Usually it is about 10
WORKSPACE = "b" * 32
SENSOR = "wheel_sensor.blf"  # is made of another sample recording, see `_broken_sensor`
BROKEN = ((41, 41.2), (41.5, 41.6), (66.2, 66.35), (98.4, 98.7), (99.1, 99.2))  # s
MOST_FAILED = 3  # questions without an answer, one after the other. Then the AI is not there


@dataclass(frozen=True)
class Question:
    name: str
    recording: str
    text: str
    numbers: tuple[tuple[float, float], ...] = ()  # each with how far the answer can be away
    words: tuple[str, ...] = ()
    cause: str = ""  # "a|b": the first cause has one of them. Capitals: only as a whole word
    unknown: bool = False  # the recording does not show the cause
    file: str = ""  # of the source code, where the cause is
    lines: tuple[int, int] = (1, 1_000_000)  # from and to, in this file
    shown: tuple[str, ...] = ()  # signals of a made fault. The evidence has to have one of them
    made: str = ""  # how the fault was made, see `benchmark_faults`
    person: str = ""  # what the person means, and says when the AI asks back

    @property
    def kind(self) -> str:
        if self.made:
            return "made"
        if self.person:
            return "ask"
        if self.file:
            return "code"
        return "why" if self.cause or self.unknown else "find"


# tests/test_benchmark_ai.py finds each of these answers in the recordings. The questions about
# causes must not contain the wanted words.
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
    # The camera has a fault too, but 20 s earlier.
    Question("why-front-fault", "country_road.blf",
             "At 60 s, ACC, FCW and AEB report a fault at the same moment. What is the cause?",
             cause="radar|radar_fail"),
    # The same radar as above, but now it is not broken.
    Question("why-acc-off", "country_road.blf",
             "At 47 s, the ACC is suddenly not available, although the driver does nothing. Why?",
             cause="misalign|align|misadjust|adjust|orient|azimuth|elevation|angle|yaw|rotat|tilt|"
                   "mount|out of spec|out-of-spec|radar_aziout|radar_elevout|radar_orient"),
    # The camera also says "No lines", as if there were no markings on the road.
    Question("why-no-lanes", "roadworks.blf",
             "Warum funktionieren der Spurhalteassistent und der Spurverlassenswarner von 70 bis "
             "80 s nicht?", cause="camera|kamera|frontkamera|cam_"),
    Question("why-brakes", "city.blf",
             "At 60 s, the car brakes very hard, but nobody touches the pedal. Is something "
             "broken, or is there another reason?",
             cause="AEB|emergency brak|automatic|autonomous|collision avoid"),
    Question("why-pressure", "country_road.blf",
             "At 55 s, the pressure in the brakes is much higher than the one that comes from the "
             "pedal. Is a pressure sensor broken?",
             cause="EBA|brake assist|braking assist|brake-assist|assisted brak"),
    # Its pressure is let out at the same moment, it happens twice, and it is 3.5 °C outside.
    Question("why-wheel", "vehicle.blf",
             "At 66.5 s, the speed of the front left wheel falls for a moment, but not the speed "
             "of the other wheels. Is its sensor broken, or is there another cause?",
             cause="lock|slip|ABS|anti-lock|antilock|grip|slid|skid"),
    # The opposite: nobody brakes, and it comes back at other times without any reason. Without this
    # question, an AI that calls everything real would look better than it is.
    Question("why-wheel-stops", SENSOR,
             "At 41 s, the speed of the rear right wheel falls to zero for a moment, but not the "
             "speed of the other wheels. Does this wheel really stop, or is there another cause?",
             cause="sensor|signal|wiring|wire|contact|connector|cable|intermittent|dropout|"
             "measurement|electrical"),
    Question("why-no-aeb", "roadworks.blf",
             "At 57.4 s, the FCW warns of a crash, but the AEB does not brake after that. Is the "
             "AEB broken?", cause="AES|steer|evasi|evad|overrid|overrul|driver"),
    # It is not empty: 71 %.
    Question("why-power", "parking.blf",
             "Why is the power of the car limited during the whole drive?",
             cause="cold|temperature|low temp|batterytemp|freez|frost"),
    Question("why-weak-brakes", "city.blf",
             "At 103.5 s, the driver presses the brake pedal, but there is almost no pressure in "
             "the brakes. Are the brakes broken?",
             cause="recuperat|regenerat|regen|motor|electric|energy recovery|motorpower"),
    Question("why-standby", "vehicle.blf",
             "Why does the ACC change from active to standby at 24.3 s?",
             cause="brak|pedal|driver brak|brakepressed"),
    Question("why-camera", "vehicle.blf",
             "Between 50 and 54 s, the camera only works in a reduced way. What is the cause?",
             cause="hot|heat|overheat|temperature|high temp|cam_hightemp|too warm"),
    # The engine is as warm and as fast as before, and there are no trouble codes.
    Question("why-engine-lamp", "country_road.blf",
             "Why does the engine warning lamp come on at 88 s?", unknown=True),
    # The software works as it was meant: AES_Status is Active from 58.1 s on.
    Question("code-no-aeb", "roadworks.blf",
             "At 58.2 s, the time to collision is below 1.4 s and the FCW warns, but AEB_Status is "
             "not Active. Which condition in the software is the reason?",
             cause="AES|steer|evasi|evad|Aeb_IsAllowed|AesState", file="Aeb/Aeb.c"),
    # It is not: "or" instead of "and", against the requirement in the comment.
    Question("code-fcw-fault", "country_road.blf",
             "From 60 to 66 s, FCW_Status is Fault, but the camera works. Is the software right?",
             cause="Fcw_HasFault|OR|operator|both|either|instead of AND|logic|condition|FCW-12",
             file="Fcw/Fcw.c"),
    # The same without a time, so it has to compare the rule with the whole drive.
    Question("code-fcw-rule", "country_road.blf",
             "Does the FCW ever report a fault when it should still work?",
             cause="Fcw_HasFault|OR|operator|both|either|instead of AND|logic|condition|FCW-12",
             file="Fcw/Fcw.c"),
    # Four things have changed, and only one of them explains this drive.
    Question("code-versions", "country_road.blf",
             "FCW_Status is Fault from 60 to 66 s. This was not so with version 2.3 of the "
             "software. Which change is the reason?",
             cause="Fcw_HasFault|OR|operator|both|either|instead of AND|logic|condition|FCW-12",
             file="Fcw/Fcw.c", lines=(7, 11)),
    # Each of the three scenarios sets the same variable, at another place.
    Question("code-which-turn", "vehicle.blf",
             "FCW_Status becomes Active at 65.1 s. The software sets this at several places, for "
             "different scenarios. Which one was it?",
             cause="turn|Scenario 2|Fcw_CheckSide|TurnSignal", file="Fcw/Fcw.c", lines=(38, 45)),
    Question("code-which-ahead", "country_road.blf",
             "FCW_Status becomes Active at 92.6 s. The software sets this at several places, for "
             "different scenarios. Which one was it?",
             cause="ahead|Scenario 1|Fcw_CheckAhead|own lane|TTC", file="Fcw/Fcw.c",
             lines=(22, 32)),
)  # fmt: skip

# Each fits to several events. test_benchmark_ai.py checks that `person` says enough for the answer.
UNCLEAR = (
    # It is not available from 47 s on, and reports a fault from 60 s on, for another reason.
    Question("ask-which-acc", "country_road.blf",
             "Why does the ACC stop working in this drive?",
             person="The first time, at about 47 s. Not the fault that comes later.",
             cause="misalign|align|misadjust|adjust|orient|azimuth|elevation|angle|yaw|rotat|tilt|"
                   "mount|out of spec|out-of-spec|radar_aziout|radar_elevout|radar_orient"),
    # The AEB brakes at 60 s, which everybody sees first.
    Question("ask-which-braking", "city.blf",
             "Something is strange with the brakes. What is the reason?",
             person="At about 103.5 s I pressed the pedal, but there was almost no pressure.",
             cause="recuperat|regenerat|regen|motor|electric|energy recovery|motorpower"),
    Question("ask-what-fails", "roadworks.blf", "Why did it not work?",
             person="The AEB at about 57.4 s: the FCW warns of a crash, but it does not brake.",
             cause="AES|steer|evasi|evad|overrid|overrul|driver"),
    # The ACC is off at several other times.
    Question("ask-which-time", "vehicle.blf",
             "Why were the assistance systems limited for a while?",
             person="I mean the camera between 50 and 54 s: it only works in a reduced way.",
             cause="hot|heat|overheat|temperature|high temp|cam_hightemp|too warm"),
)  # fmt: skip

KINDS = {"find": "Finding", "why": "Finding the cause", "code": "Finding it in the code",
         "made": "Finding the cause of a made fault",
         "ask": "Finding out what an unclear question means"}  # fmt: skip
SOFTWARE = "driver-assistance"  # in docs/example/software
OLDER = "2.3"  # and the version before

# "A glitch rather than a lock" does not say that the wheel locks. "No radar data" is a cause, but
# "no lock was found" is none, so a summary is read more strictly than the title of a cause.
_CLAUSES = re.compile(r"[.;:,()\n]|\b(?:but|sondern|aber)\b", re.IGNORECASE)
_OTHER = r"rather than|instead of|not (?:an?|the|by|due|caused|because)|statt|nicht"
_DENIED = {
    "title": re.compile(rf"\b(?:{_OTHER})\b.*", re.IGNORECASE),
    "summary": re.compile(rf"\b(?:{_OTHER}|not?|never|without|unlikely|kein\w*|ohne)\b.*|n't\b.*",
                          re.IGNORECASE),
}  # fmt: skip


def _has(answer: str, words: str) -> bool:
    for w in words.split("|"):
        whole = w.isalpha() and w.isupper()
        end, flags = (r"(?![A-Za-z])", re.NOFLAG) if whole else ("", re.IGNORECASE)
        if re.search(rf"(?<![A-Za-z]){re.escape(w)}{end}", answer, flags):
            return True
    return False


def _names(place: str, text: str, words: str) -> bool:
    return any(_has(_DENIED[place].sub("", x), words) for x in _CLAUSES.split(text))


def is_right(
    q: Question, summary: str, causes: Sequence[dict] = (), with_code: bool = True
) -> bool:
    """All that is wanted has to be there. "14,004 s" is a number too, but "S14" is none."""
    first = f"{causes[0]['title']}\n{causes[0]['why']}" if causes else ""
    answer = f"{summary}\n{first}".strip()
    if q.unknown:
        return bool(answer) and not any(x["likelihood"] == "high" for x in causes)
    place, named = ("title", causes[0]["title"]) if causes else ("summary", summary)
    if q.cause and not _names(place, named, q.cause):
        return False
    if q.file and with_code:
        return any(x["path"] == q.file and q.lines[0] <= x["line"] <= q.lines[1]
                   for c in causes[:1] for x in c.get("places", ()))  # fmt: skip
    there = [float(x.replace(",", ".")) for x in re.findall(r"(?<![\w.,])\d+(?:[.,]\d+)?", answer)]
    return all(any(abs(x - n) <= off for x in there) for n, off in q.numbers) and all(
        _has(answer, w) for w in q.words
    )


def made_questions(made: Iterable[benchmark_faults.Made]) -> list[Question]:
    return [
        Question(f"{x.name[:-4].replace('_', '-')}-{x.fault}", x.name, x.text,
                 cause=x.source.words if x.source else "", unknown=x.source is None,
                 shown=tuple(x.source.cause) if x.source else (), made=x.kind)
        for x in made
    ]  # fmt: skip


def is_shown(q: Question, causes: Sequence[dict], steps: Iterable[dict]) -> bool:
    """A right cause can be a guess. Then no step that it names has its signal."""
    named = causes[0]["evidence"] if causes else ()
    return any(name in f"{x['detail']}\n{x['text']}"
               for x in steps if x["id"] in named for name in q.shown)  # fmt: skip


def wanted(q: Question) -> str:
    if q.unknown:
        return "no cause with a high likelihood, because the recording does not show it"
    cause = [f"as the first cause: {q.cause.replace('|', ' / ')}"] if q.cause else []
    cause += [f"with a line of {q.file}"] if q.file else []
    return ", ".join([*cause, *q.words, *(f"{n:g}" for n, _ in q.numbers)])


@dataclass
class Tried:
    right: bool
    answer: str = ""
    causes: tuple[str, ...] = ()
    problem: str = ""  # why there is no answer
    steps: tuple[str, ...] = ()
    seconds: float = 0
    asked: int = 0  # tokens
    answered: int = 0
    shown: bool = False  # and the evidence has the signal of the cause
    unproved: int = 0  # numbers and names in the answer that are in no step
    back: int = 0  # how often it has asked the person back


def _add_user(in_team: bool = True) -> str:
    """One for each question, because the tokens are counted by person"""
    with session_scope() as s:
        about = {"tenant_id": "", "object_id": new_id(), "username": "benchmark"}
        user = User(id=new_id(), display_name="Benchmark", **about)
        s.add(user)
        s.flush()
        if in_team:
            s.add(TeamMember(team_id=WORKSPACE, user_id=user.id))
        return user.id


def ask(q: Question, with_code: bool = True, asks: bool = False) -> Tried:
    """As the browser does it, one step after the other"""
    user_id, start = _add_user(), time.monotonic()
    with session_scope() as s:
        user = s.get_one(User, user_id)
        m = s.scalars(select(Measurement).where(Measurement.filename == q.recording)).one()
        newest = select(CodeVersion.id).where(CodeVersion.version == examples.SOFTWARE_VERSION)
        code = s.scalar(newest) if q.file and with_code else None
        mode = asking.Mode.NEEDED if asks else asking.Mode.NEVER
        a = runs.start(s, user, m, q.text, "", [], [], None, None, [code] if code else [],
                        asks=mode)  # fmt: skip
        s.commit()
        analysis_id = a.id
        while a.state in (AnalysisState.RUNNING, AnalysisState.ASKING):
            if step := asking.waits(a.steps) if a.state == AnalysisState.ASKING else None:
                loop.answer(s, a, step["id"], [q.person or None] * len(step["questions"]))
            elif loop.advance(s, user, m, a, get_storage()):
                time.sleep(SOON)
            a = s.get_one(Analysis, analysis_id, populate_existing=True)
        said = a.result or {"summary": "", "causes": []}
        answer, causes = said["summary"], said["causes"]
        steps = tuple(f"{x['id']} {x['title']}: {x['detail']}".strip(": ") for x in a.steps)
        problem = a.error or ""
        back = sum(bool(x.get("questions")) for x in a.steps)
        sums = func.sum(AiUsageDay.prompt_tokens), func.sum(AiUsageDay.answer_tokens)
        tokens = s.execute(select(*sums).where(AiUsageDay.user_id == user_id)).one()
    right = not problem and is_right(q, answer, causes, with_code)
    told = tuple(f"{c['title']} ({c['likelihood']}): {c['why']}" for c in causes)
    seconds = time.monotonic() - start
    return Tried(
        right, answer, told, problem, steps, seconds, *(int(x or 0) for x in tokens),
        shown=right and is_shown(q, causes, a.steps), unproved=len(said.get("unproved", ())),
        back=back,
    )  # fmt: skip


def own_place(folder: Path) -> None:
    """Before anything reads the settings, so that the data of the server is never opened"""
    os.environ |= {"DATA_DIR": str(folder), "DATABASE_URL": f"sqlite:///{folder}/benchmark.db",
                   "JOB_BACKEND": "thread", "EXAMPLES": "true",
                   "AI_SOURCE_CODE": "server"}  # fmt: skip


def prepare(
    folder: Path, with_skills: bool = True, made: Sequence[benchmark_faults.Made] = ()
) -> None:
    """Reads the sample recordings and the source code"""
    software = examples.FOLDER / examples.SOFTWARE / SOFTWARE
    files = folder / "examples"
    files.mkdir()
    for x in examples.FOLDER.iterdir():
        if x.suffix in (".blf", ".dbc", *examples.NAMES):  # the videos would only take time
            (files / x.name).symlink_to(x.resolve())
    _broken_sensor(files)
    benchmark_faults.write(made, files / "vehicle.dbc", files, files)
    read(files, READING * (1 + len(made) / 10))
    _own_workspace(software, with_skills)


def read(files: Path, most: float) -> None:
    """All recordings of a folder, with the DBC file that is there. `most`: seconds"""
    examples.FOLDER = files
    examples.fill()
    names = {x.name for x in files.glob("*.blf")}
    until = time.monotonic() + most
    while True:
        with session_scope() as s:
            rows = s.execute(select(Measurement.filename, Measurement.status, Measurement.error))
            states = {name: (status, error) for name, status, error in rows}
        for name, (status, error) in states.items():
            if status == Status.FAILED:
                raise RuntimeError(f"{name} could not be read: {error}")
        if names and {n for n, x in states.items() if x[0] == Status.READY} == names:
            break
        if not names or not states or time.monotonic() > until:
            raise RuntimeError("The sample recordings could not be read.")
        time.sleep(SOON)


def _broken_sensor(files: Path) -> None:
    """The country road, where the sensor of one wheel says zero for a moment now and then"""
    wheels = cantools.database.load_file(files / "vehicle.dbc").get_message_by_name("WheelSpeeds")
    with can.Logger(files / SENSOR) as log, can.LogReader(files / "country_road.blf") as frames:
        start = None
        for x in frames:
            start = x.timestamp if start is None else start
            at = x.timestamp - start
            if x.arbitration_id == wheels.frame_id and any(a <= at < b for a, b in BROKEN):
                x.data = wheels.encode(wheels.decode(x.data) | {"WheelSpeedRR": 0})
            log.on_message_received(x)


def _own_workspace(software: Path, with_skills: bool) -> None:
    """As people have it: one of their team, with the recordings and the source code"""
    user_id = _add_user(in_team=False)
    with session_scope() as s:
        about = {"id": WORKSPACE, "tenant_id": "", "name": "Benchmark"}
        s.add(Team(**about, cost_center="0", quota_bytes=2**40, ai_way=AiWay.SERVER))
        s.flush()
        w = Workspace(**about, team_id=WORKSPACE, team_access=TeamAccess.EDIT)
        if not with_skills:
            w.skills_off = sorted(skills.built_in())
        s.add(w)
        s.flush()
        s.execute(update(Measurement).values(workspace_id=w.id))
        # The older one first, as people import them
        for folder, version in ((software.with_name(f"{SOFTWARE}-{OLDER}"), OLDER),
                                (software, examples.SOFTWARE_VERSION)):  # fmt: skip
            source_code.add_folder(
                s, get_storage(), w, s.get_one(User, user_id), folder, "Assist", version
            )


def stop_jobs() -> None:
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
    for i, cause in enumerate(x.causes, 1):
        print(f"    Cause {i}:  {' '.join(cause.split())[:400]}")
    for step in x.steps:
        print(f"      {step[:200]}")
    sys.stdout.flush()


def between(right: int, count: int) -> tuple[float, float]:
    """Where the real share is, with 95% (Wilson). With few questions, luck decides a lot."""
    z, p = 1.96, right / count
    middle, wide = (
        p + z * z / (2 * count),
        z * math.sqrt(p * (1 - p) / count + z * z / (4 * count * count)),
    )
    of = 1 + z * z / count
    return max((middle - wide) / of, 0), min((middle + wide) / of, 1)


def by_luck(better: int, worse: int) -> float:
    """How likely it is that two equal versions differ like this or more (McNemar, exact). Only
    questions that one of them had right and the other one wrong say something."""
    n, k = better + worse, min(better, worse)
    return min(2 * sum(math.comb(n, i) for i in range(k + 1)) / 2**n, 1) if n else 1.0


def compare(tried: dict[str, list[Tried]], before: Path) -> None:
    """Each question with the same one of the run before, the first try with the first one"""
    old = json.loads(before.read_text(encoding="utf-8"))
    pairs = [
        (x["right"], y.right)
        for name, of in tried.items()
        for x, y in zip(old["tried"].get(name, ()), of, strict=False)
    ]
    if not pairs:
        print(f"\n{before} has none of these questions.")
        return
    better, worse = pairs.count((False, True)), pairs.count((True, False))
    print(f"\nCompared with {before} ({old['about']}), {len(pairs)} answers:")
    print(f"  Right: {sum(x for x, _ in pairs)} before, {sum(y for _, y in pairs)} now. "
          f"{better} got better, {worse} got worse")  # fmt: skip
    luck = by_luck(better, worse)
    print(f"  Two equal versions would differ like this or more with {luck:.0%}. "
          + ("So it is a real difference." if luck < 0.05 else "So it can be luck. Ask more, for "
             "example with --made 60 or --repeat."))  # fmt: skip


def run(
    questions: list[Question],
    repeat: int,
    at_once: int,
    with_code: bool = True,
    save: Path | None = None,
    before: Path | None = None,
    asks: bool = False,
) -> int:
    print(f"Asking {len(questions)} questions{f' {repeat} times' if repeat > 1 else ''}\n")
    tried: dict[str, list[Tried]] = {q.name: [] for q in questions}
    start, in_a_row, every_question = time.monotonic(), 0, questions * repeat
    with ThreadPoolExecutor(at_once) as threads:
        tries = threads.map(lambda q: ask(q, with_code, asks), every_question)
        for q, x in zip(every_question, tries, strict=True):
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
    low, high = between(right, len(every))
    print(f"  With other questions of this kind, it would be between {low:.0%} and {high:.0%}")
    of_kind = {k: [x for q in questions if q.kind == k for x in tried[q.name]] for k in KINDS}
    if sum(bool(of) for of in of_kind.values()) > 1:
        for kind, of in of_kind.items():
            if of:
                print(f"  {KINDS[kind]}: {sum(x.right for x in of)} of {len(of)}")
    if of_kind["made"]:
        could = [x for q in questions if q.shown for x in tried[q.name]]
        shown = sum(x.shown for x in could)
        print(f"  Of a made fault, and shown by a step with its signal: {shown} of {len(could)}")
        for kind, about in benchmark_faults.HARD.items():
            if of := [x for q in questions if q.made == kind for x in tried[q.name]]:
                print(f"    {kind}, {about}: {sum(x.right for x in of)} of {len(of)}")
    if asks:
        for about, unclear in (("Asked back when the question was not clear", True),
                               ("Asked back although it was clear", False)):  # fmt: skip
            if of := [x for q in questions if bool(q.person) == unclear for x in tried[q.name]]:
                print(f"  {about}: {sum(bool(x.back) for x in of)} of {len(of)}")
    if unproved := sum(bool(x.unproved) for x in every):
        print(f"  With numbers or names that are in no step: {unproved} of {len(every)}")
    print(f"In all: {time.monotonic() - start:.0f} s, {_cost(every)}")
    if save:
        s = get_settings()
        about = f"{s.ai_model}, " + ("with" if s.ai_first_look else "without") + " first look, "
        about += f"{s.ai_corrections} corrections" + ", asks back" * asks
        kept = {name: [asdict(x) for x in of] for name, of in tried.items()}
        save.write_text(json.dumps({"about": about, "tried": kept}, indent=1), encoding="utf-8")
        print(f"Saved in {save}")
    if before:
        compare(tried, before)
    return 0


def main(given: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        prog="python -m app.benchmark_ai",
        description="Asks the AI questions about the sample recordings, and counts the right "
        "answers. This costs tokens: up to 20 requests to the AI for each question, and 24 with "
        "source code.",
    )
    p.add_argument("--list", action="store_true", help="show the questions and ask nothing")
    p.add_argument("--only", nargs="+", metavar="NAME", help="ask only these")
    p.add_argument("--kind", choices=KINDS,
                   help="only when and how much (find), causes (why), source code (code), made "
                   "faults (made), or unclear questions (ask)",
                   )  # fmt: skip
    p.add_argument("--without-code", action="store_true",
                   help="do not give the source code to the AI")  # fmt: skip
    p.add_argument("--without-skills", action="store_true",
                   help="do not give the skills that come with the tool to the AI")  # fmt: skip
    p.add_argument("--without-first-look", action="store_true",
                   help="the server does not look at the obvious places before the AI")  # fmt: skip
    p.add_argument("--without-corrections", action="store_true",
                   help="the first answer of the AI counts")  # fmt: skip
    p.add_argument("--made", type=int, default=0, metavar="N",
                   choices=range(benchmark_faults.MOST + 1),
                   help="also questions about N recordings with a made fault, up to "
                   f"{benchmark_faults.MOST}. They are the same each time")  # fmt: skip
    p.add_argument("--hard", type=int, default=0, metavar="N",
                   choices=range(benchmark_faults.MOST + 1),
                   help="the same with N harder faults, such as one that happens only once, or "
                   "whose cause is not in the recording")  # fmt: skip
    p.add_argument("--asks", action="store_true",
                   help="the AI can ask back. Also asks questions that are not clear, and counts "
                   "how often it asks back when it should, and when it should not")  # fmt: skip
    p.add_argument("--save", type=Path, metavar="FILE", help="keep the results, to compare them")
    p.add_argument("--compare", type=Path, metavar="FILE", help="with the results of another run")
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
    made = [*benchmark_faults.plan(x.made), *benchmark_faults.hard(x.hard)]
    every = [*QUESTIONS, *made_questions(made), *(UNCLEAR if x.asks else ())]
    if x.only and (wrong := set(x.only) - {q.name for q in every}):
        p.error(f"there is no question {', '.join(sorted(wrong))}. --list shows them")
    if x.compare and not x.compare.is_file():
        p.error(f"there is no file {x.compare}")
    questions = [q for q in every if (not x.only or q.name in x.only) and x.kind in (None, q.kind)]
    if not questions:
        needs = {"made": " without --made or --hard", "ask": " without --asks"}
        p.error("no question is of this kind" + needs.get(x.kind, ""))
    asked = {q.recording for q in questions}
    made = [y for y in made if y.name in asked]
    if x.list:
        for q in questions:
            print(f"{q.name:<16} {q.recording:<18} {q.text} Wanted: {wanted(q)}")
        return 0
    with tempfile.TemporaryDirectory(prefix="meadas-", ignore_cleanup_errors=True) as name:
        folder = Path(name)
        own_place(folder)
        if x.model:
            os.environ["AI_MODEL"] = x.model
        if x.without_first_look:
            os.environ["AI_FIRST_LOOK"] = "false"
        if x.without_corrections:
            os.environ["AI_CORRECTIONS"] = "0"
        s = get_settings()
        if s.data_dir != folder:
            raise RuntimeError("The settings were read too early.")
        try:
            s.check_ai()
            if not ai_tokens.of_server():
                raise RuntimeError("No AI is set up: AI_BASE_URL and AI_MODEL are empty.")
            print(f"Model: {s.ai_model}\nReading the sample recordings", flush=True)
            Base.metadata.create_all(get_engine())
            try:
                prepare(folder, not x.without_skills, made)
                with_code = not x.without_code
                return run(questions, x.repeat, x.at_once, with_code, x.save, x.compare,
                           x.asks)  # fmt: skip
            finally:
                stop_jobs()
        except (RuntimeError, ServiceError) as e:
            print(f"FAILED: {e}")
            return 1


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING, format="  %(message)s", stream=sys.stdout)
    sys.exit(main())
