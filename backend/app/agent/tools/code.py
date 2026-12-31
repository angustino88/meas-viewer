"""Read the source code: search it, and see where something is set and what has changed"""

import re
from dataclasses import replace
from pathlib import Path

from app.agent.context import Context
from app.agent.forms import AnyAction
from app.agent.results import Result
from app.agent.tools.tool import Needs, Tool, the_text
from app.agent.words import counted, place_of
from app.domain.models import CodeVersion
from app.services import code_changes, code_links, source_code
from app.services.code_files import Code, Several
from app.services.errors import ServiceError

MOST_LINKS = 20  # variables that are signals
MOST_GUARDS = 10  # conditions of a place that are told


def _in_folder(x: code_changes.Change, folder: str) -> code_changes.Change:
    """With the paths that it has next to other versions"""
    if not folder:
        return x
    return replace(x, path=x.path and f"{folder}/{x.path}",
                   old_path=x.old_path and f"{folder}/{x.old_path}")  # fmt: skip


def _change_told(x: code_changes.Change) -> str:
    at = f"{x.path}:{x.line}" if x.path else f"it was at {x.old_path}:{x.old_line}"
    if x.what == "constant":
        values = {"changed": f"{x.old_value} → {x.value}", "added": x.value, "removed": x.old_value}
        return f"constant {x.name} {x.kind}: {values[x.kind]} ({at})"
    what = "outside of functions" if (x.what, x.kind) == ("file", "changed") else x.what
    return f"{what} {x.name} {x.kind} ({at}), +{x.added} -{x.removed} lines"


def _not_set(found: source_code.Setters) -> str:
    text = f"Nothing in the source code sets “{found.name}” directly. "
    if found.first:
        text += f"It only has a value from the start: {found.first[0].write.value}. "
    if found.similar:
        text += f"Names with the same words: {', '.join(found.similar)}. "
    return text + "Look for its other names with find_in_code. It can also be set by a pointer."


_HOW_KNOWN = {"people": "people have confirmed it", "code": "the code says it",
              "name": "it has the same name"}  # fmt: skip
_HOW = {"sent": "sends it on, with", "passed": "can be set by", "set": "="}


def _setter_told(x: source_code.Setter) -> str:
    w = x.write
    if w.how == "macro":
        what = "in a macro: see who uses it"
    elif w.how == "branch":
        what = f"= {w.value}, in another branch of an #if, so its conditions are not known"
    else:
        what = f"{_HOW[w.how]} {w.value}"
    function = f" in {w.function}" if w.function else ""
    lines = [f"P{x.number} {x.path}:{w.line}{function}: {what}"]
    if (left := len(w.guards) - MOST_GUARDS) > 0:
        lines.append(f"  … {counted(left, 'condition')} before these, see the code")
    lines += [f"  {g.line}: {g.told()}" for g in w.guards[-MOST_GUARDS:]]
    if not w.guards and w.how not in ("macro", "branch"):
        lines.append("  always, when the function runs")
    return "\n".join(lines)


def code_of(ctx: Context) -> Code:
    if not ctx.versions:
        raise ServiceError(400, "No source code was chosen for this question.")
    parts = tuple((folder, ctx.storage.code_path(x.id)) for folder, x in ctx.versions)
    return Several(parts) if len(parts) > 1 else parts[0][1]


def linked(ctx: Context, lines: list[tuple[str, str, str]]) -> list[str]:
    """Which signals the variables in these lines are: of each its file, function and text"""
    if not ctx.versions:
        return []
    if ctx.links is None:
        ctx.links = []
        for folder, version in ctx.versions:
            path = ctx.storage.code_path(version.id)
            every = code_links.of_recording(ctx.s, version, path, ctx.ids)
            every = code_links.within(folder, every) if folder else every
            ctx.links += [x for x in every if x.signal]
    found: dict[str, None] = {}
    known = {x.name for x in ctx.links}
    for path, function, text in lines:
        for name in re.findall(r"[A-Za-z_]\w*", text):
            if name in known and (x := code_links.of(ctx.links, name, path, function)):
                where = f" in {x.function or x.path}" if x.function or x.path else ""
                signal = f"{ctx.short(x.signal)} {x.signal_name}"
                found[f"{name}{where} is {signal} ({_HOW_KNOWN[x.how]})"] = None
            if len(found) == MOST_LINKS:
                break
    return ["Signals of the recording:", *found] if found else []


