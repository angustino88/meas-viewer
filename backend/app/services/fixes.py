"""The code of a fix: what the pull request or the commit of a ticket has changed, see
ticket_changes.py. It stays with the case that somebody has kept.

It has vectors as the passages of the knowledge have, so a question also finds the case when only
the code or the message of a commit fits to it. The names in the changed lines are among the words
of the case. The code itself is in a table of its own, because source code is more confidential than
a case: only who can edit the workspace sees it, and it only goes to the AI if AI_SOURCE_CODE allows
that. Others find the case, but not the lines.
"""

import re
from collections.abc import Callable, Iterable, Sequence

from sqlalchemy import delete, insert, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.domain.models import CaseFix, Knowledge, User
from app.processing import names
from app.services import source_code
from app.services.errors import ServiceError

LONGEST = 1_500  # letters of a passage. The model reads 512 tokens
MOST_PASSAGES = 60  # of a case
MOST_NAMES = 80  # in the words of a case
MOST_TOLD = 8_000  # letters for the AI
MOST_READ = 1_200  # letters of a passage that become a vector

# What comes after this line in a step of the assistant is only for people who may see source code.
BEGINS = "The code of the fix. Only people who can edit the workspace see it:"

_NAME = re.compile(r"[A-Za-z_]\w{2,79}")
_COMMENT = re.compile(r"/\*(.*?)(?:\*/|\Z)|//([^\n]*)", re.DOTALL)


def pieces(changes: Iterable) -> list[dict]:
    """Of `ticket_changes.Change`: the messages of the commits, and the lines of each file"""
    found = []
    for x in changes:
        for path, text in [("", x.messages), *x.code.items()]:
            of = {"name": x.name[:200], "path": path}
            found += [of | {"text": y} for y in _cut(text)]
    return found[:MOST_PASSAGES]


def _cut(text: str) -> list[str]:
    """Between lines, and best where another part of the file begins"""
    found, now = [], ""
    for line in text.replace("\0", "").split("\n"):
        line = line[:LONGEST]
        if now and (len(now) + len(line) >= LONGEST or line.startswith("@@")):
            found.append(now)
            now = ""
        now += f"{line}\n"
    return [y for x in [*found, now] if (y := x.strip("\n")).strip()]


def save(s: Session, case_id: str, rows: Sequence[dict]) -> None:
    s.execute(delete(CaseFix).where(CaseFix.case_id == case_id))
    if rows:
        s.execute(insert(CaseFix), [{"case_id": case_id, "number": n} | x
                                    for n, x in enumerate(rows)])  # fmt: skip


def of_case(s: Session, case_id: str) -> list[CaseFix]:
    return list(s.scalars(select(CaseFix).where(CaseFix.case_id == case_id)
                          .order_by(CaseFix.number)))  # fmt: skip


# ---------------------------------------------------------------- the search


def meaning(path: str, text: str) -> str:
    """What becomes a vector. The model knows words and not code: in a test with 2,404 functions in
    C, it found the right one for 50 % of the questions about what it does among the first five
    with the names in single words, and for 41 % with the code as it is."""
    if not path:
        return text[:MOST_READ]
    comments = " ".join(" ".join(x) for x in _COMMENT.findall(text))
    each = _NAME.findall(_COMMENT.sub(" ", text))
    each = dict.fromkeys(" ".join(names.split_words(x)) for x in each)
    file = " ".join(names.split_words(path.rpartition("/")[2].rpartition(".")[0]))
    said = " ".join(re.sub(r"(?m)^[-+ ]|[*/]", " ", comments).split())
    return f"{file}. {said[:500]}. {', '.join(filter(None, each))}"[:MOST_READ]


def words(s: Session, case_id: str) -> str:
    """The names in the changed lines, with which a search finds the case too: Temp_Valid, but not
    `return`"""
    found: dict[str, None] = {}
    for x in of_case(s, case_id):
        lines = x.text.split("\n")
        changed = [y for y in lines if y[:1] in ("+", "-")] if x.path else lines
        for name in _NAME.findall(_COMMENT.sub(" ", "\n".join(changed))):
            if re.search(r"_|[a-z][A-Z]|\d", name.strip("_")):
                found[name] = None
    return " ".join(list(found)[:MOST_NAMES])


# ---------------------------------------------------------------- who may see it


def may_see(s: Session, user: User | None, case_id: str) -> bool:
    """As with imported source code: who can edit the workspace of the case"""
    x = s.get(Knowledge, case_id) if user else None
    return x is not None and source_code.can_read(s, user, x.workspace_id)


def may_send(s: Session, user: User | None, case_id: str) -> bool:
    """Whether it can go to the AI of this user"""
    if not may_see(s, user, case_id):
        return False
    try:
        source_code.check_for_ai(user)
    except ServiceError:
        return False
    return True


def told(s: Session, user: User | None, case: Knowledge) -> str:
    """For the AI, or nothing"""
    if not may_send(s, user, case.id):
        return ""
    lines, before = [], None
    for x in of_case(s, case.id):
        if (x.name, x.path) != before:
            lines.append(f"{x.name}, {x.path or 'messages of its commits'}:")
        before = x.name, x.path
        lines.append(x.text)
    if not lines:
        return ""
    text = "\n".join(lines)
    most = min(MOST_TOLD, get_settings().ai_list_chars // 4)
    text = text if len(text) <= most else f"{text[:most]}\n… (cut off, because it is too long)"
    return (
        f"{BEGINS}\nLines with - were there before, and lines with + are new. It is the software "
        f"of that case, which can be another one than in this vehicle.\n{text}"
    )


def without_code(steps: list[dict], may: Callable[[str], bool] = lambda _: False) -> list[dict]:
    """The steps of the assistant without the code of those cases that `may` says no to. Without
    it, for everybody."""
    found = []
    for x in steps:
        if (case := x.get("fix")) and not may(case):
            x = x | {"text": x["text"].partition(BEGINS)[0].rstrip(), "fix": None}
        found.append(x)
    return found
