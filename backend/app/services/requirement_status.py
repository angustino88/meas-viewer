"""Which column of a file with requirements is the status, and what each of its values means.

Each project has other names and values for it, such as “Supplier Status” with “Not agreed” or “30”.
Meadas knows the usual ones, see decoders/requirements.py. For all others a person says it once, and
the workspace remembers it for all files with the same columns, or with this column. Nothing is
guessed, because then a valid requirement could be left out without anybody noticing.

The values stay with the requirements, so nobody has to add the file again.
"""

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from sqlalchemy import select, update
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.decoders.requirements import (
    DRAFT,
    REJECTED,
    USED,
    like_status,
    meaning_of,
    named_status,
    plain,
    tidy,
)  # fmt: skip
from app.domain.models import (
    Knowledge,
    KnowledgePart,
    KnowledgeState,
    StatusRule,
    Workspace,
    utcnow,
)
from app.services.errors import ServiceError

STATUS = "status"  # in the details of a file, see `_apply`
MEANINGS = (USED, DRAFT, REJECTED)
AT_ONCE = 500  # rows of one command
MOST_KEPT = 1000  # values of a rule


@dataclass
class Column:
    name: str
    values: list[tuple[str, int, str, bool]]  # how often, its meaning, and whether it is known
    empty: int  # requirements without a value


def _key(value: str) -> str:
    return tidy(value).casefold()


def _rules(s: Session, workspace_id: str) -> list[StatusRule]:
    rows = select(StatusRule).where(StatusRule.workspace_id == workspace_id)
    return list(s.scalars(rows.order_by(StatusRule.updated_at.desc(), StatusRule.header)))


def _rule_for(rules: Sequence[StatusRule], columns: Sequence[str], header: str):
    """That of the same columns, else the newest one whose column is there too: a new version of a
    file can have one more column."""
    there = {plain(x) for x in columns}
    same = (x for x in rules if x.header == header)
    close = (x for x in rules if x.column and plain(x.column) in there)
    return next(same, None) or next(close, None)


def begin(s: Session, x: Knowledge, columns: Sequence[str], header: str) -> None:
    """After a file was read"""
    s.get_one(Workspace, x.workspace_id, with_for_update=True)  # nobody changes the rules meanwhile
    x.details = x.details | {STATUS: {"columns": list(columns), "header": header}}
    _apply(s, x, _rules(s, x.workspace_id))


def _apply(s: Session, x: Knowledge, rules: Sequence[StatusRule]) -> None:
    """Gives each requirement its state. The details have the column, whether a person has `chosen`
    it, and how many of its values nobody knows. `proposed`: when there is none, the column that
    looks like one. Without that, people have probably left out before what does not count."""
    of = x.details[STATUS]
    rule = _rule_for(rules, of["columns"], of["header"])
    column = _column_of(rule, of["columns"])
    said = rule.values if rule else {}
    states: dict[str, list[int]] = {REJECTED: [], DRAFT: []}
    count: Counter[str] = Counter()
    unknown = set()
    values: dict[str, Counter[str]] = {}
    p = KnowledgePart
    state = None
    rows = select(p.number, p.fields).where(p.knowledge_id == x.id).order_by(p.number)
    for number, fields in s.execute(rows).all():
        if fields is not None:  # else it goes on with the text of the one before
            value = fields.get(column, "") if column else ""
            state = said.get(_key(value)) or meaning_of(value) if value else USED
            if state is None:
                unknown.add(_key(value))
            count[state or USED] += 1
            if column is None and rule is None:
                for name, said_here in fields.items():
                    values.setdefault(name, Counter())[said_here] += 1
        if state in states:
            states[state].append(number)
    here = update(p).where(p.knowledge_id == x.id).execution_options(synchronize_session=False)
    s.execute(here.where(p.state.is_not(None)).values(state=None))
    for name, numbers in states.items():
        for i in range(0, len(numbers), AT_ONCE):
            s.execute(here.where(p.number.in_(numbers[i : i + AT_ONCE])).values(state=name))
    # Not "draft", which marks a skill that is not finished
    counts = {"rejected": count[REJECTED], "drafts": count[DRAFT]}
    left = {k: y for k, y in x.details.items() if k not in counts}
    now = of | {
        "column": column, "chosen": rule is not None, "unknown": len(unknown),
        "proposed": like_status(values),
    }  # fmt: skip
    x.details = left | {k: n for k, n in counts.items() if n} | {STATUS: now}


