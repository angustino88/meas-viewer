"""Skills, and what the team and other teams know"""

from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import replace

from app.agent.context import Context
from app.agent.forms import AnyAction
from app.agent.results import Result
from app.agent.tools.tool import Given, Needs, Tool, the_text
from app.agent.words import counted, standing, told_of
from app.core.config import get_settings
from app.domain.models import Check, FixResult, KnowledgeKind
from app.knowledge import skill_texts
from app.knowledge.contract import BECAME, FIELDS, GENERAL, Case, Passage, Team, known
from app.processing.passages import words_of
from app.services import auto_checks, evidence, fit
from app.services.errors import ServiceError

OF_SKILLS = 2  # and all skills together this one
MOST_PASSAGES = 6
MOST_CHECKS = 5


def passage(number: int, x: Passage) -> tuple[str, dict]:
    """For the AI, and as a source of the step"""
    place = x.made_for
    place += f", page {x.page}" if x.page else ""
    place += f", {x.what} “{x.heading}”" if x.heading else ""
    place += standing(x.state, x.valid) + x.trust
    source = {
        "name": f"K{number}", "id": x.id, "kind": x.kind, "title": x.title,
        "page": x.page, "part": x.part,
    } | ({"requirement": x.heading} if x.what == "requirement" else {})  # fmt: skip
    return f"K{number} {x.kind} “{x.title}”{place}:\n{x.text}", source


