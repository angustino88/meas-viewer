"""Decides which jobs are needed so that signals can be read.

Signals are converted when somebody looks at them for the first time. The browser asks
again until they are there, so a computed signal simply waits here for its inputs: every
request starts what is possible at that moment, and no worker is ever blocked.
"""

from sqlalchemy import select, update
from sqlalchemy.orm import Session, joinedload

from app.domain.models import ChannelGroup, GroupState, Job, JobState, Signal
from app.services import jobs

JOB_KINDS = {"native": "convert", "decoded": "decode", "computed": "compute", "uds": "uds"}
MOST_FRAMES = 5_000_000  # of messages that are decoded together. They are in the memory at once


def _with_inputs(s: Session, signals: list[Signal]) -> dict[str, Signal]:
    """The signals and everything they are calculated from."""
    known = {x.id: x for x in signals}
    waiting = list(signals)
    while waiting:
        ids = {
            i
            for x in waiting
            if x.file is None and x.inputs
            for i in x.inputs.values()
            if i not in known
        }
        if not ids:
            break
        waiting = list(
            s.scalars(select(Signal).where(Signal.id.in_(ids)).options(joinedload(Signal.group)))
        )
        known |= {x.id: x for x in waiting}
    return known


def _problem(x: Signal, known: dict[str, Signal]) -> str | None:
    """Why a computed signal can never be calculated."""
    for name, i in (x.inputs or {}).items():
        source = known.get(i)
        if source is None:
            return f"{name} is no longer in this recording."
        if source.kind != "numeric":
            return f"{name} has no numbers."
        if source.file is None and source.group.sample_count == 0:
            return f"{name} has no samples in this recording."
        if source.group.state == GroupState.FAILED:
            return f"{name} could not be read: {source.group.error}"
    return None


def request(s: Session, signals: list[Signal]) -> None:
    """Queue one job per group that has signals without data."""
    known = _with_inputs(s, signals)
    groups: dict[str, list[Signal]] = {}
    for x in known.values():
        if x.file is None and x.kind != "unsupported" and x.group.sample_count:
            groups.setdefault(x.group_id, []).append(x)
    queued = []
    for group_id, members in groups.items():
        group = members[0].group
        if group.kind == "computed" and group.state == GroupState.PENDING:
            if problem := _problem(members[0], known):
                group.state, group.error = GroupState.FAILED, problem
                continue
            if any(known[i].file is None for i in members[0].inputs.values()):
                continue  # its turn comes when the inputs are there
        # The conditional update lets only one of several parallel requests queue it.
        changed = s.execute(
            update(ChannelGroup)
            .where(ChannelGroup.id == group_id, ChannelGroup.state == GroupState.PENDING)
            .values(state=GroupState.QUEUED)
        )
        if changed.rowcount:
            queued.append(
                jobs.add_job(
                    s,
                    group.measurement_id,
                    JOB_KINDS[group.kind],
                    group_id=group_id,
                    signals=[x.id for x in members],
                )
            )
    s.commit()
    for job in queued:
        jobs.dispatch(job)


def take_along(s: Session, job: Job) -> list[Job]:
    """Claims other messages of the same recording that wait to be decoded, so that one worker can
    read the frames of all of them at once. The messages of the broker for them do no harm.

    After a lost worker, each one is alone: a message that needs too much memory must not use up
    the attempts of the others."""
    group = s.get(ChannelGroup, job.payload["group_id"])
    if job.attempt > 1 or group is None or group.message_id is None:
        return []
    waiting = s.scalars(
        select(Job)
        .where(
            Job.measurement_id == job.measurement_id,
            Job.kind == "decode",
            Job.state == JobState.QUEUED,
            Job.attempt == 0,
        )
        .order_by(Job.created_at, Job.id)
    ).all()
    group_ids = {x.id: x.payload["group_id"] for x in waiting}
    # A PDU in containers is read in another way.
    of_messages = select(ChannelGroup.id, ChannelGroup.sample_count).where(
        ChannelGroup.id.in_(group_ids.values()), ChannelGroup.message_id.is_not(None)
    )
    frames = {i: n for i, n in s.execute(of_messages)}
    left, found = MOST_FRAMES - group.sample_count, []
    for job_id, group_id in group_ids.items():
        if frames.get(group_id, left + 1) > left:
            continue
        if claimed := jobs.claim(s, job_id):
            found.append(claimed)
            left -= frames[group_id]
    return found


def state_of(x: Signal) -> str:
    """ready | pending | empty | failed | unsupported"""
    if x.file is not None:
        return "ready"
    if x.kind == "unsupported":
        return "unsupported"
    if x.group.sample_count == 0:
        return "empty"
    return "failed" if x.group.state == GroupState.FAILED else "pending"


def retry(s: Session, group: ChannelGroup) -> bool:
    """Let a failed conversion run again, with the inputs that made it fail."""
    known = _with_inputs(s, list(group.signals))
    failed = {x.group_id for x in known.values() if x.group.state == GroupState.FAILED}
    changed = s.execute(
        update(ChannelGroup)
        .where(ChannelGroup.id.in_(failed), ChannelGroup.state == GroupState.FAILED)
        .values(state=GroupState.PENDING, error=None)
    )
    s.commit()
    return bool(changed.rowcount)
