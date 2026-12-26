"""What a workspace knows: documents, confirmed cases and rules. See services/knowledge.py."""

from fastapi import APIRouter, HTTPException, UploadFile

from app.api.deps import CurrentUser, Db, EditWorkspace, OpenWorkspace, ready_measurement
from app.api.schemas import (
    KnowledgeHit,
    KnowledgeIn,
    KnowledgeName,
    KnowledgeOut,
    KnowledgeText,
    PassageOut,
)
from app.decoders.documents import EXTENSIONS
from app.domain.models import Knowledge, KnowledgeKind, KnowledgePart, User
from app.services import knowledge, workspaces
from app.services.workspaces import Role

router = APIRouter(prefix="/knowledge", tags=["knowledge"])

MOST_HITS = 20


def _out(x: Knowledge) -> dict:
    fields = ("id", "kind", "title", "filename", "pages", "size", "details", "updated_at")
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
def search(text: str, s: Db, w: OpenWorkspace) -> list[KnowledgeHit]:
    """The same search as that of the assistant"""
    hits = knowledge.search(s, w.id, text[:500], MOST_HITS)
    return [KnowledgeHit(**_passage(x.part), entry=KnowledgeOut(**_out(x.entry))) for x in hits]


@router.post("/documents", status_code=201)
def add_document(file: UploadFile, s: Db, w: EditWorkspace, user: CurrentUser) -> KnowledgeOut:
    name = (file.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    if not name.lower().endswith(EXTENSIONS):
        raise HTTPException(400, "Only PDF, Word (.docx), Markdown and text files are supported.")
    content = file.file.read(knowledge.MOST_BYTES + 1)
    if len(content) > knowledge.MOST_BYTES:
        megabytes = knowledge.MOST_BYTES // 1_000_000
        raise HTTPException(413, f"A document can have {megabytes} MB.")
    x = knowledge.add_document(s, w.id, user.id, name, content)
    s.commit()
    return KnowledgeOut(**_out(x))


def _save(
    s: Db, user: User, workspace_id: str, body: KnowledgeIn, x: Knowledge | None = None
) -> KnowledgeOut:
    recording = None
    if body.measurement_id:
        m = ready_measurement(s, body.measurement_id, user)
        recording = {"id": m.id, "filename": m.filename}
    texts = body.model_dump(include={"symptom", "cause", "fix", "text"})
    x = knowledge.save(
        s, workspace_id, user.id, KnowledgeKind(body.kind), body.title, texts, recording, x
    )
    s.commit()
    return KnowledgeOut(**_out(x))


@router.post("", status_code=201)
def add(body: KnowledgeIn, s: Db, w: EditWorkspace, user: CurrentUser) -> KnowledgeOut:
    return _save(s, user, w.id, body)


@router.get("/{entry_id}")
def read(entry_id: str, s: Db, user: CurrentUser) -> KnowledgeText:
    x = _find(s, user, entry_id)
    parts = [PassageOut(**_passage(p)) for p in knowledge.parts(s, x)]
    return KnowledgeText(**_out(x), parts=parts)


@router.put("/{entry_id}")
def change(entry_id: str, body: KnowledgeIn, s: Db, user: CurrentUser) -> KnowledgeOut:
    x = _find(s, user, entry_id, Role.EDIT)
    return _save(s, user, x.workspace_id, body, x)


@router.put("/{entry_id}/title")
def rename(entry_id: str, body: KnowledgeName, s: Db, user: CurrentUser) -> KnowledgeOut:
    x = _find(s, user, entry_id, Role.EDIT)
    knowledge.rename(s, x, body.title)
    s.commit()
    return KnowledgeOut(**_out(x))


@router.delete("/{entry_id}", status_code=204)
def delete(entry_id: str, s: Db, user: CurrentUser) -> None:
    s.delete(_find(s, user, entry_id, Role.EDIT))
    s.commit()
