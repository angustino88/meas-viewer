"""What is unusual at a moment"""

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from app.query import before_during

S = 10**9


@pytest.fixture
def file(tmp_path):
    def write(size=5000, **columns):
        t = np.arange(len(next(iter(columns.values()))), dtype="int64") * S // 10
        values = {k: pa.array(v, mask=~np.isfinite(v)) for k, v in columns.items()}
        path = tmp_path / "x.parquet"
        pq.write_table(pa.table({"t_ns": t, **values}), path, row_group_size=size)
        return path

    return write


def test_only_what_is_unusual_counts(file):
    n = np.arange(6000)  # 600 s, and something happens at 300 s
    once = np.where((n >= 3000) & (n < 3020), 1.0, 0.0)
    often = np.where(n % 40 < 20, 1.0, 0.0)  # each 4 s
    noise = np.random.default_rng(1).normal(size=6000)
    path = file(
        once=once, often=often, noise=noise, counter=n % 16.0, time=n * 1.0, still=n * 0.0,
        dip=100 + noise - 30 * once,
    )  # fmt: skip
    names = ["once", "often", "noise", "counter", "time", "still", "dip"]
    found = before_during.compare(path, names, 299 * S, 300 * S, 301 * S)
    scores = {k: x.score for k, x in found.items()}
    assert min(scores.pop("once"), scores.pop("dip")) > 0.8 and max(scores.values()) < 0.2, scores
    assert "still" not in found
    assert found["once"].new == [1.0] and found["once"].new_at == 300 * S
    assert found["once"].new_usual < 0.02 < before_during.USUAL < found["often"].new_usual
    assert found["once"].told(0) == "0" and "mean" in found["dip"].told(1)


def test_slow_signals_and_gaps(file):
    path = file(size=7, a=np.array([1.0, np.nan, 5.0]), b=np.array([np.nan, np.nan, 2.0]))
    found = before_during.compare(path, ["a", "b"], 0, S // 10, S)
    assert list(found) == ["a"] and found["a"].before == [1.0] and found["a"].during == [5.0]
    # The last value before the time is known, although it is older.
    found = before_during.compare(path, ["a"], S // 10, 2 * S // 10, S)
    assert found["a"].before == [1.0]


def test_changes_of_a_state(file):
    path = file(size=3, a=np.array([0.0, 0, 1, 1, np.nan, np.nan, 1, 0]))
    t, v = before_during.changes(path, "a", 0, S)
    assert (t * 10 // S).tolist() == [0, 2, 4, 6, 7]
    assert np.array_equal(v, [0, 1, np.nan, 1, 0], equal_nan=True)
    t, v = before_during.changes(path, "a", 3 * S // 10 + 1, 4 * S // 10)
    assert t.tolist() == [3 * S // 10 + 1, 4 * S // 10] and v[0] == 1
