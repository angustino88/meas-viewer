"""Calculate conditions of the source code with the recording"""

import math
import re
from collections import Counter

import numpy as np
import pyarrow.parquet as pq

from app.agent.context import MOST_SAMPLES, Context
from app.agent.forms import AnyAction, CodeCheck
from app.agent.results import Result
from app.agent.tools.code import MOST_GUARDS, _not_set, code_of, line_that_was_read, name_and_value
from app.agent.tools.rules import LEAST_DELAY, end_of, on_bus, steps_on_bus, values_during
from app.agent.tools.tool import Needs, Tool, with_names
from app.agent.words import (
    BEFORE,
    MOST_EVENTS,
    counted,
    place_of,
    seconds,
    span_of,
    state_of,
    to_ns,
    unit_of,
)
from app.domain.models import Signal
from app.processing import code_rule
from app.processing.compute import read_series
from app.services import source_code
from app.services.errors import ServiceError

MOST_CHECKS_OF_CODE = 10
MOST_CHECKS_OF_PLACES = 60
MOST_NEAR = 200_000_000  # ns
MOST_TRUE = 5  # times that are told of a condition


def _state_told(row: dict) -> str:
    if row["state"] == "unknown":
        return f"unknown, {row['why'] or 'the recording does not have it'}"
    state = "changes right here, so it is unclear" if row["state"] == "unclear" else row["state"]
    times = ", ".join(span_of(x["start_ns"], x["end_ns"]) for x in row["ranges"])
    return f"{state}. {f'It is true: {times}' if times else 'It is never true in the recording'}"


def _row(path: str, line: int, code: str, c: CodeCheck, at: int) -> dict:
    """A condition of the code, before it is calculated"""
    return place_of(path, line, line, "") | {
        "code": code, "formula": "", "state": "unknown", "why": c.missing.strip()[:200],
        "signals": [], "at_ns": at, "ranges": [], "values": [],
    }  # fmt: skip


def _rule_of(x: code_rule.Compared, rows: list[dict], match: str, seen: str, delay: int) -> dict:
    # The long ones say more than the first ones.
    longest = np.argsort(x.starts - x.ends, kind="stable")[:MOST_EVENTS]
    if not x.same_ns + x.different_ns:
        state = "unknown"
    elif len(x.starts):
        state = "differs"
    else:
        state = "fits" if x.expected or x.seen else "untested"
    return {
        "state": state, "seen": seen, "match": match, "checks": rows, "delay_ns": delay,
        "same_ns": x.same_ns, "different_ns": x.different_ns, "unknown_ns": x.unknown_ns,
        "expected": x.expected, "recorded": x.seen, "short": x.short, "total": len(x.starts),
        "differences": [
            {"start_ns": int(x.starts[i]), "end_ns": int(x.ends[i]),
             "kind": "more" if x.more[i] else "less", "values": []}
            for i in np.sort(longest)
        ],
    }  # fmt: skip


_RULES = {
    "fits": "The recording always follows the rule.",
    "untested": "Neither of them was ever true, so this recording says nothing about the rule.",
    "unknown": "Nothing could be compared, because conditions that decide are not recorded.",
}


_KINDS = {"less": "the rule says yes, but it was not recorded",
          "more": "it was recorded, but the rule says no"}  # fmt: skip
_ORIGINS = {"": "", "code": ", as in the code", "requirement": ", as in the requirement",
            "before": ", as it was in the version before"}  # fmt: skip


def _rule_told(x: dict) -> str:
    word = " and " if x["match"] == "all" else " or "
    code = word.join(r["formula"] or f"[{r['why'] or 'not recorded'}]" for r in x["checks"])
    lines = [f"The rule{_ORIGINS[x['origin']]}: {code}", f"Recorded: {x['seen']}"]
    if x["state"] == "differs":
        lines.append(f"They differ {counted(x['total'], 'time')}, {seconds(x['different_ns'])} in "
                     f"total, and are the same for {seconds(x['same_ns'])}.")  # fmt: skip
        if x["total"] > len(x["differences"]):
            lines.append(f"The {len(x['differences'])} longest ones:")
        for n, d in enumerate(x["differences"], 1):
            values = ", ".join(f"{v['name']} is {v['value']}" for v in d["values"])
            lines.append(f"{n}. {span_of(d['start_ns'], d['end_ns'])}: {_KINDS[d['kind']]}"
                         + (f" ({values})" if values else ""))  # fmt: skip
        if x["different_ns"] > x["same_ns"]:
            lines.append("They differ most of the time, so a formula is probably wrong, or the "
                         "state is also set somewhere else.")  # fmt: skip
    else:
        lines.append(_RULES[x["state"]])
    lines.append(f"The rule says yes {counted(x['expected'], 'time')}, and it was recorded "
                 f"{counted(x['recorded'], 'time')}.")  # fmt: skip
    if x["unknown_ns"] > x["delay_ns"]:  # at the start and the end, there is always a bit
        lines.append(f"Not known for {seconds(x['unknown_ns'])}, because something is missing.")
    if x["short"]:
        lines.append(f"{counted(x['short'], 'difference')} of up to {seconds(x['delay_ns'])} "
                     "left out, because the bus tells of a decision later.")  # fmt: skip
    return "\n".join(lines)


