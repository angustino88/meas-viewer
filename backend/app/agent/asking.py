"""The assistant asks back: when a question can mean different things, or when only a person knows
what decides where to look.

It is a step like the others, but a person gives the result. So the AI gets each question and its
answer once, and the text that it gets still only grows at its end. The analysis has the state
ASKING meanwhile, and nobody works on it. After WAIT it goes on without an answer, because people go
home, and an answer with a written assumption is better than none.

What a person says is no evidence: it says where to look, and the recording has to show it.
"""

import re
from collections.abc import Sequence
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any

from app.domain.models import utcnow

ACTION = "ask_user"
WAIT = timedelta(minutes=10)
AT_ONCE = 3  # questions, when it asks only if it is needed. More than one round disturbs
ROUNDS = 6  # each with one question, when the user wants to be asked first
EARLY = 4  # own steps of the AI. After these, an answer would come too late to change much
MOST_CHOICES = 5
MOST_LETTERS = 300  # of a question and its reason
MOST_OF_CHOICE = 80
MOST_ANSWER = 1000  # letters
_LEFT_OUT = re.compile(
    r"(i (do not|don['’]t) know|not sure|unknown|other|others|something else|none of these)\W*",
    re.IGNORECASE,
)  # which the form always has


class Mode(StrEnum):
    NEEDED = "needed"
    FIRST = "first"  # until the problem is clear, one question after the other
    NEVER = "never"


_HOW = """\
- Ask only if the question can mean different things, or if something that only a person knows \
decides where to look: which of several events is meant, what should have happened, a limit that \
neither the question nor the knowledge has, what the driver has noticed, whether a part or the \
software was changed before, or whether other vehicles have it too.
- Never ask what the recording or another action can tell. Look there. Never ask whether you \
should go on, and not what the question says already. If you would do the same after each answer, \
do not ask.
- Write in the language of the question, short and in simple words, with the names of signals and \
never S1. Use what the steps have shown: "ACC_Status has gone off at 12.3 s and at 47.1 s. Which \
one do you mean?"
- `choices` are the answers that are really possible, such as "At 12.3 s". The user can always \
write something else or say that they do not know, so leave these out.
- What the user says is the result of this step. A person has said it, and nobody has measured it. \
It says what to look for, so check it in the recording where this is possible. It is never \
evidence for a cause.
- If they do not know, or if nobody answers, go on with what is most likely. Do not ask again."""

_NEEDED = f"""

You can ask the user back, once and before most of the work. One more action:
- {ACTION}: `questions`, at most {AT_ONCE}, each with its `question`, `why` that says what depends \
on the answer, and up to {MOST_CHOICES} `choices` to click. It does not cost one of your actions.
How to ask:
- Most questions are clear enough. Then do not ask, because it costs the time of a person.
- Ask before you search for causes: a wrong start costs all of your actions. If you do not know \
yet which events there are, search for them first, and then ask which one is meant.
{_HOW}"""

_FIRST = f"""

The user wants you to ask until the problem is clear, before you look for the cause. One more \
action:
- {ACTION}: `questions` with one question, its `why` that says what depends on the answer, and up \
to {MOST_CHOICES} `choices` to click. It does not cost one of your actions. You can do this up to \
{ROUNDS} times.
How to ask:
- Always ask what changes your work the most. The next question depends on the last answer.
- What helps most often: what exactly was wrong and what should have happened, when and how often, \
under which conditions, what was changed before, what was checked already, and what the user needs \
the answer for.
- You can search for signals and events in between, to ask about what is really there. But after \
{EARLY} such actions, you cannot ask any more.
- As soon as the problem is clear, stop asking and work.
{_HOW}"""

RULES = {Mode.NEEDED: _NEEDED, Mode.FIRST: _FIRST, Mode.NEVER: ""}

WRITE = f"""

You have asked the user back with {ACTION}.
- What they have answered decides what the question means, so answer this.
- When a cause relies on something that they have said, `why` says so, such as "as you have said". \
Name the step with the measured result as its evidence, never the one with the question.
- What nobody has answered, and what you have taken for granted instead, belongs into `assumed`."""


def mode_of(context: dict, testing: bool) -> Mode:
    """Of older questions, and in tests, where nobody is there to answer: never"""
    return Mode.NEVER if testing else Mode(context.get("asking", Mode.NEVER))


def rounds(steps: Sequence[dict]) -> list[dict]:
    return [x for x in steps if x["action"] == ACTION]


def _own(steps: Sequence[dict], at_first: Sequence[str]) -> int:
    return sum(not x.get("given") and x["action"] not in at_first for x in steps)


