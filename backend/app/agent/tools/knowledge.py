"""Skills, and what the team and other teams know"""

import re
from collections.abc import Callable, Collection, Iterable, Mapping

from app.agent.context import Context
from app.agent.forms import AnyAction
from app.agent.results import Result
from app.agent.tools.tool import Given, Needs, Tool, the_text
from app.agent.words import counted, standing, told_of
from app.core.config import get_settings
from app.domain.models import Check, Knowledge, KnowledgeKind, Workspace
from app.processing.passages import words_of
from app.services import (
    auto_checks,
    conflicts,
    domains,
    evidence,
    fixes,
    graph,
    hub,
    issues,
    knowledge,
    requirement_status,
    skills,
    ticket_groups,
)
from app.services.errors import ServiceError

OF_SKILLS = 2  # and all skills together this one
MOST_PASSAGES = 6
MOST_SHARED = 20  # passages of a case of another team
MOST_CHECKS = 5


def passage(number: int, hit: knowledge.Hit) -> tuple[str, dict]:
    """For the AI, and as a source of the step"""
    x, p = hit.entry, hit.part
    place = knowledge.made_for(x)
    place += f", page {p.page}" if p.page else ""
    required = bool(x.details.get(knowledge.REQUIREMENTS)) and bool(p.heading)
    ticket = bool(x.details.get(knowledge.TICKETS))
    chapter = "requirement" if required else "ticket" if ticket else "chapter"
    place += f", {chapter} “{p.heading}”" if p.heading else ""
    place += standing(p.state, requirement_status.said_valid(x, p))
    place += knowledge.trust(x)
    source = {
        "name": f"K{number}", "id": x.id, "kind": x.kind, "title": x.title,
        "page": p.page, "part": p.number,
    } | ({"requirement": p.heading} if required else {})  # fmt: skip
    return f"K{number} {x.kind} “{x.title}”{place}:\n{p.text}", source


def _fitting_checks(
    checks: list[Check], text: str, where: str, may_see: Callable[[str, str], bool]
) -> list[Check]:
    wanted = set(words_of(text))
    return [
        x
        for x in checks
        if told_of(x.content, where, may_see)
        and wanted & set(words_of(f"{x.name} {auto_checks.described(x.content)}"))
    ][:MOST_CHECKS]


def use_skill(ctx: Context, text: str, actions: Mapping[str, str], room: int) -> Result:
    """All of the skill with this title. `actions`: that the AI has, by their titles. `room`:
    letters for all skills of the question"""
    x = skills.called(ctx.offered, text)
    if x is None:
        raise ServiceError(400, "There is no such skill. Use a title of the list, or work "
                                "without one.")  # fmt: skip
    if x.id in ctx.methods:
        return Result(f"You have this skill already, see {ctx.methods[x.id]['id']}.")
    told = skills.whole(x, actions)
    room -= sum(len(y["text"]) for y in ctx.methods.values())
    if ctx.methods and (len(ctx.methods) >= skills.MOST_AT_ONCE or len(told) > room):
        return Result("There is no room for another skill. Go on with those that you have.")
    if len(told) > room:
        told = f"{told[:room]}\n… (cut off, because it is too long)"
    source = {"name": "Skill", "id": x.id, "kind": KnowledgeKind.SKILL, "title": x.title,
              "page": None, "part": 0, "builtin": x.entry is None}  # fmt: skip
    return Result(told, sources=[source])


def knows_nothing(ctx: Context) -> bool:
    """Whether a search in the knowledge can find nothing at all"""
    return not ctx.workspace_id or (
        knowledge.is_empty(ctx.s, ctx.workspace_id, ctx.tags)
        and not auto_checks.searches(ctx.s, ctx.workspace_id)
        and not hub.external(ctx.s, ctx.hub_user, ctx.workspace_id)
    )


