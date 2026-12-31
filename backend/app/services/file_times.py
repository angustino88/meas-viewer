"""How long files take: the upload, the waiting for a worker, the reading, and the preparing of
signals when somebody looks at them first. For the report of administrators.

Recordings expire and their jobs go with them, so each step is noted here when it is done.
"""

from datetime import datetime, timedelta

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.domain.models import FileTime, Job, Measurement, Workspace, utcnow
from app.processing.ingest import BUS_LOGS
from app.services import usage, workspaces

READING = ("ingest", "unpack")  # the first job of a file. A video can have it several times
PREPARING = ("convert", "decode")  # a group of signals, when it is needed
MOST_FILES = 20


def note(s: Session, job: Job, m: Measurement, started: datetime) -> None:
    """`started` is that of the last attempt, so earlier ones count as waiting."""
    if job.kind not in READING + PREPARING or m.workspace_id in (None, workspaces.EXAMPLES):
        return
    reading, now = job.kind in READING, utcnow()
    s.add(
        FileTime(
            day=usage.today(),
            at=now,
            measurement_id=m.id,
            workspace_id=m.workspace_id,
            kind=job.kind,
            format=m.format,
            size_bytes=m.size_bytes if reading else 0,
            upload_seconds=job.payload.get("upload_seconds") if reading else None,
            wait_seconds=max((started - job.created_at).total_seconds(), 0),
            work_seconds=max((now - started).total_seconds(), 0),
        )
    )


def _sums() -> list:
    reading = FileTime.kind.in_(READING)
    # Of an MF4 file only the list of signals is read first, so its size says nothing.
    whole = reading & FileTime.format.in_(BUS_LOGS)
    sent = FileTime.upload_seconds.is_not(None)

    def total(when, value):
        return func.coalesce(func.sum(case((when, value), else_=0)), 0)

    return [
        total(reading, 1).label("files"),
        total(reading, FileTime.size_bytes).label("size_bytes"),
        total(sent, 1).label("uploads"),
        total(sent, FileTime.size_bytes).label("upload_bytes"),
        total(sent, FileTime.upload_seconds).label("upload_seconds"),
        total(reading, FileTime.wait_seconds).label("wait_seconds"),
        total(reading, FileTime.work_seconds).label("read_seconds"),
        func.max(case((reading, FileTime.work_seconds), else_=0)).label("read_longest"),
        total(whole, FileTime.size_bytes).label("whole_bytes"),
        total(whole, FileTime.work_seconds).label("whole_seconds"),
        total(~reading, 1).label("prepared"),
        total(~reading, FileTime.work_seconds).label("prepare_seconds"),
    ]


def _files(s: Session, inside, order) -> list[dict]:
    prepared = (
        select(func.sum(FileTime.work_seconds).label("seconds"), FileTime.measurement_id)
        .where(FileTime.kind.in_(PREPARING))
        .group_by(FileTime.measurement_id)
        .subquery()
    )
    rows = s.execute(
        select(
            FileTime.id,
            FileTime.at,
            FileTime.format,
            FileTime.size_bytes,
            FileTime.upload_seconds,
            FileTime.wait_seconds,
            FileTime.work_seconds.label("read_seconds"),
            prepared.c.seconds.label("prepare_seconds"),
            # None when they are gone
            Measurement.filename,
            Workspace.name.label("workspace"),
        )
        .outerjoin(prepared, prepared.c.measurement_id == FileTime.measurement_id)
        .outerjoin(Measurement, Measurement.id == FileTime.measurement_id)
        .outerjoin(Workspace, Workspace.id == FileTime.workspace_id)
        .where(inside, FileTime.kind.in_(READING))
        .order_by(order.desc(), FileTime.id)
        .limit(MOST_FILES)
    )
    return [dict(x) for x in rows.mappings()]


def report(s: Session, days: int) -> dict:
    inside = FileTime.day > usage.today() - timedelta(days=days)

    def by(column) -> list[dict]:
        rows = s.execute(select(column, *_sums()).where(inside).group_by(column).order_by(column))
        # The sum of whole numbers is a Decimal in PostgreSQL.
        return [
            {k: v if k in ("day", "format") or k.endswith(("seconds", "longest")) else int(v)
             for k, v in x.items()}
            for x in rows.mappings()
        ]  # fmt: skip

    history = by(FileTime.day)
    if not history or history[-1]["day"] != usage.today():
        empty = dict.fromkeys((x.name for x in _sums()), 0)
        history.append({"day": usage.today(), **empty})
    duration = (
        func.coalesce(FileTime.upload_seconds, 0) + FileTime.wait_seconds + FileTime.work_seconds
    )
    return {
        "since": s.scalar(select(func.min(FileTime.day))),
        "history": history,
        "formats": by(FileTime.format),
        "latest": _files(s, inside, FileTime.at),
        "slowest": _files(s, inside, duration),
    }
