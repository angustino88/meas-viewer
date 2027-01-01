"""What a workspace knows: documents, confirmed cases, rules, terms, and skills of the assistant.
See knowledge/entries.py, and skills.py for what only skills have."""

from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Form, HTTPException, Query, UploadFile

from app.agent import case_draft, collecting
from app.api.deps import (
    CurrentUser,
    Db,
    EditWorkspace,
    OpenWorkspace,
    Storage,
    needs,
    ready_measurement,
)
from app.api.schemas import (
    AskBack,
    ConfirmIn,
    DomainOut,
    DomainsIn,
    DraftIn,
    DraftOut,
    FitReason,
    FixPart,
    FrequentCase,
    KnowledgeAbout,
    KnowledgeAdded,
    KnowledgeChosen,
    KnowledgeFiles,
    KnowledgeHit,
    KnowledgeIn,
    KnowledgeMarks,
    KnowledgeNew,
    KnowledgeOut,
    KnowledgeSet,
    KnowledgeSummary,
    KnowledgeText,
    KnownProblem,
    KnownProblems,
    LaterIn,
    LessonIn,
    LessonOut,
    OpenLesson,
    OpenQuestion,
    Overview,
    PassageOut,
    Sighting,
    StatusColumn,
    StatusIn,
    StatusOut,
    StatusSaved,
    StatusValue,
    Steps,
    TicketCase,
    TicketCases,
    TicketDecided,
    TicketDecision,
    WaitingAnswer,
)
from app.core.db import only_reads
from app.decoders.documents import EXTENSIONS, ONLY
from app.domain.models import (
    Analysis,
    CheckState,
    KeptAnalysis,
    Knowledge,
    KnowledgeKind,
    KnowledgePart,
    User,
    Workspace,
)
from app.knowledge import (
    contract,
    domains,
    entries,
    fixes,
    reading,
    requirement_status,
    skills,
    sorting,
)
from app.knowledge.contract import FIELDS
from app.knowledge.library import Library
from app.llm import ai
from app.services import (
    access_tokens,
    auto_checks,
    evidence,
    fit,
    jobs,
    kept_analyses,
    open_questions,
    overview,
    roles,
    source_code,
    ticket_cases,
    workspaces,
)
from app.services.cleanup import expires_at
from app.services.workspaces import Role

router = APIRouter(prefix="/knowledge", tags=["knowledge"])

MOST_HITS = 20
MOST_SIGHTINGS = 20


def _out(x: Knowledge) -> dict:
    fields = ("id", "kind", "title", "filename", "pages", "size", "details", "updated_at")
    fields += ("pattern", "tags", "domain", "outdated", "start_here", "state", "error")
    details = {k: y for k, y in x.details.items() if k != entries.UNREAD}
    return {
        **{k: getattr(x, k) for k in fields}, "by": x.added_by.display_name, "details": details,
        "unread": bool(x.details.get(entries.UNREAD)),
    }  # fmt: skip


def _whole(s: Db, x: Knowledge) -> dict:
    """With what people can read about it elsewhere"""
    seen = auto_checks.sightings(s, x.id) if x.kind == KnowledgeKind.CASE else []
    first = (x.details.get("recording") or {}).get("id")
    shown = seen[:MOST_SIGHTINGS]
    there = entries.still_there(s, [first, *(y.measurement_id for y in shown)])
    answer = kept_analyses.answer_of(s, x) if x.kind == KnowledgeKind.CASE else None
    return {
        "recording_there": first in there,
        "kept_analysis": kept_analyses.of_case(s, x),
        "evidence": x.evidence,
        "answer": answer and answer.id,
        "cause": answer and answer.cause,
        "seen_in": len(seen),
        "sightings": [
            Sighting(
                filename=y.filename,
                measurement_id=y.measurement_id if y.measurement_id in there else None,
                total=y.total,
                seen_at=y.seen_at,
            )
            for y in shown
        ],
    }


