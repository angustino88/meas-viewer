"""The steps of a question: a new one, carrying it out, and those that the server does by itself"""

from dataclasses import asdict
from datetime import datetime, timedelta

from app.agent import asking, tools
from app.agent.context import Context
from app.agent.forms import Action, AnyAction
from app.agent.results import Result, Waiting
from app.agent.tools.knowledge import requirements_for
from app.core.config import get_settings
from app.domain.models import Analysis, Measurement, utcnow
from app.knowledge import skill_texts
from app.knowledge.contract import PREFIX
from app.processing import said_time
from app.services import jira
from app.services.errors import ServiceError

MOST_STEPS = 12
MORE_FOR_CODE = 4
MOST_NOTES = 2000  # letters
OF_ONE = 5  # one result can have this part of the question
AROUND = 500_000_000, 1_000_000_000  # ns before and after the moment of a question
MOST_VIEW = 30_000_000_000  # ns. When a person looks at a longer time, it is no moment
FIRST_WAIT = timedelta(minutes=1)  # for a look that nobody has asked for
GIVE_UP = timedelta(minutes=10)  # so long a step waits for signals or a job
# Only the server does these, before the first step of the AI
READ_TICKET, FIND_REQUIREMENTS = "read_ticket", "find_requirements"
AT_FIRST = ("use_skill", READ_TICKET, FIND_REQUIREMENTS, asking.ACTION)


def first_look(
    a: Analysis, m: Measurement, steps: list[dict], form: type[Action], many: bool
) -> dict | None:
    """Where every engineer looks first: what happened at the moment of the question, the trouble
    codes, the health of the bus, and sensors that cannot be right. It does not depend on the AI
    then, and costs none of its steps. A question that goes on with a conversation has seen it
    already. `many`: too many signals to look for the sensors by their names"""
    if not get_settings().ai_first_look or "thread" in a.context:
        return None
    if any(x["action"] not in AT_FIRST and not x.get("given") for x in steps):
        return None
    why = "The server always looks here first."
    wanted = [form(action=x, why=why)
              for x in ("trouble_codes", "bus_findings") if m.frame_count]  # fmt: skip
    wanted += [form(action="check_sensor", why=why)] * (not many)
    at = moment_of(a, m)
    if at and at[0] >= 2 * AROUND[0]:  # else there is nothing before it to compare with
        start, end = at[0] - AROUND[0], at[1] + AROUND[1] * (at[0] == at[1])
        wanted.insert(0, form(action="what_changed", why=why, start_s=start / 1e9, end_s=end / 1e9))
    done = a.context.get("looked", ())
    left = next((x for x in wanted if x.action not in done), None)
    if left is None:
        return None
    return new_step(left, steps, a.context.get("steps_before", 0)) | {"given": True}


def moment_of(a: Analysis, m: Measurement) -> tuple[int, int] | None:
    """That the question or an answer to the AI names, or a short part that the person looks at"""
    for text in (a.question, asking.said(a.steps)):
        if at := said_time.moment(text, m.duration_ns):
            return at
    start, end = a.context["start_ns"], a.context["end_ns"]
    if start is None or end is None or not 0 < end - start <= MOST_VIEW or start <= 0:
        return None
    return start, end


def most_steps(a: Analysis) -> int:
    """To read how to work, or what the problem is, is no work, so it does not cost a step. Neither
    does what the server has looked for by itself."""
    if "most" in a.context:  # an answer is corrected
        return a.context["most"]
    most = MOST_STEPS + MORE_FOR_CODE * bool(a.context.get("code"))
    looked = sum(x["action"] == FIND_REQUIREMENTS or x.get("given", False) for x in a.steps)
    looked += sum(bool(x.get("questions")) for x in a.steps)  # that a person had to answer
    return most + len(skill_texts.used(a.steps)) + len(tickets_in(a.steps)) + looked


def tickets_in(steps: list[dict]) -> list[dict]:
    """The steps that have read one"""
    return [x for x in steps if x.get("ticket")]


def tickets_of(a: Analysis, steps: list[dict]) -> list[dict]:
    """Those that this question has, also from an earlier question of the conversation"""
    last = {x["ticket"]["key"]: x for x in tickets_in(steps)}
    return [last[x["key"]] for x in a.context.get("tickets", ()) if x["key"] in last]


def told_ticket(step: dict) -> str:
    return f"The ticket, from {step['id']}:\n{step['text']}"