def search_knowledge(ctx: Context, text: str, domain: str = "") -> Result:
    """`domain`: whose passages come first"""
    if not ctx.workspace_id:
        raise ServiceError(403, "The user cannot open the knowledge of this workspace.")
    lines, sources, tickets, unsure = [], [], False, False
    for hit in knowledge.search(
        ctx.s, ctx.workspace_id, text, MOST_PASSAGES, ctx.tags, True, ctx.without,
        domains.known(domain, ctx.domains), again=True,
    ):  # fmt: skip
        tickets |= bool(hit.entry.details.get(knowledge.TICKETS))
        unsure |= hit.unsure
        line, source = passage(len(lines) + 1, hit)
        lines.append(line)
        sources.append(source)
    shared = hub.external(ctx.s, ctx.hub_user, ctx.workspace_id)
    if shared:
        context = ctx.s.get_one(Workspace, ctx.workspace_id).hub_context or {}
        labels = [*context.get("labels", []), *ctx.tags]
        for hit in hub.search(
            ctx.s, ctx.workspace_id, text, shared, labels, domain, most=3, tags=ctx.tags
        ):
            item = shared[hit.entry.id]
            line, source = passage(len(lines) + 1, hit)
            more = (
                f" read_case with {hub.PREFIX}{item.id} gives all of it."
                if item.kind == KnowledgeKind.CASE
                else ""
            )
            lines.append(
                f"Organization reference ({item.validation}, {', '.join(item.labels)}). "
                f"Verify applicability to this recording.{more} {line}"
            )
            sources.append(source | {"id": hub.PREFIX + item.id})
            unsure |= hit.unsure
    ids = {x["id"].removeprefix(hub.PREFIX) for x in sources}
    doubts = conflicts.told(ctx.s, ctx.workspace_id, shared, ids)
    for n, x in enumerate(sources):
        for said in doubts.get(x["id"].removeprefix(hub.PREFIX), ()):
            lines[n] += f"\nAttention: {said}"
    known = graph.View(ctx.s, ctx.hub_user, ctx.workspace_id, shared)
    if causes := known.told(text, ctx.tags, ctx.without):
        lines.append("Causes that people have confirmed in solved cases with these signals or "
                     "codes. Read the case before you rely on one:")  # fmt: skip
        lines += causes
    checks = _fitting_checks(
        auto_checks.searches(ctx.s, ctx.workspace_id), text, ctx.where, ctx.may_see
    )
    if checks:
        lines.append("Event searches that people have saved as automatic checks:")
        lines += [f"“{x.name}”: {auto_checks.described(x.content)}" for x in checks]
    if unsure:
        lines.append("Some of these passages are only the closest that there is. They can be "
                     "about something else: use one only if it is really about the "
                     "question.")  # fmt: skip
    if tickets:
        lines.append("A ticket tells what people have written about another case. Check with "
                     "this recording whether it is the same problem. One without a resolution "
                     "was not solved.")  # fmt: skip
    if not lines and knows_nothing(ctx):
        return Result("The knowledge of the team is still empty, so other words do not help. "
                      "Go on with the signals.")  # fmt: skip
    if not lines:
        return Result("Nothing in the knowledge has these words. Try other ones, also in "
                      "the language in which the team writes.")  # fmt: skip
    return Result("\n\n".join(lines), sources=sources)


def requirements_for(
    ctx: Context, question: str, tickets: str, known: Collection[tuple[str, int]] = ()
) -> tuple[Result, list[str]]:
    """What the server looks for by itself, and the IDs of what it has found. `known`: the entry
    and the passage of those that the conversation has already."""
    hits = knowledge.fitting(ctx.s, ctx.workspace_id, question, tickets, ctx.tags)
    hits = [x for x in hits if (x.entry.id, x.part.number) not in known]
    if not hits:
        return Result("No requirement has the words of the question. There can still be one "
                      "for it with other words, or in another language."), []  # fmt: skip
    told = [passage(n, x) for n, x in enumerate(hits, 1)]
    text = "\n\n".join(line for line, _ in told)
    return Result(text, sources=[x for _, x in told]), [x.part.heading for x in hits]