def _passage(p: KnowledgePart) -> dict:
    return {k: getattr(p, k) for k in ("number", "page", "heading", "text", "state")}


def _find(s: Db, user: User, entry_id: str, needs: Role = Role.VIEW) -> Knowledge:
    x = s.get(Knowledge, entry_id)
    if x is None or not workspaces.Access(s, user).role(x.workspace_id):
        raise HTTPException(404, "This entry does not exist or was deleted.")
    workspaces.find(s, user, x.workspace_id, needs)
    return x


@router.get("")
def list_knowledge(s: Db, w: OpenWorkspace) -> list[KnowledgeOut]:
    return [KnowledgeOut(**_out(x)) for x in entries.entries(s, w.id)]


@router.get("/search")
def search(
    text: str, s: Db, w: OpenWorkspace, tag: Annotated[list[str] | None, Query()] = None,
    domain: str | None = None,
) -> list[KnowledgeHit]:  # fmt: skip
    """The search of the assistant, but also with what is outdated. `domain`: only this one"""
    only_reads(s)
    hits = entries.search(
        s, w.id, text[:500], MOST_HITS, tag or (), domain=domain, only=domain is not None
    )
    return [KnowledgeHit(**_passage(x.part), entry=KnowledgeOut(**_out(x.entry))) for x in hits]


@router.get("/summary")
def summary(s: Db, w: OpenWorkspace) -> KnowledgeSummary:
    waiting, together, of = entries.summary(s, w.id)
    sets = [KnowledgeSet(tags=list(tags), count=n) for tags, n in together.items()]
    return KnowledgeSummary(
        waiting=waiting, sets=sets, unsorted=of[None], sort_at_once=sorting.AT_ONCE,
        domains=[DomainOut(name=x, count=of[x]) for x in domains.of(w)],
    )  # fmt: skip


@router.put("/domains", status_code=204)
def change_domains(body: DomainsIn, s: Db, w: EditWorkspace) -> None:
    """Another list for this workspace. Entries keep their domain when it gets a new name."""
    s.refresh(w, with_for_update=True)  # two people can do it at the same time
    domains.change(s, w, [(x.name, x.was) for x in body.domains])
    s.commit()


# The proxy in front waits longer for this one too.
@router.post("/domains/propose", dependencies=[needs(roles.Feature.AI)])
def propose_domains(
    body: KnowledgeChosen, s: Db, w: EditWorkspace, user: CurrentUser
) -> dict[str, str]:
    """What the AI would choose for these entries, by their IDs. Nothing is saved."""
    if len(body.ids) > sorting.AT_ONCE:
        raise HTTPException(400, f"At most {sorting.AT_ONCE} entries at once.")
    return sorting.propose(s, user, w, body.ids)


@router.get("/overview")
def show_overview(s: Db, w: OpenWorkspace) -> Overview:
    """What new colleagues read first, which problems happen often, and what is still to do"""
    x = overview.of(s, w.id)
    entries = {
        k: [KnowledgeOut(**_out(y)) for y in x.pop(k)]
        for k in ("start", "back", "lessons", "unread")
    }
    frequent = [
        FrequentCase(entry=KnowledgeOut(**_out(y)), recordings=n, last_at=at)
        for y, n, at in x.pop("frequent")
    ]
    waiting = [
        WaitingAnswer(
            id=a.id, measurement_id=m.id, filename=m.filename, question=kept_analyses.asked(a),
            by=a.user.display_name, created_at=a.created_at, expires_at=expires_at(m),
        )
        for a, m in x.pop("waiting")
    ]  # fmt: skip
    learned = [OpenLesson(**y) for y in x.pop("learned")]
    return Overview(**x, **entries, frequent=frequent, waiting=waiting, learned=learned)


@router.get("/questions")
def list_questions(s: Db, w: OpenWorkspace) -> list[OpenQuestion]:
    """What the assistant could not answer with this knowledge"""
    return [OpenQuestion(**x) for x in open_questions.listed(s, w.id)]


