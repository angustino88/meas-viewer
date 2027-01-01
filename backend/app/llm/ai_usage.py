"""How much each person has asked the AI, on each day. It never says what was asked."""

from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.days import save, today
from app.core.db import session_scope
from app.domain.models import AiUsageDay

OWN = " (own token)"  # after the model, for questions that the server has not paid
_AI = ("questions", "failed", "uncounted", "prompt_tokens", "answer_tokens", "seconds")


def count_ai(user_id: str, kind: str, model: str, **numbers: float) -> None:
    """One question. In an own session, because one that failed counts too."""
    row = {"day": today(), "user_id": user_id, "kind": kind, "model": model[:200]}
    row |= {"questions": 1, **numbers}
    with session_scope() as s:
        save(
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


def report(s: Session, days: int) -> dict:
    """What the AI was asked: on each day, for each use, and by each person."""
    return {
        "since": s.scalar(select(func.min(AiUsageDay.day))),
        "history": _ai_days(s, days),
        "uses": _ai_sums(s, days, AiUsageDay.kind, AiUsageDay.model),
        "people": {x["user_id"]: x for x in _ai_sums(s, days, AiUsageDay.user_id)},
    }
