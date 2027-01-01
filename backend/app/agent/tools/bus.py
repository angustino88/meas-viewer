"""The health of the bus, and trouble codes"""

import json
from collections.abc import Callable

from app.agent.context import Context
from app.agent.results import Result, Waiting
from app.agent.tools.tool import Tool
from app.agent.words import MOST_EVENTS, seconds, span_of
from app.domain import buses
from app.processing import findings
from app.services import bus_health, diagnostics, jobs, names
from app.services.errors import ServiceError

MOST_LINES = 40  # findings or trouble codes
_FAULTS = 0x2F  # the bits of a status that say something about a fault
MOST_READINGS = 5  # with another status that are told


def dtc_status(status: int) -> str:
    """In words, because the bits decide whether a fault is there now or was there once"""
    if status & 0x01:
        said = ["the test fails now"]
    elif status & 0x08:
        said = ["only stored, the test does not fail now"]
    elif status & 0x04:
        said = ["pending, not confirmed"]
    else:
        said = ["no fault now"]
    if status & 0x01 and not status & 0x08:
        said.append("not confirmed yet")
    if status & 0x40:
        said.append("not tested yet since the start")
    if status & 0x80:
        said.append("warning lamp on")
    return f"0x{status:02X} ({', '.join(said)})"


def later_status(history: list[dict]) -> str:
    """When a later reading had another status"""
    told, last = [], None
    for x in history:
        if x["status"] is None or x["kind"] != "read" or x["status"] == last:
            continue
        if last is not None:
            told.append(f"{dtc_status(x['status'])} at {seconds(x['at_ns'])}")
        last = x["status"]
    more = f" and {len(told) - MOST_READINGS} more" if len(told) > MOST_READINGS else ""
    return ", ".join(told[:MOST_READINGS]) + more


_BUS_PARTS = ("channels", "messages", "pdus")


def _allowed(bus: dict, may_see: Callable[[str, str], bool]) -> dict:
    """Only the channels and messages that the AI may see, so that it is not told of others"""

    def seen(x: dict, name: str) -> bool:
        return may_see(name, buses.channel_name(x["channel"]))

    return bus | {
        "channels": [x for x in bus["channels"] if seen(x, "")],
        "messages": [x for x in bus["messages"] if seen(x, x["name"] or f"0x{x['can_id']:X}")],
        "pdus": [x for x in bus["pdus"] if seen(x, x["name"])],
    }


def _bus_lines(bus: dict) -> list[tuple[int, int, str]]:
    """One line for each kind of finding of a message, with the first and the last time of it."""
    rows: list[tuple[int, int, str]] = []

    def add(about: str, what: str, places: list[dict], count: int | None = None) -> None:
        if places:
            start, end = places[0]["start_ns"], max(x["end_ns"] for x in places)
            n = len(places) if count is None else count
            rows.append((start, end, f"{about}: {what}, {n} times, {span_of(start, end)}"))

    for c in bus["channels"]:
        name = buses.channel_name(c["channel"])
        add(name, "no frames from any message", c["silences"])
        for x in c["errors"]["list"]:
            types = ", ".join(t["type"] for t in x["types"])
            ids = ", ".join(i["name"] or f"0x{i['can_id']:X}" for i in x["ids"][:5])
            add(name, f"error frames ({types}{', of ' if ids else ''}{ids})", [x], x["count"])
        states = [x for x in c["states"]["list"] if x["state"] != "unknown"]
        for state in dict.fromkeys(x["state"] for x in states):
            add(name, f"controller {state}", [x for x in states if x["state"] == state])
    contents = [(m["name"] or f"0x{m['can_id']:X}", m) for m in bus["messages"]]
    for name, m in [*contents, *((m["name"], m) for m in bus["pdus"])]:
        about = f"{name} on {buses.channel_name(m['channel'])}"
        gaps = [x for x in m.get("gaps", ()) if x["missing"] >= 2]
        add(about, f"gaps, up to {max((x['missing'] for x in gaps), default=0)} frames missing",
            gaps)  # fmt: skip
        if m.get("starts_late"):
            rows.append(
                (0, m["first_ns"], f"{about}: first frame only {span_of(m['first_ns'], 0)}")
            )
        if m.get("stops_early"):
            rows.append((m["last_ns"], bus["duration_ns"],
                         f"{about}: no more frames {span_of(m['last_ns'], 0)}"))  # fmt: skip
        for x in m["counters"]:
            for key, what in (("stuck", "does not change"), ("jumps", "jumps"),
                              ("lost", "says that frames are lost")):  # fmt: skip
                add(about, f"live counter {x['signal']} {what}", x[key]["list"], x[key]["frames"])
        for x in m["checksums"]:
            wrong = x["wrong"]
            add(about, f"checksum {x['signal']} is wrong", wrong["list"], wrong["frames"])
        for x in m["invalid"]:
            add(about, f"{x['signal']} is invalid", x["list"], x["frames"])
    return rows


