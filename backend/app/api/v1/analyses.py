"""Questions to the assistant about a recording. The server works on them, see
services/runner.py, or the browser asks for each step. The proxy in front waits longer for
addresses with /ai/."""

from fastapi import APIRouter, Response

from app.agent import loop, runner, runs
from app.agent.steps import most_steps
from app.api.deps import (
    CurrentUser,
    Db,
    Storage,
    editable_measurement,
    needs,
    ready_measurement,
    require_ready,
)
from app.api.schemas import (
    AnalysisIn,
    AnalysisNext,
    AnalysisOut,
    AnalysisRow,
    AnswersIn,
    RuleOutIn,
    SettledIn,
)
from app.domain.models import Analysis, Measurement, User
from app.knowledge import contract, fixes
from app.services import (
    access_tokens,
    code_in_answers,
    jira,
    kept_analyses,
    open_questions,
    roles,
    source_code,
)
from app.services.workspaces import Access

router = APIRouter(prefix="/measurements/{measurement_id}/ai/analyses", tags=["ai"])
FOR_MEMBERS = needs(roles.Feature.AI)


def _row(a: Analysis, user: User) -> dict:
    return {
        "id": a.id,
        "question": a.question,
        "thread": runs.thread_of(a),
        "begins": a.context.get("begins", ""),
        "tickets": a.context.get("tickets", []),
        "state": a.state,
        "background": runs.in_background(a),
        "paused": runs.paused(a),
        "by": a.user.display_name,
        "mine": a.user_id == user.id,
        "created_at": a.created_at,
        "outcome": a.outcome,
    }


def _beside(s: Db, m: Measurement, a: Analysis, user: User) -> list[dict]:
    given = a.context.get("beside", [])
    there = {x.letter: x.m.filename for x in runs.beside(s, user, m, given)}
    return [{"letter": x["letter"], "filename": there.get(x["letter"])} for x in given]


def _whole(s: Db, m: Measurement, a: Analysis, user: User) -> dict:
    steps = contract.without_code(a.steps, lambda i: fixes.may_see(s, user, i))
    result, code = a.result, a.context.get("code")
    if why := source_code.hidden(s, user, a):
        steps = code_in_answers.without_code(steps, why)
        result = result and code_in_answers.without_logic(result)
    return {
        **_row(a, user),
        "tags": a.context.get("tags", []),
        "where": a.context.get("where", "").strip(),
        "error": a.error,
        "beside": _beside(s, m, a, user),
        "code": code and {**code, "hidden": why},
        "steps": steps,
        "most_steps": most_steps(a),
        "corrects": bool(a.context.get("drafts")),
        "result": result,
        "ruled_out": a.ruled_out,
        "case": kept_analyses.case_of(s, Access(s, user).memory(m), a),
        "cause": a.cause,
    }


# Without the AI, and for visitors, what others have asked can still be read.
@router.get("")
def list_analyses(measurement_id: str, s: Db, user: CurrentUser) -> list[AnalysisRow]:
    m = ready_measurement(s, measurement_id, user)
    return [AnalysisRow(**_row(a, user)) for a in runs.listed(s, user, m)]


@router.post("", status_code=201, dependencies=[FOR_MEMBERS])
def ask(measurement_id: str, body: AnalysisIn, s: Db, user: CurrentUser) -> AnalysisOut:
    """Keeps the question, and begins to work on it. With an own token, the first `next` does."""
    m = ready_measurement(s, measurement_id, user)
    after = runs.find(s, user, m, body.after) if body.after else None
    tickets = []
    if body.tickets:
        runs.may_have_ticket(m)
        logins = access_tokens.for_jira(s, user)
        s.commit()  # gives the connection to the database back while Jira is asked
        tickets = jira.read(logins, body.tickets)
    a = runs.start(
        s, user, m, body.question, body.where, body.tags, body.signals, body.start_ns, body.end_ns,
        [x for x in (body.code, *body.more_code) if x],
        runs.beside(s, user, m, [x.model_dump() for x in body.beside]), after,
        runner.possible(s, user), body.skill, tickets, body.asking,
    )  # fmt: skip
    s.commit()
    runner.begin(a)
    return AnalysisOut(**_whole(s, m, a, user))