def _fitting_checks(
    checks: Iterable[Check], text: str, where: str, may_see: Callable[[str, str], bool]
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
    x = skill_texts.called(ctx.offered, text)
    if x is None:
        raise ServiceError(400, "There is no such skill. Use a title of the list, or work "
                                "without one.")  # fmt: skip
    if x.id in ctx.methods:
        return Result(f"You have this skill already, see {ctx.methods[x.id]['id']}.")
    told = skill_texts.whole(x, actions)
    room -= sum(len(y["text"]) for y in ctx.methods.values())
    if ctx.methods and (len(ctx.methods) >= skill_texts.MOST_AT_ONCE or len(told) > room):
        return Result("There is no room for another skill. Go on with those that you have.")
    if len(told) > room:
        told = f"{told[:room]}\n… (cut off, because it is too long)"
    source = {"name": "Skill", "id": x.id, "kind": KnowledgeKind.SKILL, "title": x.title,
              "page": None, "part": 0, "builtin": x.builtin}  # fmt: skip
    return Result(told, sources=[source])


def knows_nothing(ctx: Context) -> bool:
    """Whether a search in the knowledge can find nothing at all"""
    return ctx.library.is_empty(ctx.scope()) and not (
        ctx.workspace_id and auto_checks.searches(ctx.s, ctx.workspace_id)
    )


def _of_team(x: Passage, line: str) -> str:
    more = f" read_case with {x.id} gives all of it." if x.kind == KnowledgeKind.CASE else ""
    return (f"Organization reference ({x.team.validation}, {', '.join(x.team.labels)}). "
            f"Verify applicability to this recording.{more} {line}")  # fmt: skip


def search_knowledge(ctx: Context, text: str, domain: str = "") -> Result:
    """`domain`: whose passages come first"""
    if not ctx.workspace_id:
        raise ServiceError(403, "The user cannot open the knowledge of this workspace.")
    lines, sources = [], []
    found = ctx.library.search(text, ctx.scope(domain), MOST_PASSAGES)
    for n, x in enumerate(found, 1):
        line, source = passage(n, x)
        line = _of_team(x, line) if x.team else line
        lines.append(line + "".join(f"\nAttention: {said}" for said in x.doubts))
        sources.append(source)
    cases = [x.id for x in found if x.kind == KnowledgeKind.CASE]
    lines += ctx.library.experience(cases, ctx.scope())
    if causes := ctx.library.similar(text, ctx.scope()):
        lines.append("Causes that people have confirmed in solved cases with these signals or "
                     "codes. Read the case before you rely on one:")  # fmt: skip
        lines += causes
    checks = _fitting_checks(
        auto_checks.searches(ctx.s, ctx.workspace_id), text, ctx.where, ctx.may_see
    )
    if checks:
        lines.append("Event searches that people have saved as automatic checks:")
        lines += [f"“{x.name}”: {auto_checks.described(x.content)}" for x in checks]
    if any(x.unsure for x in found):
        lines.append("Some of these passages are only the closest that there is. They can be "
                     "about something else: use one only if it is really about the "
                     "question.")  # fmt: skip
    if any(x.what == "ticket" and not x.team for x in found):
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
    found = ctx.library.fitting(question, tickets, ctx.scope())
    found = [x for x in found if (x.id, x.part) not in known]
    if not found:
        return Result("No requirement has the words of the question. There can still be one "
                      "for it with other words, or in another language."), []  # fmt: skip
    told = [passage(n, x) for n, x in enumerate(found, 1)]
    text = "\n\n".join(line for line, _ in told)
    return Result(text, sources=[x for _, x in told]), [x.heading for x in found]


def read_case(ctx: Context, title: str) -> Result:
    """All that a solved case says, with the steps and signals that have proved it. Of each
    signal, whether this recording has it too."""
    if not ctx.workspace_id:
        raise ServiceError(403, "The user cannot open the knowledge of this workspace.")
    found = ctx.library.read(title, ctx.scope())
    if x := found.case:
        return _shared_case(ctx, x) if x.team else _own_case(ctx, x, found.others)
    if found.withdrawn:
        return Result("This case of another team cannot be read, or not any more. Search "
                      "again, and do not use what it said.")  # fmt: skip
    if found.others:
        return Result("Several teams have published a case with this title. Read the one that "
                      "fits, by its ID:\n" + _listed(found.others))  # fmt: skip
    return Result(f"There is no solved case “{title.strip()[:200]}”. Use its title as "
                  "search_knowledge gives it.")  # fmt: skip


def _listed(others: Mapping[str, Team]) -> str:
    return "\n".join(f"- {i} ({x.validation}, {', '.join(x.labels)})" for i, x in others.items())


def _source(x: Case) -> dict:
    return {"name": "K1", "id": x.id, "kind": x.kind, "title": x.title, "page": None, "part": 0}


def _own_case(ctx: Context, x: Case, others: Mapping[str, Team]) -> Result:
    lines = [f"The solved case “{x.title}”{x.made_for}{x.trust}:"]
    called = FIELDS[KnowledgeKind.CASE]
    lines += [f"{called[name]}: {text}" for name, text in x.texts.items()]
    if x.tickets:
        lines.append(f"Its tickets: {', '.join(x.tickets)}")
    if x.changes:
        lines.append(f"The change in the source code: {' '.join(x.changes)}")
    if of_pattern := x.pattern and told_of(x.pattern, ctx.where, ctx.may_see):
        count = len(auto_checks.sightings(ctx.s, x.id))
        lines.append(f"Its pattern: {auto_checks.described(x.pattern)}. "
                     f"{counted(count, 'recording')} of the team had it so far.")  # fmt: skip
    signals = []
    if proof := x.evidence:
        told = evidence.seen_by(proof, ctx.may_see) if ctx.where.strip() else proof
        signals = _proved_with(ctx, told, lines)
        if len(told["steps"]) < len(proof["steps"]):
            lines.append("Some steps are left out, because of “Look only in”.")
    lines += _of_the_fix(x)
    lines += ctx.library.experience([x.id], ctx.scope())
    seen = replace(x, evidence=told if x.evidence else None,
                   pattern=x.pattern if of_pattern else None)  # fmt: skip
    lines += _how_it_fits(ctx, seen)
    lines += [f"Attention: {said}" for said in x.doubts]
    lines += x.alike
    if others:
        lines.append("This is the case of this workspace. Other teams have published one with "
                     f"the same title:\n{_listed(others)}")  # fmt: skip
    if x.code:  # last, because others see the step without it
        lines += ["", x.code]
    return Result("\n".join(lines), signals, sources=[_source(x)], fix=x.id if x.code else None)


def _shared_case(ctx: Context, x: Case) -> Result:
    """Only its published passages. Its recording and its steps stay with its team."""
    of = x.team
    lines = [f"The solved case “{x.title}” of another team ({of.validation}, "
             f"{', '.join(of.labels)}):", *x.passages]  # fmt: skip
    if of.scope:
        said = "checked it. It is right for" if of.right else "says that it is wrong"
        lines.append(f"An expert {said}: {of.scope}")
    if of.solved or of.unsolved:
        lines.append(f"The fix has solved the problem of {counted(of.solved, 'other team')}, "
                     f"and not that of {of.unsolved}.")  # fmt: skip
    if of.useful or of.failed:
        lines.append(f"Votes of readers: useful {of.useful}, did not help {of.failed}. "
                     "They prove nothing.")  # fmt: skip
    lines.append("It is about another recording, and maybe about another vehicle or version. "
                 "Its cause is only an idea until this recording shows it. When a "
                 "requirement of this workspace says something else, it counts: "
                 "name both.")  # fmt: skip
    lines += _of_the_fix(x)
    lines += ctx.library.experience([x.id], ctx.scope())
    lines += _how_it_fits(ctx, x)
    lines += [f"Attention: {said}" for said in x.doubts]
    return Result("\n".join([*lines, *x.alike]), sources=[_source(x)])


def _of_the_fix(x: Case) -> list[str]:
    """What people have reported about it, with the conditions: a fix can work in one version and
    not in another."""
    if not x.attempts:
        return []
    lines = ["What people have reported about the fix:"]
    for y in x.attempts:
        line = f"- {f'Another fix ({y.done})' if y.done else 'It'} {BECAME[y.result]}"
        line += f", {y.where}" if y.where else ", nobody has said where"
        line += "" if y.mine else ", in another team"
        lines.append(line + (", about an earlier text of this case" if y.earlier else ""))
    if x.came_back:
        lines.append("Attention: the problem came back after this fix, and nobody has looked at "
                     "the case since. Do not propose this fix as the solution. Say that it was "
                     "not enough, and look for what it has missed.")  # fmt: skip
    elif any(y.result != FixResult.WORKED for y in x.attempts):
        lines.append("Do not propose what has not worked, unless the conditions are different "
                     "here. Then say what is different.")  # fmt: skip
    return lines


def _how_it_fits(ctx: Context, x: Case) -> list[str]:
    """Counted by the server, so that a similar text is not taken for a similar case"""
    chosen = [(y.project, y.version) for _, y in ctx.versions]
    found = fit.reasons(ctx.s, x, ctx.m, ctx.storage, chosen, ctx.may_see)
    return ["How well it fits to this recording:",
            *(f"- {y.about}: {y.says}, {y.text}" for y in found),
            "What is unknown does not speak for this case. Name what is different when you rely "
            "on it."]  # fmt: skip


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
    skill = skill_texts.called(ctx.offered, x.text)
    return skill.title if skill else x.text


def _searched(ctx: Context, x: AnyAction) -> str:
    first = known(x.domain, ctx.domains)
    return f"{x.text}, first in {first}" if first and first != GENERAL else x.text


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