def find_in_code(ctx: Context, text: str) -> Result:
    found = source_code.search(code_of(ctx), text)
    if not found.places:
        return Result(
            "Nothing in the source code has these names or words, also not in another "
            "spelling. Try the name or the ID of the message, or a part of the name with *."
        )
    lines = [
        f"There is no “{name}”. Names with the same words, which can be something else: "
        + ", ".join(others)
        for name, others in found.similar.items()
    ]
    for x in found.places:
        lines.append(f"{x.path}{f', in {x.function}' if x.function else ''}"
                     f"{' (something is written here)' if x.writes else ''}:")  # fmt: skip
        lines += [f"{n}: {code}" for n, code in x.lines]
        if x.more:
            lines.append(f"… and {x.more} more lines of it have these names.")
    if found.more:
        lines.append(f"… and {found.more} more places. More exact names give fewer.")
    # First, because the rest can be too long.
    lines = linked(ctx, [(x.path, x.function, code) for x in found.places
                          for _, code in x.lines]) + lines  # fmt: skip
    return Result("\n".join(lines), places=[place_of(x.path, x.line, x.line, x.function)
                                            for x in found.places])  # fmt: skip


def read_code(ctx: Context, what: str, letters: int) -> Result:
    # Constants and callers need some room too.
    x = source_code.read(code_of(ctx), what, letters * 3 // 4)
    lines = [f"{x.path}, lines {x.start} to {x.end}"
             + (f", function {x.function}" if x.function else "")]  # fmt: skip
    lines += [f"{n}: {text}" for n, text in enumerate(x.lines, x.start)]
    if x.goes_on:
        lines.append(f"The function goes on: read {x.path}:{x.end + 1}.")
    if x.others:
        lines.append(f"Functions with the same name are at {', '.join(x.others)}.")
    if x.callers:
        lines.append("Called by " + ", ".join(f"{f} ({at})" for f, at in x.callers))
    if x.constants:
        lines.append("Constants in it, as they are in the code:")
        lines += [f"{name} = {value} ({at})" for name, value, at in x.constants]
    lines += linked(ctx, [(x.path, x.function, text) for text in x.lines])
    return Result("\n".join(lines), places=[place_of(x.path, x.start, x.end, x.function)])


def compare_code(ctx: Context, text: str, version: str, letters: int) -> Result:
    """What has changed since another version of the project, first in a list, and then the
    lines, as long as there is room for them"""
    folder, own, other = _two_versions(ctx, version)
    old, new = ctx.storage.code_path(other.id), ctx.storage.code_path(own.id)
    compared = {"id": other.id, "version": other.version, "of": own.id}
    found = code_changes.compare(old, new, text)
    what = f"from version {other.version} to {own.version}"
    if folder:
        what = f"in {folder} {what}"
    if not found.rows:
        about = f" with “{text.strip()[:100]}”" if text.strip() else ""
        return Result(f"Nothing{about} has changed {what}.", compared=compared)
    count = len(found.rows) + found.more
    lines = [f"{counted(count, 'change')} {what}. Comments and spaces do not count:"]
    room = letters - 500
    # Constants and functions can have an effect that is measured.
    rows = sorted(found.rows, key=lambda x: (x.what == "file", x.what == "function"))
    for x in rows:
        told = _change_told(_in_folder(x, folder))
        if room - len(told) < letters // 3 and x is not rows[0]:
            left = count - len(lines) + 1
            lines.append(f"… and {left} more. Ask for a part with names in `text`.")
            break
        room -= len(told) + 1
        lines.append(told)
    links = linked(ctx, [
        (_in_folder(x, folder).path, x.name * (x.what == "function"), " ".join(x.names))
        for x in rows if x.path
    ])  # fmt: skip
    room -= sum(map(len, links))
    places, left_out = [], 0
    for x in rows:
        if x.what == "constant" or (x.what == "file" and x.kind != "changed"):
            continue
        told = _difference(ctx, old, new, x, folder)
        if len(told) > room:
            left_out += 1
            continue
        room -= len(told) + 1
        lines.append(told)
        if x.path and x.what == "function":
            end = max(int(n) for n in re.findall(r"^[ +] (\d+):", told, re.MULTILINE))
            places.append(place_of(_in_folder(x, folder).path, x.line, end, x.name))
    if left_out:
        lines.append(f"There was no room for the lines of {left_out} of them. "
                     "Ask for one with its name in `text`.")  # fmt: skip
    return Result("\n".join([*lines, *links]), places=places, compared=compared)


def _two_versions(ctx: Context, wanted: str) -> tuple[str, CodeVersion, CodeVersion]:
    """The folder and the version that was chosen, and the other one of the same project.
    `wanted`: its number, with the project before it if several were chosen, or nothing"""
    code_of(ctx)
    every = [(folder, own, code_changes.before(ctx.s, own)) for folder, own in ctx.versions]
    every = [x for x in every if x[2]]
    if not every:
        projects = " or ".join(own.project for _, own in ctx.versions)
        raise ServiceError(400, f"There is no other version of {projects}.")
    name = " ".join(wanted.split()).casefold()
    if not name and len(every) == 1:
        folder, own, others = every[0]
        return folder, own, others[0]
    found = [
        (folder, own, x) for folder, own, others in every for x in others
        if name in [f"{before}{x.version}".casefold()
                    for before in ("", f"{own.project} ", f"{folder} ", f"{folder}/")]
    ]  # fmt: skip
    if len(found) == 1:
        return found[0]
    there = ", ".join(f"{folder} {x.version}".strip() for folder, _, some in every
                      for x in some)  # fmt: skip
    if not name or found:
        raise ServiceError(400, f"Which one? Give one of these as `value`: {there}.")
    raise ServiceError(400, f"There is no version “{wanted[:50]}”, only {there}.")


def _difference(ctx: Context, old: Path, new: Path, x: code_changes.Change, folder: str) -> str:
    """The lines of a change, those of the old version with -, of the new one with +"""
    shown = _in_folder(x, folder)
    try:
        rows = code_changes.difference(
            old, new, x.old_path, x.old_line, x.path, x.line, x.what == "file"
        )
    except ServiceError as e:
        return f"{shown.path or shown.old_path}: {e.message}"
    lines = (f"{r.mark} {r.new if r.new is not None else r.old}: {r.text}" for r in rows)
    return "\n".join([f"{x.name}, {shown.path or shown.old_path}:", *lines])


def line_that_was_read(ctx: Context, text: str) -> tuple[str, int]:
    """The file and the line of a place. The AI can only speak of what it has seen."""
    at = re.search(r"([^\s,;()]+):(\d+)", text)
    if not at:
        raise ServiceError(400, f"“{text[:100]}” is no place such as Brake/Abs.c:120.")
    name, line = at[1].casefold(), int(at[2])
    for path, start, end in ctx.has_read:
        if start <= line <= end and f"/{path}".casefold().endswith(f"/{name}"):
            return path, line
    raise ServiceError(400, f"Read the code at {at[0]} first, then check its conditions.")


def where_set(ctx: Context, text: str, value: str, letters: int) -> Result:
    """Every place that sets a name, with the conditions to get there"""
    found = source_code.setters(code_of(ctx), text, value)
    if not found.rows:
        return Result(_not_set(found))
    fitting = [x for x in found.rows if x.fits]
    value = value.strip()
    lines = [f"{found.name} is set at {counted(len(found.rows) + found.more, 'place')}"
             + (f", {len(fitting)} of them can give it {value}" if value else "")
             + ". One is only reached when all its conditions are true:"]  # fmt: skip
    room = letters * 2 // 3 - len(lines[0])
    shown = []
    for x in fitting:
        told = _setter_told(x)
        room -= len(told)
        if room < 0:
            break
        shown.append(x)
        lines.append(told)
    if left := len(fitting) - len(shown):
        lines.append(
            f"… and {left} more places, from P{fitting[len(shown)].number} on. There is no "
            f"room for them. Ask for one file: “{found.name} in "
            f"{fitting[len(shown)].path}”."
        )
    if found.more:
        lines.append(f"{found.more} further places were not looked at.")
    if others := [x for x in found.rows if not x.fits]:
        some = ", ".join(f"P{x.number} {x.path}:{x.write.line} ({x.write.value})"
                         for x in others[:20])  # fmt: skip
        more = f" and {len(others) - 20} more" if len(others) > 20 else ""
        lines.append(f"These give it another value: {some}{more}")
    for x in found.first[:5]:
        lines.append(f"From the start: {x.path}:{x.write.line} {x.write.value}")
    for path, c in found.calls:
        when = "; ".join(g.told() for g in c.guards[-MOST_GUARDS:]) or "without a condition"
        lines.append(f"{c.name} is called at {path}:{c.line} in {c.function}: {when}")
    if found.constants:
        some = ", ".join(f"{n} = {v} ({at})" for n, v, at in found.constants)
        lines.append(f"Constants, as they are in the code: {some}")
    lines += linked(ctx, 
        [(x.path, x.write.function, f"{found.name} {g.text}") for x in shown
         for g in x.write.guards]
        + [(path, c.function, g.text) for path, c in found.calls for g in c.guards]
    )  # fmt: skip
    lines.append("Not in this list: what is written through a pointer or as a part of a copy.")
    return Result("\n".join(lines), places=[
        place_of(x.path, x.write.line, x.write.line, x.write.function) for x in shown
    ])  # fmt: skip


def name_and_value(x: AnyAction) -> str:
    return f"{x.text.strip()} = {x.value.strip()}" if x.value.strip() else x.text.strip()


def _since(ctx: Context, x: AnyAction) -> str:
    return ", ".join(t for t in (x.value.strip() and f"since {x.value.strip()}", x.text) if t)


FIND_IN_CODE = Tool(
    "find_in_code",
    "Search the code",
    tells="""\
- find_in_code: `text` with names or words, also a part of a name with *, such as "AEB_Status" or \
"0x501". Finds functions, first those that write it. A signal often has another name in the code, \
or is only read with the name or the ID of its message. When it is known which variable is which \
signal of the recording, the result says so, and then you do not have to search for it.""",
    run=lambda ctx, x, given: find_in_code(ctx, x.text),
    needs=Needs.CODE,
    detail=the_text,
)


READ_CODE = Tool(
    "read_code",
    "Read the code",
    tells="""\
- read_code: `text` with the name of a function, or a place such as "Brake/Abs.c:120". Gives the \
lines with their numbers, who calls the function, and the values of its constants.""",
    run=lambda ctx, x, given: read_code(ctx, x.text, given.most_letters),
    needs=Needs.CODE,
    detail=the_text,
)


WHERE_SET = Tool(
    "where_set",
    "Where it is set",
    tells="""\
- where_set: `text` with one name in the code, such as "Fcw_State_en", or "State in Fcw/Fcw.c" for \
one file, and `value` with the constant or number that it got, such as "ASSIST_ACTIVE". Lists \
every place that sets it as P1, P2 and so on, each with all conditions to get there, and the \
conditions under which its function is called.""",
    run=lambda ctx, x, given: where_set(ctx, x.text, x.value, given.most_letters),
    needs=Needs.CODE,
    detail=lambda ctx, x: name_and_value(x),
)


COMPARE_CODE = Tool(
    "compare_code",
    "Compare the versions",
    tells="""\
- compare_code: what has changed since another version of the software: constants with both \
values, and functions with their old (-) and new (+) lines. `value` is that version, or empty for \
the one right before. `text` can have names, to get only the changes with them.""",
    run=lambda ctx, x, given: compare_code(ctx, x.text, x.value, given.most_letters),
    needs=Needs.CODE,
    detail=_since,
)
