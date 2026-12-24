"""Counts what the bus health lists as findings.

The texts are made in the browser, by `findingsOf` in frontend/src/features/analysis/bus.ts. Both
must agree on what a finding is, so their tests use the same file, findings.fixture.json.
"""

from collections import Counter

KINDS = ("timing", "counter", "checksum", "invalid", "error", "state", "dbc")
FD_LENGTHS = (*range(9), 12, 16, 20, 24, 32, 48, 64)  # bytes that a frame can have
TOLERANCE = 0.1  # of the cycle time
LEAST_CYCLES = 10


def count(bus: dict, limit: int) -> dict[str, int]:
    """Findings of each kind. `limit`: missing frames in a row from which a gap is one."""
    found, awake = Counter(), {}
    for c in bus["channels"]:
        silent = sum(x["end_ns"] - x["start_ns"] for x in c["silences"])
        awake[c["channel"]] = bus["duration_ns"] - silent
        found["timing"] += len(c["silences"])
        found["error"] += len(c["errors"]["list"])
        found["state"] += len(c["states"]["list"])
        if c["never_sent"] is not None:  # there is a DBC
            found["dbc"] += any(x["fixed"] for x in c["never_sent"])
            found["dbc"] += any(
                m["name"] is None for m in bus["messages"] if m["channel"] == c["channel"]
            )
    for m in [*bus["messages"], *bus["pdus"]]:
        for x in m["counters"]:
            found["counter"] += sum(len(x[y]["list"]) for y in ("stuck", "lost", "gaps", "jumps"))
        found["counter"] += len(m["dead_counters"])
        found["checksum"] += sum(len(x["wrong"]["list"]) for x in m["checksums"])
        found["dbc"] += len(m["misfits"])
        found["invalid"] += sum(len(x["list"]) for x in m["invalid"])
        found["invalid"] += any(x["always"] for x in m["invalid"])
    for m in bus["messages"]:
        found["dbc"] += _unlike_dbc(m, awake.get(m["channel"], bus["duration_ns"]))
        if m["cycle_ns"]:
            found["timing"] += sum(x["missing"] >= limit for x in m["gaps"])
            found["timing"] += m["starts_late"] + m["stops_early"]
    return {kind: found[kind] for kind in KINDS if found[kind]}


def _unlike_dbc(m: dict, awake_ns: int) -> int:
    expected, now = m["expected"], m["cycle_ns"]
    if not expected:
        return 0
    cycle, length = expected["cycle_ns"], expected["length"]
    wanted = [x for x in (cycle, expected["fast_ns"]) if x]
    other = bool(now and cycle) and all(abs(now - x) > TOLERANCE * x for x in wanted)
    irregular = cycle and expected["fixed"] and not now and awake_ns >= LEAST_CYCLES * cycle
    lengths = 0
    if length is not None:
        sent = next((x for x in FD_LENGTHS if x >= length), length)
        lengths = sum(x["bytes"] != sent for x in m["lengths"])
    return int(other) + bool(irregular) + lengths
