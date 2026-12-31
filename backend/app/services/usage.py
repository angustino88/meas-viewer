"""What the report for administrators shows over time.

Recordings expire, so the past cannot be counted later. Each upload is counted when it is
complete, and the size of every workspace is noted once an hour. The last note of a day stays.
Each question to the AI is counted for the person who asked.
"""

from collections.abc import Iterable
from datetime import date, timedelta

from sqlalchemy import delete, func, inspect, select
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.orm import Session

from app.core.db import session_scope
from app.domain.models import AiUsageDay, Base, FileTime, UsageDay, Workspace, utcnow
from app.services import learned, workspaces

KEEP_DAYS = 400
OWN = " (own token)"  # after the model, for questions that the server has not paid


def today() -> date:
    return utcnow().date()


def _save(s: Session, rows: list[dict], change, table: type[Base] = UsageDay) -> None:
    """Several processes can add the row of a day at the same time."""
    if rows:
        dialect = postgresql if s.get_bind().dialect.name == "postgresql" else sqlite
        insert = dialect.insert(table).values(rows)
        key = [x.name for x in inspect(table).primary_key]
        s.execute(insert.on_conflict_do_update(index_elements=key, set_=change(insert)))


def count_upload(s: Session, workspace_id: str) -> None:
    if workspace_id == workspaces.EXAMPLES:
        return  # nobody has uploaded them
    row = {"day": today(), "workspace_id": workspace_id, "uploads": 1}
    _save(s, [row], lambda _: {"uploads": UsageDay.uploads + 1})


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
            _save(
                s,
                rows,
                lambda new: {
                    "recordings": new.excluded.recordings,
                    "size_bytes": new.excluded.size_bytes,
                },
            )
        for table in (UsageDay, AiUsageDay, FileTime):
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


_AI = ("questions", "failed", "uncounted", "prompt_tokens", "answer_tokens", "seconds")


def count_ai(user_id: str, kind: str, model: str, **numbers: float) -> None:
    """One question. In an own session, because one that failed counts too."""
    row = {"day": today(), "user_id": user_id, "kind": kind, "model": model[:200]}
    row |= {"questions": 1, **numbers}
    with session_scope() as s:
        _save(
            s,
            [row],
            lambda new: {x: getattr(AiUsageDay, x) + new.excluded[x] for x in _AI},
            AiUsageDay,
        )


def ai_today(s: Session, user_id: str) -> int:
    """The tokens that this person has used today with the key of the server"""
    tokens = func.sum(AiUsageDay.prompt_tokens + AiUsageDay.answer_tokens)
    mine = AiUsageDay.day == today(), AiUsageDay.user_id == user_id
    return int(s.scalar(select(tokens).where(*mine, ~AiUsageDay.model.endswith(OWN))) or 0)


def _ai_sums(s: Session, days: int, *by, only=()) -> list[dict]:
    rows = s.execute(
        select(*by, *(func.sum(getattr(AiUsageDay, x)).label(x) for x in _AI))
        .where(AiUsageDay.day > today() - timedelta(days=days), *only)
        .group_by(*by)
        .order_by(*by)
    )
    # The sum of whole numbers is a Decimal in PostgreSQL.
    return [
        {k: int(v) if k in _AI and k != "seconds" else v for k, v in x.items()}
        for x in rows.mappings()
    ]


def _ai_days(s: Session, days: int, only=()) -> list[dict]:
    """The days with a question, and always today as the last one"""
    history = _ai_sums(s, days, AiUsageDay.day, only=only)
    if not history or history[-1]["day"] != today():
        history.append({"day": today(), **dict.fromkeys(_AI, 0)})
    return history


def own_ai(s: Session, user_id: str, days: int) -> dict:
    """What this person has used with own tokens, also with those that are deleted by now"""
    only = AiUsageDay.user_id == user_id, AiUsageDay.model.endswith(OWN)
    uses = _ai_sums(s, days, AiUsageDay.kind, AiUsageDay.model, only=only)
    return {
        "days": days,
        "since": s.scalar(select(func.min(AiUsageDay.day)).where(*only)),
        "history": _ai_days(s, days, only),
        "uses": [x | {"model": x["model"].removesuffix(OWN)} for x in uses],
    }


def ai(s: Session, days: int) -> dict:
    """What the AI was asked: on each day, for each use, and by each person."""
    return {
        "since": s.scalar(select(func.min(AiUsageDay.day))),
        "history": _ai_days(s, days),
        "uses": _ai_sums(s, days, AiUsageDay.kind, AiUsageDay.model),
        "people": {x["user_id"]: x for x in _ai_sums(s, days, AiUsageDay.user_id)},
        "suggestions": learned.kept(s, days),
    }