@router.get("/{analysis_id}")
def read(measurement_id: str, analysis_id: str, s: Db, user: CurrentUser) -> AnalysisOut:
    m = ready_measurement(s, measurement_id, user)
    return AnalysisOut(**_whole(s, m, runs.find(s, user, m, analysis_id), user))


@router.post("/{analysis_id}/next", dependencies=[FOR_MEMBERS])
def go_on(
    measurement_id: str, analysis_id: str, s: Db, user: CurrentUser, storage: Storage
) -> AnalysisNext:
    """The next step, for a question that the server does not work on by itself. It takes as long as
    the AI thinks."""
    m = ready_measurement(s, measurement_id, user)
    wait = loop.advance(s, user, m, runs.find(s, user, m, analysis_id, own=True), storage)
    a = runs.find(s, user, m, analysis_id)
    return AnalysisNext(**_whole(s, m, a, user), wait=wait)


@router.post("/{analysis_id}/stop")
def stop(measurement_id: str, analysis_id: str, s: Db, user: CurrentUser) -> AnalysisOut:
    m = ready_measurement(s, measurement_id, user)
    a = runs.find(s, user, m, analysis_id, own=True)
    runs.stop(s, a)
    s.commit()
    return AnalysisOut(**_whole(s, m, a, user))


@router.post("/{analysis_id}/continue", dependencies=[FOR_MEMBERS])
def resume(measurement_id: str, analysis_id: str, s: Db, user: CurrentUser) -> AnalysisOut:
    m = ready_measurement(s, measurement_id, user)
    a = runs.find(s, user, m, analysis_id, own=True)
    runs.resume(s, user, m, a, runner.possible(s, user))
    s.commit()
    runner.begin(a)
    return AnalysisOut(**_whole(s, m, a, user))


@router.post("/{analysis_id}/answers", dependencies=[FOR_MEMBERS])
def answer(
    measurement_id: str, analysis_id: str, body: AnswersIn, s: Db, user: CurrentUser
) -> AnalysisOut:
    """To what the assistant has asked back. Without answers, it goes on without them."""
    m = ready_measurement(s, measurement_id, user)
    a = runs.find(s, user, m, analysis_id, own=True)
    loop.answer(s, a, body.step, body.answers, runner.possible(s, user))
    runner.begin(a)
    return AnalysisOut(**_whole(s, m, a, user))


@router.put("/{analysis_id}/causes/{number}")
def rule_out(
    measurement_id: str, analysis_id: str, number: int, body: RuleOutIn, s: Db, user: CurrentUser
) -> AnalysisOut:
    """People know that this cause was wrong, or take that back."""
    m = ready_measurement(s, measurement_id, user)
    a = runs.find(s, user, m, analysis_id)
    open_questions.rule_out(s, user, m, a, number, body.ruled_out, body.note)
    s.commit()
    return AnalysisOut(**_whole(s, m, a, user))


@router.put("/{analysis_id}/settled")
def settle(
    measurement_id: str, analysis_id: str, body: SettledIn, s: Db, user: CurrentUser
) -> AnalysisOut:
    """There is nothing to confirm in this answer, or there is again."""
    m = require_ready(editable_measurement(s, measurement_id, user))
    a = runs.find(s, user, m, analysis_id)
    kept_analyses.settle(a, body.settled)
    s.commit()
    return AnalysisOut(**_whole(s, m, a, user))


@router.delete("/{analysis_id}", status_code=204)
def delete(
    measurement_id: str, analysis_id: str, s: Db, user: CurrentUser, conversation: bool = False
) -> Response:
    """`conversation`: with all other questions of it"""
    m = ready_measurement(s, measurement_id, user)
    runs.remove(s, user, m, analysis_id, conversation)
    s.commit()
    return Response(status_code=204)