def _column_of(rule: StatusRule | None, columns: Sequence[str]) -> str | None:
    if rule is None:
        return named_status(columns)
    return next((x for x in columns if rule.column and plain(x) == plain(rule.column)), None)


def said_valid(x: Knowledge, p: KnowledgePart) -> bool:
    """Whether people have said that it counts, although the words of its status say something else
    or nothing. The AI reads these words too."""
    of = x.details.get(STATUS) or {}
    value = (p.fields or {}).get(of.get("column") or "")
    return bool(value and of.get("chosen") and not p.state and meaning_of(value) != USED)


# ---------------------------------------------------------------- what people choose


def _of(x: Knowledge) -> dict:
    if not (of := x.details.get(STATUS)):
        raise ServiceError(400, "This entry has no columns to choose from. Add the file again.")
    return of


def choices(s: Session, x: Knowledge) -> tuple[str | None, list[Column]]:
    """The column that is probably the status, and all that can be it, with their values"""
    of = _of(x)
    values: dict[str, Counter[str]] = {name: Counter() for name in of["columns"]}
    p, total = KnowledgePart, 0
    for fields in s.scalars(select(p.fields).where(p.knowledge_id == x.id, p.fields.is_not(None))):
        total += 1
        for name, value in fields.items():
            values[name][value] += 1
    rules = _rules(s, x.workspace_id)
    rule = _rule_for(rules, of["columns"], of["header"])
    found = []
    for name, count in values.items():
        fits = [r for r in rules if r.column and plain(r.column) == plain(name)]
        said = next((r.values for r in (rule, *fits) if r in fits), {})
        rows = []
        for value, n in count.most_common():
            meaning = said.get(_key(value)) or meaning_of(value)
            rows.append((value, n, meaning or USED, meaning is not None))
        found.append(Column(name, rows, total - count.total()))
    return of["column"] or of["proposed"], found


def choose(s: Session, x: Knowledge, column: str | None, values: Mapping[str, str]) -> int:
    """Remembers it for the workspace, and uses it for all files that it fits to. Returns how many
    others these are. Call it with the workspace locked."""
    of = _of(x)
    if column is not None and column not in of["columns"]:
        raise ServiceError(400, "This file has no such column.")
    rules = _rules(s, x.workspace_id)
    rule = next((r for r in rules if r.header == of["header"]), None)
    if rule is None:
        rule = StatusRule(workspace_id=x.workspace_id, header=of["header"], values={})
        s.add(rule)
        rules.append(rule)
    same = rule.column and column and plain(rule.column) == plain(column)
    said = {_key(value): meaning for value, meaning in values.items()} if column else {}
    kept = {k: v for k, v in (rule.values if same else {}).items() if k not in said}
    rule.values = dict([*said.items(), *kept.items()][:MOST_KEPT])
    rule.column, rule.updated_at = column, utcnow()
    s.flush()
    rules.sort(key=lambda r: r.updated_at, reverse=True)
    others = 0
    rows = select(Knowledge).where(
        Knowledge.workspace_id == x.workspace_id, Knowledge.state == KnowledgeState.READY,
        Knowledge.details[STATUS]["header"].as_string().is_not(None),
    )  # fmt: skip
    for entry in s.scalars(rows).all():
        has = entry.details[STATUS]
        if _rule_for(rules, has["columns"], has["header"]) is rule:
            _apply(s, entry, rules)
            flag_modified(entry, "updated_at")  # it stays: this is no new version
            others += entry.id != x.id and not entry.outdated
    return others
