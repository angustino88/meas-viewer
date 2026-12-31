"""The links in a ticket: to the change in the source code that has solved it, and to pages such as
the analysis. Only the addresses are kept. Nothing is opened, because each server decides by itself
who may read there.
"""

import re
from collections.abc import Iterable
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

MOST = 10  # of a ticket
LONGEST = 500

_LINK = re.compile(r"https?://[^\s|\[\]<>\"“”„(){}^\\]+", re.IGNORECASE)
# A pull request or a commit of GitHub, GitLab, Bitbucket Cloud and Data Center
_CHANGE = re.compile(
    r"/(pull|pull-requests|merge_requests)/[0-9]+(/|$)|/commits?/[0-9a-f]{7,64}(/|$)", re.IGNORECASE
)
# Files at the ticket, pictures, other tickets, and pages of people
_NO_PAGE = re.compile(
    r"/secure/|/attachments?/|/avatar|/browse/[A-Z][A-Z0-9_]*-[0-9]+$|/rest/api/|/~|/(users?|people|"
    r"profiles?|wiki/people)/|\.(png|jpe?g|gif|svg|bmp)$",
    re.IGNORECASE,
)
_SECRET = re.compile(r"token|sig|key|auth|pass|secret|code|session|credential", re.IGNORECASE)


def found_in(texts: Iterable[str]) -> list[str]:
    """Each once, those to a change of the source code first"""
    links = dict.fromkeys(y for t in texts for x in _LINK.findall(t) if (y := _clean(x)))
    return sorted(links, key=lambda x: not is_change(x))[:MOST]


def is_change(link: str) -> bool:
    return bool(_CHANGE.search(urlsplit(link).path))


def _clean(link: str) -> str:
    try:
        x = urlsplit(link.rstrip(".,;:!?'’*_"))
        host = f"{x.hostname}:{x.port}" if x.port else x.hostname
    except ValueError:
        return ""
    if not host or "@" in x.path or _NO_PAGE.search(x.path) or not x.path.strip("/"):
        return ""
    asked = [(k, v) for k, v in parse_qsl(x.query) if not _SECRET.search(k) and "@" not in v]
    path = _short(x.path) if _CHANGE.search(x.path) else x.path
    clean = urlunsplit((x.scheme.lower(), host, path, urlencode(asked), ""))
    return clean if len(clean) <= LONGEST else ""


def _short(path: str) -> str:
    """…/pull/12/files and …/pull/12 are the same change."""
    m = _CHANGE.search(path)
    return path[: m.end()].rstrip("/") if m else path
