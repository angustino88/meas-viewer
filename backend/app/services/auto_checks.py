"""Automatic checks: the bus health, saved event searches, and the patterns of solved cases, on
every new recording.

A workspace says what is checked. After a recording was read, or when its DBC files change, a job
checks it and saves what it has found, which the list of files shows. That is no verdict: nearly
every recording has findings, for example from messages that nobody uses. The job never waits for
signals that must be converted first: it goes back to the queue, and is sent again when one is
there.
"""

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.core.db import session_scope
from app.domain.models import (
    CaseSighting,
    ChannelGroup,
    Check,
    CheckResult,
    CheckState,
    GroupState,
    Job,
    JobState,
    Knowledge,
    Measurement,
    Signal,
    Status,
    Workspace,
    utcnow,
)
from app.processing import findings
from app.processing.scan import Report
from app.services import bus_health, computed, event_search, jobs
from app.services.errors import ServiceError
from app.storage.local import LocalStorage

MOST = 50  # searches in a workspace
MOST_PATTERNS = 200  # solved cases of a workspace that are searched
MOST_NAMES = 20  # signals that are listed for a search with a pattern
LIMITS = (1, 2, 3, 5, 10)  # missing frames, as in the bus health
# Not values that are not available, nor a DBC that is not up to date: there are too many of them.
USUAL = {
    "on": True,
    "kinds": ["timing", "counter", "checksum", "error", "state"],
    "limit": 2,
}


# ---------------------------------------------------------------- what is checked


def bus_rule(w: Workspace) -> dict:
    return {**USUAL, **(w.bus_check or {})}


def set_bus_rule(s: Session, w: Workspace, on: bool, kinds: list[str], limit: int) -> None:
    if limit not in LIMITS:
        raise ServiceError(400, "This number of missing frames cannot be chosen.")
    if on and not kinds:
        raise ServiceError(400, "Choose at least one kind of finding.")
    w.bus_check = {"on": on, "kinds": [k for k in findings.KINDS if k in kinds], "limit": limit}
    mark_stale(s, w.id)


def searches(s: Session, workspace_id: str) -> list[Check]:
    rows = select(Check).where(Check.workspace_id == workspace_id)
    return list(s.scalars(rows.order_by(func.lower(Check.name), Check.id)))


def save_search(s: Session, w: Workspace, name: str, content: dict) -> Check:
    """Create one, or replace the one with this name."""
    name = " ".join(name.split())
    if not name:
        raise ServiceError(400, "Enter a name.")
    existing = searches(s, w.id)
    row = next((x for x in existing if x.name == name), None)
    if row is None:
        if len(existing) >= MOST:
            raise ServiceError(409, f"A workspace can have {MOST} searches. Delete one first.")
        row = Check(workspace_id=w.id, name=name)
        s.add(row)
    row.content = content
    mark_stale(s, w.id)
    s.flush()
    return row


def cases(s: Session, workspace_id: str) -> list[Knowledge]:
    """The solved cases that are found by their pattern. What is outdated is not suggested."""
    rows = select(Knowledge).where(
        Knowledge.workspace_id == workspace_id,
        Knowledge.pattern.is_not(None),
        Knowledge.outdated.is_(False),
    )
    return list(s.scalars(rows.order_by(Knowledge.updated_at.desc(), Knowledge.id)))


def described(content: dict) -> str:
    """A search in words, for people and for the AI"""
    parts = []
    for c in content["conditions"]:
        name = c["pattern"] or c["signal"]["name"]
        value = c["text"] if c["text"] is not None else f"{c['value']:.6g}"
        parts.append(
            f"{name} {c['operator']}" + (f" {value}" if c["operator"] != "invalid" else "")
        )
    text = (" and " if content["match"] == "all" else " or ").join(parts)
    least = content["min_duration_ns"] / 1e9
    return text + (f" for at least {least:.6g} s" if least else "")