def _setter_of(found: source_code.Setters, text: str) -> source_code.Setter:
    if (m := re.search(r"\bP(\d+)\b", text)) and 0 < int(m[1]) <= len(found.rows):
        return found.rows[int(m[1]) - 1]
    raise ServiceError(
        400, f"“{text[:100]}” is none of the places that where_set has listed, such as P1."
    )


_ORDER = ("can", "unknown", "unchecked", "out", "other")
_VERDICTS = {"can": "can have set it", "unknown": "not known", "unchecked": "NOT CHECKED",
             "out": "ruled out"}  # fmt: skip


def _verdict_told(x: source_code.Setter, p: dict) -> list[str]:
    lines = [f"P{x.number} {x.path}:{x.write.line} `{x.code}`: {_VERDICTS[p['state']]}"
             + (f". {p['why']}" if p["why"] else "")]  # fmt: skip
    for r in p["checks"]:
        values = ", ".join(f"{v['name']} is {v['value']}" for v in r["values"])
        if r["formula"]:
            lines.append(f"  {r['formula']}{f' ({values})' if values else ''}: {_state_told(r)}")
        else:
            lines.append(f"  {r['why'] or 'A condition'}: unknown, not in the recording")
    if p["state"] == "unchecked":
        lines += [f"  {g.line}: {g.told()}" for g in x.write.guards[-MOST_GUARDS:]]
    return lines


def _left_told(places: list[dict]) -> str:
    count = Counter(p["state"] for p in places)
    if count["unchecked"]:
        return (f"{counted(count['unchecked'], 'place')} not checked, so this is not complete. Use "
                "who_set again with the conditions of all places.")  # fmt: skip
    if not count["can"] and not count["unknown"]:
        return ("All places are ruled out, so something does not fit: a formula, the moment, the "
                "version of the software, or it is set through a pointer.")  # fmt: skip
    if count["can"] + count["unknown"] == 1:
        left = next(f"P{n}" for n, p in enumerate(places, 1) if p["state"] in ("can", "unknown"))
        if count["can"]:
            return f"Only {left} is left."
        return (f"Only {left} is left, because the others are ruled out. But not all of its own "
                "conditions are known, so say what has to be recorded to be sure.")  # fmt: skip
    return ("More than one place is left. If they run one after the other, the last one counts. "
            "One whose conditions have become true right here fits better than one where they were "
            "true long before.")  # fmt: skip


def _told_of(number: int, row: dict) -> str:
    values = ", ".join(f"{x['name']} is {x['value']}" for x in row["values"])
    formula = f" as {row['formula']}" if row["formula"] else ""
    formula += f" ({values})" if values else ""
    return f"{number}. {row['path']}:{row['line']} `{row['code']}`{formula}: {_state_told(row)}"


def check_logic(ctx: Context, checks: list[CodeCheck], match: str, at: int) -> Result:
    """Whether conditions of the code were true at a moment, from the recorded samples"""
    if not checks:
        raise ServiceError(400, "This action needs at least one entry in `checks`.")
    rows = []
    for c in checks[:MOST_CHECKS_OF_CODE]:
        path, line = line_that_was_read(ctx, c.place)
        rows.append(_row(path, line, source_code.line_of(code_of(ctx), path, line), c, at))
    usable, near = _calculate_checks(ctx, rows, checks, at)
    usable = [x for x in usable if x]
    lines = [f"At {seconds(at)}:"]
    lines += [_told_of(n, row) for n, row in enumerate(rows, 1)]
    if len(usable) > 1:
        word = " and " if match == "all" else " or "
        together = ctx.signal(word.join(f"({x})" for x in usable))
        row = {"state": "unknown", "ranges": [], "why": ""}
        if not ctx.read([together]):
            _judge(ctx, row, together, at, near)
        less = " that can be calculated" if len(usable) < len(rows) else ""
        what = f"{'All' if match == 'all' else 'At least one'} of the conditions{less}"
        lines.append(f"{what}: {_state_told(row)}")
    used = list(dict.fromkeys(i for r in rows for i in r["signals"]))
    return Result(
        "\n".join(lines), used, [{"start_ns": at, "end_ns": at}],
        places=[{k: r[k] for k in ("path", "line", "end", "function")} for r in rows],
        logic=rows,
    )  # fmt: skip


