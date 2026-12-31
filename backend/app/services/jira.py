"""Reads tickets of Jira, for a question to the assistant: what the problem is, what has changed,
and what people have written about it.

It only reads, with the token of the person who asks, so Jira decides what this person may see. Jira
Cloud and Data Center both have version 2 of the API, which gives texts as people have typed them.

The AI gets one text of each, and together they have a limited length. No AI makes this text: fixed
rules choose what is in it, see also ticket_text.py. It has no names of people: the reporter is
“Reporter”, and others are “Person 1”. Comments that only some people in Jira may read are left out,
because everybody in the workspace can read the question.
"""

import http.client
import json
import logging
import re
import threading
import unicodedata
import urllib.error
import urllib.request
from collections import Counter
from collections.abc import Collection, Iterable
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit

from app.core.config import get_settings
from app.core.tls import tls_context
from app.services import access_tokens
from app.services.access_tokens import Login
from app.services.errors import ServiceError
from app.services.ticket_people import People
from app.services.ticket_text import same_words, short, without_repeats

log = logging.getLogger(__name__)

SECONDS = 20  # for one request
MOST = 3  # tickets of one question
AT_ONCE = 4  # people for whom one process of the API reads tickets at the same time
MOST_BYTES = 20_000_000  # of an answer
PAGE = 100  # comments or changes. Of more, only the first and the last ones are read
PART = 4  # so much of a question to the AI is for the tickets

MOST_VALUE = 1500  # letters of an own field
MOST_PROJECT = 800  # of what Jira says about the project
MOST_COMMENT = 3000
MOST_CHANGE = 200  # of a value in the history

_NAMED = re.compile(r"(?<![A-Za-z0-9_-])([A-Z][A-Z0-9_]*)-[1-9][0-9]*(?![A-Za-z0-9_-])")
_KEY = re.compile(r"[A-Za-z][A-Za-z0-9_]*-[1-9][0-9]*")
_free = threading.BoundedSemaphore(AT_ONCE)

# Own fields of a Jira that say something about a problem. Others have people in them, or data that
# only a plug-in can read.
_PLAIN = "com.atlassian.jira.plugin.system.customfieldtypes:"
_KINDS = {
    "textfield", "textarea", "float", "datepicker", "datetime", "select", "multiselect",
    "radiobuttons", "multicheckboxes", "cascadingselect", "labels", "url", "version",
    "multiversion",
}  # fmt: skip
# Changes that say nothing about the problem, or who somebody is
_DULL = {
    "assignee", "reporter", "creator", "rank", "sprint", "attachment", "comment", "worklogid",
    "timespent", "timeestimate", "timeoriginalestimate", "remoteissuelink", "workflow",
    "story points", "epic child", "security",
}  # fmt: skip
# The categories of Jira for a status
_STAGES = {"new": "new", "indeterminate": "doing", "done": "done"}
_LONG = {"description", "environment"}  # a ticket shows how they are now


@dataclass
class Ticket:
    key: str
    url: str
    title: str
    status: str
    stage: str  # of the status: new, doing or done
    text: str  # exactly what the AI gets
    comments: int  # that are in it
    changes: int
    others: list[dict]  # tickets that are linked or named in it: key, url, title and status

    @property
    def about(self) -> dict[str, str]:
        """What stays with the question"""
        return {k: getattr(self, k) for k in ("key", "url", "title", "status", "stage")}


# ---------------------------------------------------------------- which ticket


def key_of(text: str) -> tuple[str, str]:
    """From ABC-123, or from a link to it. First the address of its Jira in the settings, empty for
    a key alone. Of a link, nothing else is used, so no request goes to another address."""
    text = unicodedata.normalize("NFKC", text).strip()  # ＡＢＣ－１, from a Japanese keyboard
    if _KEY.fullmatch(text):
        return "", text.upper()
    try:
        link = urlsplit(text if "://" in text else f"https://{text}")
        there = link.hostname, link.port
    except ValueError:
        there = None, None
    all_ = access_tokens.servers("jira")
    same = [x for x in all_ if there == ((y := urlsplit(x.address)).hostname, y.port)]
    if len(same) > 1:  # each with its own path. If none fits, it is not clear which one is meant
        path = f"{link.path}/"
        same = [x for x in same if path.startswith(f"{urlsplit(x.address).path}/")]
    if there[0] and "." in there[0] and not same:
        hosts = " and ".join(x.host for x in all_)
        raise ServiceError(400, f"This server only reads tickets of {hosts}.")
    if same:
        here = max(same, key=lambda x: len(x.address)).address
        chosen = parse_qs(link.query).get("selectedIssue", [""])[0]  # on a board
        for x in (chosen, *reversed(link.path.split("/"))):
            if _KEY.fullmatch(x):
                return here, x.upper()
    raise ServiceError(400, "Enter the key of a ticket, such as ABC-123, or its link.")


