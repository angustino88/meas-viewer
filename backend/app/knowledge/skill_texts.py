"""What a skill is, how the AI is told of it, and its file. Nothing here needs the database, see
skills.py for which ones there are."""

import json
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from app.domain.models import KnowledgeKind
from app.knowledge import contract
from app.services.errors import ServiceError
from app.services.folders import clean_tags

FIELDS = contract.FIELDS[KnowledgeKind.SKILL]
RECORDING, CODE = "recording", "code"  # what it is about. The latter needs source code
AREAS = (RECORDING, CODE)
MOST_LETTERS = 6000  # of one, because it is sent with each step after it was chosen
MOST_WHEN = 400  # letters that say when to use it
MOST_AT_ONCE = 3  # in one question
MOST_TITLE = 200  # letters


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
    builtin: bool = True  # it comes with Meadas
    made_for: str = ""  # the domain and the tags, as they are told behind the title
    by: str | None = None  # who has written it
    changed: datetime | None = None
    answers: Sequence[str] = ()  # the wrong ones that it was made from


def called(there: Iterable[Skill], text: str) -> Skill | None:
    """The one with this ID or title. Small models do not always copy a title exactly."""
    wanted = " ".join(text.split()).strip(" “”\"'").casefold()
    if not wanted:
        return None
    every = [(x.title.casefold(), x) for x in there]
    same = (x for title, x in every if wanted in (x.id, title))
    near = (x for title, x in every if title in wanted or wanted in title)
    return next(same, None) or next(near, None)


# ---------------------------------------------------------------- what the AI is told


def told(there: Iterable[Skill]) -> list[str]:
    """Also those in use, so that this text is the same in each step, see agent/told.py"""
    if not (lines := [f"- “{x.title}”{x.made_for}: {x.texts['when']}" for x in there]):
        return []
    return ["Skills, each with when to use it. use_skill gives all of one:", *lines]


def whole(x: Skill, actions: Mapping[str, str]) -> str:
    """`actions`: what the AI can do here, by the titles that people know from the steps"""
    parts = [f"{name}: {x.texts[key]}" if key == "when" else f"{name}:\n{x.texts[key]}"
             for key, name in FIELDS.items() if x.texts[key]]  # fmt: skip
    text = "\n\n".join([f"Skill “{x.title}”{x.made_for}", *parts])
    named = [f"“{title}” is {name}" for title, name in actions.items() if title in text]
    return f"{text}\n\nActions in it: {', '.join(named)}." if named else text


def used(steps: Iterable[dict]) -> list[str]:
    """The IDs of the skills that these steps have got. A step of the archive has no action."""
    found = (y for x in steps for y in x.get("sources", ()))
    return list(dict.fromkeys(y["id"] for y in found if y["kind"] == KnowledgeKind.SKILL))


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
    return x.id if x.builtin and x.id else "-".join(words)[:64].strip("-") or "skill"
