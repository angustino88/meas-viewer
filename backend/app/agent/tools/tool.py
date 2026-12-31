"""How a tool is defined: everything about it is in one place."""

import re
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum

from app.agent.context import Context
from app.agent.forms import AnyAction
from app.agent.results import Result
from app.agent.words import seconds, to_ns
from app.services.errors import ServiceError


class Needs(StrEnum):
    """What has to be there, so that the AI is told of a tool at all"""

    NOTHING = "nothing"
    PERSON = "person"  # who can answer
    SKILLS = "skills"
    KNOWLEDGE = "knowledge"  # not again if there is nothing in it
    REQUIREMENTS = "requirements"
    FILES = "files"  # several in the window
    CODE = "code"


@dataclass(frozen=True)
class Given:
    """What a tool gets besides the fields that the AI has filled in: its times in ns, how long the
    result can be, and the other tools that are possible"""

    x: AnyAction
    start: int
    end: int
    least: int
    most_letters: int
    actions: Callable[[], dict[str, str]]  # by their titles

    def moment(self) -> int:
        if self.x.start_s is None:
            raise ServiceError(400, "This action needs `start_s`, the moment to look at.")
        return self.start


def _nothing(ctx: Context, x: AnyAction, given: Given) -> Result:
    raise ServiceError(400, f"There is no action “{x.action[:40]}”.")


@dataclass(frozen=True)
class Tool:
    """All about one thing that the assistant can do. The name is in the answers that people have
    kept, so it never changes."""

    name: str
    title: str  # for people
    tells: str = ""  # to the AI: which fields it uses, and what it is good for
    run: Callable[[Context, AnyAction, Given], Result] = _nothing
    needs: Needs = Needs.NOTHING
    # What a step has asked for, in words for people. None: see `describe`
    detail: Callable[[Context, AnyAction], str] | None = None
    # Of these words
    of_a_time: bool = False  # `start_s` and `end_s` are in them
    with_text: bool = False
    cause: bool = False  # its text is one, and the conditions are the effect


def the_text(ctx: Context, x: AnyAction) -> str:
    return x.text


def _name(ctx: Context, short: str) -> str:
    try:
        return ctx.signal(short).name
    except ServiceError:
        return short


def with_names(ctx: Context, text: str) -> str:
    return re.sub(r"\bS\d+\b", lambda x: _name(ctx, x[0]), text)


def describe(tool: Tool, ctx: Context, x: AnyAction) -> str:
    """What a step has asked for, in words for the user"""
    if tool.detail:
        return tool.detail(ctx, x)
    parts = []
    if x.conditions:
        word = " and " if x.match == "all" else " or "
        conditions = (f"{_name(ctx, c.signal)} {c.operator} {with_names(ctx, c.value)}".strip()
                      for c in x.conditions)  # fmt: skip
        of = f"{with_names(ctx, x.text)} as the cause of " if tool.cause else ""
        parts.append(of + word.join(conditions))
    if x.signals:
        parts.append(", ".join(_name(ctx, y) for y in x.signals))
    if tool.with_text and x.text.strip():
        parts.append(x.text.strip())
    if tool.of_a_time and (x.start_s is not None or x.end_s is not None):
        end = "the end" if x.end_s is None else seconds(to_ns(x.end_s, 0))
        parts.append(f"{seconds(to_ns(x.start_s, 0))} to {end}")
    return "; ".join(parts)
