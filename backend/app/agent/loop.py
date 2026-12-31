"""Does one step after the other until there is a report.

In each step the AI chooses one tool, it is carried out here on the server, and the AI gets the
result as a text. At the end it writes a report, in which each cause names the steps that are its
evidence.

The server does this also when the browser is closed, see runner.py. With an own token, the browser
asks for each step instead. The access is checked again with each step.
"""

import logging
from collections.abc import Callable, Sequence
from datetime import datetime, timedelta
from functools import cache
from typing import Annotated

from pydantic import Field, create_model
from sqlalchemy import or_, update
from sqlalchemy.orm import Session

from app.agent import asking, report_check, tools
from app.agent.context import Context
from app.agent.forms import Action, AskAction, CodeAction, CodeReport, Report, RequirementAction
from app.agent.prompts import (
    AGAIN,
    FILES,
    NO_KNOWLEDGE,
    REQUIREMENTS,
    SKILLS,
    TALK,
    TICKET,
    TICKETS,
    WORK,
    WORK_CODE,
    WRITE,
    WRITE_AGAIN,
    WRITE_CODE,
    WRITE_REQUIREMENTS,
    WRITE_TALK,
    WRITE_TICKET,
    WRITE_TICKETS,
)
from app.agent.report import checked_report, clean, relied_on
from app.agent.runs import beside, talk_of
from app.agent.steps import (
    AT_FIRST,
    carry_out,
    first_look,
    most_steps,
    new_step,
    read_lines,
    repeats,
    requirements_step,
    tickets_of,
    told_ticket,
)
from app.agent.told import (
    about_recording,
    now_told,
    short_names,
    signals_of,
    steps_of,
    told_before,
    told_steps,
)
from app.agent.tools import causes
from app.agent.tools.knowledge import knows_nothing
from app.agent.tools.sensors import wrong_sensor
from app.core.config import get_settings
from app.domain.models import Analysis, AnalysisState, Measurement, User, utcnow
from app.knowledge import skill_texts
from app.knowledge.contract import Scope
from app.knowledge.library import Library
from app.llm import ai
from app.llm.answers import Text
from app.services import code_in_answers, kept_analyses, open_questions, source_code
from app.services.errors import ServiceError
from app.services.workspaces import Access
from app.storage.local import LocalStorage

log = logging.getLogger(__name__)

# Seconds. It is by far the longest answer. For a model that thinks first, 90 s were not enough, and
# then a second try with the same time was too late again.
FOR_THE_REPORT = 270
MOST_REPEATED = 2  # steps that were done before. Then it does not know what else to do
MORE_TO_CHECK = 3  # steps after a first answer in which the server has found something wrong


@cache
def form_of(
    code: bool, files: bool, skilled: bool, empty: bool, required: bool, asks: bool, must: bool
) -> type[Action]:
    """`must`: it can only ask the user back"""
    names = [asking.ACTION] if must else list(
        tools.possible(code, files, skilled, empty, required, asks))  # fmt: skip
    names = Field(json_schema_extra={"enum": names})
    base = CodeAction if code else Action
    more = (base, *[RequirementAction] * required, *[AskAction] * asks)
    return create_model(base.__name__, __base__=more, action=(Annotated[Text, names], ...))


