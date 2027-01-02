"""Work that is done for many frames or messages at once has to give the same as one after the
other: reading ahead, large parts of a recording, and messages that are decoded together."""

import threading
import time

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from conftest import upload_ready, wait_for
from sqlalchemy import select
from test_bus import log

from app.core.db import session_scope
from app.domain.models import ChannelGroup, FileTime, GroupState, Job, JobState, Measurement
from app.parsers.can_log import FRAME_SCHEMA, CanLogReader
from app.processing import ingest, scan, series
from app.query import frames
from app.query.frames import Together, Wanted, payloads
from app.services import cleanup, conversion, jobs
from app.storage import series_file
from app.storage.local import get_storage
from app.workers import runner

# Large parts


def test_large_parts_have_the_same_frames(tmp_path, monkeypatch):
    path = log(tmp_path / "f", (1, 5, range(1000), {"data": bytes(8)}), rows=97)
    file = pq.ParquetFile(path)
    columns = ["t_ns", "data"]
    whole = pa.concat_tables(scan.batches(file, columns, lambda _: None))

    def sizes() -> list[int]:
        parts = list(scan.large_parts(file, columns, lambda _: None))
        assert pa.concat_tables(parts).equals(whole)
        return [len(x) for x in parts]

    assert sizes() == [1000]
    monkeypatch.setattr(scan, "MOST_ROWS", 300)
    assert sizes() == [291, 291, 291, 127]
    monkeypatch.setattr(scan, "MOST_BYTES", 1)  # long frames: one row group is the least
    assert sizes() == [97] * 10 + [30]


# Reading ahead


def test_frames_are_stored_as_they_are_read(client, samples):
    m = upload_ready(client, samples / "sample.blf")
    stored = pq.ParquetFile(get_storage().frames_path(m["id"]))
    reader = CanLogReader(samples / "sample.blf", "blf")
    assert stored.read().equals(pa.concat_tables(reader.batches(1000)))
    reader.close()
    column = stored.metadata.row_group(0).column(FRAME_SCHEMA.names.index("t_ns"))
    assert "DELTA_BINARY_PACKED" in column.encodings


class _Reader:
    """Stands in for CanLogReader. It says when two threads use it at once."""

    def __init__(self, fails_at: int | None = None) -> None:
        self.done, self.fails_at, self.busy = 0, fails_at, threading.Lock()

    def batches(self, size):
        for i in range(5):
            with self.busy:
                time.sleep(0.02)
                if i == self.fails_at:
                    raise ValueError("The file is damaged")
                self.done = i + 1
            yield i

    def progress(self) -> float:
        assert self.busy.acquire(blocking=False)
        self.busy.release()
        return self.done / 5


def test_reading_ahead_keeps_the_order_and_the_progress():
    found = list(ingest._read_ahead(_Reader(), 1))
    assert found == [(0, 0.2), (1, 0.4), (2, 0.6), (3, 0.8), (4, 1.0)]


def test_an_error_while_reading_ahead_comes_after_what_was_read():
    parts = ingest._read_ahead(_Reader(fails_at=2), 1)
    assert [next(parts)[0], next(parts)[0]] == [0, 1]
    with pytest.raises(ValueError, match="damaged"):
        next(parts)


def test_nobody_reads_any_more_after_a_job_was_canceled():
    reader = _Reader()
    parts = ingest._read_ahead(reader, 1)
    next(parts)
    parts.close()
    done = reader.done
    time.sleep(0.1)
    assert reader.done == done <= 2
    assert not [x for x in threading.enumerate() if x.name.startswith("read_")]


# Several messages


def test_messages_that_are_read_together(tmp_path):
    rng = np.random.default_rng(1)
    messages = []
    for channel, can_id, fields in (
        (1, 5, {}), (1, 5, {"extended": True}), (1, 6, {}), (1, 7, {}), (2, 5, {}),
        (1, 6, {"error": True}), (1, 7, {"remote": True}),
    ):  # fmt: skip
        times = rng.integers(0, 10_000, 200)
        data = bytes([channel, can_id, *fields.values(), 9])
        messages.append((channel, can_id, times, {"data": data, **fields}))
    path = log(tmp_path / "f", *messages)
    # Not in the order of time, as some loggers write it. The order of the file has to stay.
    table = pq.read_table(path)
    table = table.take(rng.permutation(len(table))).set_column(0, "frame", table["frame"])
    pq.write_table(table, path, row_group_size=97)

    wanted = [
        Wanted(1, (5,), False), Wanted(1, (5,), True), Wanted(2, (5,), False),
        Wanted(1, (6, 7), False), Wanted(1, (7,), False), Wanted(1, (99,), False),
    ]  # fmt: skip
    together = Together(path, wanted)
    for x, count in zip(wanted, (200, 200, 200, 400, 200, 0), strict=True):
        t, data = together.payloads(x)
        alone_t, alone = payloads(path, x)
        assert t.tolist() == alone_t.tolist() and data == alone and len(data) == count


