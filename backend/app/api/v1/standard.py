"""Standard questions of a workspace, and the tests with them. See agent/standard.py. The proxy
in front waits longer for addresses with /ai/."""

from typing import Literal

from fastapi import APIRouter

from app.agent import standard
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
    StandardAnswer,
    StandardOut,
    StandardQuestionIn,
    StandardQuestionOut,
    StandardTestIn,
    StandardTestNext,
    StandardTestOut,
    StandardTestRow,
    StandardVerdict,
)
from app.domain.models import StandardQuestion, StandardTest, User
from app.services import roles

router = APIRouter(prefix="/ai/standard", tags=["ai"])
FOR_MEMBERS = needs(roles.Feature.AI)


def _question(x: StandardQuestion, filename: str) -> StandardQuestionOut:
    fields = ("id", "measurement_id", "question", "expected", "tags")
    given = {k: getattr(x, k) for k in fields}
    return StandardQuestionOut(**given, filename=filename, by=x.added_by.display_name)


def _row(x: StandardTest, user: User, given: dict) -> dict:
    fields = ("id", "note", "model", "entries", "created_at")
    return {
        **{k: getattr(x, k) for k in fields},
        "by": x.user.display_name,
        "mine": x.user_id == user.id,
        "questions": len(given),
        "verdicts": standard.count(given),
    }


def _whole(s: Db, x: StandardTest, user: User) -> dict:
    before, rows = standard.before(s, x), standard.answers(s, x)
    found = [
        StandardAnswer(
            id=a.id, measurement_id=a.measurement_id, filename=filename, question=a.question,
            expected=a.test["expected"], verdict=a.test["verdict"], why=a.test["why"],
            by=a.test["by"], before=before.get(a.test["question"]), result=a.result,
        )
        for a, filename in rows
    ]  # fmt: skip
    problem = standard.problem(standard.current(s, x))
    given = {a.id: a.test["verdict"] for a, _ in rows}
    return {**_row(x, user, given), "answers": found, "problem": problem}


@router.get("")
def read(s: Db, w: OpenWorkspace, user: CurrentUser) -> StandardOut:
    given = standard.verdicts(s, w.id)
    return StandardOut(
        questions=[_question(x, name) for x, name in standard.questions(s, w.id)],
        tests=[
            StandardTestRow(**_row(x, user, given.get(x.id, {}))) for x in standard.tests(s, w.id)
        ],
    )


def _save(
    s: Db, w: EditWorkspace, user: User, body: StandardQuestionIn, x: StandardQuestion | None = None
) -> StandardQuestionOut:
    m = ready_measurement(s, body.measurement_id, user)
    x = standard.save(s, w.id, user, m, body.question, body.expected, body.tags, x)
    s.commit()
    return _question(x, m.filename)


@router.post("/questions", status_code=201)
def add(
    body: StandardQuestionIn, s: Db, w: EditWorkspace, user: CurrentUser
) -> StandardQuestionOut:
    return _save(s, w, user, body)


@router.put("/questions/{question_id}")
def change(
    question_id: str, body: StandardQuestionIn, s: Db, w: EditWorkspace, user: CurrentUser
) -> StandardQuestionOut:
    return _save(s, w, user, body, standard.find_question(s, w.id, question_id))


@router.delete("/questions/{question_id}", status_code=204)
def delete_question(question_id: str, s: Db, w: EditWorkspace) -> None:
    """The tests that have asked it keep its answers."""
    s.delete(standard.find_question(s, w.id, question_id))
    s.commit()


@router.post("/tests", status_code=201, dependencies=[FOR_MEMBERS])
def start(body: StandardTestIn, s: Db, w: EditWorkspace, user: CurrentUser) -> StandardTestOut:
    """Only writes the questions down. The work begins with the first `next`."""
    x = standard.start(s, w.id, user, body.where, body.note)
    s.commit()
    return StandardTestOut(**_whole(s, x, user))


@router.get("/tests/{test_id}")
def read_test(test_id: str, s: Db, w: OpenWorkspace, user: CurrentUser) -> StandardTestOut:
    return StandardTestOut(**_whole(s, standard.find(s, w.id, test_id), user))


@router.post("/tests/{test_id}/next", dependencies=[FOR_MEMBERS])
def go_on(
    test_id: str, s: Db, w: EditWorkspace, user: CurrentUser, storage: Storage
) -> StandardTestNext:
    workspace_id = w.id
    wait = standard.advance(s, user, standard.find(s, workspace_id, test_id, user), storage)
    s.expire_all()
    x = standard.find(s, workspace_id, test_id)  # it can have been deleted meanwhile
    return StandardTestNext(**_whole(s, x, user), wait=wait)


@router.post("/tests/{test_id}/{what}", dependencies=[FOR_MEMBERS])
def after_a_problem(
    test_id: str, what: Literal["again", "skip"], s: Db, w: EditWorkspace, user: CurrentUser
) -> StandardTestOut:
    x = standard.find(s, w.id, test_id, user)
    standard.go_on(s, x, skip=what == "skip")
    s.commit()
    return StandardTestOut(**_whole(s, x, user))


@router.put("/tests/{test_id}/answers/{analysis_id}")
def correct(
    test_id: str,
    analysis_id: str,
    body: StandardVerdict,
    s: Db,
    w: EditWorkspace,
    user: CurrentUser,
) -> StandardTestOut:
    x = standard.find(s, w.id, test_id)
    standard.correct(s, user, x, analysis_id, body.verdict)
    s.commit()
    return StandardTestOut(**_whole(s, x, user))


@router.delete("/tests/{test_id}", status_code=204)
def delete_test(test_id: str, s: Db, w: EditWorkspace) -> None:
    s.delete(standard.find(s, w.id, test_id))
    s.commit()