def _no_frames(ctx: Context) -> str:
    log = next((x for x in ctx.beside.values() if x.m.frame_count), None)
    more = f" {log.letter} has some. For this, open that file first." if log else ""
    return f"This recording has no frames of a bus.{more}"


def bus_findings(ctx: Context) -> Result:
    if not ctx.m.frame_count:
        raise ServiceError(409, _no_frames(ctx))
    bus = bus_health.load(ctx.s, ctx.m.id, ctx.storage)
    if bus is None:
        if error := jobs.ensure(ctx.s, ctx.m.id, "bus"):
            raise ServiceError(409, f"The bus health could not be calculated: {error}")
        raise Waiting
    everything, bus = bus, _allowed(bus, ctx.may_see)
    rows = sorted(_bus_lines(bus), key=lambda x: x[0])
    counts = ", ".join(f"{kind} {n}" for kind, n in findings.count(bus, 2).items())
    lines = [f"Findings by kind: {counts or 'none'}"]
    if any(len(bus[x]) < len(everything[x]) for x in _BUS_PARTS):
        lines.append("With “Look only in”, the user hides other messages or channels from you.")
    if len(rows) > MOST_LINES:
        lines.append(f"The first {MOST_LINES} of {len(rows)} lines:")
    lines += [text for _, _, text in rows[:MOST_LINES]]
    return Result(
        "\n".join(lines),
        ranges=[{"start_ns": a, "end_ns": b} for a, b, _ in rows[:MOST_EVENTS]],
    )


def trouble_codes(ctx: Context) -> Result:
    if not ctx.m.frame_count:
        raise ServiceError(409, _no_frames(ctx))
    files = names.numbers(ctx.s, ctx.m.id)
    saved = diagnostics.load(ctx.m.id, (), files, ctx.storage)
    if saved is None:
        if error := jobs.ensure(ctx.s, ctx.m.id, "diagnostics", links="", names=files):
            raise ServiceError(409, f"The diagnostics could not be read: {error}")
        raise Waiting
    found = json.loads(saved)
    if not found["rows"]:
        return Result("The recording has no diagnostic messages, so nothing about DTCs.")
    ecus = [buses.ecu_name(x["channel"], x["can_id"], x["extended"]) for x in found["ids"]]
    codes = [d for d in found["dtcs"] if d["fault"]]
    lines = [
        f"{len(found['rows'])} diagnostic messages, {len(found['dtcs'])} DTCs were read, "
        f"{len(codes)} of them had a fault."
    ]
    ranges, at_first = [], False
    for d in codes[:MOST_LINES]:
        at = d["history"][0]["at_ns"]
        text = f"{d['text']} {d['name'] or '(no description)'}, ECU {ecus[d['ecu']]}, "
        text += f"first read at {seconds(at)} with status {dtc_status(d['first_status'])}"
        at_first |= bool(d["first_status"] & _FAULTS)
        if later := later_status(d["history"]):
            text += f", then {later}"
        if d["cleared_ns"] is not None:
            text += f", cleared at {seconds(d['cleared_ns'])}"
        if d["back_ns"] is not None:
            text += f", there again at {seconds(d['back_ns'])}"
        lines.append(text)
        ranges.append({"start_ns": at, "end_ns": at})
    if at_first:
        lines.append(
            "A code that is set when it is read first was set at some time before, perhaps "
            "before this recording. The time of the reading is not the time of the fault, so "
            "look for the moment when its condition was true."
        )
    return Result("\n".join(lines), ranges=ranges[:MOST_EVENTS])


BUS_FINDINGS = Tool(
    "bus_findings",
    "Bus health",
    tells="""\
- bus_findings: missing frames, wrong counters and checksums, invalid values and error frames.""",
    run=lambda ctx, x, given: bus_findings(ctx),
)


TROUBLE_CODES = Tool(
    "trouble_codes",
    "Trouble codes",
    tells="""\
- trouble_codes: the DTCs that a tester has read during the recording, and whether each fault is \
there now or only stored.""",
    run=lambda ctx, x, given: trouble_codes(ctx),
)