@pytest.fixture
def waiting(client, samples, blf):
    """Makes the messages of a recording wait to be decoded, without a worker that does it."""
    with session_scope() as s:
        s.query(Job).filter_by(measurement_id=blf["id"], kind="decode").delete()
        groups = s.scalars(
            select(ChannelGroup)
            .where(
                ChannelGroup.measurement_id == blf["id"],
                ChannelGroup.kind == "decoded",
                ChannelGroup.sample_count > 0,
            )
            .order_by(ChannelGroup.name)
        ).all()
        assert len(groups) > 2
        ids = []
        for g in groups:
            g.state = GroupState.QUEUED
            for x in g.signals:
                x.file = None
            ids.append(jobs.add_job(s, blf["id"], "decode", group_id=g.id, signals=[]).id)
        s.query(FileTime).filter_by(kind="decode").delete()
    yield ids
    with session_scope() as s:  # for the tests after this one
        for job_id in ids:
            s.delete(s.get_one(Job, job_id))
        for g in s.scalars(select(ChannelGroup).where(ChannelGroup.id.in_([g.id for g in groups]))):
            if g.state != GroupState.READY:
                g.state, g.error = GroupState.PENDING, None


def _states(ids: list[str]) -> list[str]:
    with session_scope() as s:
        return [s.get_one(Job, i).state for i in ids]


def _decoded(ids: list[str]) -> dict[str, pa.Table]:
    with session_scope() as s:
        found = {}
        for i in ids:
            group = s.get_one(ChannelGroup, s.get_one(Job, i).payload["group_id"])
            for x in group.signals:
                path = get_storage().processed_dir(group.measurement_id) / x.file
                found[f"{group.id} {x.name}"] = series_file.read(path, ["t_ns", x.column])
        return found


def _count_queries(monkeypatch) -> list[str]:
    asked = []
    for name, thing in (("together", frames.Together), ("alone", frames.payloads)):

        def count(*args, name=name, thing=thing):
            asked.append(name)
            return thing(*args)

        monkeypatch.setattr(frames, thing.__name__, count)
    return asked


def test_one_worker_decodes_all_that_wait(waiting, monkeypatch):
    asked = _count_queries(monkeypatch)
    runner.run_job(waiting[0])
    assert asked == ["together"]
    assert _states(waiting) == [JobState.DONE] * len(waiting)
    together = _decoded(waiting)
    with session_scope() as s:  # each is noted on its own for the report
        assert s.query(FileTime).filter_by(kind="decode").count() == len(waiting)
        for i in waiting:
            s.get_one(Job, i).state = JobState.QUEUED

    asked.clear()
    monkeypatch.setattr(conversion, "take_along", lambda s, job: [])
    for i in waiting:
        runner.run_job(i)
    assert asked == ["alone"] * len(waiting)
    alone = _decoded(waiting)
    assert together.keys() == alone.keys()
    assert all(together[k].equals(alone[k]) for k in alone)


def test_a_message_that_fails_does_not_stop_the_others(waiting, monkeypatch):
    real = series.decode_matrix
    broken = []

    def decode(message, data, sizes):
        if not broken:
            broken.append(message.name)
            raise ValueError("Broken")
        return real(message, data, sizes)

    monkeypatch.setattr(series, "decode_matrix", decode)
    runner.run_job(waiting[0])
    assert _states(waiting) == [JobState.FAILED] + [JobState.DONE] * (len(waiting) - 1)


def test_messages_are_read_alone_when_it_does_not_work_together(waiting, monkeypatch):
    def fail(*_):
        raise MemoryError

    monkeypatch.setattr(frames, "Together", fail)
    runner.run_job(waiting[0])
    assert _states(waiting) == [JobState.DONE] * len(waiting)


def test_only_as_many_frames_as_fit_are_read_together(waiting, monkeypatch):
    monkeypatch.setattr(conversion, "MOST_FRAMES", 0)
    runner.run_job(waiting[0])
    assert _states(waiting) == [JobState.DONE] + [JobState.QUEUED] * (len(waiting) - 1)


def test_after_a_lost_worker_each_message_is_alone(waiting):
    with session_scope() as s:
        for i in waiting[:2]:
            s.get_one(Job, i).attempt = 1
    runner.run_job(waiting[0])  # it takes no others
    assert _states(waiting) == [JobState.DONE] + [JobState.QUEUED] * (len(waiting) - 1)
    runner.run_job(waiting[2])  # and others do not take it
    assert _states(waiting)[1] == JobState.QUEUED
    assert set(_states(waiting[2:])) == {JobState.DONE}


def test_a_recording_can_be_deleted_while_its_messages_wait(client, samples):
    m = upload_ready(client, samples / "sample.blf")
    with session_scope() as s:
        # Jobs that were claimed, but whose turn has not come yet
        ids = [jobs.add_job(s, m["id"], "decode", group_id=str(i), signals=[]).id for i in range(2)]
        for i in ids:
            s.get_one(Job, i).state = JobState.RUNNING
    with session_scope() as s:
        delete = cleanup.mark_deleting(s, s.get_one(Measurement, m["id"]))
    runner.run_job(delete.id)  # it has to wait
    assert _states([delete.id]) == [JobState.QUEUED]
    for i in ids:
        runner._attempt(i, m["id"], "decode", {"group_id": "0"}, series.FrameReader())

    def gone():
        with session_scope() as s:
            return s.get(Measurement, m["id"]) is None

    wait_for(gone)
