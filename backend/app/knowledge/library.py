"""What one person may know in one workspace: the questions to the knowledge.

This is the only way for the assistant, and for all others that are not the knowledge itself. Each
answer is for the person who asks, whose rights are looked at with each call. The forms of the
answers are in contract.py. Nothing here asks an AI, so it is fast and costs nothing.

Today it needs a session of the database. When the knowledge becomes a program of its own, only
this file is written again, with requests over HTTP.
"""

import re
from collections.abc import Collection, Mapping
from dataclasses import replace

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domain.models import Knowledge, KnowledgeKind, KnowledgeState, User, Workspace
from app.knowledge import (
    attempts,
    conflicts,
    domains,
    entries,
    experience,
    fixes,
    graph,
    hub,
    issues,
    requirement_status,
    skills,
    ticket_groups,
)
from app.knowledge.contract import (
    FIELDS,
    PREFIX,
    Case,
    Passage,
    Read,
    Requirement,
    Scope,
    Team,
    known,
)
from app.knowledge.skill_texts import Skill

EVERYWHERE = Scope()
MOST_SHARED = 20  # passages of a case of another team
OF_TEAMS = 3  # passages of other teams in one search


class Library:
    """`workspace_id`: None if this person may not see what the workspace knows. `user`: None for
    somebody who gets nothing of other teams"""

    def __init__(self, s: Session, user: User | None, workspace_id: str | None):
        self.s, self.user, self.workspace_id = s, user, workspace_id

    def _shared(self) -> hub.Catalog:
        """What other teams have published. Read again each time, because it can be withdrawn."""
        return hub.external(self.s, self.user, self.workspace_id)

    # ------------------------------------------------------------ search and read

    def is_empty(self, scope: Scope = EVERYWHERE) -> bool:
        """Whether a search can find nothing at all, whatever the words are"""
        return not self.workspace_id or (
            entries.is_empty(self.s, self.workspace_id, scope.tags) and not self._shared()
        )

    def search(self, question: str, scope: Scope, most: int) -> list[Passage]:
        """The best passages, those of the workspace first. Of other teams, there are a few more."""
        if not self.workspace_id:
            return []
        own = entries.search(
            self.s, self.workspace_id, question, most, scope.tags, True, scope.without,
            known(scope.domain, self.domains()), again=True,
        )  # fmt: skip
        found, shared = [_passage(x) for x in own], self._shared()
        if shared:
            context = self.s.get_one(Workspace, self.workspace_id).hub_context or {}
            labels = [*context.get("labels", []), *scope.tags]
            for x in hub.search(
                self.s, self.workspace_id, question, shared, labels, scope.domain, most=OF_TEAMS,
                tags=scope.tags,
            ):  # fmt: skip
                found.append(_passage(x, _team(shared[x.entry.id])))
        ids = {x.id.removeprefix(PREFIX) for x in found}
        doubts = conflicts.told(self.s, self.workspace_id, shared, ids)
        return [replace(x, doubts=doubts.get(x.id.removeprefix(PREFIX), ())) for x in found]

    def own(self, question: str, scope: Scope, most: int) -> list[Passage]:
        """Only of this workspace, and in the order of the first search, which is faster"""
        given = self.s, self.workspace_id, question, most, scope.tags, True, scope.without
        return [_passage(x) for x in entries.search(*given)]

    def similar(self, question: str, scope: Scope) -> list[str]:
        """What solved cases say about the signals, trouble codes and requirements in this text.
        Only causes that people have confirmed"""
        view = graph.View(self.s, self.user, self.workspace_id, self._shared())
        return view.told(question, scope.tags, scope.without)

    def experience(self, cases: Collection[str], scope: Scope) -> list[str]:
        """What these and other cases about the same problem teach together, if an expert has
        checked it"""
        if not cases or not self.workspace_id:
            return []
        ids = [x.removeprefix(PREFIX) for x in cases]
        return experience.told(
            self.s, ids, self.workspace_id, self._shared(), scope.tags, scope.without
        )

    def read(self, name: str, scope: Scope) -> Read:
        """All of a solved case, by its title or its ID. One of this workspace goes before those of
        others with the same title. If none has it, it is the one that a search finds first."""
        if m := re.search(rf"{PREFIX}(\w+)", name):
            return self._of_team(m[1], scope)
        given = self.s, self.workspace_id, name, scope.tags, scope.without
        x, others = entries.case_called(*given), self._published(name, scope)
        if x is None and others:
            if len(others) == 1:
                return self._of_team(next(iter(others)), scope)
            return Read(None, others)
        x = x or entries.case_like(*given)
        return Read(x and self._own(x, scope), others)

    def _own(self, x: Knowledge, scope: Scope) -> Case:
        of, shared = x.details.get(ticket_groups.FROM), self._shared()
        return replace(
            _case(x),
            tickets=of["keys"] if of else (),
            changes=[y["url"] for y in of["links"] if y["code"]] if of else (),
            doubts=conflicts.told(self.s, self.workspace_id, shared, [x.id]).get(x.id, ()),
            alike=issues.told(self.s, x.id, shared, self.workspace_id, scope.tags, scope.without),
            **self._fix(x),
            code=fixes.told(self.s, self.user, x),
        )

    def _fix(self, x: Knowledge) -> dict:
        return {
            "attempts": attempts.listed(self.s, x, self.workspace_id)[: attempts.MOST_TOLD],
            "came_back": x.id in attempts.came_back(self.s, [x.id]),
        }

    def _published(self, title: str, scope: Scope) -> dict[str, Team]:
        """The cases of other teams with this title, which the person may use"""
        wanted, shared = entries.as_title(title), self._shared()
        same = [i for i, x in shared.items() if entries.as_title(x.title) == wanted]
        found = ((i, self._may_read(i, scope)) for i in same)
        return {PREFIX + i: _team(x[0]) for i, x in found if x}

    def _may_read(self, entry: str, scope: Scope) -> tuple[hub.Item, Knowledge] | None:
        """Looked at again each time: it can have been withdrawn since the search."""
        item = hub.may_read(self.s, self.user, self.workspace_id, entry)
        if not item or item.kind != KnowledgeKind.CASE:
            return None
        x = self.s.get_one(Knowledge, entry)
        return (item, x) if entries.fits(x.tags, scope.tags) or not x.tags else None

    def _of_team(self, entry: str, scope: Scope) -> Read:
        """Only its published passages. Its recording and its steps stay with its team."""
        entry = entry.removeprefix(PREFIX)
        if not (found := self._may_read(entry, scope)):
            return Read(withdrawn=True)
        (item, x), shared = found, self._shared()
        doubts = conflicts.told(self.s, self.workspace_id, shared, [entry])
        case = Case(
            PREFIX + entry,
            x.title,
            passages=[p.text for p in hub.passages_of(self.s, entry, MOST_SHARED)],
            doubts=doubts.get(entry, ()),
            alike=issues.told(self.s, entry, shared, self.workspace_id, scope.tags, scope.without),
            **self._fix(x),
            team=_team(item),
        )
        return Read(case)

    def cases(self, ids: Collection[str]) -> dict[str, Case]:
        """Of this workspace, and not outdated: what they say, without the rest"""
        x = Knowledge
        rows = select(x).where(
            x.id.in_(ids), x.workspace_id == self.workspace_id, x.kind == KnowledgeKind.CASE,
            x.outdated.is_(False),
        )  # fmt: skip
        return {x.id: _case(x) for x in self.s.scalars(rows)}

    def case(self, entry: str) -> Case | None:
        """By its ID, also one of another team that this person may read"""
        if entry.startswith(PREFIX):
            return self._of_team(entry, EVERYWHERE).case
        return self.cases([entry]).get(entry)

    def titles(self, wanted: Collection[str]) -> set[str]:
        """Which of these an entry has already, in small letters"""
        return entries.titles(self.s, self.workspace_id, wanted)

    def count(self) -> int:
        """How many entries can be used"""
        rows = select(func.count()).where(
            Knowledge.workspace_id == self.workspace_id,
            Knowledge.state == KnowledgeState.READY,
            Knowledge.outdated.is_(False),
        )
        return self.s.scalar(rows) or 0

    def domains(self) -> list[str]:
        return domains.listed(self.s, self.workspace_id)

    # ------------------------------------------------------------ requirements

    def has_requirements(self, scope: Scope = EVERYWHERE) -> bool:
        return entries.has_requirements(self.s, self.workspace_id, scope.tags)

    def fitting(self, question: str, tickets: str, scope: Scope) -> list[Passage]:
        """The requirements for a question, before anybody has looked for something"""
        found = entries.fitting(self.s, self.workspace_id, question, tickets, scope.tags)
        return [_passage(x) for x in found]

    def requirements(self, name: str, scope: Scope) -> list[Requirement]:
        """Those with exactly this ID, that of the newest file first"""
        return [
            Requirement(x.id, x.text, x.entry.id, x.entry.title, x.part, x.state, x.valid)
            for x in entries.requirements(self.s, self.workspace_id, name, scope.tags)
        ]

    # ------------------------------------------------------------ skills

    def methods(self, scope: Scope, code: bool, chosen: str | None = None) -> list[Skill]:
        """The skills that fit. `code`: there is source code. `chosen`: a person wants this one"""
        return skills.for_question(self.s, self.workspace_id, scope.tags, code, chosen)

    def every_method(self) -> list[Skill]:
        """Also those that nobody uses, with their states"""
        return skills.listed(self.s, self.workspace_id)

    def method(self, name: str, code: bool) -> Skill:
        """That a person has chosen. An error says why it cannot be used."""
        return skills.choose(self.s, self.workspace_id, name, code)

    # ------------------------------------------------------------ what people have found out

    def may_send_code(self, case: str) -> bool:
        """Whether the code of its fix can go to the AI of this person"""
        return fixes.may_send(self.s, self.user, case)

    def room_for_pattern(self) -> bool:
        return entries.room_for_pattern(self.s, self.workspace_id)

    def unread(self, entry: str, change: bool = False) -> Case | None:
        """A case that was made with one click, as long as nobody has read it. With `change`,
        nobody else can change it until the transaction ends."""
        x = self.s.get(Knowledge, entry, with_for_update=change or None, populate_existing=True)
        if not x or x.workspace_id != self.workspace_id or not x.details.get(entries.UNREAD):
            return None
        return _case(x)

    def complete(self, of: Case, title: str, texts: Mapping[str, str], domain: str | None,
                 proof: dict | None) -> None:  # fmt: skip
        """Better texts for `unread`. It stays unread: a person has to look at them."""
        x = self.s.get_one(Knowledge, of.id)
        entries.save(
            self.s, x.workspace_id, self.user.id, KnowledgeKind.CASE, title, dict(texts), None, x,
            x.tags, x.outdated, x.pattern, x.start_here, proof, True, domain,
        )  # fmt: skip


def _team(x: hub.Item) -> Team:
    return Team(x.validation, x.labels, x.right, x.scope, x.solved, x.unsolved, x.useful, x.failed)


def _passage(hit: entries.Hit, team: Team | None = None) -> Passage:
    x, p = hit.entry, hit.part
    what = "chapter"
    if x.details.get(entries.REQUIREMENTS) and p.heading:
        what = "requirement"
    elif x.details.get(entries.TICKETS):
        what = "ticket"
    return Passage(
        PREFIX + x.id if team else x.id, x.kind, x.title, p.text, p.number, p.page, p.heading,
        what, entries.made_for(x), entries.trust(x), p.state, requirement_status.said_valid(x, p),
        hit.unsure, team=team,
    )  # fmt: skip


def _case(x: Knowledge) -> Case:
    return Case(
        x.id, x.title, made_for=entries.made_for(x), trust=entries.trust(x), tags=x.tags,
        domain=x.domain, changed=x.updated_at, recording=entries.found_in(x.details),
        pattern=x.pattern, evidence=x.evidence,
        texts={k: y for k in FIELDS[KnowledgeKind.CASE] if (y := x.details.get(k))},
    )  # fmt: skip
