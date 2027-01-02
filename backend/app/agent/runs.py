"""The questions of a recording: ask one, find, stop, go on with and delete it"""

from collections.abc import Iterable, Sequence
from datetime import timedelta

from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.agent import asking
from app.agent.forms import Action
from app.agent.results import Beside
from app.agent.steps import most_steps, new_step, ticket_step
from app.agent.told import MOST_SHOWN
from app.core.config import get_settings
from app.domain import buses
from app.domain.models import (
    Analysis,
    AnalysisState,
    ChannelGroup,
    FrameIdSummary,
    Measurement,
    Signal,
    Status,
    User,
    utcnow,
)
from app.knowledge.library import Library
from app.llm import ai, ai_tokens
from app.services import ai_signals, jira, source_code
from app.services.errors import ServiceError
from app.services.folders import clean_tags
from app.services.workspaces import EXAMPLES, Access

MOST = 100  # analyses of a recording
PAUSED = timedelta(minutes=1)  # after so long without a step, no browser asks for the next one


def start(
    s: Session,
    user: User,
    m: Measurement,
    question: str,
    where: str,
    tags: list[str],
    shown: list[str],
    start_ns: int | None,
    end_ns: int | None,
    code: list[str] | None = None,
    beside: list[Beside] | None = None,
    after: Analysis | None = None,
    background: bool = False,
    skill: str | None = None,
    tickets: Sequence[jira.Ticket] = (),
    asks: asking.Mode = asking.Mode.NEVER,
) -> Analysis:
    """`after`: goes on with the conversation of this question, with its settings. What the AI has
    seen before is told to it again, so it may not see more than before. `background`: the caller
    gives it to runner.py after the commit. Else somebody has to call `advance`. `skill`: that
    the user has chosen. The AI gets it at once, and no other one. `tickets`: that the question
    is about. Everybody who can read the question can read them. `asks`: whether the AI can ask
    the user back. Only the first question of a conversation is asked until all is clear."""
    if not ai.available():
        raise ServiceError(404, "No AI is set up on this server.")
    if not (question := question.strip()):
        raise ServiceError(400, "Enter a question.")
    ai_tokens.need_one(s, user)
    count = select(func.count()).where(Analysis.measurement_id == m.id, Analysis.test_id.is_(None))
    if s.scalar(count) >= MOST:
        raise ServiceError(409, f"A recording can have {MOST} analyses. Delete one first.")
    talk: list[Analysis] = []
    if after:
        talk = _open_talk(s, user, m, after)
        where, tags = talk[-1].context["where"], talk[-1].context.get("tags", [])
        code = source_code.still_there(s, user, talk[-1].context)
        before = asking.mode_of(talk[-1].context, False)
        asks = asking.Mode.NEEDED if before == asking.Mode.FIRST else before
    beside = beside or []
    ids = [m.id, *(x.m.id for x in beside)]
    _check_where(s, ids, where)
    context = {"where": where, "tags": clean_tags(tags), "start_ns": start_ns, "end_ns": end_ns}
    context["asking"] = str(asks)
    if beside:
        context["beside"] = [
            {"id": x.m.id, "letter": x.letter, "offset_ns": x.offset_ns} for x in beside
        ]
    if code:
        context["code"] = source_code.for_question(s, user, code, m.workspace_id)
    if background:
        context["background"] = True
    if tickets:
        may_have_ticket(m)
        context["tickets"] = [x.about for x in tickets]
    elif talk and (before := talk[-1].context.get("tickets")):
        context["tickets"] = before
    method = None
    if skill:
        method = Library(s, user, Access(s, user).memory(m)).method(skill, bool(code))
        context["skill"] = method.id
    elif talk and (before := talk[-1].context.get("skill")):
        context["skill"] = before  # so that the AI can use a draft again
    a = Analysis(
        measurement_id=m.id,
        user_id=user.id,
        question=question,
        context=context,
        signals={},
        steps=[],
        state=AnalysisState.RUNNING,
    )
    may_see = ai_signals.allowed(where)
    rows = s.scalars(
        select(Signal)
        .join(ChannelGroup)
        .where(ChannelGroup.measurement_id.in_(ids), Signal.id.in_(shown), Signal.kind == "numeric")
        .options(joinedload(Signal.group))
    )
    there = {x.id for x in rows if may_see(x.group.name, x.group.source, x.origin)}
    chosen = [i for i in dict.fromkeys(shown) if i in there][:MOST_SHOWN]
    known = dict(talk[-1].signals) if talk else {}  # the earlier steps use their short names
    new = [i for i in chosen if i not in known.values()]
    first = max((int(n[1:]) for n in known), default=0) + 1
    a.signals = known | {f"S{n}": i for n, i in enumerate(new, first)}
    a.context |= {"shown": chosen}
    if talk:
        a.context |= {
            "thread": thread_of(talk[0]),
            "begins": talk[0].context.get("begins") or talk[0].question,
            "steps_before": max((int(x["id"][1:]) for y in talk for x in y.steps), default=0),
        }
    first_number = a.context.get("steps_before", 0) + 1
    a.steps = [ticket_step(x, n) for n, x in enumerate(tickets, first_number)]
    if method:
        first_step = Action(why="The user has chosen this skill.", action="use_skill",
                             text=method.id)  # fmt: skip
        step = new_step(first_step, a.steps, a.context.get("steps_before", 0))
        a.steps = [*a.steps, step | {"chosen": True}]
    s.add(a)
    s.flush()
    return a


