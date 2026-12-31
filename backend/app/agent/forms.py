"""What the AI fills in: the next step, and the report"""

import re
from typing import Annotated

from pydantic import BeforeValidator, Field

from app.llm import ai
from app.llm.answers import Text, Texts, as_list


class CodeCheck(ai.Answer):
    """A condition in the source code, as a formula with signals. Without one, the recording does
    not have what it needs."""

    place: Text = ""
    formula: Text = ""
    missing: Text = ""


class Condition(ai.Answer):
    signal: Text = ""
    operator: Text = ""
    value: Text = ""


AREAS = ("software", "calibration", "vehicle", "bus", "design")  # where a cause is


def _maybe(value: object) -> float | None:
    """A model can leave it empty, or write "12 s"."""
    found = re.match(r"\s*-?\d+(\.\d+)?", str(value))
    return float(found[0]) if found else None


Seconds = Annotated[float | None, BeforeValidator(_maybe)]
Conditions = Annotated[list[Condition], BeforeValidator(as_list)]
Match = Annotated[str, BeforeValidator(lambda x: "any" if x == "any" else "all"),
                  Field(json_schema_extra={"enum": ["all", "any"]})]  # fmt: skip


class Action(ai.Answer):
    notes: Text = ""  # first, so that it thinks before it chooses
    why: Text = ""
    action: Text  # only those that are possible, see `_form`
    text: Text = ""
    domain: Text = ""
    signals: Texts = []
    conditions: Conditions = []
    match: Match = "all"
    least_s: Seconds = None
    start_s: Seconds = None
    end_s: Seconds = None


Checks = Annotated[list[CodeCheck], BeforeValidator(as_list)]


class CodeAction(Action):
    """With source code. Without it, the AI is not told of these fields."""

    checks: Checks = []
    value: Text = ""


class RequirementAction(ai.Answer):
    """More fields, when the knowledge has requirements"""

    when: Text = ""
    must: Text = ""


class Question(ai.Answer):
    question: Text
    why: Text = ""
    choices: Texts = []


class AskAction(ai.Answer):
    """One more field, when the AI can ask the user back"""

    questions: Annotated[list[Question], BeforeValidator(as_list)] = []


class AnyAction(AskAction, RequirementAction, CodeAction):
    """With all fields, to carry it out"""


class Cause(ai.Answer):
    title: Text
    likelihood: Annotated[Text, Field(json_schema_extra={"enum": ["high", "medium", "low"]})]
    why: Text = ""
    evidence: Texts = []
    test: Text = ""


class Advice(ai.Answer):
    kind: Annotated[Text, Field(json_schema_extra={"enum": ["fix", "test"]})]
    text: Text
    why: Text = ""
    evidence: Texts = []


class Offer(ai.Answer):
    kind: Annotated[
        Text, Field(json_schema_extra={"enum": ["signals", "events", "bookmark", "formula"]})
    ]
    title: Text
    signals: Texts = []
    conditions: Conditions = []
    match: Match = "all"
    least_s: Seconds = None
    start_s: Seconds = None
    end_s: Seconds = None
    formula: Text = ""
    unit: Text = ""


class Lesson(ai.Answer):
    """A rule or a term that may help with other recordings"""

    kind: Annotated[Text, Field(json_schema_extra={"enum": ["rule", "term"]})]
    title: Text
    text: Text
    domain: Text = ""
    evidence: Texts = []


Lessons = Annotated[list[Lesson], BeforeValidator(as_list)]


class Report(ai.Answer):
    summary: Text
    causes: Annotated[list[Cause], BeforeValidator(as_list)] = []
    advice: Annotated[list[Advice], BeforeValidator(as_list)] = []
    offers: Annotated[list[Offer], BeforeValidator(as_list)] = []
    open: Texts = []
    assumed: Texts = []
    domain: Text = ""
    learned: Lessons = []
    said: Text = ""


class CodeCause(Cause):
    area: Annotated[Text, Field(json_schema_extra={"enum": list(AREAS)})] = ""
    places: Texts = []


class CodeReport(Report):
    causes: Annotated[list[CodeCause], BeforeValidator(as_list)] = []
    logic: Text = ""