def read_case(ctx: Context, title: str) -> Result:
    """All that a solved case says, with the steps and signals that have proved it. Of each
    signal, whether this recording has it too."""
    if not ctx.workspace_id:
        raise ServiceError(403, "The user cannot open the knowledge of this workspace.")
    if m := re.search(rf"{hub.PREFIX}(\w+)", title):
        return _shared_case(ctx, m[1])
    given = ctx.s, ctx.workspace_id, title, ctx.tags, ctx.without
    x, others = knowledge.case_called(*given), _published(ctx, title)
    if x is None and len(others) == 1:
        return _shared_case(ctx, others[0])
    if x is None and others:
        return Result("Several teams have published a case with this title. Read the one that "
                      "fits, by its ID:\n" + _listed(ctx, others))  # fmt: skip
    if x is None:
        x = knowledge.case_like(*given)
    if x is None:
        return Result(f"There is no solved case “{title.strip()[:200]}”. Use its title as "
                      "search_knowledge gives it.")  # fmt: skip
    lines = [f"The solved case “{x.title}”{knowledge.made_for(x)}{knowledge.trust(x)}:"]
    for name, called in knowledge.FIELDS[KnowledgeKind.CASE].items():
        if text := x.details.get(name):
            lines.append(f"{called}: {text}")
    if of := x.details.get(ticket_groups.FROM):
        lines.append(f"Its tickets: {', '.join(of['keys'])}")
        if changes := [y["url"] for y in of["links"] if y["code"]]:
            lines.append(f"The change in the source code: {' '.join(changes)}")
    if x.pattern and told_of(x.pattern, ctx.where, ctx.may_see):
        count = len(auto_checks.sightings(ctx.s, x.id))
        lines.append(f"Its pattern: {auto_checks.described(x.pattern)}. "
                     f"{counted(count, 'recording')} of the team had it so far.")  # fmt: skip
    signals = []
    if proof := x.evidence:
        told = evidence.seen_by(proof, ctx.may_see) if ctx.where.strip() else proof
        signals = _proved_with(ctx, told, lines)
        if len(told["steps"]) < len(proof["steps"]):
            lines.append("Some steps are left out, because of “Look only in”.")
    shared = hub.external(ctx.s, ctx.hub_user, ctx.workspace_id)
    doubts = conflicts.told(ctx.s, ctx.workspace_id, shared, [x.id])
    lines += [f"Attention: {said}" for said in doubts.get(x.id, ())]
    lines += issues.told(ctx.s, x.id, shared, ctx.workspace_id, ctx.tags, ctx.without)
    if others:
        lines.append("This is the case of this workspace. Other teams have published one with "
                     f"the same title:\n{_listed(ctx, others)}")  # fmt: skip
    source = {"name": "K1", "id": x.id, "kind": x.kind, "title": x.title, "page": None,
              "part": 0}  # fmt: skip
    # Last, because others see the step without it.
    if code := fixes.told(ctx.s, ctx.hub_user, x):
        lines += ["", code]
    return Result("\n".join(lines), signals, sources=[source], fix=x.id if code else None)


def _published(ctx: Context, title: str) -> list[str]:
    """The cases of other teams with this title, which the assistant may use"""
    wanted = knowledge.as_title(title)
    shared = hub.external(ctx.s, ctx.hub_user, ctx.workspace_id)
    found = [i for i, x in shared.items() if knowledge.as_title(x.title) == wanted]
    return [i for i in found if _shared(ctx, i)]


def _shared(ctx: Context, entry: str) -> tuple[hub.Item, Knowledge] | None:
    """Checked again each time: it can have been withdrawn since the search."""
    item = hub.may_read(ctx.s, ctx.hub_user, ctx.workspace_id, entry)
    if not item or item.kind != KnowledgeKind.CASE:
        return None
    x = ctx.s.get_one(Knowledge, entry)
    return (item, x) if knowledge.fits(x.tags, ctx.tags) or not x.tags else None


def _listed(ctx: Context, entries: Iterable[str]) -> str:
    found = ((i, _shared(ctx, i)) for i in entries)
    return "\n".join(f"- {hub.PREFIX}{i} ({x[0].validation}, {', '.join(x[0].labels)})"
                     for i, x in found if x)  # fmt: skip


def _shared_case(ctx: Context, entry: str) -> Result:
    """Only its published passages. Its recording and its steps stay with its team."""
    if not (found := _shared(ctx, entry)):
        return Result("This case of another team cannot be read, or not any more. Search "
                      "again, and do not use what it said.")  # fmt: skip
    item, x = found
    lines = [f"The solved case “{x.title}” of another team ({item.validation}, "
             f"{', '.join(item.labels)}):"]  # fmt: skip
    lines += [p.text for p in hub.passages_of(ctx.s, entry, MOST_SHARED)]
    if item.scope:
        said = "checked it. It is right for" if item.right else "says that it is wrong"
        lines.append(f"An expert {said}: {item.scope}")
    if item.solved or item.unsolved:
        lines.append(f"The fix has solved the problem of {counted(item.solved, 'other team')}, "
                     f"and not that of {item.unsolved}.")  # fmt: skip
    if item.useful or item.failed:
        lines.append(f"Votes of readers: useful {item.useful}, did not help {item.failed}. "
                     "They prove nothing.")  # fmt: skip
    lines.append("It is about another recording, and maybe about another vehicle or version. "
                 "Its cause is only an idea until this recording shows it. When a "
                 "requirement of this workspace says something else, it counts: "
                 "name both.")  # fmt: skip
    shared = hub.external(ctx.s, ctx.hub_user, ctx.workspace_id)
    doubts = conflicts.told(ctx.s, ctx.workspace_id, shared, [entry])
    lines += [f"Attention: {said}" for said in doubts.get(entry, ())]
    lines += issues.told(ctx.s, entry, shared, ctx.workspace_id, ctx.tags, ctx.without)
    source = {"name": "K1", "id": hub.PREFIX + entry, "kind": x.kind, "title": x.title,
              "page": None, "part": 0}  # fmt: skip
    return Result("\n".join(lines), sources=[source])


