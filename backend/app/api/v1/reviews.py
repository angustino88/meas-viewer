"""Working through the differences of two database files together. Everyone who can open both files
sees who has looked at what, and who can edit the workspace of the first one takes part."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload

from app.api.deps import CurrentUser, Db
from app.api.schemas import (
    ComparisonReview,
    ReviewComment,
    ReviewCommentIn,
    ReviewedFiles,
    ReviewMark,
    ReviewMarkIn,
)
from app.api.v1.databases import find_database
from app.domain.models import DatabaseComment, DatabaseReview, User
from app.services.workspaces import Access, Role

router = APIRouter(prefix="/databases/compare/review", tags=["databases"])

MOST_MARKS = 50_000  # of two buses, for all nodes together
MOST_COMMENTS = 1000


def _workspace(c: ReviewedFiles, s: Db, user: User, needs: Role = Role.VIEW) -> str:
    first = find_database(s, user, c.before, needs)
    second = find_database(s, user, c.after)
    for file, cluster in ((first, c.before_cluster), (second, c.after_cluster)):
        if cluster and cluster not in {x["name"] for x in file.clusters}:
            raise HTTPException(404, f"{file.filename} has no bus with this name.")
    return first.workspace_id


def _files(c: ReviewedFiles) -> dict[str, str]:
    return {
        "before_id": c.before,
        "after_id": c.after,
        "before_cluster": c.before_cluster,
        "after_cluster": c.after_cluster,
    }


def _review(c: ReviewedFiles, s: Db, user: User, workspace: str) -> ComparisonReview:
    marks = s.scalars(
        select(DatabaseReview)
        .filter_by(**_files(c), node=c.node)
        .options(joinedload(DatabaseReview.user))
    )
    comments = s.scalars(
        select(DatabaseComment)
        .filter_by(**_files(c))
        .options(joinedload(DatabaseComment.user))
        .order_by(DatabaseComment.created_at, DatabaseComment.id)
    )
    role = Access(s, user).role(workspace)
    return ComparisonReview(
        marks=[ReviewMark(key=x.key, by=x.user.display_name, at=x.created_at) for x in marks],
        comments=[
            ReviewComment(
                id=x.id,
                key=x.key,
                text=x.text,
                by=x.user.display_name,
                at=x.created_at,
                can_delete=_can_delete(x, user, role),
            )
            for x in comments
        ],
    )


def _can_delete(x: DatabaseComment, user: User, role: Role | None) -> bool:
    return role == Role.OWNER or (role == Role.EDIT and x.user_id == user.id)


def _check_space(s: Db, table: type[DatabaseReview | DatabaseComment], c, most: int) -> None:
    count = select(func.count()).select_from(table).filter_by(**_files(c))
    if s.scalar(count) >= most:
        raise HTTPException(409, f"Two files can have {most:,} of these. Delete one first.")


@router.get("")
def show(c: Annotated[ReviewedFiles, Depends()], s: Db, user: CurrentUser) -> ComparisonReview:
    return _review(c, s, user, _workspace(c, s, user))


@router.put("")
def mark(body: ReviewMarkIn, s: Db, user: CurrentUser) -> ComparisonReview:
    """The first one who has looked at it stays, until somebody takes the mark away."""
    workspace = _workspace(body, s, user, Role.EDIT)
    this = {**_files(body), "node": body.node, "key": body.key}
    if not body.reviewed:
        s.execute(delete(DatabaseReview).filter_by(**this))
        s.commit()
    elif s.scalar(select(DatabaseReview.id).filter_by(**this)) is None:
        _check_space(s, DatabaseReview, body, MOST_MARKS)
        s.add(DatabaseReview(**this, user_id=user.id))
        try:
            s.commit()
        except IntegrityError:  # somebody else did the same at this moment
            s.rollback()
    return _review(body, s, user, workspace)


@router.post("/comments", status_code=201)
def comment(body: ReviewCommentIn, s: Db, user: CurrentUser) -> ComparisonReview:
    workspace = _workspace(body, s, user, Role.EDIT)
    text = body.text.strip()
    if not text:
        raise HTTPException(400, "Enter a text.")
    _check_space(s, DatabaseComment, body, MOST_COMMENTS)
    s.add(DatabaseComment(**_files(body), key=body.key, text=text, user_id=user.id))
    s.commit()
    return _review(body, s, user, workspace)


@router.delete("/comments/{comment_id}", status_code=204)
def delete_comment(comment_id: str, s: Db, user: CurrentUser) -> None:
    """One's own. The owner of the workspace can delete all of them."""
    x = s.get(DatabaseComment, comment_id)
    if x is None:
        raise HTTPException(404, "This comment does not exist.")
    first = find_database(s, user, x.before_id)
    find_database(s, user, x.after_id)
    if not _can_delete(x, user, Access(s, user).role(first.workspace_id)):
        raise HTTPException(403, "Only the person who wrote it, or the owner, can delete it.")
    s.delete(x)
    s.commit()