def may_have_ticket(m: Measurement) -> None:
    if m.workspace_id == EXAMPLES:
        raise ServiceError(
            403, "Questions in the examples are visible to everyone on this server, so tickets "
                 "cannot be used. Upload the recording to your own workspace.",
        )  # fmt: skip


def thread_of(a: Analysis) -> str:
    """Of a conversation: the ID of its first question, also when that was deleted"""
    return a.context.get("thread") or a.id


def talk_of(s: Session, user: User, m: Measurement, thread: str) -> list[Analysis]:
    """All questions of a conversation that this user can see, the oldest first"""
    rows = s.scalars(
        select(Analysis)
        .where(
            Analysis.measurement_id == m.id,
            Analysis.test_id.is_(None),
            or_(Analysis.id == thread, Analysis.context["thread"].as_string() == thread),
            _visible(s, user, m),
        )
        .order_by(Analysis.created_at, Analysis.id)
    )
    return list(rows)


def _open_talk(s: Session, user: User, m: Measurement, after: Analysis) -> list[Analysis]:
    talk = talk_of(s, user, m, thread_of(after))
    if not talk:
        raise ServiceError(404, "This analysis does not exist or was deleted.")
    if any(x.state == AnalysisState.RUNNING for x in talk):
        raise ServiceError(409, "The assistant still works on the question before. Wait for it, "
                                "or stop it.")  # fmt: skip
    if any(x.state == AnalysisState.ASKING for x in talk):
        raise ServiceError(409, "The assistant waits for an answer to its question. Answer it, or "
                                "let it go on without.")  # fmt: skip
    return talk


def beside(s: Session, user: User, m: Measurement, given: Iterable[dict]) -> list[Beside]:
    """The other files of the window that the AI may read. Only of the same workspace, because
    everybody who can open it can read the answer."""
    access, found = Access(s, user), []
    for x in given:
        other = s.get(Measurement, x["id"])
        if (
            other
            and other.id != m.id
            and other.status == Status.READY
            and other.workspace_id == m.workspace_id
            and access.can_open(other)
        ):
            found.append(Beside(x["letter"], other, x["offset_ns"]))
    return found


def _check_where(s: Session, ids: list[str], where: str) -> None:
    """It is kept for all recordings, so it is often from another one. Then the AI would find
    nothing in all of its steps."""
    may_see = ai_signals.allowed(where)
    groups = s.execute(
        select(ChannelGroup.name, ChannelGroup.source)
        .where(ChannelGroup.measurement_id.in_(ids), ChannelGroup.sample_count > 0)
        .distinct()
    ).all()
    if not groups or any(may_see(*x) for x in groups):
        return
    origins = s.execute(
        select(ChannelGroup.name, ChannelGroup.source, Signal.origin)
        .join(Signal)
        .where(ChannelGroup.measurement_id.in_(ids), Signal.origin != "")
        .where(ChannelGroup.sample_count > 0)
        .distinct()
    )
    if any(may_see(*x) for x in origins):
        return
    # A question about a bus without a DBC file needs no signals.
    of = FrameIdSummary.measurement_id.in_(ids)
    channels = s.scalars(select(FrameIdSummary.can_channel).where(of).distinct())
    if not any(may_see("", buses.channel_name(x)) for x in channels):
        raise ServiceError(
            400,
            f"“Look only in” is “{where.strip()}”. No message or channel of this recording fits, "
            "so the assistant would find no signals. Change it or leave it empty.",
        )