def answer(
    s: Session, a: Analysis, step_id: str, answers: Sequence[str | None] | None,
    background: bool = False, late: bool = False,
) -> None:  # fmt: skip
    """What the user says to the question of the AI. `answers`: one for each question, None: they do
    not know. Without `answers`, it goes on without. `late`: because the time is over"""
    step = asking.waits(a.steps)
    too_late = ServiceError(409, "The assistant does not wait for this answer any more. When it "
                                 "is done, write it as your next question.")  # fmt: skip
    if a.state != AnalysisState.ASKING or not step or step["id"] != step_id:
        raise too_late
    if answers is not None and len(answers) != len(step["questions"]):
        raise ServiceError(400, "Give one answer for each question.")
    step = asking.left(step, late) if answers is None else asking.answered(step, answers)
    context = a.context if late else a.context | {"background": background, "lost": 0}
    done = s.execute(
        update(Analysis)
        .where(Analysis.id == a.id, Analysis.state == AnalysisState.ASKING)
        .values(state=AnalysisState.RUNNING, steps=[*a.steps[:-1], step], context=context,
                updated_at=utcnow(), busy_until=None),
        execution_options={"synchronize_session": False},
    )  # fmt: skip
    s.commit()
    s.refresh(a)
    if not done.rowcount:
        raise too_late


def not_answered(s: Session, a: Analysis) -> bool:
    """Goes on without an answer when the time for it is over. Returns whether it is."""
    step = asking.waits(a.steps)
    if a.state != AnalysisState.ASKING or not step or not asking.overdue(step):
        return False
    answer(s, a, step["id"], None, late=True)
    return True


def _until(seconds: float = 0) -> datetime:
    """So long nobody else works on it: for a question to the AI with a second try, and for the
    tool"""
    return utcnow() + timedelta(seconds=2 * max(seconds, get_settings().ai_timeout) + 60)


def advance(s: Session, user: User, m: Measurement, a: Analysis, storage: LocalStorage) -> bool:
    """One question to the AI with what it wants to know, or another look at what a step has waited
    for. Returns whether the next request should wait a moment."""
    if a.state == AnalysisState.ASKING:
        return not not_answered(s, a)
    now = utcnow()
    until = _until()
    claimed = s.execute(
        update(Analysis)
        .where(
            Analysis.id == a.id,
            Analysis.state == AnalysisState.RUNNING,
            or_(Analysis.busy_until.is_(None), Analysis.busy_until < now),
        )
        .values(busy_until=until)
    )
    s.commit()
    s.refresh(a)
    if not claimed.rowcount:
        return True
    analysis_id = a.id
    try:
        return _next(s, user, m, a, storage)
    except ServiceError as e:
        s.rollback()
        if e.status == 503:  # too many questions of others
            return True
        fail(s, analysis_id, e.message)
        return False
    except Exception:
        log.exception("A step of analysis %s failed", analysis_id)
        s.rollback()
        fail(s, analysis_id, "Something went wrong in this step. Try it again.")
        return False
    finally:
        s.rollback()
        s.execute(update(Analysis).where(Analysis.id == analysis_id).values(busy_until=None))
        s.commit()
        s.expire_all()


def fail(s: Session, analysis_id: str, why: str) -> None:
    _save(s, analysis_id, state=AnalysisState.FAILED, error=why)


def _save(s: Session, analysis_id: str, **values) -> None:
    """Only while it is running: the user can have stopped or deleted it meanwhile."""
    s.execute(
        update(Analysis)
        .where(Analysis.id == analysis_id, Analysis.state == AnalysisState.RUNNING)
        .values(updated_at=utcnow(), **values),
        execution_options={"synchronize_session": False},
    )
    s.commit()


