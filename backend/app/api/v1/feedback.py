"""What users say about the tool: bugs, wishes and questions. The board of the administrators is in
admin.py."""

from typing import Annotated

from fastapi import APIRouter, Form, UploadFile
from fastapi.responses import FileResponse
from pydantic import Json

from app.api.deps import CurrentUser, Db, Storage
from app.api.schemas import (
    FeedbackCommentIn,
    FeedbackCommentOut,
    FeedbackIn,
    FeedbackNews,
    FeedbackOut,
    FeedbackRow,
)
from app.domain.models import Feedback, User
from app.services import feedback, roles

router = APIRouter(prefix="/feedback", tags=["feedback"])


def _read(pictures: list[UploadFile]) -> list[bytes]:
    """One more of each limit, so that the service sees what is too much."""
    some = pictures[: feedback.MOST_PICTURES + 1]
    return [x.file.read(feedback.MOST_PICTURE_BYTES + 1) for x in some]


def row(f: Feedback, comments: int, user: User) -> dict:
    mine = f.user_id == user.id
    return {
        "id": f.id,
        "number": f.number,
        "kind": f.kind,
        "title": f.title,
        "state": f.state,
        "by": f.user.display_name,
        "mine": mine,
        "unseen": mine and f.unseen,
        "comments": comments,
        "created_at": f.created_at,
        "updated_at": f.updated_at,
    }


def _out(s: Db, f: Feedback, user: User) -> FeedbackOut:
    said = feedback.comments(s, f)
    admin = roles.is_admin(user)
    pictures = feedback.picture_ids(s, f)

    def of(comment_id: str | None) -> list[str]:
        return [x for x, comment in pictures if comment == comment_id]

    return FeedbackOut(
        **row(f, len(said), user),
        text=f.text,
        pictures=of(None),
        page=f.page,
        about=f.about,
        can_delete=feedback.can_delete(s, user, f),
        priority=f.priority if admin else None,
        assigned_to_id=f.assigned_to_id if admin else None,
        said=[
            FeedbackCommentOut(
                id=x.id, by=x.user.display_name, text=x.text, at=x.created_at, pictures=of(x.id)
            )
            for x in said
        ],
    )


@router.get("")
def list_own(s: Db, user: CurrentUser) -> list[FeedbackRow]:
    return [FeedbackRow(**row(f, n, user)) for f, n in feedback.own(s, user)]


@router.get("/news")
def news(s: Db, user: CurrentUser) -> FeedbackNews:
    answers, board = feedback.news(s, user)
    return FeedbackNews(answers=answers, board=board)


@router.post("", status_code=201)
def create(
    body: Annotated[Json[FeedbackIn], Form()],
    s: Db,
    user: CurrentUser,
    storage: Storage,
    pictures: list[UploadFile] = [],  # noqa: B006
) -> FeedbackOut:
    """Text and pictures come together, so that a request never has only a part of them."""
    f = feedback.create(s, storage, user, _read(pictures), **body.model_dump())
    s.commit()
    return _out(s, f, user)


@router.get("/{feedback_id}")
def show(feedback_id: str, s: Db, user: CurrentUser) -> FeedbackOut:
    return _out(s, feedback.find(s, user, feedback_id), user)


@router.put("/{feedback_id}/seen", status_code=204)
def seen(feedback_id: str, s: Db, user: CurrentUser) -> None:
    f = feedback.find(s, user, feedback_id)
    if f.user_id == user.id:  # an administrator who reads it does not count
        f.unseen = False
        s.commit()


@router.post("/{feedback_id}/comments", status_code=201)
def comment(
    feedback_id: str,
    body: Annotated[Json[FeedbackCommentIn], Form()],
    s: Db,
    user: CurrentUser,
    storage: Storage,
    pictures: list[UploadFile] = [],  # noqa: B006
) -> FeedbackOut:
    f = feedback.find(s, user, feedback_id)
    feedback.comment(s, storage, user, f, _read(pictures), body.text)
    s.commit()
    return _out(s, f, user)


@router.get("/{feedback_id}/pictures/{picture_id}")
def picture(
    feedback_id: str, picture_id: str, s: Db, user: CurrentUser, storage: Storage
) -> FileResponse:
    p = feedback.find_picture(s, user, feedback_id, picture_id)
    # Not kept by the browser: somebody else can use the same computer.
    headers = {"Cache-Control": "private, no-store"}
    return FileResponse(storage.picture_path(p.id), media_type=p.media_type, headers=headers)


@router.delete("/{feedback_id}", status_code=204)
def delete(feedback_id: str, s: Db, user: CurrentUser, storage: Storage) -> None:
    pictures = feedback.delete(s, user, feedback.find(s, user, feedback_id))
    s.commit()
    for x in pictures:
        storage.picture_path(x).unlink(missing_ok=True)
