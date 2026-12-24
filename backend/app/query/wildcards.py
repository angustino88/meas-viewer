"""Names with wildcards, as in the signal list. The browser has the same in shared/search.ts, and
both are tested with frontend/src/shared/wildcards.fixture.json."""

import re
from collections.abc import Callable


def _parts(typed: str) -> str:
    return re.sub(r"\s*\*\s*", "*", typed.strip())


def matcher(typed: str) -> Callable[[str], bool]:
    """ "cyc" is contained, "cyc*" starts and "*cyc" ends the name. With a "?", which is one
    character, the end stays open. Upper and lower case are the same."""
    text = _parts(typed)
    pattern = "".join(
        {"*": ".*", "?": "."}.get(c, re.escape(c))
        for c in (text.strip("*") if has_wildcards(text) else text)
    )
    if has_wildcards(text):
        start = "" if text.startswith("*") else r"\A"
        end = "" if text.endswith("*") or "?" in text else r"\Z"
        pattern = f"{start}{pattern}{end}"
    found = re.compile(pattern, re.IGNORECASE | re.DOTALL)
    return lambda name: found.search(name) is not None


def has_wildcards(text: str) -> bool:
    return "*" in text or "?" in text


def longest_piece(typed: str) -> str:
    """What every name that matches contains, so that the database can leave out most others."""
    # Databases do not agree about upper and lower case of other letters.
    return max(re.split(r"[*?]|[^\x00-\x7f]", _parts(typed)), key=len)
