"""Skills of the assistant: methods for one kind of problem, such as how to find out why a control
unit has set a state. Each says when to use it, what it needs, the steps, and how to decide.

Some come with Meadas, as files in app/skills. A workspace can switch each of them off, or use an
own version of it. Others are entries of its knowledge: whoever can edit the workspace writes them.

The AI only knows the titles and when to use each. The one that it chooses is sent completely. A
skill says what to do, so it is the only text of people, besides the question, that the AI follows.
It cannot do more with it than without it: the AI can only choose from its steps, and none of them
writes anything. And it is no evidence, because it says nothing about the recording.
"""

import json
import re
from collections import Counter
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from enum import StrEnum
from functools import cache
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.domain.models import (
    Analysis,
    AnalysisState,
    KeptAnalysis,
    Knowledge,
    KnowledgeKind,
    Measurement,
    Outcome,
    Workspace,
)
from app.services import domains, knowledge
from app.services.errors import ServiceError
from app.services.folders import clean_tags

FOLDER = Path(__file__).parents[1] / "skills"
FIELDS = knowledge.FIELDS[KnowledgeKind.SKILL]
RECORDING, CODE = "recording", "code"  # what it is about. The latter needs source code
AREAS = (RECORDING, CODE)
MOST = 50  # own ones of a workspace, because the AI is told all of them with each step
MOST_LETTERS = 6000  # of one, because it is sent with each step after it was chosen
MOST_WHEN = 400  # letters that say when to use it
MOST_AT_ONCE = 3  # in one question
MOST_TITLE = 200  # letters
MOST_BYTES = 100_000  # of a file


class State(StrEnum):
    ON = "on"  # the assistant can choose it
    DRAFT = "draft"  # only when a person chooses it for a question
    OUTDATED = "outdated"
    OFF = "off"  # comes with Meadas, and this workspace does not want it
    REPLACED = "replaced"  # comes with Meadas, and this workspace has an own version of it


NOT_USED = (State.OUTDATED, State.OFF)  # also not when a person wants to choose it


@dataclass(frozen=True)
class Skill:
    id: str  # of the entry in the knowledge, or the name of the file
    title: str
    area: str
    texts: Mapping[str, str]  # by the names in FIELDS
    tags: Sequence[str] = ()
    domain: str | None = None
    state: State = State.ON
    replaces: str | None = None  # the name of the one that comes with Meadas
    entry: Knowledge | None = field(default=None, compare=False)  # None: comes with Meadas


# ---------------------------------------------------------------- which ones there are


@cache
def built_in() -> dict[str, Skill]:
    return {x.stem: replace(read(x.read_text("utf-8")), id=x.stem) for x in _files()}


def _files() -> list[Path]:
    return sorted(FOLDER.glob("*.md"))


def _own(s: Session, workspace_id: str) -> list[Skill]:
    rows = s.scalars(
        select(Knowledge)
        .where(Knowledge.workspace_id == workspace_id, Knowledge.kind == KnowledgeKind.SKILL)
        .options(joinedload(Knowledge.added_by))
        .order_by(func.lower(Knowledge.title), Knowledge.id)
    )
    return [of_entry(x) for x in rows]


def of_entry(x: Knowledge) -> Skill:
    of = x.details
    state = State.OUTDATED if x.outdated else State.DRAFT if of.get("draft") else State.ON
    return Skill(
        x.id, x.title, of.get("area", RECORDING), {k: of.get(k, "") for k in FIELDS}, x.tags,
        x.domain, state, of.get("replaces"), x,
    )  # fmt: skip


def listed(s: Session, workspace_id: str | None) -> list[Skill]:
    """All of them with their states, the own ones first. None: this person may not see what the
    workspace has, so there are only those that come with Meadas."""
    own = _own(s, workspace_id) if workspace_id else []
    off = s.get_one(Workspace, workspace_id).skills_off or () if workspace_id else ()
    replaced = {x.replaces for x in own if x.state == State.ON}

    def state(name: str) -> State:
        return State.REPLACED if name in replaced else State.OFF if name in off else State.ON

    return [*own, *(replace(x, state=state(x.id)) for x in built_in().values())]


