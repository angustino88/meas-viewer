"""Reads the change of the source code that a ticket has a link to: a pull request or a commit on
GitHub, GitHub Enterprise, Bitbucket Cloud or Bitbucket Data Center.

It only uses git, as repositories.py does, so a token needs no more than the right to read the
contents of the repository, and there is no API that can change. git knows no pull requests, so it
has to be found out what belongs to one:

- GitHub and Data Center have a reference to its last commit. If this is in a lasting branch, such
  as main or release/3.4, the change is that of the commit that has brought it there. If not, it was
  squashed, or is still open: then the change begins where it has left the closest lasting branch.
- Bitbucket Cloud has none. There, and when a reference is gone, the message of the commit that has
  merged it has its number: “Merged in fix/radar (pull request #12)”.

What the AI has read of it stays with the case that somebody keeps, see fixes.py. Nothing else does.
"""

import re
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from app.processing import code_scan
from app.services import repositories
from app.services.errors import ServiceError
from app.services.git import Git, GitError
from app.services.repositories import Repository
from app.services.source_code import text_of, why_not
from app.services.ticket_people import People
from app.services.ticket_text import short

LONGEST = 120  # seconds for one change
WAIT = 60  # when others are read at the same time
MOST_FILES = 40  # whose lines are read
MOST_NAMED = 100  # files
MOST_TEXT = 15_000  # letters of the lines, for one change
MOST_COMMITS = 20
MOST_MESSAGES = 3_000  # letters
AROUND = 6  # lines

_PLACE = re.compile(
    r"(?P<repository>/.+?)/(?:(?:pull|pull-requests)/(?P<number>[0-9]+)|"
    r"commits?/(?P<commit>[0-9a-f]{7,64}))(?:/|$)",
    re.IGNORECASE,
)
_LASTING = re.compile(
    r"(main|master|trunk|dev|develop|development|integration|releases?|rel|support|stable)"
    r"([/_.\-0-9].*)?",
    re.IGNORECASE,
)
_TEST = re.compile(r"(^|[/_.-])(tests?|mocks?|stubs?)([/_.-]|$)", re.IGNORECASE)
_SIGNED = re.compile(r"(?m)^[A-Za-z-]+-by:.*$\n?")


@dataclass(frozen=True)
class Place:
    source: Repository
    number: str = ""  # of a pull request
    commit: str = ""

    @property
    def name(self) -> str:
        """What people see: front-radar #212, or front-radar 0a1b2c3d"""
        return f"{self.source.name} {f'#{self.number}' if self.number else self.commit[:8]}"


@dataclass
class Change:
    name: str
    messages: str = ""
    files: list[str] = field(default_factory=list)  # M src/Radome.c
    code: dict[str, str] = field(default_factory=dict)  # what was changed in some of them

    @property
    def lines(self) -> str:
        return "\n\n".join(f"{path}:\n{text}" for path, text in self.code.items())

    @property
    def told(self) -> str:
        """For the AI"""
        named = self.files[:MOST_NAMED]
        if more := len(self.files) - len(named):
            named.append(f"and {more} more")
        return (
            f"{self.name}\nMessages of its commits:\n{self.messages}\n\n"
            f"Files (A: new, D: deleted, M: changed):\n{'\n'.join(named)}\n\n{self.lines}"
        )


def place_of(link: str) -> Place:
    m = _PLACE.match((parts := urlsplit(link)).path)
    if not m or "/-/" in parts.path or "/merge_requests/" in parts.path:
        raise ServiceError(400, "Only changes on GitHub and Bitbucket can be read.")
    source = repositories.find(f"{parts.scheme}://{parts.netloc}{m['repository']}")
    return Place(source, m["number"] or "", (m["commit"] or "").lower())


def read(link: str, tmp: Path, saved: Mapping[str, str]) -> Change:
    """`saved`: the tokens of the person who asks, for each server"""
    x = place_of(link)
    try:
        with repositories.opened(x.source, tmp, saved, WAIT) as git:
            git.end = min(git.end, time.monotonic() + LONGEST)
            try:
                return _read(git, x)
            except GitError as e:
                if "timed out" in str(e):
                    raise ServiceError(504, f"{x.source.host} did not answer in time.") from None
                raise
    except ServiceError as e:
        if e.status == 413:
            raise ServiceError(413, "This repository is too large to look for the change.") from e
        raise


def _read(git: Git, x: Place) -> Change:
    if len(x.commit) in (40, 64):
        git.fetch(x.commit, depth=2)
        old, new = _before(git, x.commit), x.commit
        messages = _messages(git, "-1", new)
    else:
        old, new = _of_history(git, x)
        messages = _messages(git, f"-{MOST_COMMITS}", f"{old}..{new}")
        # The folders of both. The files come later, when it is known which ones are different.
        git.load([_folder(git, old), _folder(git, new)])
    rows = git.changed(_folder(git, old), _folder(git, new))
    if not rows:
        raise ServiceError(400, "This change contains no differences.")
    return Change(x.name, messages, [f"{what} {path}" for what, path, _, _ in rows],
                  _lines(git, rows))  # fmt: skip


def _folder(git: Git, commit: str) -> str:
    return git.ask("log", "-1", "--format=%T", commit)


def _before(git: Git, commit: str) -> str:
    if not (parents := git.ask("log", "-1", "--format=%P", commit).split()):
        raise ServiceError(400, "This is the first commit of its repository, not a change.")
    return parents[0]


