"""Skills of the assistant: methods for one kind of problem, such as how to find out why a control
unit has set a state. Each says when to use it, what it needs, the steps, and how to decide.

Some come with Meadas, as files in app/skills. A workspace can switch each of them off, or use an
own version of it. Others are entries of its knowledge: whoever can edit the workspace writes them.

The AI only knows the titles and when to use each. The one that it chooses is sent completely. A
skill says what to do, so it is the only text of people, besides the question, that the AI follows.
It cannot do more with it than without it: the AI can only choose from its steps, and none of them
writes anything. And it is no evidence, because it says nothing about the recording.
"""

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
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
from app.knowledge import contract, domains, entries
from app.knowledge.skill_texts import (
    CODE,
    FIELDS,
    MOST_LETTERS,
    MOST_TITLE,
    MOST_WHEN,
    NOT_USED,
    RECORDING,
    Skill,
    State,
    read,
)
from app.services.errors import ServiceError

FOLDER = Path(__file__).parents[1] / "skills"
MOST = 50  # own ones of a workspace, because the AI is told all of them with each step
MOST_BYTES = 100_000  # of a file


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
        x.domain, state, of.get("replaces"), False, entries.made_for(x),
        x.added_by.display_name, x.updated_at, of.get("answers") or (),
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
        if not x.builtin and x.state == State.ON and (not x.tags or entries.fits(x.tags, wanted))
    ]
    # An own version for another vehicle does not replace anything here.
    replaced = {x.replaces for x in own}
    others = [x for x in every if x.builtin and x.state != State.OFF and x.id not in replaced]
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


def switch(w: Workspace, name: str, on: bool) -> None:
    """Whether the assistant can choose one that comes with Meadas"""
    if name not in built_in():
        raise ServiceError(404, "There is no such skill.")
    # Without those that a later version of Meadas does not have any more
    off = {x for x in w.skills_off or () if x in built_in()} - {name}
    w.skills_off = sorted(off if on else off | {name}) or None


# ---------------------------------------------------------------- what people write


def details(
    s: Session,
    workspace_id: str,
    texts: Mapping[str, str],
    area: str,
    draft: bool,
    replaces: str | None,
    x: Knowledge | None = None,
    answers: Sequence[str] = (),
) -> dict:
    """What an entry has besides its texts, when it is a skill. `x`: that is changed. `answers`:
    the wrong ones that it was made from, see agent/skill_draft.py"""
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
    has = (x.details.get("answers") or ()) if x else ()
    made = list(dict.fromkeys([*has, *answers]))
    return {"area": area, "draft": draft, "replaces": known} | ({"answers": made} if made else {})


def add_file(s: Session, workspace_id: str, user_id: str, content: bytes) -> Knowledge:
    """A draft, because nobody here has read it yet"""
    if len(content) > MOST_BYTES:
        raise ServiceError(413, f"The file of a skill can have {MOST_BYTES // 1000} kB.")
    try:
        x = read(content.decode("utf-8-sig"))
    except UnicodeDecodeError as e:
        raise ServiceError(400, "This is no text file (UTF-8).") from e
    more = details(s, workspace_id, x.texts, x.area, True, x.replaces)
    return entries.save(
        s, workspace_id, user_id, KnowledgeKind.SKILL, x.title[:MOST_TITLE], dict(x.texts),
        tags=x.tags, domain=contract.known(x.domain, domains.listed(s, workspace_id)), more=more,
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
