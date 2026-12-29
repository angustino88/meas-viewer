"""The source code of a repository on GitHub, GitHub Enterprise or Bitbucket Cloud.

A repository often has the projects of many control units, so people first see its folders and then
choose which ones are loaded. Each step asks the server again: nothing is kept in between, also not
the token.
"""

import re
import tempfile
import threading
from collections.abc import Collection, Iterable, Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass, replace
from pathlib import Path, PurePosixPath
from urllib.parse import parse_qs, unquote, urlsplit

from app.core.config import get_settings
from app.services.errors import ServiceError
from app.services.git import Git, GitError, Refs, explain
from app.services.source_code import MOST_FILES, why_not

AT_ONCE = 3  # repositories that one process of the API reads at the same time
MOST_FOLDERS = 50_000

_NAME = re.compile(r"[A-Za-z0-9._-]+")
_BITBUCKET = "bitbucket.org"
_turns = threading.BoundedSemaphore(AT_ONCE)


@dataclass(frozen=True)
class Repository:
    host: str
    owner: str
    name: str
    rest: str = ""  # after /tree/: a branch and maybe a folder. Both can have slashes

    @property
    def in_bitbucket(self) -> bool:
        return self.host == _BITBUCKET

    @property
    def user(self) -> str:
        """The name that git has to send with a token, the same for each kind of token"""
        return "x-token-auth" if self.in_bitbucket else "x-access-token"

    @property
    def address(self) -> str:
        return f"https://{self.host}/{self.owner}/{self.name}"


@dataclass
class Folder:
    path: str  # "" is the repository itself
    files: int  # source files directly in it


@dataclass
class Listing:
    address: str
    ref: str  # the branch, tag or commit
    commit: str
    project: str  # suggestions for both
    version: str
    folder: str  # of the link, if there is one
    folders: list[Folder]
    others: list[str]  # folders that are repositories of their own (submodules)


def find(address: str) -> Repository:
    """From https://github.com/owner/name, with /tree/branch/folder behind it or not. In Bitbucket,
    this is /src/branch/folder."""
    text = address.strip().removeprefix("git clone ").strip()  # as Bitbucket copies it
    if match := re.match(r"git@([^:/]+):(.+)$", text):
        text = f"https://{match[1]}/{match[2]}"
    if "://" not in text:
        text = f"https://{text}"
    try:
        parts = urlsplit(text)
        host = (parts.hostname or "").removeprefix("www.").lower()
    except ValueError:
        host = ""
    allowed = [h.lower() for h in get_settings().github_hosts]
    if host not in allowed:
        raise ServiceError(400, f"Only repositories on {', '.join(allowed)} can be read."
                           if allowed else "This server does not read repositories.")  # fmt: skip
    path = [unquote(p) for p in parts.path.split("/") if p]
    if len(path) < 2:
        raise ServiceError(400, f"The address needs an owner and a repository, such as "
                                f"https://{host}/owner/name.")  # fmt: skip
    owner, name = path[0], path[1].removesuffix(".git")
    if not _NAME.fullmatch(owner) or not _NAME.fullmatch(name) or {owner, name} & {".", ".."}:
        raise ServiceError(400, "This is not the address of a repository.")
    found = Repository(host, owner, name)
    pages = ("src", "branch", "commits") if found.in_bitbucket else ("tree", "blob", "commit")
    if len(path) <= 3 or path[2] not in pages:
        return found
    rest = path[3:]
    if found.in_bitbucket and (branch := parse_qs(parts.query).get("at")):
        rest[0] = branch[0]  # /src/<commit>/folder?at=feature/x is how it shows a branch
    return replace(found, rest="/".join(rest))


def resolve(refs: Refs, source: Repository, ref: str) -> tuple[str, str, str]:
    """The name of the branch, tag or commit, the commit, and the folder of the link. `ref`: what
    somebody has entered. It goes before the one in the link."""
    if not refs.commits:
        raise ServiceError(400, "This repository is empty.")
    # In /tree/feature/x/src, only the names of the branches say where this one ends.
    parts = source.rest.split("/") if source.rest else []
    tries = [("/".join(parts[:i]), "/".join(parts[i:])) for i in range(1, len(parts) + 1)]
    folder = next((below for name, below in tries if name == ref or _commit(refs, name)), "")
    if ref:
        tries = [(ref, folder)]
    elif not tries:
        tries = [("HEAD", "")]
    for name, below in tries:
        if commit := _commit(refs, name):
            return (refs.default or name) if name == "HEAD" else name, commit, below
    if re.fullmatch(r"[0-9a-f]{7,39}", tries[0][0]):
        raise ServiceError(400, "Enter the whole commit ID, with 40 characters.")
    raise ServiceError(400, f"There is no branch, tag or commit “{ref or source.rest or 'HEAD'}”.")