def check_rule(
    ctx: Context,
    checks: list[CodeCheck],
    match: str,
    seen: str,
    start: int,
    end: int,
    delay: int,
    origin: str = "",
) -> Result:
    """Whether the whole recording does what conditions of the code say. `seen`: a formula for
    what must be true with them. `origin`: the code, a requirement, or the version before"""
    if not checks:
        raise ServiceError(400, "This action needs at least one entry in `checks`.")
    if not seen.strip():
        raise ServiceError(400, "`text` needs a formula for what was recorded, as S1 == 2.")
    rows, given = [], []
    for c in checks[:MOST_CHECKS_OF_CODE]:
        path, line = line_that_was_read(ctx, c.place)
        code = source_code.line_of(code_of(ctx), path, line)
        rows.append(place_of(path, line, line, "") | {
            "code": code, "formula": "", "why": c.missing.strip()[:200], "signals": []
        })  # fmt: skip
        given.append(ctx.condition(c.formula) if c.formula.strip() else None)
    shown = ctx.condition(seen)
    problems = ctx.read([x for x in (*given, shown) if x])
    if shown.id in problems:
        raise ServiceError(400, f"{shown.name} {problems[shown.id]}")
    there, cycle = on_bus(ctx, [x for x in (*given, shown) if x], problems)
    each = []
    for row, x in zip(rows, given, strict=True):
        if x:
            row["formula"], row["signals"] = x.name, [y.id for y in ctx.real([x])]
        if x and x.id in problems:
            row["why"] = f"{x.name} {problems[x.id]}"
        known = x and x.id not in problems
        each.append(steps_on_bus(ctx, x, there) if known else code_rule.NOT_KNOWN)
    delay = max(delay, min(max(2 * cycle, LEAST_DELAY), BEFORE))
    end = end_of(ctx, start, end)
    found = code_rule.compare(
        code_rule.joined(each, match == "all"), steps_on_bus(ctx, shown, there), start, end, delay
    )
    rule = _rule_of(found, rows, match, shown.name, delay)
    rule["origin"] = next(
        (x for x in ("code", "requirement", "before") if x in origin.casefold()), ""
    )
    values_during(ctx, rule["differences"], ctx.real([x for x in (*given, shown) if x]),
                        there)  # fmt: skip
    used = list(dict.fromkeys(
        [y.id for y in ctx.real([shown])] + [i for r in rows for i in r["signals"]]
    ))  # fmt: skip
    return Result(
        _rule_told(rule), used,
        [{k: d[k] for k in ("start_ns", "end_ns")} for d in rule["differences"][:3]],
        places=[{k: r[k] for k in ("path", "line", "end", "function")} for r in rows],
        rule=rule,
    )  # fmt: skip


def _calculate_checks(
    ctx: Context, rows: list[dict], checks: list[CodeCheck], at: int, cycle: int = 0
) -> tuple[list[str], int]:
    """Fills the rows of these checks. Returns the formulas that can be used, or nothing at
    their place, and how old a value can be."""
    known = [(row, ctx.condition(text), text, n) for n, (row, c) in enumerate(
        zip(rows, checks, strict=False)) if (text := c.formula.strip())]  # fmt: skip
    problems = ctx.read([x for _, x, _, _ in known]) if known else {}
    usable, near = [""] * len(rows), cycle
    for row, x, text, n in known:
        real = ctx.real([x])
        row["formula"], row["signals"] = x.name, [y.id for y in real]
        if x.id in problems:
            row["why"] = f"{x.name} {problems[x.id]}"
        else:
            own = max(_values_at(ctx, row, real, at), cycle)
            near = max(near, own)
            _judge(ctx, row, x, at, own)
            usable[n] = text
    return usable, near