def mark_stale(s: Session, workspace_id: str) -> None:
    """Results stay visible after a change, but the list says that they are out of date."""
    here = select(Measurement.id).where(Measurement.workspace_id == workspace_id)
    s.execute(
        update(CheckResult).where(CheckResult.measurement_id.in_(here)).values(stale=True),
        execution_options={"synchronize_session": False},
    )


# ---------------------------------------------------------------- starting


def _applies(s: Session, m: Measurement) -> bool:
    if m.status != Status.READY or m.workspace is None:
        return False
    return bool(
        (m.frame_count and bus_rule(m.workspace)["on"])
        or searches(s, m.workspace_id)
        or cases(s, m.workspace_id)
    )


def request(s: Session, m: Measurement) -> Job | None:
    """The caller dispatches the job after the commit. None: nothing to do, or it waits already."""
    if not _applies(s, m):
        s.execute(delete(CheckResult).where(CheckResult.measurement_id == m.id))
        return None
    row = s.merge(CheckResult(measurement_id=m.id, state=CheckState.PENDING, stale=False))
    if row.items is None:
        row.items = []
    if _waiting(s, m.id):
        return None  # it reads what is to be checked when it starts
    return jobs.add_job(s, m.id, "check")


def request_all(s: Session, workspace_id: str, most: int | None = None) -> list[Job]:
    """Every recording of the workspace again, or only the newest ones. The caller dispatches the
    jobs after the commit."""
    rows = (
        select(Measurement)
        .where(Measurement.workspace_id == workspace_id, Measurement.status == Status.READY)
        .order_by(Measurement.created_at.desc())
        .limit(most)
    )
    return [job for m in s.scalars(rows) if (job := request(s, m))]


def _waiting(s: Session, measurement_id: str) -> list[Job]:
    rows = select(Job).where(
        Job.measurement_id == measurement_id, Job.kind == "check", Job.state == JobState.QUEUED
    )
    return list(s.scalars(rows))


def returned(measurement_id: str) -> None:
    """A check went back to the queue. The last signal can have been converted just before that,
    when nothing was waiting for it yet."""
    with session_scope() as s:
        busy = s.scalar(
            select(ChannelGroup.id)
            .where(
                ChannelGroup.measurement_id == measurement_id,
                ChannelGroup.state == GroupState.QUEUED,
            )
            .limit(1)
        )
    if not busy:
        wake(measurement_id)


def wake(measurement_id: str) -> None:
    """A signal was converted, for which a check may be waiting. There are two when one was asked
    for while another one ran. All go on: no new one starts while one is left in the queue."""
    with session_scope() as s:
        waiting = _waiting(s, measurement_id)
    for job in waiting:
        jobs.dispatch(job)


# ---------------------------------------------------------------- the job


def run(measurement_id: str, storage: LocalStorage, report: Report) -> None:
    items, pending = [], False
    with session_scope() as s:
        m = s.get_one(Measurement, measurement_id)
        if not _applies(s, m):
            s.execute(delete(CheckResult).where(CheckResult.measurement_id == m.id))
            return
        rule, rows = bus_rule(m.workspace), searches(s, m.workspace_id)
        # From here on, a change of the checks makes this result out of date.
        s.execute(update(CheckResult).where(CheckResult.measurement_id == m.id).values(stale=False))
        s.commit()
        with_bus = bool(m.frame_count) and rule["on"]
        # First, so that their signals are converted while the bus health is calculated.
        for check in rows:
            item = _search(s, m, check, storage)
            pending |= item is None
            items.append(item)
        if known := cases(s, m.workspace_id):
            item = _known(s, m, known, storage)
            pending |= item is None
            items.append(item)
    report(None)
    if with_bus:
        items.insert(0, _bus(measurement_id, rule, storage, report))
    if pending:
        raise jobs.JobBusy
    _save(measurement_id, items)


