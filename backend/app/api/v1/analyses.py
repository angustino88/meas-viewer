"""Questions to the assistant about a recording. The browser asks for each step, see
services/agent.py. The proxy in front waits longer for addresses with /ai/."""

from fastapi import APIRouter, Response

from app.api.deps import CurrentUser, Db, Storage, needs, ready_measurement
from app.api.schemas import AnalysisIn, AnalysisNext, AnalysisOut, AnalysisRow
from app.domain.models import Analysis, User
from app.services import agent, roles

router = APIRouter(prefix="/measurements/{measurement_id}/ai/analyses", tags=["ai"])
FOR_MEMBERS = needs(roles.Feature.AI)


def _row(a: Analysis, user: User) -> dict:
    return {
        "id": a.id,
        "question": a.question,
        "state": a.state,
        "by": a.user.display_name,
        "mine": a.user_id == user.id,
        "created_at": a.created_at,
    }


def _whole(a: Analysis, user: User) -> dict:
    return {
        **_row(a, user),
        "tags": a.context.get("tags", []),
        "error": a.error,
        "steps": a.steps,
        "most_steps": agent.MOST_STEPS,
        "result": a.result,
    }


# Without the AI, and for visitors, what others have asked can still be read.
@router.get("")
def list_analyses(measurement_id: str, s: Db, user: CurrentUser) -> list[AnalysisRow]:
    m = ready_measurement(s, measurement_id, user)
    return [AnalysisRow(**_row(a, user)) for a in agent.listed(s, user, m)]


@router.post("", status_code=201, dependencies=[FOR_MEMBERS])
def ask(measurement_id: str, body: AnalysisIn, s: Db, user: CurrentUser) -> AnalysisOut:
    """Only keeps the question. The work begins with the first `next`."""
    m = ready_measurement(s, measurement_id, user)
    a = agent.start(
        s, user, m, body.question, body.where, body.tags, body.signals, body.start_ns, body.end_ns
    )
    s.commit()
    return AnalysisOut(**_whole(a, user))


@router.get("/{analysis_id}")
def read(measurement_id: str, analysis_id: str, s: Db, user: CurrentUser) -> AnalysisOut:
    m = ready_measurement(s, measurement_id, user)
    return AnalysisOut(**_whole(agent.find(s, user, m, analysis_id), user))


@router.post("/{analysis_id}/next", dependencies=[FOR_MEMBERS])
def go_on(
    measurement_id: str, analysis_id: str, s: Db, user: CurrentUser, storage: Storage
) -> AnalysisNext:
    """The next step. It takes as long as the AI thinks."""
    m = ready_measurement(s, measurement_id, user)
    wait = agent.advance(s, user, m, agent.find(s, user, m, analysis_id, own=True), storage)
    a = agent.find(s, user, m, analysis_id)
    return AnalysisNext(**_whole(a, user), wait=wait)


@router.post("/{analysis_id}/stop")
def stop(measurement_id: str, analysis_id: str, s: Db, user: CurrentUser) -> AnalysisOut:
    m = ready_measurement(s, measurement_id, user)
    a = agent.find(s, user, m, analysis_id, own=True)
    agent.stop(s, a)
    s.commit()
    return AnalysisOut(**_whole(a, user))


@router.post("/{analysis_id}/continue", dependencies=[FOR_MEMBERS])
def resume(measurement_id: str, analysis_id: str, s: Db, user: CurrentUser) -> AnalysisOut:
    m = ready_measurement(s, measurement_id, user)
    a = agent.find(s, user, m, analysis_id, own=True)
    agent.go_on(s, a)
    s.commit()
    return AnalysisOut(**_whole(a, user))


@router.delete("/{analysis_id}", status_code=204)
def delete(measurement_id: str, analysis_id: str, s: Db, user: CurrentUser) -> Response:
    m = ready_measurement(s, measurement_id, user)
    agent.remove(s, user, m, analysis_id)
    s.commit()
    return Response(status_code=204)