def who_set(
    ctx: Context, text: str, value: str, checks: list[CodeCheck], at: int, signals: list[str]
) -> Result:
    """Which of all places can have set a name at a moment. Those that the AI has not checked
    are in the result too, so that none of them is forgotten."""
    if " ".join(text.split()) not in ctx.listed:
        raise ServiceError(400, f"Use where_set with `text` “{text[:100]}” first.")
    found = source_code.setters(code_of(ctx), text, value, calls=False)
    if not found.rows:
        raise ServiceError(400, _not_set(found))
    rows, of = [], []
    for c in checks[:MOST_CHECKS_OF_PLACES]:
        x = _setter_of(found, c.place)
        rows.append(_row(x.path, x.write.line, x.code, c, at) | {"function": x.write.function})
        of.append(x.number)
    # The bus tells of a change later than it was decided, up to one cycle.
    shown = ctx.real(ctx.signals(signals)) if signals else []
    problems = ctx.read(shown) if shown else {}
    cycle = max((_cycle_of(ctx, x) for x in shown if x.id not in problems), default=0)
    usable, near = _calculate_checks(ctx, rows, checks, at, min(cycle, MOST_NEAR))
    places = [
        _verdict(ctx, x, [(rows[n], usable[n]) for n in range(len(rows)) if of[n] == x.number],
                      at, near) for x in found.rows
    ]  # fmt: skip
    value = value.strip()[:100]
    lines = [f"{found.name} is set at {counted(len(places) + found.more, 'place')}. "
             f"At {seconds(at)}{f', for {value}' if value else ''}:"]  # fmt: skip
    for x, p in zip(found.rows, places, strict=True):
        if p["state"] != "other":
            lines += _verdict_told(x, p)
    if others := [f"P{x.number}" for x in found.rows if not x.fits]:
        lines.append(f"Another value: {', '.join(others)}")
    if found.more:
        lines.append(f"{found.more} further places were not looked at.")
    lines.append(_left_told(places))
    used = list(dict.fromkeys(i for r in rows for i in r["signals"]))
    # Those that are left first, and those with another value last
    order = sorted(range(len(places)), key=lambda n: _ORDER.index(places[n]["state"]))
    return Result(
        "\n".join(lines), used, [{"start_ns": at, "end_ns": at}],
        places=[{k: p[k] for k in ("path", "line", "end", "function")} for p in places],
        setters={"name": found.name, "value": value, "at_ns": at,
                 "more": found.more, "places": [places[n] for n in order]},
    )  # fmt: skip


def _verdict(
    ctx: Context, x: source_code.Setter, checks: list[tuple[dict, str]], at: int, near: int
) -> dict:
    """`near`: a condition that was true shortly before or after this moment counts too."""
    place = place_of(x.path, x.write.line, x.write.line, x.write.function) | {
        "code": x.code, "sets": x.write.value[:100], "why": "",
        "checks": [r for r, _ in checks],
    }  # fmt: skip
    states = [r["state"] for r, _ in checks]
    usable = [text for _, text in checks if text]
    if not x.fits:
        return place | {"state": "other"}
    if "false" in states:
        return place | {"state": "out"}
    if len(usable) > 1:
        together = ctx.signal(" and ".join(f"({text})" for text in usable))
        row = {"state": "unknown", "ranges": [], "why": ""}
        if not ctx.read([together]):
            _judge(ctx, row, together, at, near)
        if row["state"] == "false":
            return place | {"state": "out", "why": "Its conditions were not true together."}
    if "unknown" in states:
        return place | {"state": "unknown"}
    if x.write.how in ("macro", "branch") and not checks:
        where = "a macro" if x.write.how == "macro" else "another branch of an #if"
        return place | {"state": "unchecked", "why": f"It is in {where}."}
    if x.write.guards and not checks:
        return place | {"state": "unchecked"}
    if len(checks) < (all_of_them := len(x.write.guards)):
        why = f"Only {len(checks)} of its {all_of_them} conditions in the code were checked."
        return place | {"state": "can", "why": why}
    return place | {"state": "can"}


def _values_at(ctx: Context, row: dict, signals: list[Signal], at: int) -> int:
    """What people and the AI want to see next to "false". Returns the longest cycle."""
    longest = 0
    for x in signals:
        path = ctx.folder / x.file
        if pq.read_metadata(path).num_rows > MOST_SAMPLES:
            continue
        s = read_series(path, x.column)
        longest = max(longest, code_rule.cycle_of(s.t))
        if i := int(np.searchsorted(s.t, at, side="right")):
            value = state_of(x, float(s.v[i - 1])) + unit_of(x)
            row["values"].append({"signal": x.id, "name": x.name, "value": value})
    return min(longest, MOST_NEAR)


def _cycle_of(ctx: Context, x: Signal) -> int:
    path = ctx.folder / x.file
    if pq.read_metadata(path).num_rows > MOST_SAMPLES:
        return 0
    return code_rule.cycle_of(read_series(path, x.column).t)


