"""What a tool gives back"""

import logging
from dataclasses import dataclass, field

from app.domain.models import Measurement

log = logging.getLogger(__name__)


class Waiting(Exception):
    """Something has to be read or calculated first."""


@dataclass
class Result:
    text: str
    signals: list[str] = field(default_factory=list)  # IDs, for the graph
    ranges: list[dict] = field(default_factory=list)  # times to look at
    search: dict | None = None  # that found them, which can become the pattern of a case
    sources: list[dict] = field(default_factory=list)  # passages of the knowledge
    recordings: list[dict] = field(default_factory=list)  # what R1 and R2 are
    places: list[dict] = field(default_factory=list)  # lines of the source code
    logic: list[dict] = field(default_factory=list)  # conditions of it, calculated here
    setters: dict | None = None  # who can have set something, see `who_set`
    rule: dict | None = None  # the code and the whole recording, see `check_rule`
    requirement: dict | None = None  # and whether it is met, see `check_requirement`
    compared: dict | None = None  # the other version of the source code
    cause: dict | None = None  # and how it goes together with its effect, see `test_cause`
    goes: dict | None = None  # what begins before something, see `what_goes_with`
    fix: str | None = None  # the case whose code is at the end of the text, see knowledge/fixes.py


@dataclass
class Beside:
    """Another file in the same window, such as what a control unit has recorded inside during the
    drive of a bus log. Its signals get the times of the open recording."""

    letter: str  # as in the window, where the open recording is A
    m: Measurement
    offset_ns: int  # when it begins in the open recording