def _login_for(logins: list[Login], address: str) -> Login:
    """`address`: of the Jira in the link, or empty"""
    all_ = access_tokens.servers("jira")
    if not address and len(all_) > 1 and len(logins) != 1:
        raise ServiceError(400, "This server reads tickets of several Jira. Enter the link of the "
                                "ticket.")  # fmt: skip
    if found := next((x for x in logins if address in ("", x.server.address)), None):
        return found
    host = next(x.host for x in all_ if x.address == address)
    raise ServiceError(409, f"Enter your token for {host} first.")


# ---------------------------------------------------------------- requests


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """The token only goes to the address in the settings."""

    def redirect_request(self, *_args):
        return None


_REFUSED = "Jira refused your token. Perhaps it has expired. Enter it again."
_REASONS = {
    401: _REFUSED,
    403: "Jira refused this. Perhaps your token has expired or may not read this, or Jira wants "
    "you to sign in there first.",
    404: "There is no such ticket, or your account in Jira may not read it.",
    429: "Jira has too many requests at the moment. Try again in a minute.",
}


class _Refused(ServiceError):
    """Jira does not take the token for this."""


def _get(login: Login, path: str, **query: str | int) -> Any:
    return _load(
        urllib.request.Request(
            f"{login.base}/rest/api/2/{path}{'?' * bool(query)}{urlencode(query)}",
            headers={"Accept": "application/json", "Authorization": login.header},
        )
    )


def _load(request: urllib.request.Request) -> Any:
    # HTTPS_PROXY and NO_PROXY count here, as for the login.
    opener = urllib.request.build_opener(
        _NoRedirect, urllib.request.HTTPSHandler(context=tls_context())
    )
    try:
        with opener.open(request, timeout=SECONDS) as response:
            said = response.read(MOST_BYTES + 1)
    except urllib.error.HTTPError as e:
        # Never what Jira has written: it can have parts of a ticket in it.
        log.info("Jira answered %s", e.code)
        if 300 <= e.code < 400:  # to the page where people sign in
            raise _Refused(502, _REFUSED) from e
        if e.code in (401, 403):
            raise _Refused(502, _REASONS[e.code]) from e
        raise ServiceError(502, _REASONS.get(e.code, f"Jira reported an error ({e.code}).")) from e
    except TimeoutError as e:
        raise ServiceError(504, "Jira took too long to answer.") from e
    except (OSError, http.client.HTTPException) as e:  # also URLError
        log.warning("Jira cannot be reached: %s", e)
        raise ServiceError(502, "Jira cannot be reached.") from e
    if len(said) > MOST_BYTES:
        raise ServiceError(413, "This ticket is too large.")
    try:
        return json.loads(said)
    except ValueError as e:  # a page to sign in, or of a proxy
        raise ServiceError(
            502, "Jira gave an answer that cannot be read. Perhaps your token has expired."
        ) from e


def _page(login: Login, path: str, name: str) -> tuple[list[dict], int]:
    """The first ones and the last ones of a long list, which begins with the oldest, and how many
    there are"""
    first = _get(login, path, startAt=0, maxResults=PAGE)
    found = list(first.get(name) or ())
    total = max(int(first.get("total") or 0), len(found))
    if total > len(found) > 0:
        start = max(total - PAGE, len(found))
        found += _get(login, path, startAt=start, maxResults=PAGE).get(name) or ()
    return found, total


@contextmanager
def _place():
    if not _free.acquire(blocking=False):
        raise ServiceError(503, "Other tickets are being read. Try again in a moment.")
    try:
        yield
    finally:
        _free.release()


def check(login: Login, only_reads: bool = False) -> Login:
    """Whether Jira takes this token, and how it has to be sent. Jira Cloud has two kinds: without
    scopes, it can do all that its owner can do. With scopes, it only works at another address.
    What its scopes are cannot be asked, only whether it can read tickets. `only_reads`: one
    without scopes is refused."""
    with _place():
        try:
            who = _get(login, "myself")
            if not isinstance(who, dict) or not (who.get("accountId") or who.get("name")):
                raise _Refused(502, _REFUSED)
        except _Refused:
            if not login.server.in_cloud:
                raise
            login = access_tokens.with_site(login, _site(login))
            found = _get(login, "project/search", maxResults=1)
            if not isinstance(found, dict) or not isinstance(found.get("values"), list):
                raise
            return login
    if only_reads:
        raise ServiceError(400, "This token can also change tickets. Make an API token with "
                                "scopes, and only choose read:jira-work.")  # fmt: skip
    return login