def _visible(s: Session, user: User, m: Measurement):
    """Who can open the workspace sees all of them, because they are about its knowledge too. For
    others it is as with everything else that is not theirs."""
    mine = Analysis.user_id == user.id
    return or_(mine, Access(s, user).memory(m) is not None)


def listed(s: Session, user: User, m: Measurement) -> list[Analysis]:
    return list(
        s.scalars(
            select(Analysis)
            .where(
                Analysis.measurement_id == m.id, Analysis.test_id.is_(None), _visible(s, user, m)
            )
            .options(joinedload(Analysis.user))
            .order_by(Analysis.created_at.desc(), Analysis.id)
        )
    )


def find(s: Session, user: User, m: Measurement, analysis_id: str, own: bool = False) -> Analysis:
    a = s.scalar(
        select(Analysis).where(
            Analysis.id == analysis_id, Analysis.measurement_id == m.id, _visible(s, user, m)
        )
    )
    if a is None:
        raise ServiceError(404, "This analysis does not exist or was deleted.")
    if own and a.user_id != user.id:
        raise ServiceError(403, "Only the person who asked can do this.")
    return a


def remove(s: Session, user: User, m: Measurement, analysis_id: str, whole: bool = False) -> None:
    """`whole`: with all other questions of its conversation. Those of others stay if this user
    cannot edit the workspace."""
    a = find(s, user, m, analysis_id)
    all_of_them = Access(s, user).can_edit(m.workspace_id)
    wanted = talk_of(s, user, m, thread_of(a)) if whole and a.test_id is None else [a]
    ids = [x.id for x in wanted if all_of_them or x.user_id == user.id]
    if not ids:
        raise ServiceError(403, "Only the person who asked can do this.")
    s.execute(delete(Analysis).where(Analysis.id.in_(ids)))


def in_background(a: Analysis) -> bool:
    """Whether the server works on it. Else the browser of the person who asked does."""
    return bool(a.context.get("background")) and get_settings().ai_background > 0


def paused(a: Analysis) -> bool:
    """It is not finished, but goes on only when the person who asked opens the recording."""
    if a.state != AnalysisState.RUNNING or in_background(a):
        return False
    now = utcnow()
    return a.updated_at < now - PAUSED and (a.busy_until is None or a.busy_until < now)


def working(s: Session, workspace_ids: Iterable[str]) -> dict[str, list[Analysis]]:
    """The questions of each recording that are not finished, for the list of recordings"""
    rows = s.scalars(
        select(Analysis)
        .join(Measurement, Measurement.id == Analysis.measurement_id)
        .where(
            Measurement.workspace_id.in_(workspace_ids),
            Analysis.state.in_([AnalysisState.RUNNING, AnalysisState.ASKING]),
            Analysis.test_id.is_(None),
        )
        .options(joinedload(Analysis.user))
        .order_by(Analysis.created_at, Analysis.id)
    )
    found: dict[str, list[Analysis]] = {}
    for a in rows:
        found.setdefault(a.measurement_id, []).append(a)
    return found


def step_now(a: Analysis) -> int:
    """The number of the step that it does or thinks about. The report is no step."""
    done = len(a.steps) - bool(a.steps and a.steps[-1]["state"] == "waiting")
    return min(done + 1, most_steps(a))


def stop(s: Session, a: Analysis) -> None:
    if a.state in (AnalysisState.RUNNING, AnalysisState.ASKING):
        a.state = AnalysisState.STOPPED


def resume(s: Session, user: User, m: Measurement, a: Analysis, background: bool = False) -> None:
    """Only the last question of a conversation: the ones after it do not know of more steps.
    `background`: as for `start`, because the person can use another token now."""
    if a.test_id is None and talk_of(s, user, m, thread_of(a))[-1].id != a.id:
        raise ServiceError(409, "The conversation has continued. Ask your question at its end.")
    ai_tokens.need_one(s, user)
    a.context = {**a.context, "background": background, "lost": 0}
    go_on(s, a)


def go_on(s: Session, a: Analysis) -> None:
    """After it was stopped, or after the AI could not be reached"""
    if a.state in (AnalysisState.STOPPED, AnalysisState.FAILED):
        a.state, a.error, a.updated_at = AnalysisState.RUNNING, None, utcnow()
        if asking.waits(a.steps):  # it was stopped before somebody has answered
            step = dict(a.steps[-1])
            asking.again(step)
            a.state, a.steps = AnalysisState.ASKING, [*a.steps[:-1], step]
