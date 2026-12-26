"""What a workspace knows: documents, confirmed cases and rules. See services/knowledge.py."""

from typing import Annotated

from fastapi import APIRouter, Form, HTTPException, Query, UploadFile

from app.api.deps import CurrentUser, Db, EditWorkspace, OpenWorkspace, Storage, ready_measurement
from app.api.schemas import (
    KnowledgeAbout,
    KnowledgeAdded,
    KnowledgeChosen,
    KnowledgeFiles,
    KnowledgeHit,
    KnowledgeIn,
    KnowledgeMarks,
    KnowledgeOut,
    KnowledgeSet,
    KnowledgeSummary,
    KnowledgeText,
    KnownProblem,
    KnownProblems,
    OpenQuestion,
    PassageOut,
)
from app.decoders.documents import EXTENSIONS
from app.domain.models import CheckState, Knowledge, KnowledgeKind, KnowledgePart, User
from app.services import auto_checks, knowledge, open_questions, workspaces
from app.services.workspaces import Role

router = APIRouter(prefix="/knowledge", tags=["knowledge"])

MOST_HITS = 20


def _out(x: Knowledge) -> dict:
    fields = ("id", "kind", "title", "filename", "pages", "size", "details", "updated_at")
    fields += ("pattern", "tags", "outdated", "state", "error")
    return {**{k: getattr(x, k) for k in fields}, "by": x.added_by.display_name}


def _passage(p: KnowledgePart) -> dict:
    return {"number": p.number, "page": p.page, "heading": p.heading, "text": p.text}


def _find(s: Db, user: User, entry_id: str, needs: Role = Role.VIEW) -> Knowledge:
    x = s.get(Knowledge, entry_id)
    if x is None or not workspaces.Access(s, user).role(x.workspace_id):
        raise HTTPException(404, "This entry does not exist or was deleted.")
    workspaces.find(s, user, x.workspace_id, needs)
    return x


@router.get("")
def list_knowledge(s: Db, w: OpenWorkspace) -> list[KnowledgeOut]:
    return [KnowledgeOut(**_out(x)) for x in knowledge.entries(s, w.id)]


@router.get("/search")
def search(
    text: str, s: Db, w: OpenWorkspace, tag: Annotated[list[str] | None, Query()] = None
) -> list[KnowledgeHit]:
    """The search of the assistant, but also with what is outdated"""
    hits = knowledge.search(s, w.id, text[:500], MOST_HITS, tag or ())
    return [KnowledgeHit(**_passage(x.part), entry=KnowledgeOut(**_out(x.entry))) for x in hits]


@router.get("/summary")
def summary(s: Db, w: OpenWorkspace) -> KnowledgeSummary:
    waiting, together = knowledge.summary(s, w.id)
    sets = [KnowledgeSet(tags=list(tags), count=n) for tags, n in together.items()]
    return KnowledgeSummary(waiting=waiting, sets=sets)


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
    return knowledge.known(s, w.id, body.checksums)


@router.post("/marks", status_code=204)
def mark(body: KnowledgeMarks, s: Db, w: EditWorkspace) -> None:
    knowledge.mark(s, w.id, body.ids, body.add, body.remove, body.outdated)
    s.commit()


@router.post("/remove", status_code=204)
def remove(body: KnowledgeChosen, s: Db, w: EditWorkspace, storage: Storage) -> None:
    knowledge.remove(s, storage, w.id, body.ids)


@router.post("/documents", status_code=201)
def add_document(
    file: UploadFile,
    s: Db,
    w: EditWorkspace,
    user: CurrentUser,
    storage: Storage,
    tag: Annotated[list[str] | None, Form()] = None,
) -> KnowledgeAdded:
    """A worker reads it soon. The same file is only kept once."""
    name = (file.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    if not name.lower().endswith(EXTENSIONS):
        raise HTTPException(400, "Only PDF, Word (.docx), Markdown and text files are supported.")
    content = file.file.read(knowledge.MOST_BYTES + 1)
    if len(content) > knowledge.MOST_BYTES:
        megabytes = knowledge.MOST_BYTES // 1_000_000
        raise HTTPException(413, f"A document can have {megabytes} MB.")
    x, new = knowledge.add_document(s, storage, w.id, user.id, name, content, tag or ())
    s.commit()
    if new:
        knowledge.send()
    return KnowledgeAdded(**_out(x), new=new)


def _save(
    s: Db, user: User, workspace_id: str, body: KnowledgeIn, x: Knowledge | None = None
) -> KnowledgeOut:
    recording = None
    if body.measurement_id:
        m = ready_measurement(s, body.measurement_id, user)
        recording = {"id": m.id, "filename": m.filename}
    texts = body.model_dump(include={"symptom", "cause", "fix", "text"})
    x = knowledge.save(
        s, workspace_id, user.id, KnowledgeKind(body.kind), body.title, texts, recording, x,
        body.tags, body.outdated, body.pattern and body.pattern.model_dump(),
    )  # fmt: skip
    if body.analysis_id:
        open_questions.close(s, workspace_id, body.analysis_id)
    s.commit()
    return KnowledgeOut(**_out(x))


@router.post("", status_code=201)
def add(body: KnowledgeIn, s: Db, w: EditWorkspace, user: CurrentUser) -> KnowledgeOut:
    return _save(s, user, w.id, body)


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


@router.get("/{entry_id}")
def read(entry_id: str, s: Db, user: CurrentUser) -> KnowledgeText:
    x = _find(s, user, entry_id)
    parts = [PassageOut(**_passage(p)) for p in knowledge.parts(s, x)]
    return KnowledgeText(**_out(x), parts=parts)


@router.put("/{entry_id}")
def change(entry_id: str, body: KnowledgeIn, s: Db, user: CurrentUser) -> KnowledgeOut:
    x = _find(s, user, entry_id, Role.EDIT)
    return _save(s, user, x.workspace_id, body, x)


@router.put("/{entry_id}/about")
def describe(entry_id: str, body: KnowledgeAbout, s: Db, user: CurrentUser) -> KnowledgeOut:
    x = _find(s, user, entry_id, Role.EDIT)
    knowledge.describe(s, x, body.title, body.tags, body.outdated)
    s.commit()
    return KnowledgeOut(**_out(x))


@router.delete("/{entry_id}", status_code=204)
def delete(entry_id: str, s: Db, user: CurrentUser, storage: Storage) -> None:
    x = _find(s, user, entry_id, Role.EDIT)
    knowledge.remove(s, storage, x.workspace_id, [x.id])