def for_question(
    s: Session, workspace_id: str | None, tags: Iterable[str], code: bool, chosen: str | None = None
) -> list[Skill]:
    """Those that the AI can choose. As with the rest of the knowledge, those with other tags are
    left out. `code`: there is source code. `chosen`: a person wants this one, also a draft."""
    wanted, every = list(tags), listed(s, workspace_id)
    own = [
        x
        for x in every
        if x.entry and x.state == State.ON and (not x.tags or knowledge.fits(x.tags, wanted))
    ]
    # An own version for another vehicle does not replace anything here.
    replaced = {x.replaces for x in own}
    others = [x for x in every if not x.entry and x.state != State.OFF and x.id not in replaced]
    first = [x for x in every if x.id == chosen and x.state not in NOT_USED]
    fit = [x for x in [*own, *others] if x.id != chosen]
    return [x for x in [*first, *fit] if code or x.area != CODE]


def choose(s: Session, workspace_id: str | None, skill_id: str, code: bool) -> Skill:
    """That a person has chosen for a question"""
    x = next((x for x in listed(s, workspace_id) if x.id == skill_id), None)
    if x is None or x.state in NOT_USED:
        raise ServiceError(409, "This skill is not used in this workspace any more. Choose another "
                                "one.")  # fmt: skip
    if x.area == CODE and not code:
        raise ServiceError(400, f"The skill “{x.title}” needs source code. Choose it too.")
    return x


def called(there: Iterable[Skill], text: str) -> Skill | None:
    """The one with this ID or title. Small models do not always copy a title exactly."""
    wanted = " ".join(text.split()).strip(" “”\"'").casefold()
    if not wanted:
        return None
    every = [(x.title.casefold(), x) for x in there]
    same = (x for title, x in every if wanted in (x.id, title))
    near = (x for title, x in every if title in wanted or wanted in title)
    return next(same, None) or next(near, None)


def switch(w: Workspace, name: str, on: bool) -> None:
    """Whether the assistant can choose one that comes with Meadas"""
    if name not in built_in():
        raise ServiceError(404, "There is no such skill.")
    # Without those that a later version of Meadas does not have any more
    off = {x for x in w.skills_off or () if x in built_in()} - {name}
    w.skills_off = sorted(off if on else off | {name}) or None


# ---------------------------------------------------------------- what the AI is told


def told(there: Iterable[Skill], used: Collection[str]) -> list[str]:
    """`used`: these are in the question completely. Of the others, their titles are enough then:
    the list is in every question, and few analyses need a second one."""
    left = [x for x in there if x.id not in used]
    if not left:
        return []
    if used:
        titles = ", ".join(f"“{x.title}”{_for(x)}" for x in left)
        return [f"Other skills, of which use_skill gives all: {titles}"]
    lines = [f"- “{x.title}”{_for(x)}: {x.texts['when']}" for x in left]
    return ["Skills, each with when to use it. use_skill gives all of one:", *lines]


def whole(x: Skill, actions: Mapping[str, str]) -> str:
    """`actions`: what the AI can do here, by the titles that people know from the steps"""
    parts = [f"{name}: {x.texts[key]}" if key == "when" else f"{name}:\n{x.texts[key]}"
             for key, name in FIELDS.items() if x.texts[key]]  # fmt: skip
    text = "\n\n".join([f"Skill “{x.title}”{_for(x)}", *parts])
    named = [f"“{title}” is {name}" for title, name in actions.items() if title in text]
    return f"{text}\n\nActions in it: {', '.join(named)}." if named else text


def _for(x: Skill) -> str:
    return knowledge.made_for(x.entry) if x.entry else ""


def used(steps: Iterable[dict]) -> list[str]:
    """The IDs of the skills that these steps have got. A step of the archive has no action."""
    found = (y for x in steps for y in x.get("sources", ()))
    return list(dict.fromkeys(y["id"] for y in found if y["kind"] == KnowledgeKind.SKILL))


