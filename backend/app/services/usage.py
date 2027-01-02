"""What the report for administrators shows over time.

Recordings expire, so the past cannot be counted later. Each upload is counted when it is
complete, and the size of every workspace is noted once an hour. The last note of a day stays.
Each question to the AI is counted for the person who asked.
"""

from collections.abc import Iterable
from datetime import date, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.days import save, today
from app.core.db import session_scope
from app.domain.models import AiUsageDay, FileTime, TeamDay, UsageDay, Workspace
from app.llm import ai_usage
from app.services import costs, learned, workspaces

KEEP_DAYS = 400


def count_upload(s: Session, workspace_id: str) -> None:
    if workspace_id == workspaces.EXAMPLES:
        return  # nobody has uploaded them
    row = {"day": today(), "workspace_id": workspace_id, "uploads": 1}
    save(s, [row], lambda _: {"uploads": UsageDay.uploads + 1})


def note_sizes() -> None:
    with session_scope() as s:
        ids = s.scalars(
            select(Workspace.id).where(
                Workspace.trashed_at.is_(None), Workspace.id != workspaces.EXAMPLES
            )
        ).all()
        sizes, day = workspaces.usage(s, ids), today()
        # Not too many at once: a statement can only have so many values.
        for i in range(0, len(ids), 500):
            rows = [
                {
                    "day": day,
                    "workspace_id": x,
                    "uploads": 0,
                    "recordings": sizes.get(x, (0, 0))[0],
                    "size_bytes": sizes.get(x, (0, 0))[1],
                }
                for x in ids[i : i + 500]
            ]
            save(
                s,
                rows,
                lambda new: {
                    "recordings": new.excluded.recordings,
                    "size_bytes": new.excluded.size_bytes,
                },
            )
        costs.note_storage(s)
        for table in (UsageDay, TeamDay, AiUsageDay, FileTime):
            s.execute(delete(table).where(table.day < day - timedelta(days=KEEP_DAYS)))


def history(s: Session, days: int, now: Iterable[tuple[int, int]]) -> list[dict]:
    """One row for each of the last days that is known, for all workspaces together. `now` has
    the recordings and sizes of this moment, which are newer than the last note."""
    rows = s.execute(
        select(
            UsageDay.day,
            func.sum(UsageDay.uploads),
            func.sum(UsageDay.recordings),
            func.sum(UsageDay.size_bytes),
        )
        .where(UsageDay.day > today() - timedelta(days=days))
        .group_by(UsageDay.day)
        .order_by(UsageDay.day)
    )
    result = {
        day: {
            "day": day,
            "uploads": int(uploads),
            "recordings": None if recordings is None else int(recordings),
            "size_bytes": None if size is None else int(size),
        }
        for day, uploads, recordings, size in rows
    }
    last = result.setdefault(today(), {"day": today(), "uploads": 0})
    now = list(now)
    last["recordings"], last["size_bytes"] = sum(x for x, _ in now), sum(x for _, x in now)
    return list(result.values())


def uploads(s: Session, days: int) -> dict[str, int]:
    """In each workspace"""
    rows = s.execute(
        select(UsageDay.workspace_id, func.sum(UsageDay.uploads))
        .where(UsageDay.day > today() - timedelta(days=days))
        .group_by(UsageDay.workspace_id)
    )
    return {workspace_id: int(n) for workspace_id, n in rows}


def since(s: Session) -> date | None:
    """The first day that is known"""
    return s.scalar(select(func.min(UsageDay.day)))


def ai(s: Session, days: int) -> dict:
    """What the AI was asked, and how many of its suggestions people have kept"""
    return ai_usage.report(s, days) | {"suggestions": learned.kept(s, days)}