def _judge(ctx: Context, row: dict, x: Signal, at: int, cycle: int) -> None:
    """`cycle`: how old a value on the bus can be"""
    path = ctx.folder / x.file
    if pq.read_metadata(path).num_rows > MOST_SAMPLES:
        row["why"] = "it has too many samples"
        return
    s = read_series(path, x.column)
    i = int(np.searchsorted(s.t, at, side="right")) - 1
    if i < 0 or at > s.t[-1] + max(BEFORE, code_rule.cycle_of(s.t)) or not math.isfinite(s.v[i]):
        row["why"] = "there is no valid value at this time"
        return
    true = np.nan_to_num(s.v) != 0
    # The control unit has calculated with values that are a bit older than those on the bus,
    # so a change right here can be before or after its decision.
    near = slice(
        max(min(i - 1, int(np.searchsorted(s.t, at - cycle))), 0),
        max(i + 2, int(np.searchsorted(s.t, at + cycle, side="right"))),
    )
    row["state"] = "unclear" if true[near].any() and not true[near].all() else (
        "true" if true[i] else "false"
    )  # fmt: skip
    edges = np.flatnonzero(np.diff(np.concatenate([[False], true, [False]]).astype(np.int8)))
    starts, ends = s.t[edges[::2]], s.t[np.minimum(edges[1::2], len(s.t) - 1)]
    # Those around this moment say more than the first ones.
    order = np.sort(np.argsort(np.maximum(starts - at, at - ends), kind="stable")[:MOST_TRUE])
    row["ranges"] = [{"start_ns": int(starts[k]), "end_ns": int(ends[k])} for k in order]


def _at_the_moment(ctx: Context, x: AnyAction) -> str:
    at = "" if x.start_s is None else f" at {seconds(to_ns(x.start_s, 0))}"
    return name_and_value(x) + at


def _rule_and_time(ctx: Context, x: AnyAction) -> str:
    text = with_names(ctx, x.text)
    return f"{text}, in the whole recording" if x.end_s is None else text


def _conditions(ctx: Context, x: AnyAction) -> str:
    count = len(x.checks[:MOST_CHECKS_OF_CODE])
    return f"{count} condition{'s' * (count != 1)} at {seconds(to_ns(x.start_s, 0))}"


CHECK_LOGIC = Tool(
    "check_logic",
    "Check the logic",
    tells="""\
- check_logic: `checks`, each with the `place` of a condition in code that you have read, such as \
"Brake/Abs.c:120", and a `formula` with signals that says the same, such as "S1 == 2 and S2 < \
1.4". `start_s` is the moment to look at. The server calculates each one on the samples: true, \
false or unclear. When the recording does not have a variable, leave `formula` empty, and write \
its name into `missing`. `match` says whether all or any of them must be true. Use one check for \
each part of a condition, so that it is clear which part has decided.""",
    run=lambda ctx, x, given: check_logic(ctx, x.checks, x.match, given.moment()),
    needs=Needs.CODE,
    detail=_conditions,
)


WHO_SET = Tool(
    "who_set",
    "Origin of the value",
    tells="""\
- who_set: the same `text` and `value` after where_set, `start_s` with the moment when it changed, \
`signals` with the signal that shows it on the bus, and `checks` for all places that can give this \
value: `place` is "P1", and `formula` or `missing` as in check_logic, one check for each \
condition. Says which places can have set it, which are ruled out, and which are not known.""",
    run=lambda ctx, x, given: who_set(ctx, x.text, x.value, x.checks, given.moment(), x.signals),
    needs=Needs.CODE,
    detail=_at_the_moment,
)


CHECK_RULE = Tool(
    "check_rule",
    "Check a rule",
    tells="""\
- check_rule: `checks` and `match` as in check_logic, and `text` with a formula for what the \
recording shows when the code does this, such as "S3 == 2". `value` is "code" if the conditions \
are as in the code, "requirement" if they are as a comment or the knowledge wants it, or \
"before" if they are as in an older version. Compares \
both over the whole recording, or from `start_s` to `end_s`, and lists every time when they \
differ. `least_s` is a delay that is allowed, such as a debounce time in the code. This finds a \
fault without knowing when it was, and shows whether an explanation is also true at all other \
times.""",
    run=lambda ctx, x, given: check_rule(
        ctx, x.checks, x.match, x.text, given.start, given.end, given.least, x.value
    ),
    needs=Needs.CODE,
    detail=_rule_and_time,
)
