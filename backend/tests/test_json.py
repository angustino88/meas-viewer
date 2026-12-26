import json

import numpy as np

from app.core.json import dump


def test_numpy_and_numbers_that_json_does_not_know():
    content = {
        "t_ns": np.array([2**60 + 1, 2]),
        "values": np.array([0.1, np.nan, np.inf]),
        "one": np.int64(3),
        "text": 'Ä"\n',
        "none": float("nan"),
    }
    assert json.loads(dump(content)) == {
        "t_ns": [2**60 + 1, 2],
        "values": [0.1, None, None],
        "one": 3,
        "text": 'Ä"\n',
        "none": None,
    }


def test_strings_before_numbers_and_nested_lists():
    """What writes past the end of the memory of orjson"""
    for size in range(1, 2000, 7):
        mixed = ["x" * size] * 9 + [2**62] * 40
        assert json.loads(dump(mixed)) == mixed
    deep = []
    for _ in range(150):
        deep = [deep]
    assert json.loads(dump(deep)) == deep