def _commit(refs: Refs, name: str) -> str | None:
    if found := next((refs.commits[x] for x in (f"refs/heads/{name}", f"refs/tags/{name}")
                      if x in refs.commits), None):  # fmt: skip
        return found
    if name == "HEAD":
        return refs.commits.get(name)
    return name if re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", name) else None


@contextmanager
def _open(source: Repository, token: str, tmp: Path) -> Iterator[Git]:
    if not _turns.acquire(blocking=False):
        raise ServiceError(429, "Other repositories are being read. Try again in a minute.")
    try:
        with tempfile.TemporaryDirectory(dir=tmp, ignore_cleanup_errors=True) as work:
            yield Git(f"{source.address}.git", source.user, token, Path(work))
    except GitError as e:
        raise explain(str(e), source.host, token) from None
    finally:
        _turns.release()


def _parent(path: str) -> str:
    return path.rpartition("/")[0]


def folders(address: str, ref: str, token: str, tmp: Path) -> Listing:
    """All folders with source files, also deeper inside of them"""
    source, ref = find(address), ref.strip()
    with _open(source, token, tmp) as git:
        refs = git.refs()
        name, commit, link = resolve(refs, source, ref)
        git.fetch(commit)
        tree, day = git.tree(commit), git.day(commit)
    count: dict[str, int] = {}
    for path, _ in tree.files:
        if not why_not(path, 0):
            count[_parent(path)] = count.get(_parent(path), 0) + 1
    if not count:
        raise ServiceError(400, "There are no source files in this repository.")
    for path in list(count):
        while path:
            path = _parent(path)
            count.setdefault(path, 0)
    if len(count) > MOST_FOLDERS:
        raise ServiceError(413, f"This repository has more than {MOST_FOLDERS:,} folders.")
    link = link.strip("/")
    if any(path == link for path, _ in tree.files):  # a link to a file
        link = _parent(link)
    is_tag = f"refs/tags/{name}" in refs.commits and f"refs/heads/{name}" not in refs.commits
    return Listing(
        address=source.address, ref=name, commit=commit, project=source.name,
        # The day first, so that versions are in the right order
        version=name[:100] if is_tag else f"{day} {commit[:8]}",
        folder=link if link in count else "",
        folders=[Folder(p, count[p]) for p in sorted(count, key=lambda p: p.split("/"))],
        others=sorted(tree.others),
    )  # fmt: skip


def inside(chosen: Iterable[str]) -> str:
    """The deepest folder with all of these in it"""
    paths = [PurePosixPath(p).parts for p in chosen]
    first, last = min(paths), max(paths)
    same = next((i for i, (a, b) in enumerate(zip(first, last, strict=False)) if a != b),
                min(len(first), len(last)))  # fmt: skip
    return "/".join(first[:same])


@contextmanager
def files(
    address: str, commit: str, chosen: Collection[str], token: str, tmp: Path
) -> Iterator[Iterator[tuple[str, int, Iterable[bytes]]]]:
    """The files directly in the chosen folders, for `source_code.add_files`. Their paths begin at
    the folder that has all of them in it, as when somebody chooses this folder on a computer."""
    source, wanted = find(address), {p.strip("/") for p in chosen}
    if not wanted:
        raise ServiceError(400, "Choose a folder.")
    top = inside(wanted)
    name = top.rpartition("/")[2] or source.name  # `finish` takes it away again
    with _open(source, token, tmp) as git:
        git.fetch(commit)
        there = [(p, n) for p, n in git.tree(commit).files if _parent(p) in wanted]
        use = [(p, n) for p, n in there if not why_not(p, 0)]
        if len(use) > MOST_FILES:
            raise ServiceError(413, f"A version can have {MOST_FILES:,} files. "
                                    "Choose fewer folders.")  # fmt: skip
        git.load(n for _, n in use)
        contents = git.read([n for _, n in use])

        def each() -> Iterator[tuple[str, int, Iterable[bytes]]]:
            def path(p: str) -> str:
                return f"{name}/{p[len(top) + 1 if top else 0 :]}"

            for p, _ in there:
                if why_not(p, 0):  # only counted
                    yield path(p), 0, ()
            for (p, _), (size, blocks) in zip(use, contents, strict=True):
                yield path(p), size, blocks

        with closing(contents):  # git still runs when somebody stops before the last file
            yield each()
