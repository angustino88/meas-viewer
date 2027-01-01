"""The source code in the answers of the assistant: which versions it has read, and taking the lines
out again for who may not see them, for the archive, and when the code was deleted."""

from collections.abc import Iterable

from sqlalchemy import or_, select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.domain.models import Analysis, CodeVersion

DELETED = "The source code was deleted."
STEPS = ("find_in_code", "read_code", "check_logic", "where_set", "who_set", "check_rule",
         "compare_code")  # fmt: skip


def without_code(steps: list[dict], why: str) -> list[dict]:
    """For who may not see it, for the archive, and after it was deleted. The places stay."""
    return [
        without_logic(x) | {"text": why, "compared": None}
        if x.get("places") or x.get("logic") or x["action"] in STEPS
        else x
        for x in steps
    ]


def without_logic(x: dict) -> dict:
    """Of a step or a result: the lines and values are from the code, the formulas are not."""

    def blank(rows: Iterable[dict]) -> list[dict]:
        return [row | {"code": ""} for row in rows]

    left = {"logic": blank(x.get("logic", ()))}
    if of := x.get("setters"):
        places = [p | {"checks": blank(p["checks"]), "sets": ""} for p in blank(of["places"])]
        left["setters"] = of | {"places": places}
    if of := x.get("rule"):
        left["rule"] = of | {"checks": blank(of["checks"])}
    return x | left


def chosen(context: dict) -> list[dict]:
    """The versions of a question: ID, project, version, and the folder if there are several"""
    code = context.get("code")
    return [code, *code.get("others", ())] if code else []


def forget(s: Session, x: CodeVersion) -> None:
    """Also in those of other workspaces that it is shared with"""
    of_project = select(CodeVersion.id).where(CodeVersion.workspace_id == x.workspace_id)
    code = Analysis.context["code"]
    others = [code["others"].as_string().contains(i) for i in s.scalars(of_project)]
    used = or_(code["id"].as_string().in_(of_project), *others)
    for a in s.scalars(select(Analysis).where(used)):
        if x.id in [y["id"] for y in chosen(a.context)]:
            a.steps = without_code(a.steps, DELETED)
            if a.result:
                a.result = without_logic(a.result)
                flag_modified(a, "result")
        elif any(_has_compared(e, x) for e in a.steps):
            # Its lines are only in the text. The places are of the version that is still there.
            gone = {"text": DELETED, "compared": None}
            a.steps = [e | gone if _has_compared(e, x) else e for e in a.steps]


def _has_compared(step: dict, x: CodeVersion) -> bool:
    return (step.get("compared") or {}).get("id") == x.id