# ---------------------------------------------------------------- what people write


def details(
    s: Session,
    workspace_id: str,
    texts: Mapping[str, str],
    area: str,
    draft: bool,
    replaces: str | None,
    x: Knowledge | None = None,
) -> dict:
    """What an entry has besides its texts, when it is a skill. `x`: that is changed"""
    letters = sum(len(texts[k].strip()) for k in FIELDS)
    if letters > MOST_LETTERS:
        raise ServiceError(
            400,
            f"A skill can have {MOST_LETTERS:,} letters, because the AI reads all of it with each "
            f"step. This one has {letters:,}. Write it shorter, or make two of it.",
        )
    if len(texts["when"].strip()) > MOST_WHEN:
        raise ServiceError(400, f"Say in {MOST_WHEN} letters when to use it. The AI chooses by it.")
    here = Knowledge.workspace_id == workspace_id, Knowledge.kind == KnowledgeKind.SKILL
    if x is None and s.scalar(select(func.count()).where(*here)) >= MOST:
        raise ServiceError(409, f"A workspace can have {MOST} own skills. Delete one first.")
    # Another version of Meadas can have had it.
    known = replaces if replaces in built_in() else None
    return {"area": area, "draft": draft, "replaces": known}


def add_file(s: Session, workspace_id: str, user_id: str, content: bytes) -> Knowledge:
    """A draft, because nobody here has read it yet"""
    if len(content) > MOST_BYTES:
        raise ServiceError(413, f"The file of a skill can have {MOST_BYTES // 1000} kB.")
    try:
        x = read(content.decode("utf-8-sig"))
    except UnicodeDecodeError as e:
        raise ServiceError(400, "This is no text file (UTF-8).") from e
    more = details(s, workspace_id, x.texts, x.area, True, x.replaces)
    return knowledge.save(
        s, workspace_id, user_id, KnowledgeKind.SKILL, x.title[:MOST_TITLE], dict(x.texts),
        tags=x.tags, domain=domains.known(x.domain, domains.listed(s, workspace_id)), more=more,
    )  # fmt: skip


@dataclass
class Usage:
    answers: int = 0  # that have used it
    solved: int = 0  # of them, about which people have said what it was
    named: int = 0  # of these, in which the assistant had named the cause


def usage(s: Session, workspace_id: str) -> dict[str, Usage]:
    """How often each skill was used in this workspace, and whether that has helped. Also answers
    whose recording was deleted"""
    said = Outcome.CONFIRMED, Outcome.WRONG
    live = (
        select(Analysis.context, Analysis.outcome, Analysis.cause)
        .join(Measurement, Measurement.id == Analysis.measurement_id)
        .where(
            Measurement.workspace_id == workspace_id,
            Analysis.state == AnalysisState.DONE,
            Analysis.test_id.is_(None),
            Analysis.context["skills"].as_string().is_not(None),
        )
    )
    kept = select(KeptAnalysis.context, KeptAnalysis.outcome, KeptAnalysis.cause).where(
        KeptAnalysis.workspace_id == workspace_id,
        KeptAnalysis.context["skills"].as_string().is_not(None),
    )
    answers, solved, named = Counter[str](), Counter[str](), Counter[str]()
    for query in (live, kept):
        for context, outcome, cause in s.execute(query):
            for x in context["skills"]:
                answers[x] += 1
                solved[x] += outcome in said
                named[x] += outcome in said and cause is not None
    return {x: Usage(n, solved[x], named[x]) for x, n in answers.items()}


# ---------------------------------------------------------------- as a file

# The format that other tools use for skills too (SKILL.md): a head with `name` and `description`,
# and then Markdown. What this tool adds is optional, so files of others can be read.
_FILE = re.compile(r"\s*---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n(.*))?\Z", re.DOTALL)
_HEADING = re.compile(r"#{1,6}\s+(.+?)[\s#:]*\Z")
_BY_HEADING = {name.casefold(): key for key, name in FIELDS.items()}