def _site(login: Login) -> str:
    """The ID of a Jira in the cloud, which everybody can ask without a token"""
    found = _load(urllib.request.Request(f"{login.server.address}/_edge/tenant_info"))
    site = str(found.get("cloudId") if isinstance(found, dict) else "")
    if not re.fullmatch(r"[0-9a-fA-F-]{8,64}", site):
        raise _Refused(502, _REFUSED)
    return site


@dataclass
class _Found:
    """What Jira has answered about a ticket. Of long lists, not everything is in it."""

    login: Login
    issue: dict
    comments: list[dict]
    of_comments: int
    history: list[dict]
    of_history: int
    project: str  # what it is about, as its page in Jira says

    def people(self) -> Iterable[str]:
        """The names of those who have something to do with it"""
        f = self.issue["fields"]
        for x in (f.get("reporter"), f.get("assignee"),
                  *(x.get("author") for x in (*self.comments, *self.history))):  # fmt: skip
            if x and x.get("displayName"):
                yield str(x["displayName"])


def _find(login: Login, key: str) -> _Found:
    cloud = login.server.in_cloud
    issue = _get(
        login, f"issue/{key}", fields="*all,-comment,-worklog",
        # In the cloud, this would only have the newest changes.
        expand="names,schema" if cloud else "names,schema,changelog",
    )  # fmt: skip
    comments, of_comments = _page(login, f"issue/{key}/comment", "comments")
    if cloud:
        history, of_history = _page(login, f"issue/{key}/changelog", "values")
    else:
        log_ = issue.get("changelog") or {}
        history = log_.get("histories") or []
        of_history = max(int(log_.get("total") or 0), len(history))
    return _Found(
        login, issue, comments, of_comments, history, of_history, _about_project(login, issue)
    )  # fmt: skip


def _about_project(login: Login, issue: dict) -> str:
    """It says what the ticket is about in general, but a ticket is good enough without it."""
    try:
        key = str(issue["fields"]["project"]["key"])
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", key):
            return ""
        return str(_get(login, f"project/{key}").get("description") or "")
    except ServiceError, LookupError, TypeError, AttributeError:
        log.info("Jira says nothing about the project of a ticket")
        return ""