@router.post("/questions/{analysis_id}/close", status_code=204)
def close_question(analysis_id: str, s: Db, w: EditWorkspace) -> None:
    open_questions.close(s, w.id, analysis_id)
    s.commit()


@router.post("/known")
def known(body: KnowledgeFiles, s: Db, w: OpenWorkspace) -> list[str]:
    return entries.known(s, w.id, body.checksums)


@router.post("/similar")
def similar(body: KnowledgeNew, s: Db, w: OpenWorkspace) -> list[KnowledgeOut]:
    """Rules and terms that say nearly the same, or the opposite"""
    found = entries.similar(s, w.id, body.title, body.text, body.without)
    return [KnowledgeOut(**_out(x)) for x in found]


@router.post("/marks", status_code=204)
def mark(body: KnowledgeMarks, s: Db, w: EditWorkspace) -> None:
    entries.mark(s, w.id, body.ids, body.add, body.remove, body.outdated, body.read, body.domain,
                   body.draft)  # fmt: skip
    s.commit()


@router.post("/remove", status_code=204)
def remove(body: KnowledgeChosen, s: Db, w: EditWorkspace, storage: Storage) -> None:
    entries.remove(s, storage, w.id, body.ids)


@router.post("/documents", status_code=201)
def add_document(
    file: UploadFile,
    s: Db,
    w: EditWorkspace,
    user: CurrentUser,
    storage: Storage,
    tag: Annotated[list[str] | None, Form()] = None,
    domain: Annotated[str | None, Form()] = None,
) -> KnowledgeAdded:
    """A worker reads it soon. The same file is only kept once."""
    name = (file.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    if not name.lower().endswith(EXTENSIONS):
        raise HTTPException(400, ONLY)
    content = file.file.read(entries.MOST_BYTES + 1)
    if len(content) > entries.MOST_BYTES:
        megabytes = entries.MOST_BYTES // 1_000_000
        raise HTTPException(413, f"A document can have {megabytes} MB.")
    x, new = entries.add_document(s, storage, w.id, user.id, name, content, tag or (), domain)
    s.commit()
    if new:
        reading.send()
    return KnowledgeAdded(**_out(x), new=new)


@router.post("/skills", status_code=201)
def add_skill(
    file: UploadFile, s: Db, w: EditWorkspace, user: CurrentUser, afterwards: BackgroundTasks
) -> KnowledgeOut:
    """From a file, such as one of another workspace. It is a draft until somebody has read it."""
    x = skills.add_file(s, w.id, user.id, file.file.read(skills.MOST_BYTES + 1))
    s.commit()
    return _sort(afterwards, user, KnowledgeOut(**_out(x)))


def _save(
    s: Db,
    user: User,
    workspace_id: str,
    body: KnowledgeIn,
    x: Knowledge | None = None,
    unread: bool = False,
) -> KnowledgeOut:
    recording = None
    if body.measurement_id:
        m = ready_measurement(s, body.measurement_id, user)
        recording = {"id": m.id, "filename": m.filename}
    elif body.analysis_id and (y := s.get(KeptAnalysis, body.analysis_id)):
        if y.workspace_id == workspace_id:
            recording = {k: y.recording[k] for k in ("id", "filename")}
    texts = body.model_dump(include=set().union(*FIELDS.values()))
    more = None
    if body.kind == KnowledgeKind.SKILL:
        of = body.area, body.draft, body.replaces
        more = skills.details(s, workspace_id, texts, *of, x, body.answers)
    x = entries.save(
        s, workspace_id, user.id, KnowledgeKind(body.kind), body.title, texts, recording, x,
        body.tags, body.outdated, body.pattern and body.pattern.model_dump(), body.start_here,
        _proof(s, workspace_id, body, x), unread, body.domain, more,
    )  # fmt: skip
    if not roles.may(user, roles.Feature.SHARE):
        x.sharing = "local"
    elif body.sharing is not None:
        x.sharing = body.sharing
    if body.analysis_id:
        open_questions.close(s, workspace_id, body.analysis_id)
        if x.kind == KnowledgeKind.CASE:
            number = body.cause_number
            kept_analyses.confirm(s, workspace_id, body.analysis_id, x.id, number)
    s.commit()
    return KnowledgeOut(**_out(x))


def _proof(s: Db, workspace_id: str, body: KnowledgeIn, x: Knowledge | None) -> dict | None:
    if body.kind != KnowledgeKind.CASE:
        return None
    if body.analysis_id and (a := kept_analyses.answer(s, workspace_id, body.analysis_id)):
        return evidence.of_answer(s, a, body.cause_number, body.evidence)
    if x is None:
        return None
    return x.evidence if body.evidence is None else evidence.only(x.evidence, body.evidence)


def _sort(afterwards: BackgroundTasks, user: User, x: KnowledgeOut) -> KnowledgeOut:
    """Nobody has to choose a domain: the AI does it when the person has gone on."""
    if x.domain is None and ai.available() and roles.may(user, roles.Feature.AI):
        afterwards.add_task(sorting.sort_new, [x.id], user.id, user.cookie)
    return x


@router.post("", status_code=201)
def add(
    body: KnowledgeIn, s: Db, w: EditWorkspace, user: CurrentUser, afterwards: BackgroundTasks
) -> KnowledgeOut:
    return _sort(afterwards, user, _save(s, user, w.id, body))


def _answer(s: Db, workspace_id: str, analysis_id: str) -> Analysis | KeptAnalysis:
    if x := kept_analyses.answer(s, workspace_id, analysis_id):
        return x
    raise HTTPException(404, "This analysis does not exist or was deleted.")


@router.get("/answers/{analysis_id}/steps")
def list_steps(
    analysis_id: str, s: Db, w: EditWorkspace, cause: Annotated[int | None, Query(ge=0)] = None
) -> Steps:
    """All steps of the conversation of an answer, to choose those that prove a case, and searches
    that can be its pattern. Also when its recording was deleted."""
    x = _answer(s, w.id, analysis_id)
    return Steps(**evidence.offered(s, x), patterns=collecting.patterns(s, x, cause))


# The proxy in front waits longer for this one, because the AI has to read a lot.
@router.post("/answers/{analysis_id}/draft", dependencies=[needs(roles.Feature.AI)])
def draft(analysis_id: str, body: DraftIn, s: Db, w: EditWorkspace, user: CurrentUser) -> DraftOut:
    x, given = _answer(s, w.id, analysis_id), body.model_dump(exclude={"cause_number", "case"})
    return DraftOut(**case_draft.write(s, user, x, w.id, body.cause_number, given, body.case))


@router.post("/answers/{analysis_id}/confirm", status_code=201)
def confirm(
    analysis_id: str, body: ConfirmIn, s: Db, w: EditWorkspace, user: CurrentUser,
    afterwards: BackgroundTasks,
) -> KnowledgeOut:  # fmt: skip
    """Somebody knows what it was. That is enough for a case, which the AI then completes."""
    x = _answer(s, w.id, analysis_id)
    s.refresh(x, with_for_update=True)  # two people can click at the same time
    given = collecting.case_of(s, x, body.cause_number, body.said)
    here = {"measurement_id": x.measurement_id} if isinstance(x, Analysis) else {}
    case = _save(s, user, w.id, KnowledgeIn(kind=KnowledgeKind.CASE, **given, **here), unread=True)
    if case.pattern:  # nobody has to think of “Check all recordings again”
        again = auto_checks.request_all(s, w.id, collecting.MOST_SEARCHED)
        s.commit()
        for job in again:
            jobs.dispatch(job)
    if ai.available() and roles.may(user, roles.Feature.AI):
        afterwards.add_task(
            collecting.complete, w.id, case.id, analysis_id, body.cause_number, body.said.strip(),
            user.id, user.cookie,
        )  # fmt: skip
    return case


@router.put("/answers/{analysis_id}/lessons/{number}")
def decide(
    analysis_id: str, number: int, body: LessonIn, s: Db, w: EditWorkspace, user: CurrentUser,
    afterwards: BackgroundTasks,
) -> LessonOut:  # fmt: skip
    """Keeps a rule or a term that the assistant has proposed in its answer, or not"""
    x = _answer(s, w.id, analysis_id)
    of = collecting.lesson(s, x, number)
    collecting.decide(x, number, {True: "kept", False: "no", None: None}[body.keep])
    if not body.keep:
        s.commit()
        return LessonOut(answer="no" if body.keep is False else None, entry=None)
    here = {"measurement_id": x.measurement_id} if isinstance(x, Analysis) else {}
    given = {k: of[k] for k in ("kind", "title", "text")}
    given["domain"] = contract.known(of.get("domain"), domains.of(w))
    tags = x.context.get("tags", [])
    # Without the ID of the answer: this does not solve it, so an open question stays open.
    entry = _sort(afterwards, user, _save(s, user, w.id, KnowledgeIn(**given, tags=tags, **here)))
    return LessonOut(answer="kept", entry=entry.id)


@router.get("/ask-back")
def ask_back(s: Db, user: CurrentUser) -> AskBack | None:
    """In all workspaces, because the person can be in another one now"""
    x = collecting.ask_back(s, user)
    return AskBack(**x) if x else None


@router.post("/answers/{analysis_id}/later", status_code=204)
def ask_later(analysis_id: str, body: LaterIn, s: Db, w: EditWorkspace) -> None:
    collecting.ask_later(s, _answer(s, w.id, analysis_id), body.never)
    s.commit()


@router.get("/found/{measurement_id}")
def found_in(measurement_id: str, s: Db, user: CurrentUser) -> KnownProblems:
    """The solved cases whose pattern is in this recording"""
    m = ready_measurement(s, measurement_id, user)
    if not workspaces.Access(s, user).memory(m):
        return KnownProblems(checking=False, found=[])
    counts = ("total", "total_ns", "first_ns")
    return KnownProblems(
        checking=m.check is not None and m.check.state == CheckState.PENDING,
        found=[
            KnownProblem(entry=KnowledgeOut(**_out(x)), **{k: found[k] for k in counts})
            for x, found in auto_checks.known_problems(s, m)
        ],
    )


@router.get("/found/{measurement_id}/{entry_id}")
def how_it_fits(
    measurement_id: str, entry_id: str, s: Db, user: CurrentUser, storage: Storage
) -> list[FitReason]:
    """Whether a solved case is about the same vehicle, control unit, version, signals and trouble
    codes. `entry_id`: one of another team begins with hub-"""
    m = ready_measurement(s, measurement_id, user)
    if not workspaces.Access(s, user).memory(m):
        raise HTTPException(404, "This recording is in no workspace that you can open.")
    if not (x := Library(s, user, m.workspace_id).case(entry_id)):
        raise HTTPException(404, "This case does not exist, or not any more.")
    return [FitReason(about=y.about, says=y.says, text=y.text)
            for y in fit.reasons(s, x, m, storage)]  # fmt: skip


@router.get("/{entry_id}")
def read(entry_id: str, s: Db, user: CurrentUser) -> KnowledgeText:
    x = _find(s, user, entry_id)
    parts = [PassageOut(**_passage(p)) for p in entries.parts(s, x)]
    return KnowledgeText(**_out(x), **_whole(s, x), parts=parts)


@router.put("/{entry_id}")
def change(
    entry_id: str, body: KnowledgeIn, s: Db, user: CurrentUser, afterwards: BackgroundTasks
) -> KnowledgeOut:
    x = _find(s, user, entry_id, Role.EDIT)
    return _sort(afterwards, user, _save(s, user, x.workspace_id, body, x))


@router.get("/{entry_id}/status")
def status(entry_id: str, s: Db, user: CurrentUser) -> StatusOut:
    proposed, columns = requirement_status.choices(s, _find(s, user, entry_id))
    names = ("value", "count", "meaning", "known")
    return StatusOut(
        proposed=proposed,
        columns=[
            StatusColumn(
                name=x.name, empty=x.empty,
                values=[StatusValue(**dict(zip(names, v, strict=True))) for v in x.values],
            )
            for x in columns
        ],
    )  # fmt: skip


@router.put("/{entry_id}/status")
def choose_status(entry_id: str, body: StatusIn, s: Db, user: CurrentUser) -> StatusSaved:
    x = _find(s, user, entry_id, Role.EDIT)
    # Two people can do it at the same time.
    s.get_one(Workspace, x.workspace_id, with_for_update=True)
    s.refresh(x)
    others = requirement_status.choose(s, x, body.column, body.values)
    s.commit()
    return StatusSaved(others=others)


@router.put("/{entry_id}/about")
def describe(entry_id: str, body: KnowledgeAbout, s: Db, user: CurrentUser) -> KnowledgeOut:
    x = _find(s, user, entry_id, Role.EDIT)
    entries.describe(s, x, body.title, body.tags, body.outdated, body.start_here, body.domain)
    s.commit()
    return KnowledgeOut(**_out(x))


@router.get("/{entry_id}/fix")
def read_fix(entry_id: str, s: Db, user: CurrentUser) -> list[FixPart]:
    """The code of the fix of a case, only for who may see source code"""
    x = _find(s, user, entry_id)
    if not fixes.may_see(s, user, x.id):
        raise HTTPException(403, source_code.NOT_YOURS)
    return [FixPart(name=y.name, path=y.path, text=y.text) for y in fixes.of_case(s, x.id)]


def _tickets(s: Db, user: User, entry_id: str, needs: Role) -> Knowledge:
    x = _find(s, user, entry_id, needs)
    if not x.details.get(entries.TICKETS):
        raise HTTPException(400, "This entry has no tickets.")
    return x


@router.get("/{entry_id}/cases")
def cases_of(entry_id: str, s: Db, user: CurrentUser) -> TicketCases:
    return TicketCases(**ticket_cases.listed(s, user, _tickets(s, user, entry_id, Role.VIEW)))


@router.post("/{entry_id}/cases", dependencies=[needs(roles.Feature.AI)])
def find_case(
    entry_id: str, s: Db, user: CurrentUser, storage: Storage, code: bool = False
) -> TicketCase | None:
    """The AI reads the most frequent problem that nobody has read yet. None: there is no more.
    `code`: also the changes of the source code that its tickets have a link to"""
    x = _tickets(s, user, entry_id, Role.EDIT)
    found = ticket_cases.next_one(s, user, x, _code(s, user, storage) if code else None)
    return found and TicketCase(**found)


@router.post("/{entry_id}/cases/{group_id}/changes", dependencies=[needs(roles.Feature.AI)])
def read_changes(
    entry_id: str, group_id: str, s: Db, user: CurrentUser, storage: Storage
) -> TicketCase:
    """The AI reads this problem again, with the changes of the source code"""
    x = _tickets(s, user, entry_id, Role.EDIT)
    code = _code(s, user, storage)
    return TicketCase(**ticket_cases.with_changes(s, user, x, group_id, code))


def _code(s: Db, user: User, storage: Storage) -> ticket_cases.Code:
    source_code.check_for_ai(user)
    return ticket_cases.Code(storage.local_tmp, access_tokens.for_git(s, user))


@router.put("/{entry_id}/cases/{group_id}")
def decide_case(
    entry_id: str, group_id: str, body: TicketDecision, s: Db, user: CurrentUser
) -> TicketDecided:
    x = _tickets(s, user, entry_id, Role.EDIT)
    case = ticket_cases.decide(s, user, x, group_id, body.keep)
    s.commit()
    return TicketDecided(case_id=case)


@router.delete("/{entry_id}", status_code=204)
def delete(entry_id: str, s: Db, user: CurrentUser, storage: Storage) -> None:
    x = _find(s, user, entry_id, Role.EDIT)
    entries.remove(s, storage, x.workspace_id, [x.id])