def failed(s: Session, measurement_id: str, error: str) -> None:
    """The job itself has failed, which says nothing about the recording."""
    item = {"kind": "job", "name": "", "problem": error}
    row = s.get(CheckResult, measurement_id)
    if row:
        row.state, row.items, row.checked_at = CheckState.DONE, [item], utcnow()


def _save(measurement_id: str, items: list[dict]) -> None:
    with session_scope() as s:
        # Not `stale`: the checks can have been changed while they were running.
        s.execute(
            update(CheckResult)
            .where(CheckResult.measurement_id == measurement_id)
            .values(state=CheckState.DONE, items=items, checked_at=utcnow())
        )


def _bus(measurement_id: str, rule: dict, storage: LocalStorage, report: Report) -> dict:
    bus_health.run(measurement_id, storage, report)
    with session_scope() as s:
        result = bus_health.load(s, measurement_id, storage)
    if result is None:
        raise jobs.JobBusy  # a DBC was attached meanwhile
    counts = findings.count(result, rule["limit"])
    counts = {k: n for k, n in counts.items() if k in rule["kinds"]}
    return {"kind": "bus", "name": "Bus health", "counts": counts, "limit": rule["limit"]}


def _known(
    s: Session, m: Measurement, known: list[Knowledge], storage: LocalStorage
) -> dict | None:
    """Which solved cases have their pattern in this recording. Most cases are about other signals
    than it has, so these are only counted."""
    found, absent, checked, unchecked, pending = [], [], 0, 0, False
    for x in known:
        if (x.details.get("recording") or {}).get("id") == m.id:
            continue  # it comes from here, which people know
        result = _found(s, m, x.pattern, storage)
        if result is None:
            pending = True
        elif "problem" in result:
            unchecked += 1
        else:
            checked += 1
            if result["total"]:
                pattern = described(x.pattern)
                found.append({"id": x.id, "name": x.title, "pattern": pattern, **result})
            else:
                absent.append(x.id)
    if pending:
        return None
    _note_sightings(s, m, found, absent)
    return {
        "kind": "cases", "name": "Known problems",
        "found": found, "checked": checked, "unchecked": unchecked,
    }  # fmt: skip


def _note_sightings(s: Session, m: Measurement, found: list[dict], absent: list[str]) -> None:
    """They stay when the recording is deleted. A case whose signals are missing now says nothing
    new."""
    file = m.fingerprint or m.id
    here = CaseSighting.file == file, CaseSighting.knowledge_id.in_(absent)
    s.execute(delete(CaseSighting).where(*here))
    for x in found:
        fields = {"measurement_id": m.id, "filename": m.filename, "total": x["total"]}
        if row := s.get(CaseSighting, (x["id"], file)):
            for name, value in fields.items():
                setattr(row, name, value)
            continue
        try:
            with s.begin_nested():
                s.add(CaseSighting(knowledge_id=x["id"], file=file, **fields))
        except IntegrityError:  # the case was deleted just now
            continue
    s.commit()


def forget_sightings(s: Session, case_id: str) -> None:
    """Its pattern is another one now. What was found with the old one says nothing about it."""
    s.execute(delete(CaseSighting).where(CaseSighting.knowledge_id == case_id))


def sightings(s: Session, case_id: str) -> list[CaseSighting]:
    rows = select(CaseSighting).where(CaseSighting.knowledge_id == case_id)
    return list(s.scalars(rows.order_by(CaseSighting.seen_at.desc(), CaseSighting.file)))


def known_problems(s: Session, m: Measurement) -> list[tuple[Knowledge, dict]]:
    """The cases that were found, as they are now. Those that were deleted, are outdated or have
    another pattern since then are left out."""
    row = s.get(CheckResult, m.id)
    found = {y["id"]: y for x in (row.items if row else ()) if x["kind"] == "cases"
             for y in x["found"]}  # fmt: skip
    if not found:
        return []
    return [
        (x, found[x.id])
        for x in cases(s, m.workspace_id)
        if x.id in found and described(x.pattern) == found[x.id]["pattern"]
    ]