def read(text: str) -> Skill:
    """Without an ID. What is under another heading stays in the part before it, at first in the
    steps: files of other tools do not have these headings."""
    found = _FILE.match(text)
    head = _head(found[1]) if found else {}
    if not head.get("description"):
        raise ServiceError(
            400,
            "This is no file of a skill. It begins with a line of three hyphens. Then come lines "
            "with “name: …” and “description: …”, which says when to use it, and three hyphens.",
        )
    parts = {key: [] for key in FIELDS}
    now, code = "steps", False
    for line in (found[2] or "").splitlines():
        code ^= line.lstrip().startswith("```")
        heading = None if code else _HEADING.match(line)
        if heading and (key := _BY_HEADING.get(heading[1].casefold())):
            now = key
        else:
            parts[now].append(line.rstrip())
    texts = {key: "\n".join(lines).strip() for key, lines in parts.items()}
    texts["when"] = " ".join(f"{head['description']} {texts['when']}".split())
    name = head.get("name", "")
    return Skill(
        id="",
        title=head.get("title") or re.sub(r"[-_]+", " ", name).strip().capitalize(),
        area=CODE if head.get("area", "").casefold() == CODE else RECORDING,
        texts=texts,
        tags=clean_tags(_list(head.get("tags", ""))),
        domain=head.get("domain") or None,
        replaces=head.get("replaces") or None,
    )


def _head(text: str) -> dict[str, str]:
    """The simple part of YAML that such files have: names with a text, which can go on in the next
    lines. No library, because it would also do what nobody needs with a file from elsewhere."""
    found: dict[str, str] = {}
    last = None
    for line in text.splitlines():
        name, colon, value = line.partition(":")
        if last and line.lstrip().startswith("- "):  # a list, such as of tags
            found[last] = ", ".join(filter(None, [found[last], line.strip()[2:].strip()]))
        elif last and line[:1].isspace():
            found[last] = f"{found[last]} {line.strip()}".strip()
        elif colon and re.fullmatch(r"[\w-]+", name):
            last = name.casefold()
            found[last] = "" if re.fullmatch(r"[|>][-+]?", value.strip()) else value.strip()
    return {name: _plain(value) for name, value in found.items()}


def _plain(value: str) -> str:
    if len(value) > 1 and value[0] == value[-1] == "'":
        return value[1:-1].replace("''", "'")
    if value.startswith('"'):
        try:
            return str(json.loads(value))
        except ValueError:
            return value.strip('"')
    return value


def _list(value: str) -> list[str]:
    """Such as [Brakes, V1], also with quotes"""
    inside = value.removeprefix("[").removesuffix("]")
    try:
        found = json.loads(f"[{inside}]")
    except ValueError, RecursionError:
        found = []
    if found and all(isinstance(x, str) for x in found):
        return found
    return [x.strip(" \"'") for x in inside.split(",")]


def write(x: Skill) -> str:
    """The same again as a file, for another workspace or to keep it with the source code"""

    def quoted(text: str) -> str:
        return json.dumps(" ".join(text.split()), ensure_ascii=False)

    head = {
        "name": filename(x),
        "title": quoted(x.title),
        "area": x.area,
        "description": quoted(x.texts["when"]),
        "tags": f"[{', '.join(map(quoted, x.tags))}]" if x.tags else "",
        "domain": quoted(x.domain) if x.domain else "",
        "replaces": x.replaces or "",
    }
    lines = ["---", *(f"{name}: {value}" for name, value in head.items() if value), "---"]
    for key, name in FIELDS.items():
        if key != "when" and x.texts[key]:
            lines += ["", f"## {name}", "", x.texts[key]]
    return "\n".join([*lines, ""])


def filename(x: Skill) -> str:
    """Without the end. Such names have small letters, digits and hyphens."""
    words = re.findall(r"[a-z0-9]+", x.title.casefold())
    return x.id if not x.entry and x.id else "-".join(words)[:64].strip("-") or "skill"
