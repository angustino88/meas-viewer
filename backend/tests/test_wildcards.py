import json
from pathlib import Path

import pytest

from app.query import wildcards

FIXTURE = Path(__file__).parents[2] / "frontend/src/shared/wildcards.fixture.json"


@pytest.mark.parametrize("case", json.loads(FIXTURE.read_text()), ids=lambda c: c["typed"])
def test_names_match_as_in_the_browser(case):
    fits = wildcards.matcher(case["typed"])
    assert [x for x in case["fits"] if not fits(x)] == []
    assert [x for x in case["not"] if fits(x)] == []
    # The database looks for this piece first, so it must not lose a name.
    piece = wildcards.longest_piece(case["typed"]).lower()
    assert all(piece in x.lower() for x in case["fits"])
