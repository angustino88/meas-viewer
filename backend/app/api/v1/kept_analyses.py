"""The archive: answers of the assistant whose recording was deleted. See
services/kept_analyses.py. Writing a case for one of them is in knowledge.py."""

from fastapi import APIRouter

from app.api.deps import CurrentUser, Db, OpenWorkspace
from app.api.schemas import KeptAnalysisOut, KeptChange, KeptList, KeptRow
from app.core.config import get_settings
from app.domain.models import AnalysisState, KeptAnalysis, Outcome, User
from app.services import kept_analyses, workspaces
from app.services.workspaces import Role

router = APIRouter(prefix="/kept-analyses", tags=["ai"])


def _base(x: KeptAnalysis, user: User) -> dict:
    return {
        "id": x.id,
        "question": x.question,
        "begins": x.context.get("begins", ""),
        "by": x.user.display_name,
        "mine": x.user_id == user.id,
        "created_at": x.created_at,
        "outcome": x.outcome,
        "outdated": x.outdated,
        "tags": x.context.get("tags", []),
    }


def _whole(s: Db, x: KeptAnalysis, user: User) -> KeptAnalysisOut:
    same, code = kept_analyses.again(s, x), x.context.get("code")
    return KeptAnalysisOut(
        **_base(x, user),
        state=AnalysisState.DONE,
        where=x.context.get("where", "").strip(),
        tickets=x.context.get("tickets", []),
        code=code and {**code, "hidden": "Source code is not kept in the archive."},
        start_ns=x.context.get("start_ns"),
        end_ns=x.context.get("end_ns"),
        error=None,
        steps=x.steps,
        most_steps=len(x.steps),
        result=x.result,
        ruled_out=x.ruled_out,
        case=kept_analyses.case_of(s, x.workspace_id, x),
        cause=x.cause,
        recording=x.recording,
        signals=x.signals,
        kept_at=x.kept_at,
        again=same and {"id": same.id, "filename": same.filename},
    )


@router.get("")
def list_kept(
    s: Db, w: OpenWorkspace, user: CurrentUser, text: str = "", outcome: Outcome | None = None
) -> KeptList:
    rows, total = kept_analyses.listed(s, w.id, text[:500], outcome)
    return KeptList(
        rows=[
            KeptRow(**_base(x, user), filename=x.recording["filename"], summary=x.result["summary"])
            for x in rows
        ],
        total=total,
        counts=kept_analyses.counts(s, w.id),
        days=get_settings().archive_days,
    )


@router.get("/{analysis_id}")
def read(analysis_id: str, s: Db, user: CurrentUser) -> KeptAnalysisOut:
    return _whole(s, kept_analyses.find(s, user, analysis_id), user)


@router.patch("/{analysis_id}")
def change(analysis_id: str, body: KeptChange, s: Db, user: CurrentUser) -> KeptAnalysisOut:
    x = kept_analyses.find(s, user, analysis_id)
    workspaces.find(s, user, x.workspace_id, Role.EDIT)
    if body.outdated is not None:
        x.outdated = body.outdated
    if body.settled is not None:
        kept_analyses.settle(x, body.settled)
    s.commit()
    return _whole(s, x, user)


@router.delete("/{analysis_id}", status_code=204)
def delete(analysis_id: str, s: Db, user: CurrentUser) -> None:
    kept_analyses.remove(s, user, kept_analyses.find(s, user, analysis_id))
    s.commit()
