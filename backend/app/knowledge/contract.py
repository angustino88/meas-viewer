"""What the knowledge gives to those who ask it, such as the assistant.

Only plain data: no session of the database and no rows of its tables. So who asks does not have to
change when the answers come from another program one day, see docs/design/agent-platform.md. What
is here are the forms of the answers, and functions that need nothing but them. The questions are
in library.py.
"""

import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime

from app.domain.models import FixResult, KnowledgeKind

PREFIX = "hub-"  # before the ID of an entry of another team, wherever both can be meant

# What is typed in, by its kind, and how it is called in the text
FIELDS = {
    KnowledgeKind.CASE: {
        "symptom": "Symptom", "cause": "Cause", "proof": "How it was proved",
        "not_it": "What it was not", "fix": "Fix", "lesson": "Lesson learned",
    },
    KnowledgeKind.RULE: {"text": ""},
    KnowledgeKind.TERM: {"text": ""},
    KnowledgeKind.SKILL: {
        "when": "When to use it", "needs": "What it needs", "steps": "How to do it",
        "decide": "How to decide", "avoid": "What to watch out for",
    },
}  # fmt: skip


# To the AI: what a person has said about a fix
BECAME = {
    FixResult.WORKED: "worked", FixResult.FAILED: "did not work",
    FixResult.BACK: "seemed to work, but the problem came back",
}  # fmt: skip


@dataclass(frozen=True)
class Scope:
    """Where to look. `domain`: whose passages come first. `without`: the recording whose cases may
    not be told, because in a test they would be the answer"""

    tags: Sequence[str] = ()
    domain: str = ""
    without: str | None = None


@dataclass(frozen=True)
class Attempt:
    """What became of the fix of a case in one workspace. Nobody is told in which one."""

    id: str
    result: FixResult
    where: str  # the vehicle, the version and the conditions
    done: str  # empty: what the case says. Else what was done instead
    at: datetime
    own: bool  # by the team that has written the case
    mine: bool  # by the workspace that reads it
    earlier: bool  # about an earlier text of the case
    hidden: bool  # its text stays in its workspace


@dataclass(frozen=True)
class Team:
    """Of an entry of another team: how much it is worth, and never who has written it"""

    validation: str
    labels: Sequence[str]
    right: bool | None = None  # what an expert says about it, and None without one
    scope: str = ""  # where it is right, or what is wrong
    solved: int = 0  # other teams whose problem the fix has solved, and where it has not
    unsolved: int = 0
    useful: int = 0
    failed: int = 0


@dataclass(frozen=True)
class Passage:
    """`part` and `page`: where it is in the entry. `what`: it is a chapter, a ticket or a
    requirement, whose ID or name is the heading. `state` and `valid`: of a requirement"""

    id: str
    kind: str
    title: str
    text: str
    part: int
    page: int | None = None
    heading: str = ""
    what: str = "chapter"
    made_for: str = ""  # the domain and the tags, as they are told behind the title
    trust: str = ""  # what to know about where it is from
    state: str | None = None
    valid: bool = False
    unsure: bool = False  # it only means about the same, and can be something else
    doubts: Sequence[str] = ()  # what contradicts it
    team: Team | None = None  # None: it is of this workspace


@dataclass(frozen=True)
class Case:
    """All of a solved case that this person may know. One of another team only has its published
    `passages`, and neither texts by their names nor steps."""

    id: str
    title: str
    kind: str = KnowledgeKind.CASE
    made_for: str = ""
    trust: str = ""
    tags: Sequence[str] = ()
    domain: str | None = None
    changed: datetime | None = None
    texts: Mapping[str, str] = field(default_factory=dict)  # by the names in FIELDS
    passages: Sequence[str] = ()
    tickets: Sequence[str] = ()
    changes: Sequence[str] = ()  # links to what was changed in the source code
    recording: str | None = None  # from which it is
    pattern: dict | None = None
    evidence: dict | None = None
    doubts: Sequence[str] = ()
    alike: Sequence[str] = ()  # what others there are about this problem or with its symptoms
    code: str = ""  # what was changed, only for who may see it
    attempts: Sequence[Attempt] = ()  # what became of the fix, the last one first
    came_back: bool = False  # the problem, and nobody has looked at the case since
    team: Team | None = None


@dataclass(frozen=True)
class Read:
    """`others`: cases of other teams with the same title, by their IDs. Without `case`, one of
    them has to be chosen. `withdrawn`: there was one of another team with this ID, or never one"""

    case: Case | None = None
    others: Mapping[str, Team] = field(default_factory=dict)
    withdrawn: bool = False


@dataclass(frozen=True)
class Requirement:
    id: str
    text: str
    entry: str
    title: str
    part: int  # its first passage
    state: str | None  # rejected, draft or None
    valid: bool  # its status does not sound so, but people have said it


# ---------------------------------------------------------------- domains

GENERAL = "General"  # for all of them, or not clear. It is always there
# To the AI: how it says which domain something belongs to
TOLD = """the one of the listed domains in which the problem is noticed, exactly as it is \
written there, because there somebody looks for it the next time. The cause can be somewhere \
else. Names of signals and trouble codes help: P is for the powertrain, C for the chassis, B for \
the body, and U for the network. Empty if it is not clear, or if no domains are listed."""


def known(name: str | None, there: Iterable[str]) -> str | None:
    """As it is in the list. None: it is not, for example because it was renamed meanwhile."""
    wanted = " ".join((name or "").split()).casefold()
    return next((x for x in there if x.casefold() == wanted), None)


def pick(name: str | None, there: Iterable[str]) -> str:
    """What the AI has said. If it is not sure, the entry is for all of them."""
    return known(name, there) or GENERAL


def told(there: Sequence[str]) -> str:
    """For the AI. Without a list there is nothing to choose."""
    return f"Domains of the knowledge: {'; '.join(there)}." if len(there) > 1 else ""


# ---------------------------------------------------------------- texts of cases

# A trouble code: P0301, or P0301-00 with the kind of the fault
CODE = re.compile(r"\b[PCBU][0-3][0-9A-F]{3}(?:-?[0-9A-F]{2})?\b")
# Before a fix that nobody has confirmed, see collecting.py
NOT_CONFIRMED = "Proposed by the assistant, not confirmed:"
# What comes after this line in a step of the assistant is only for people who may see source code.
BEGINS = "The code of the fix. Only people who can edit the workspace see it:"


def without_code(steps: list[dict], may: Callable[[str], bool] = lambda _: False) -> list[dict]:
    """The steps of the assistant without the code of those cases that `may` says no to. Without
    it, for everybody."""
    found = []
    for x in steps:
        if (case := x.get("fix")) and not may(case):
            x = x | {"text": x["text"].partition(BEGINS)[0].rstrip(), "fix": None}
        found.append(x)
    return found