def read_lines(steps: list[dict]) -> list[tuple[str, int, int]]:
    """What the AI has seen of the code. A line that a search has found is not enough to judge."""
    return [
        (p["path"], p["line"], p["end"])
        for x in steps
        if x["action"] in ("read_code", "where_set", "compare_code")
        for p in x.get("places", ())
    ]


def new_step(x: Action, steps: list[dict], before: int) -> dict:
    """`before`: how many the conversation has had. Each number is there once."""
    asked = x.model_dump(exclude={"notes", "why"})
    step = {
        "id": f"E{before + len(steps) + 1}", "action": x.action, "why": x.why.strip()[:500],
        "notes": x.notes.strip()[:MOST_NOTES],
        "asked": asked, "title": tools.title(x.action), "detail": "",
        "state": "waiting",
        "since": utcnow().isoformat(), "memo": {}, **asdict(Result("")),
    }  # fmt: skip
    same = next((e for e in steps if e["asked"] == asked), None)
    if same:
        step |= {"state": "done", "memo": {}, "repeated": True,
                 "text": f"You have done this before, see {same['id']}."}  # fmt: skip
    return step


def repeats(steps: list[dict]) -> int:
    """How often the AI has done one of its own steps again. The first time that it does one of the
    server does not count, because a skill can begin with the trouble codes or the bus."""
    looked = [x["asked"] for x in steps if x.get("given")]
    count = 0
    for x in steps:
        if x.get("repeated") and x["asked"] in looked:
            looked.remove(x["asked"])
        else:
            count += x.get("repeated", False)
    return count


def ticket_step(x: jira.Ticket, number: int) -> dict:
    """It is done already: only the request with the question can open the token for Jira."""
    asked = Action(action=READ_TICKET, text=x.key).model_dump(exclude={"notes", "why"})
    return {
        "id": f"E{number}", "action": READ_TICKET, "asked": asked, "notes": "", "memo": {},
        "why": "The question belongs to this ticket.", "title": "Read the ticket", "detail": x.key,
        "state": "done", "since": utcnow().isoformat(), **asdict(Result(x.text)),
        "ticket": x.about,
    }  # fmt: skip


def requirements_step(
    a: Analysis, steps: list[dict], earlier: list[dict], ctx: Context
) -> dict | None:
    """Always the first look, so that it does not depend on the AI whether it knows what the vehicle
    has to do. A question that goes on with a conversation only gets what is new."""
    if any(x["action"] not in AT_FIRST or x["action"] == FIND_REQUIREMENTS for x in steps):
        return None
    tickets = tickets_in(steps)
    question = " ".join([a.question, *(x["ticket"]["title"] for x in tickets)])
    known = {(y["id"], y.get("part")) for x in earlier for y in x.get("sources", ())}
    found, ids = requirements_for(ctx, question, "\n".join(x["text"] for x in tickets), known)
    if not ids and earlier:
        return None
    found.text = shortened_text(found.text)
    asked = Action(action=FIND_REQUIREMENTS, text=question).model_dump(exclude={"notes", "why"})
    return {
        "id": f"E{a.context.get('steps_before', 0) + len(steps) + 1}", "action": FIND_REQUIREMENTS,
        "asked": asked, "notes": "", "memo": {}, "why": "What must the vehicle do here?",
        "title": "Search the requirements", "detail": ", ".join(ids) or "none with these words",
        "state": "done", "since": utcnow().isoformat(), **asdict(found),
    }  # fmt: skip


def carry_out(step: dict, ctx: Context) -> None:
    x = AnyAction(**step["asked"], why=step["why"])
    given = step.get("given", False)
    try:
        found = tools.run(ctx, x, most_letters())
    except Waiting:
        since = datetime.fromisoformat(step["since"])
        if utcnow() - since < (FIRST_WAIT if given else GIVE_UP):
            return
        step |= {"failed": True} if given else {}
        found = Result("This took too long, because the signals or the bus are still being read.")
    except ServiceError as e:
        step |= {"failed": True} if given else {}
        found = Result(e.message)
    finally:
        ctx.close()
    if x.action != "use_skill":  # which looks at its room itself
        found.text = shortened_text(found.text)
    detail = tools.detail(ctx, x)
    if x.action == "read_case" and PREFIX in x.text:  # people do not know it by its ID
        detail = found.sources[0]["title"] if found.sources else "A case of another team"
    step |= {"state": "done", "memo": {}, "detail": detail, **asdict(found)}


def shortened_text(text: str) -> str:
    most = most_letters()
    return text if len(text) <= most else f"{text[:most]}\n… (cut off, because it is too long)"


def most_letters() -> int:
    return max(get_settings().ai_list_chars // OF_ONE, 1000)