def _search(s: Session, m: Measurement, check: Check, storage: LocalStorage) -> dict | None:
    """None while signals are still read from the file."""
    result = _found(s, m, check.content, storage)
    item = {"kind": "search", "id": check.id, "name": check.name}
    return None if result is None else item | result


def _found(s: Session, m: Measurement, content: dict, storage: LocalStorage) -> dict | None:
    try:
        found = event_search.search(
            s,
            m.id,
            storage,
            _conditions(s, m, content, storage),
            content["match"] == "all",
            content["min_duration_ns"],
        )
    except ServiceError as e:
        s.rollback()
        return {"problem": e.message}
    if found is None:
        return None
    starts, ends = found.starts, found.ends
    result = {
        "total": len(starts),
        "total_ns": int((ends - starts).sum()),
        "first_ns": int(starts[0]) if len(starts) else None,
    }
    if not found.patterns:
        return result
    names = dict.fromkeys(x.signal.name for x in found.checked if x.part and x.part.times)
    return {
        **result,
        "signals": list(names)[:MOST_NAMES],
        "more": max(len(names) - MOST_NAMES, 0),
        "checked": len(found.checked),
        "unchecked": sum(x.problem is not None for x in found.checked),
    }


# ---------------------------------------------------------------- signals by their names


def _conditions(
    s: Session, m: Measurement, content: dict, storage: LocalStorage
) -> list[event_search.Condition]:
    wanted = [c["signal"] for c in content["conditions"] if not c["pattern"]]
    found = [find_signal(s, m.id, ref) for ref in wanted]
    if not all(found) and content["computed"]:
        _create_computed(s, m, content["computed"], storage)
        found = [find_signal(s, m.id, ref) for ref in wanted]
    for ref, x in zip(wanted, found, strict=True):
        if x is None:
            raise ServiceError(404, f"This recording has no signal {ref['name']}.")
    rest = iter(found)
    return [
        event_search.Condition(
            None if c["pattern"] else next(rest),
            c["operator"],
            c["value"],
            c["pattern"],
            c["text"],
        )
        for c in content["conditions"]
    ]


def find_signal(s: Session, measurement_id: str, ref: dict) -> Signal | None:
    """The same rule as `findSignal` in the browser: another group is fine as long as the name is
    unique."""
    same = s.scalars(
        select(Signal)
        .join(ChannelGroup)
        .where(
            ChannelGroup.measurement_id == measurement_id,
            ChannelGroup.sample_count > 0,
            Signal.name == ref["name"],
            Signal.kind == "numeric",
        )
        .options(joinedload(Signal.group))
        .order_by(
            ChannelGroup.kind, ChannelGroup.source_index, ChannelGroup.source, ChannelGroup.name
        )
    ).all()
    in_group = [x for x in same if x.group.name == ref["group"]]
    exact = [x for x in in_group if x.group.source == ref["source"]]
    return next(iter([*exact, *in_group, *(same if len(same) == 1 else [])]), None)


def _create_computed(
    s: Session, m: Measurement, definitions: list[dict], storage: LocalStorage
) -> None:
    """Computed signals belong to one recording, so a new one does not have them yet. What
    needs one that cannot be created is left out, and is then reported as missing."""
    known = {
        x
        for x in s.scalars(
            select(ChannelGroup.name).where(
                ChannelGroup.measurement_id == m.id, ChannelGroup.kind == "computed"
            )
        )
    }
    for c in definitions:
        inputs = {alias: find_signal(s, m.id, ref) for alias, ref in c["inputs"].items()}
        if c["name"] in known or not all(inputs.values()):
            continue
        ids = {alias: x.id for alias, x in inputs.items()}
        computed.save(
            s, m, storage, name=c["name"], unit=c["unit"], formula=c["formula"], inputs=ids
        )
    s.commit()