def read(logins: list[Login], texts: list[str]) -> list[Ticket]:
    """What the AI gets of these tickets, when a question has exactly these."""
    asked = [(_login_for(logins, address), key) for address, key in map(key_of, texts)]
    asked = list(dict.fromkeys(asked))
    if len(asked) > MOST:
        raise ServiceError(400, f"A question can have {MOST} tickets.")

    def find(one: tuple[Login, str]) -> _Found:
        login, key = one
        try:
            return _find(login, key)
        except ServiceError as e:
            if len(asked) == 1:
                raise
            raise ServiceError(e.status, f"{key}: {e}") from e

    with _place(), ThreadPoolExecutor(MOST) as pool:
        found = list(pool.map(find, asked))
    try:
        # A ticket that was moved is found with its old key too.
        found = list({(x.login, x.issue["key"]): x for x in found}.values())
        if len({x.issue["key"] for x in found}) < len(found):
            raise ServiceError(400, "Two Jira have a ticket with this key. Ask about them in two "
                                    "questions, so that nobody mixes them up.")  # fmt: skip
        told = set()
        for x in found:  # of a project, it is enough to say it once
            x.project = "" if x.project in told else x.project
            told.add(x.project)
        return _all_written(found, max(get_settings().ai_list_chars // PART, 2000))
    except (LookupError, TypeError, ValueError, AttributeError) as e:
        log.exception("A ticket of Jira cannot be read")
        raise ServiceError(502, "This ticket cannot be read, because Jira gave an answer that "
                                "Meadas does not know.") from e  # fmt: skip


def _all_written(found: list[_Found], room: int) -> list[Ticket]:
    """Each gets the same part of the room, and what short ones do not need is for the others."""
    names = {name for x in found for name in x.people()}
    tickets = {x.issue["key"]: _written(x, room, names) for x in found}
    by_length = sorted(found, key=lambda x: len(tickets[x.issue["key"]].text))
    for n, x in enumerate(by_length):
        share = room // (len(found) - n)
        if len(tickets[x.issue["key"]].text) > share:
            tickets[x.issue["key"]] = _written(x, share, names)
        room = max(room - len(tickets[x.issue["key"]].text), 0)
    return list(tickets.values())


# ---------------------------------------------------------------- what the AI gets


def _time(x: object) -> str:
    """2026-03-01T10:12:33.000+0100, in the time zone of the account in Jira"""
    return str(x or "")[:16].replace("T", " ")


def _name(x: object) -> str:
    return str(x.get("name") or x.get("value") or "") if isinstance(x, dict) else str(x or "")


def _value(x: object) -> str:
    """Of an own field: a text, a number, a choice, or some of them"""
    if isinstance(x, list):
        return ", ".join(filter(None, map(_value, x)))
    if isinstance(x, dict):
        return " / ".join(filter(None, (_name(x), _value(x.get("child")))))
    if isinstance(x, float) and x.is_integer():
        x = int(x)
    return "" if x is None else str(x)


def _line(name: str, value: str) -> str:
    return f"{name}:\n{value}" if "\n" in value else f"{name}: {value}"


def _written(found: _Found, room: int, names: Collection[str]) -> Ticket:
    """`names`: of people, also from the other tickets of the question"""
    issue, comments, history = found.issue, found.comments, found.history
    f, people = issue["fields"], People()
    people.add(f.get("reporter"), "Reporter")
    people.add(f.get("assignee"), "Assignee")
    for x in (*comments, *history):
        people.add(x.get("author"))
    for x in names:
        people.hide(x, "somebody")
    key, title = issue["key"], people.without(f.get("summary") or "")
    status = _name(f.get("status"))
    others = list(_links(f, people))

    head = [f"Ticket {key}: {title}", _facts(f, status)]
    project = f.get("project") or {}
    category = _name(project.get("projectCategory"))
    named = f"{_name(project)}{f' ({category})' if category else ''}"
    for name, value in (
        ("Project", named), ("About the project", short(found.project, MOST_PROJECT)),
        ("Components", f.get("components")), ("Labels", f.get("labels")),
        ("Affects versions", f.get("versions")), ("Fix versions", f.get("fixVersions")),
        ("Environment", f.get("environment")),
    ):  # fmt: skip
        if text := people.without(_value(value)):
            head.append(_line(name, short(text, MOST_VALUE)))
    after = [*_own_fields(issue, people), *_told_links(others), *_attachments(f)]
    parts = ["\n".join(head)]
    if problem := people.without(f.get("description") or ""):
        parts.append(f"Description:\n{short(problem, room * 2 // 5)}")
    if after:
        parts.append(short("\n".join(after), room // 5))

    changes = _changes(issue, history, people)
    told = _newest(changes, room // 6)
    if told:
        first = "" if len(told) == len(changes) and found.of_history <= len(history) else (
            " (only the newest)")  # fmt: skip
        parts.append("\n".join([f"History{first}:", *told]))
    left = max(room - sum(map(len, parts)) - 200, room // 10)
    open_, hidden = _comments(comments, people, problem)
    said = _newest(open_, left)
    if said:
        missing = found.of_comments - hidden - len(said)
        first = f" ({missing} are left out)" if missing > 0 else ""
        parts.append("\n".join([f"Comments, the oldest first{first}:", *said]))
    else:
        parts.append("Nobody has written a comment that can be told here.")
    text, here = short("\n\n".join(parts), room), f"{found.login.server.address}/browse"
    others = [{k: x[k] for k in ("key", "title", "status")} for x in others if x["key"]]
    others += _named(text, {key, *(x["key"] for x in others)})
    return Ticket(
        key=key, url=f"{here}/{key}", title=title, status=status,
        stage=_STAGES.get(_stage_of(f), ""),
        text=text, comments=len(said), changes=len(told),
        others=[x | {"url": f"{here}/{x['key']}"} for x in others],
    )  # fmt: skip


def _stage_of(f: dict) -> str:
    return str(((f.get("status") or {}).get("statusCategory") or {}).get("key") or "")


def _facts(f: dict, status: str) -> str:
    given = [
        ("Type", _name(f.get("issuetype"))), ("Status", status),
        ("Priority", _name(f.get("priority"))), ("Resolution", _name(f.get("resolution"))),
        ("Created", _time(f.get("created"))), ("Changed", _time(f.get("updated"))),
        ("Resolved", _time(f.get("resolutiondate"))),
    ]  # fmt: skip
    return ". ".join(f"{name}: {x}" for name, x in given if x)


def _own_fields(issue: dict, people: People) -> Iterable[str]:
    names, schema = issue.get("names") or {}, issue.get("schema") or {}
    for field_id, x in issue["fields"].items():
        kind = str((schema.get(field_id) or {}).get("custom") or "")
        if not kind.startswith(_PLAIN) or kind.removeprefix(_PLAIN) not in _KINDS:
            continue
        if text := people.without(_value(x)):
            yield _line(str(names.get(field_id) or field_id), short(text, MOST_VALUE))


def _links(f: dict, people: People) -> Iterable[dict]:
    def other(how: str, x: dict) -> dict:
        of = x.get("fields") or {}
        title = people.without(of.get("summary") or "")
        return {"how": how, "key": str(x.get("key") or ""), "status": _name(of.get("status")),
                "title": title}  # fmt: skip

    if f.get("parent"):
        yield other("is part of", f["parent"])
    for x in f.get("issuelinks") or ():
        kind = x.get("type") or {}
        for side in ("outward", "inward"):
            if there := x.get(f"{side}Issue"):
                yield other(str(kind.get(side) or "belongs to"), there)
    for x in f.get("subtasks") or ():
        yield other("has the part", x)


def _named(text: str, known: Collection[str]) -> Iterable[dict]:
    """Other tickets that people have only written into the text. Only of projects that are known
    from this ticket and its links, because ISO-26262 looks like one too."""
    projects = {x.rpartition("-")[0] for x in known}
    for x in dict.fromkeys(m[0] for m in _NAMED.finditer(text) if m[1] in projects):
        if x not in known:
            yield {"key": x, "title": "", "status": ""}


def _told_links(others: list[dict]) -> Iterable[str]:
    if others:
        yield "Other tickets:"
    for x in others:
        status = f" ({x['status']})" if x["status"] else ""
        yield f"- {x['how']} {x['key']}{status}: {x['title']}"


def _attachments(f: dict) -> Iterable[str]:
    """Not their names, because the name of a file can say who a customer is"""
    kinds = Counter(
        f"*.{end.lower()}" if dot else "without an ending"
        for _, dot, end in (str(x.get("filename") or "").rpartition(".")
                            for x in f.get("attachment") or ())
    )  # fmt: skip
    if kinds:
        some = ", ".join(f"{n} {kind}" for kind, n in kinds.most_common())
        yield f"Attachments, which you cannot read: {some}"


def _changes(issue: dict, history: list[dict], people: People) -> list[str]:
    names, schema = issue.get("names") or {}, issue.get("schema") or {}
    with_people = {
        str(y).casefold()
        for i, x in schema.items()
        if "user" in (x.get("type"), x.get("items"))
        for y in (i, names.get(i, i))
    }
    lines = []
    for x in sorted(history, key=lambda x: str(x.get("created") or "")):
        said = []
        for y in x.get("items") or ():
            name = str(y.get("field") or "")
            if name.casefold() in _DULL | with_people or y.get("fieldId") in with_people:
                continue
            if name.casefold() in _LONG:
                said.append(f"{name} was changed")
                continue
            old, new = (short(" ".join(people.without(y.get(k) or "").split()), MOST_CHANGE)
                        or "nothing" for k in ("fromString", "toString"))  # fmt: skip
            said.append(f"{name}: {old} → {new}")
        if said:
            who = people.add(x.get("author"))
            lines.append(f"- {_time(x.get('created'))}, {who}: {'; '.join(said)}")
    return lines


def _comments(given: list[dict], people: People, problem: str) -> tuple[list[str], int]:
    """Those that everybody may read who can open the ticket, and how many are left out on purpose:
    those for some people, and those that say again what a newer one says. `problem`: the
    description, which people like to quote"""
    rows, hidden = [], 0
    for x in sorted(given, key=lambda x: str(x.get("created") or "")):
        if x.get("visibility") or x.get("jsdPublic") is False:
            hidden += 1
        elif text := people.without(x.get("body") or ""):
            rows.append((x, text))
    texts = without_repeats([text for _, text in rows], problem)
    last = {}
    for n, (x, text) in enumerate(rows):
        machine = (x.get("author") or {}).get("accountType") == "app"
        last[same_words(text, machine)] = n
    lines = []
    for n, (x, text) in enumerate(rows):
        machine = (x.get("author") or {}).get("accountType") == "app"
        if last[same_words(text, machine)] != n:
            hidden += 1
            continue
        who = people.add(x.get("author"))
        lines.append(f"- {_time(x.get('created'))}, {who}:\n{short(texts[n], MOST_COMMENT)}")
    return lines, hidden


def _newest(lines: list[str], room: int) -> list[str]:
    """As many as there is room for. The newest ones say what is true now."""
    found: list[str] = []
    for x in reversed(lines):
        if (room := room - len(x) - 1) < 0:
            if not found:
                found.append(short(x, max(room + len(x), 200)))
            break
        found.append(x)
    return found[::-1]
