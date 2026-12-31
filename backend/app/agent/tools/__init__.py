"""What the assistant can do in a recording, and which tools there are.

Each tool calculates something from the original samples and writes the result as a text. The AI and
the user get the same text, so everybody can see what the AI has seen. Samples and frames are never
in it, nor the names of files: other recordings are R1, R2 and so on.

A tool never waits: if signals have to be converted first, or a job has to run, it raises
`Waiting`, and is started again some time later.
"""

from app.agent import asking
from app.agent.context import Context
from app.agent.forms import AnyAction
from app.agent.results import Result
from app.agent.tools import (
    bus,
    causes,
    code,
    events,
    files,
    knowledge,
    logic,
    requirements,
    sensors,
    signals,
)
from app.agent.tools.tool import Given, Needs, Tool, describe
from app.agent.words import END, to_ns
from app.services import knowledge as knowledge_service
from app.services.errors import ServiceError

ASK_BACK = Tool(asking.ACTION, "Ask back", needs=Needs.PERSON)


FINISH = Tool(
    "finish",
    "Write the report",
    tells="""\
- finish: when you can answer the question, or when nothing more would help.""",
)


# In this order, the AI is told of them. A new one has its definition in its file, and a place here
EVERY = (
    ASK_BACK,
    knowledge.USE_SKILL,
    knowledge.SEARCH_KNOWLEDGE,
    knowledge.READ_CASE,
    requirements.CHECK_REQUIREMENT,
    signals.FIND_SIGNALS,
    signals.STATISTICS,
    signals.STATE_CHANGES,
    causes.WHAT_CHANGED,
    events.FIND_EVENTS,
    causes.TEST_CAUSE,
    events.OTHER_RECORDINGS,
    causes.WHAT_GOES_WITH,
    signals.USUAL_VALUES,
    signals.FREQUENCIES,
    sensors.CHECK_SENSOR,
    files.COMPARE_FILES,
    bus.BUS_FINDINGS,
    bus.TROUBLE_CODES,
    code.FIND_IN_CODE,
    code.READ_CODE,
    logic.CHECK_LOGIC,
    code.WHERE_SET,
    logic.WHO_SET,
    logic.CHECK_RULE,
    code.COMPARE_CODE,
    FINISH,
)


_BY_NAME = {x.name: x for x in EVERY}


def title(name: str) -> str:
    """For people. The AI can also name something that does not exist."""
    return _BY_NAME[name].title if name in _BY_NAME else name[:40]


def possible(
    code: bool,
    files: bool,
    skilled: bool,
    empty: bool = False,
    required: bool = False,
    asks: bool = False,
) -> dict[str, str]:
    """The names with their titles. The AI is not told of the others. `skilled`: with skills.
    `empty`: there is no knowledge to search. `required`: there are requirements in it. `asks`: a
    person can answer a question"""
    there = {Needs.CODE: code, Needs.FILES: files, Needs.SKILLS: skilled,
             Needs.KNOWLEDGE: not empty, Needs.REQUIREMENTS: required, Needs.PERSON: asks,
             Needs.NOTHING: True}  # fmt: skip
    return {x.name: x.title for x in EVERY if there[x.needs]}


def run(ctx: Context, x: AnyAction, most_letters: int) -> Result:
    def actions() -> dict[str, str]:
        required = knowledge_service.has_requirements(ctx.s, ctx.workspace_id, ctx.tags)
        there = possible(bool(ctx.versions), bool(ctx.beside), False, required=required)
        return {title: name for name, title in there.items()}

    start, end = to_ns(x.start_s, 0), to_ns(x.end_s, END)
    if end < start:
        raise ServiceError(400, "The end of the time is before its start.")
    given = Given(x, start, end, to_ns(x.least_s, 0), most_letters, actions)
    tool = _BY_NAME.get(x.action, FINISH)
    return tool.run(ctx, x, given)


def detail(ctx: Context, x: AnyAction) -> str:
    """What a step has asked for, in words for the user"""
    return describe(_BY_NAME.get(x.action, FINISH), ctx, x)