# ---------------------------------------------------------------- which commits


def _of_history(git: Git, x: Place) -> tuple[str, str]:
    """The commits before and after the change"""
    ref = ""
    if x.number and not x.source.in_bitbucket:
        ref = (
            f"refs/pull-requests/{x.number}/from" if x.source.base else f"refs/pull/{x.number}/head"
        )
    refs = git.refs(*filter(None, [ref]))
    there = ref in refs.commits
    git.fetch_history(*[ref] if there else [])
    lasting = [n for n in (k.removeprefix("refs/heads/") for k in refs.commits
                           if k.startswith("refs/heads/")) if _LASTING.fullmatch(n)]  # fmt: skip
    branches = [f"refs/heads/{n}" for n in dict.fromkeys([refs.default, *lasting]) if n]
    if x.commit:
        return _of_short(git, x.commit)
    if there and (found := _of_head(git, refs.commits[ref], branches)):
        return found
    if found := _of_message(git, x.number):
        return found
    raise ServiceError(
        400, f"The pull request #{x.number} is not in the history of the repository."
    )


def _of_short(git: Git, commit: str) -> tuple[str, str]:
    try:
        whole = git.ask("rev-parse", "--verify", "--quiet", f"{commit}^{{commit}}")
    except GitError:
        raise ServiceError(400, f"There is no commit {commit} in any branch.") from None
    return _before(git, whole), whole


def _of_head(git: Git, head: str, branches: list[str]) -> tuple[str, str] | None:
    """Of a pull request, by its last commit"""
    apart = []
    for name in branches:
        gone, own = map(int, git.ask("rev-list", "--left-right", "--count",
                                     f"{name}...{head}").split())  # fmt: skip
        if own:  # not in this branch
            apart.append((own, name))
        elif gone and (merge := _merge_of(git, head, name)):
            return _before(git, merge), merge
    if apart:
        base = git.ask("merge-base", min(apart, key=lambda x: x[0])[1], head)
        return base, head
    # Its commits were put on top of the branch, and nothing says where they begin.
    return None


def _merge_of(git: Git, head: str, branch: str) -> str:
    """The first commit that has merged exactly `head`, or nothing. Not one that has brought it
    later into another branch with a whole release."""
    words = ("rev-list", "--reverse", "--merges", "--ancestry-path", "--parents")
    for line in git.ask(*words, f"{head}..{branch}").splitlines():
        commit, _, *others = line.split()
        if head in others:
            return commit
    return ""


def _of_message(git: Git, number: str) -> tuple[str, str] | None:
    """The oldest one, because later ones can take it back or bring it into another branch"""
    words = (
        "log",
        "--branches",
        "--reverse",
        "-i",
        "-E",
        f"--grep=pull request #{number}([^0-9]|$)",
    )
    for line in git.ask(*words, "--format=%H %s").splitlines():
        commit, _, title = line.partition(" ")
        if not title.lower().startswith("revert"):
            return _before(git, commit), commit
    return None


# ---------------------------------------------------------------- what is in it


def _messages(git: Git, *which: str) -> str:
    """Without the names of who has written them"""
    people, texts = People(), []
    for one in git.ask("log", *which, "--format=%an%x1f%cn%x1f%B%x1e").split("\x1e"):
        author, _, rest = one.strip().partition("\x1f")
        committer, _, text = rest.partition("\x1f")
        for name in (author, committer):
            people.hide(name, "somebody")
        texts.append(_SIGNED.sub("", text).strip())
    return short(people.without("\n\n".join(dict.fromkeys(filter(None, texts)))), MOST_MESSAGES)


def _lines(git: Git, rows: list[tuple[str, str, str, str]]) -> dict[str, str]:
    """Of the files with source code first. Files that only moved, and those that are gone, are
    named. Large ones get no more room than others."""
    moved = {a for what, _, a, _ in rows if what == "D"} & {b for w, _, _, b in rows if w == "A"}
    wanted = [r for r in rows if r[0] != "D" and r[3] not in moved and not why_not(r[1], 0)]
    wanted = sorted(wanted, key=lambda r: _order(r[1]))[:MOST_FILES]
    git.load(n for _, _, a, b in wanted for n in (a, b) if n.strip("0"))
    found = []
    for _, path, a, b in wanted:
        there = [n for n in (a, b) if n.strip("0")]
        if any(why_not(path, size) for size in git.sizes(there)):
            continue
        if len(there) == 1:
            [(_, blocks)] = [(size, b"".join(blocks)) for size, blocks in git.read(there)]
            text = text_of(blocks)
            text = text and "\n".join(f"+{y}" for y in text.split("\n"))
        else:
            text = text_of(git.difference(a, b, AROUND))
            text = text and text[text.find("\n@@") + 1 :]  # without the numbers of the files
        if text:
            found.append((path, text))
    room, told = MOST_TEXT, {}
    for n, (path, text) in enumerate(sorted(found, key=lambda x: len(x[1]))):
        told[path] = short(text, room // (len(found) - n))
        room -= len(told[path])
    return {path: told[path] for path, _ in found}


def _order(path: str) -> tuple[bool, bool, str]:
    return bool(_TEST.search(path)), path.rpartition(".")[2].lower() not in code_scan.CODE, path