def possible(mode: Mode, steps: Sequence[dict], at_first: Sequence[str]) -> bool:
    """Whether the AI can ask now. `at_first`: what does not count as its own steps"""
    before = rounds(steps)
    if mode == Mode.NEVER or any(x.get("skipped") for x in before):
        return False
    if mode == Mode.NEEDED:
        return not before
    return len(before) < ROUNDS and _own(steps, at_first) < EARLY


def must(mode: Mode, steps: Sequence[dict], at_first: Sequence[str]) -> bool:
    """Who has chosen to be asked first is asked. AIs hardly ever do it by themselves."""
    return mode == Mode.FIRST and not rounds(steps) and not _own(steps, at_first)


def now(mode: Mode, steps: Sequence[dict], at_first: Sequence[str]) -> list[str]:
    """What the end of the message says about it, because it changes with the steps"""
    if mode == Mode.NEVER:
        return []
    if not possible(mode, steps, at_first):
        return ["You cannot ask the user any more."]
    if must(mode, steps, at_first):
        return [f"Begin with {ACTION}, because the user wants to be asked first."]
    if mode == Mode.FIRST:
        return [f"You have asked {len(rounds(steps))} of at most {ROUNDS} questions."]
    return []


def questions(given: Sequence[Any], mode: Mode, clean) -> list[dict]:
    """What the AI wants to know, as people see it. `clean`: puts the names of signals into it"""
    found = []
    for x in given:
        if not (text := clean(x.question, MOST_LETTERS)):
            continue
        choices = [clean(y, MOST_OF_CHOICE) for y in x.choices]
        choices = [y for y in dict.fromkeys(choices) if y and not _LEFT_OUT.fullmatch(y)]
        found.append({"question": text, "why": clean(x.why, MOST_LETTERS), "answer": None,
                      "choices": choices[:MOST_CHOICES]})  # fmt: skip
    return found[: 1 if mode == Mode.FIRST else AT_ONCE]


def ask(step: dict, found: list[dict]) -> bool:
    """Puts the questions into the step. Returns False if there is none, so nobody has to answer."""
    step["questions"] = found
    if not found:
        step |= {"state": "done", "text": "There was no question in `questions`. Go on without."}
        return False
    again(step)
    return True


def again(step: dict) -> None:
    """The time to answer begins now."""
    step["until"] = (utcnow() + WAIT).isoformat()


def waits(steps: Sequence[dict]) -> dict | None:
    """The step to which a person can still give the answers"""
    last = steps[-1] if steps else None
    return last if last and last["action"] == ACTION and last["state"] == "waiting" else None


def overdue(step: dict) -> bool:
    return utcnow() >= datetime.fromisoformat(step["until"])


def answered(step: dict, answers: Sequence[str | None]) -> dict:
    """The step with its result. None or an empty text: the person does not know."""
    said = [(x or "").strip()[:MOST_ANSWER] for x in answers]
    asked = [x | {"answer": y} for x, y in zip(step["questions"], said, strict=True)]
    lines = ["The user has answered. They have said it, and nobody has measured it."]
    for n, x in enumerate(asked, 1):
        lines.append(f"{n}. {x['question']}\n   Answer: {x['answer'] or 'They do not know.'}")
    known = sum(map(bool, said))
    detail = f"{known} of {len(asked)} answered" if len(asked) > 1 else (
        "answered" if known else "not known")  # fmt: skip
    return step | {"state": "done", "memo": {}, "questions": asked, "detail": detail,
                   "text": "\n".join(lines)}  # fmt: skip


def left(step: dict, late: bool) -> dict:
    """Nobody has answered. `late`: the time is over. Else the user wants it to go on without."""
    why = "Nobody has answered in time." if late else "The user wants you to go on without this."
    lines = [f"{why} Go on with what is most likely, and write into `assumed` of the report what "
             "you have taken for granted. The questions were:"]  # fmt: skip
    lines += [f"{n}. {x['question']}" for n, x in enumerate(step["questions"], 1)]
    return step | {"state": "done", "memo": {}, "detail": "not answered", "skipped": True,
                   "text": "\n".join(lines)}  # fmt: skip


def said(steps: Sequence[dict]) -> str:
    """Only what people have answered, for example to find the time that they mean"""
    return "\n".join(y["answer"] for x in rounds(steps) for y in x.get("questions", ())
                     if y["answer"])  # fmt: skip


def open_ones(steps: Sequence[dict]) -> list[str]:
    """The questions that nobody has answered"""
    return [y["question"] for x in rounds(steps) if x.get("skipped") for y in x["questions"]]
