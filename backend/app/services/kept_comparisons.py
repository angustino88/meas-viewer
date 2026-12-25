"""Comparisons of two database files that stay in the list of their workspace.

One is kept as soon as somebody works on it: reviews a message, writes a comment or starts a
session. Only looking at two files leaves nothing behind. It belongs to the workspace of the first
file, as reviews and comments do.
"""

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.domain.models import (
    BusDatabase,
    DatabaseComment,
    DatabaseReview,
    KeptComparison,
    User,
    utcnow,
)
from app.services.errors import ServiceError
from app.services.workspaces import Role

Files = dict[str, str]  # before_id, after_id, before_cluster, after_cluster


def files_of(x: KeptComparison) -> Files:
    return {
        name: getattr(x, name)
        for name in ("before_id", "after_id", "before_cluster", "after_cluster")
    }


def find(s: Session, files: Files) -> KeptComparison | None:
    return s.scalar(select(KeptComparison).filter_by(**files))


def keep(
    s: Session, user: User, files: Files, joined: str | None = None, apart: str | None = None
) -> KeptComparison:
    """The one of these files, which is made when there is none. Without pairs, those stay."""
    if (x := find(s, files)) is None:
        try:
            with s.begin_nested():
                x = KeptComparison(**files, joined="", apart="", updated_by_id=user.id)
                s.add(x)
        except IntegrityError:  # somebody else has started it at the same moment
            x = s.scalars(select(KeptComparison).filter_by(**files)).one()
    if joined is not None:
        x.joined = joined
    if apart is not None:
        x.apart = apart
    x.updated_by_id, x.updated_at = user.id, utcnow()
    s.flush()
    return x


def of(s: Session, workspace_id: str) -> list[KeptComparison]:
    """The last one that somebody has worked on comes first."""
    return list(
        s.scalars(
            select(KeptComparison)
            .join(BusDatabase, KeptComparison.before_id == BusDatabase.id)
            .where(BusDatabase.workspace_id == workspace_id)
            .options(
                joinedload(KeptComparison.before),
                joinedload(KeptComparison.after),
                joinedload(KeptComparison.updated_by),
            )
            .order_by(KeptComparison.updated_at.desc(), KeptComparison.id)
        )
    )


def counts(s: Session, rows: list[KeptComparison]) -> list[tuple[int, int]]:
    """For each: how many differences were reviewed, for all nodes together, and how many comments
    there are"""
    firsts = {x.before_id for x in rows}

    def of_each(table: type[DatabaseReview | DatabaseComment], *only) -> dict[tuple, int]:
        files = (table.before_id, table.after_id, table.before_cluster, table.after_cluster)
        found = select(*files, func.count()).where(table.before_id.in_(firsts), *only)
        return {tuple(row[:4]): row[4] for row in s.execute(found.group_by(*files))}

    reviewed, comments = (
        of_each(DatabaseReview, DatabaseReview.node == ""),
        of_each(DatabaseComment),
    )
    keys = [tuple(files_of(x).values()) for x in rows]
    return [(reviewed.get(key, 0), comments.get(key, 0)) for key in keys]


def stamp(s: Session, comparison_id: str) -> str:
    """Another text when somebody has reviewed something or has written or deleted a comment."""
    if (x := s.get(KeptComparison, comparison_id)) is None:
        return ""
    found = []
    for table in (DatabaseReview, DatabaseComment):
        row = select(func.count(), func.max(table.created_at)).filter_by(**files_of(x))
        found += s.execute(row).one()
    return " ".join(map(str, found))


def remove(s: Session, x: KeptComparison, user: User, role: Role | None) -> None:
    """With its reviews and comments. Those of other people only go when the owner says so."""
    files = files_of(x)
    if role != Role.OWNER:
        others = select(DatabaseComment.id).filter_by(**files)
        if s.scalar(others.where(DatabaseComment.user_id != user.id).limit(1)):
            raise ServiceError(
                403, "Other people have written comments here. Only the owner can delete it."
            )
    for table in (DatabaseReview, DatabaseComment):
        s.execute(delete(table).filter_by(**files))
    s.delete(x)