def _proved_with(ctx: Context, proof: dict, lines: list[str]) -> list[str]:
    here = []
    if proof["signals"]:
        lines += ["", "The signals that have proved it, and what they are in this recording:"]
    for y in proof["signals"]:
        x = auto_checks.find_signal(ctx.s, ctx.m.id, y)
        if x and ctx.may_see(x.group.name, x.group.source, x.origin):
            here.append(x.id)
            lines.append(f"- {y['name']} of {y['group']}: {ctx.named(x)}")
        else:
            lines.append(f"- {y['name']} of {y['group']}: not here")
    if proof["places"]:
        of = ", ".join(f"{y['project']} {y['version']}" for y in proof["code"])
        lines += ["", f"Lines of the source code{f' of {of}' if of else ''} that it was about:"]
        lines += [f"- {y['path']}:{y['line']} {y['function']}".rstrip()
                  for y in proof["places"]]  # fmt: skip
    if proof["steps"]:
        lines += ["", "The steps that have proved it. Their values and times are from the "
                      "recording of this case, not from this one:"]  # fmt: skip
    for n, y in enumerate(proof["steps"], 1):
        detail = f" ({y['detail']})" if y["detail"] else ""
        lines.append(f"{n}. {y['title']}{detail}:\n{y['text']}")
    return here


def _use_skill(ctx: Context, x: AnyAction, given: Given) -> Result:
    room = max(get_settings().ai_list_chars // OF_SKILLS, 1000)
    return use_skill(ctx, x.text, given.actions(), room)


def _title_of_skill(ctx: Context, x: AnyAction) -> str:
    skill = skills.called(ctx.offered, x.text)
    return skill.title if skill else x.text


def _searched(ctx: Context, x: AnyAction) -> str:
    first = domains.known(x.domain, ctx.domains)
    return f"{x.text}, first in {first}" if first and first != domains.GENERAL else x.text


USE_SKILL = Tool(
    "use_skill",
    "Use a skill",
    tells="""\
- use_skill: `text` with the title of a listed skill. Gives all of it: what it needs, the steps, \
and how to decide. It does not cost one of your actions.""",
    run=_use_skill,
    needs=Needs.SKILLS,
    detail=_title_of_skill,
)


SEARCH_KNOWLEDGE = Tool(
    "search_knowledge",
    "Search the knowledge",
    tells="""\
- search_knowledge: `text` with the words to look for. Finds passages in the documents, confirmed \
cases, rules and terms of the team. Names of parts, symptoms and codes of errors work best. In \
brackets after a title is what it is for, such as a domain, a project, a vehicle or a version. \
`domain` is one of the listed domains, exactly as it is written there: its passages come first, \
and good ones of others follow. Begin with the domain in which the problem is noticed. If this \
does not help, search in the one where its cause could be, or leave it empty.""",
    run=lambda ctx, x, given: search_knowledge(ctx, x.text, x.domain),
    needs=Needs.KNOWLEDGE,
    detail=_searched,
)


READ_CASE = Tool(
    "read_case",
    "Read a solved case",
    tells="""\
- read_case: `text` with the title of a solved case that search_knowledge has found, or that is \
named below. Gives all of it, with the signals and the steps that have proved it, and says which \
of these signals this recording has. For one of another team, `text` is its ID, such as \
hub-12ab.""",
    run=lambda ctx, x, given: read_case(ctx, x.text),
    needs=Needs.KNOWLEDGE,
    detail=the_text,
)