def _next(s: Session, user: User, m: Measurement, a: Analysis, storage: LocalStorage) -> bool:
    analysis_id, steps, known = a.id, [dict(x) for x in a.steps], dict(a.signals)
    place, where = Access(s, user).memory(m), a.context["where"]
    testing = a.test_id is not None

    # Checked in each step: it can have been deleted, or be not allowed any more.
    code = [(x.get("folder", ""), source_code.for_ai(s, user, x["id"]))
            for x in code_in_answers.chosen(a.context)]  # fmt: skip
    others = beside(s, user, m, a.context.get("beside", ()))
    talk = [] if testing or "thread" not in a.context else [
        x for x in talk_of(s, user, m, a.context["thread"]) if x.id != a.id
    ]  # fmt: skip
    earlier = steps_of(s, user, a, talk)
    tags, wanted = a.context.get("tags", ()), a.context.get("skill")
    library, scope = Library(s, user, place), Scope(tags)
    offered = library.methods(scope, bool(code), wanted)
    if any(x.get("chosen") for x in steps):
        offered = [x for x in offered if x.id == wanted]
    methods = [x for x in steps if skill_texts.used([x])]

    def context_for(memo: dict) -> Context:
        read = read_lines([*earlier, *steps])
        listed = {" ".join(x["asked"]["text"].split()) for x in [*earlier, *steps]
                  if x["action"] == "where_set" and x.get("places")}  # fmt: skip
        return Context(s, m, storage, place, where, known, memo, tags, testing, code, read, listed,
                     others, offered, methods, hub_user=user)  # fmt: skip

    asker = ai.asker(user, "assistant")
    if not steps or steps[-1]["state"] != "waiting":
        look = context_for({})
        # Only to choose the next step. For the report, nobody needs them.
        required = library.has_requirements(scope)
        if required and (step := requirements_step(a, steps, earlier, look)):
            _save(s, analysis_id, steps=[*steps, step])
            return False
        mode = asking.mode_of(a.context, testing)
        asks = mode != asking.Mode.NEVER
        form = form_of(bool(code), bool(others), bool(offered), False, required, asks, False)
        many = look.signal_counts[2] > causes.MOST_COMPARED
        if step := first_look(a, m, steps, form, many):
            looked = [*a.context.get("looked", ()), step["action"]]
            _save(s, analysis_id, steps=[*steps, step], context=a.context | {"looked": looked})
            return False
        about = about_recording(s, m, a, look)
        names = {look.label(x): look.named(x) for x in signals_of(s, look.ids, a.signals.values())}
        # The first search stays: open_questions.py needs it to know what the knowledge lacks.
        searched = any(x["action"] == "search_knowledge" for x in steps)
        empty = searched and knows_nothing(look)
        about += "".join(f"\n{x}" for x in skill_texts.told(offered))
        room = get_settings().ai_list_chars
        tickets = tickets_of(a, [*earlier, *steps])
        about += "".join(f"\n\n{told_ticket(x)}" for x in tickets if x not in steps)
        if talk:
            before = told_before(talk, [x for x in earlier if x not in tickets])
            about, room = f"{about}\n\n{before}", room - len(before)
        drafts = a.context.get("drafts", [])
        doubts = report_check.told(drafts[-1]) if drafts else ""
        s.commit()  # gives the connection to the database back while the AI thinks
        left = most_steps(a) - len(steps)
        action, again = None, repeats(steps)
        rules = WORK_CODE if code else WORK
        rules += FILES * bool(others) + SKILLS * bool(offered) + REQUIREMENTS * required
        rules += TICKET * bool(tickets) + TICKETS * (len(tickets) > 1) + TALK * bool(talk)
        rules = ai.with_schema(rules + asking.RULES[mode], form)
        question = f"{about}\n\n{told_steps(steps, room)}"
        now = now_told(question, names, steps, doubts)
        if left > 0 and again < MOST_REPEATED:
            can_ask = not drafts and asking.possible(mode, steps, AT_FIRST)
            must = can_ask and asking.must(mode, steps, AT_FIRST)
            can = form_of(bool(code), bool(others), bool(offered), empty, required, can_ask, must)
            now_to = [*now, *[NO_KNOWLEDGE] * empty, *[AGAIN] * bool(drafts),
                      *asking.now(mode if can_ask or not drafts else asking.Mode.NEVER, steps,
                                  AT_FIRST),
                      f"Actions left before the report: {left}"]  # fmt: skip
            action = _or_finish(
                drafts,
                lambda: ai.ask_twice(
                    rules, _joined(question, now_to), can, asker, schema_told=True
                ),
            )
        if action is None or action.action == "finish":
            write, wanted = (WRITE_CODE, CodeReport) if code else (WRITE, Report)
            write += WRITE_TICKET * bool(tickets) + WRITE_TICKETS * (len(tickets) > 1)
            checked = any(x.get("requirement") for x in [*earlier, *steps])
            write += WRITE_REQUIREMENTS * checked + WRITE_TALK * bool(talk)
            write += asking.WRITE * bool(asking.rounds(steps)) + WRITE_AGAIN * bool(drafts)
            now_to = [*now, ai.with_schema(write, wanted)]
            _save(s, analysis_id, busy_until=_until(FOR_THE_REPORT))
            report = _or_finish(
                drafts,
                lambda: ai.ask_twice(rules, _joined(question, now_to), wanted, asker,
                                     FOR_THE_REPORT, schema_told=True),
            )  # fmt: skip
            if report:
                result = checked_report(report, steps, context_for({}), m, earlier)
                known_first = "\n".join([about, *names.values(), asking.said([*earlier, *steps])])
                found = report_check.check(result, [*earlier, *steps], known_first)
                drafts = [*drafts, {"result": result, "found": found}]
            if report and report_check.again(drafts, get_settings().ai_corrections):
                # More steps only once. After that, the text is corrected with what is there.
                more = MORE_TO_CHECK * (len(drafts) == 1 and report_check.needs_steps(found))
                context = a.context | {"drafts": drafts, "most": len(steps) + more}
                _save(s, analysis_id, signals=known, context=context)
                return False
            result = report_check.best(drafts)
            alone = place and not testing and not talk
            gap = open_questions.gap_of(steps, result) if alone else None
            outcome = None if testing else kept_analyses.at_first(result)
            context = {k: v for k, v in a.context.items() if k not in ("drafts", "looked")}
            context |= {"skills": used} if (used := skill_texts.used(steps)) else {}
            _save(
                s, analysis_id, state=AnalysisState.DONE, result=result, signals=known, gap=gap,
                outcome=outcome, steps=[*relied_on(result, earlier), *steps], context=context,
            )  # fmt: skip
            return False
        steps.append(new_step(action, steps, a.context.get("steps_before", 0)))
        if action.action == asking.ACTION and ask_back(action, steps, mode, can_ask, look):
            _save(s, analysis_id, steps=steps, signals=known, state=AnalysisState.ASKING)
            return False
    step = steps[-1]
    if step["state"] == "waiting":
        carry_out(step, context_for(step["memo"]))
        s.rollback()
        fine = step["action"] == "check_sensor" and not wrong_sensor(step["text"])
        done = step["state"] == "done"
        if done and step.get("given") and (step.pop("failed", False) or fine):
            steps.pop()  # nobody has asked for it, and the AI can still do it
    _save(s, analysis_id, steps=steps, signals=known)
    return step["state"] == "waiting"


def ask_back(x: Action, steps: list[dict], mode: asking.Mode, can: bool, look: Context) -> bool:
    """Puts the questions of the AI into its last step. Returns whether a person has to answer."""
    step = steps[-1]
    if step["state"] != "waiting":
        return False
    if not can:
        step |= {"state": "done", "text": "You cannot ask the user now. Go on without."}
        return False
    names = short_names(look)
    step["why"] = clean(step["why"], names, 500)
    given = asking.questions(
        getattr(x, "questions", ()), mode, lambda text, most: clean(text, names, most))  # fmt: skip
    return asking.ask(step, given)


def _or_finish[T](drafts: list[dict], ask: Callable[[], T]) -> T | None:
    """An answer that is there already is not lost when the AI cannot correct it."""
    try:
        return ask()
    except ServiceError as e:
        if e.status == 503 or not drafts:  # 503: too many questions of others, so it waits
            raise
        log.info("The AI could not correct its answer: %s", e)
        return None


def _joined(question: str, now: list[str]) -> str:
    return "\n\n".join([question, *now])
