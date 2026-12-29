"""The source code of a repository on GitHub, GitHub Enterprise or Bitbucket Cloud.

A repository often has the projects of many control units, so people first see its folders and files
and then choose which ones are loaded. Each step asks the server again: nothing is kept in between,
also not the token.
"""

import re
import tempfile
import threading
from collections import Counter
from collections.abc import Collection, Iterable, Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from app.core.config import get_settings
from app.services import source_code
from app.services.errors import ServiceError
from app.services.git import Git, GitError, Refs, explain
from app.services.source_code import MOST_FILES, why_not

AT_ONCE = 3  # repositories that one process of the API reads at the same time
MOST_LISTED = 200_000  # source files of a repository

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
    files: list[str]  # names of the source files directly in it


@dataclass
class Listing:
    address: str
    ref: str  # the branch, tag or commit
    commit: str
    project: str  # suggestions for both
    version: str
    folder: str  # of the link, if there is one
    folders: list[Folder]  # only those with source files
    skipped: dict[str, int]  # why files are not listed, and how many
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
    """All folders with source files, and the names of these"""
    source, ref = find(address), ref.strip()
    with _open(source, token, tmp) as git:
        refs = git.refs()
        name, commit, link = resolve(refs, source, ref)
        git.fetch(commit)
        tree, day = git.tree(commit), git.day(commit)
    there: dict[str, list[str]] = {}
    skipped = Counter[str]()
    for path, _ in tree.files:
        if why := why_not(path, 0):
            skipped[why] += 1
        else:
            there.setdefault(_parent(path), []).append(path.rpartition("/")[2])
    if not there:
        raise ServiceError(400, "There are no source files in this repository.")
    if sum(map(len, there.values())) > MOST_LISTED:
        raise ServiceError(413, f"This repository has more than {MOST_LISTED:,} source files, "
                                "which are too many to choose from.")  # fmt: skip
    link = link.strip("/")
    if any(path == link for path, _ in tree.files):  # a link to a file
        link = _parent(link)
    is_tag = f"refs/tags/{name}" in refs.commits and f"refs/heads/{name}" not in refs.commits
    return Listing(
        address=source.address, ref=name, commit=commit, project=source.name,
        # The day first, so that versions are in the right order
        version=name[:100] if is_tag else f"{day} {commit[:8]}",
        folder=link if any(f"{p}/".startswith(f"{link}/") for p in there) else "",
        folders=[Folder(p, sorted(there[p])) for p in sorted(there)], skipped=dict(skipped),
        others=sorted(tree.others),
    )  # fmt: skip


def _check_sizes(there: list[tuple[str, int]], top: str) -> None:
    """Before all of it is read. It says what is large, because nobody sees that in the tree."""
    there = [(p, size) for p, size in there if not why_not(p, size)]
    total, most = sum(size for _, size in there), source_code.MOST_TEXT
    if total <= most:
        return
    folders, types = Counter[str](), Counter[str]()
    for path, size in there:
        inside = path[len(top) + 1 if top else 0 :]
        if "/" in inside:
            folders[path[: len(path) - len(inside)] + inside.partition("/")[0]] += size
        name = path.rpartition("/")[2]
        types[f"*.{name.rpartition('.')[2].lower()}" if "." in name else name] += size
    largest = [", ".join(f"{name} ({_megabytes(n)})" for name, n in x.most_common(3))
               for x in (folders, types) if x]  # fmt: skip
    raise ServiceError(413, f"These files have {_megabytes(total)}, and a version can have "
                            f"{_megabytes(most)}. The largest are {', and '.join(largest)}. "
                            "Exclude what you do not need.")  # fmt: skip


def _megabytes(size: int) -> str:
    return f"{size / 1e6:,.0f} MB" if size >= 1e7 else f"{size / 1e6:.2g} MB"


@contextmanager
def files(
    address: str, commit: str, chosen: Collection[str], top: str, token: str, tmp: Path
) -> Iterator[Iterator[tuple[str, int, Iterable[bytes]]]]:
    """The chosen files, for `source_code.add_files`. `top`: the folder that their paths begin at,
    as when somebody chooses this folder on a computer. "" is the repository itself."""
    source, wanted, top = find(address), set(chosen), top.strip("/")
    if not wanted:
        raise ServiceError(400, "Choose a file.")
    if top and not all(p.startswith(f"{top}/") for p in wanted):
        raise ServiceError(400, "Some of the files are not in this folder.")
    if len(wanted) > MOST_FILES:
        raise ServiceError(413, f"A version can have {MOST_FILES:,} files. Choose fewer.")
    name = top.rpartition("/")[2] or source.name  # `finish` takes it away again
    with _open(source, token, tmp) as git:
        git.fetch(commit)
        use = [(p, n) for p, n in git.tree(commit).files if p in wanted and not why_not(p, 0)]
        if len(use) < len(wanted):
            raise ServiceError(400, "Some of the files are not in the repository, or are no source "
                                    "files. Show the folders again.")  # fmt: skip
        git.load(n for _, n in use)
        _check_sizes([(p, size) for (p, _), size in
                      zip(use, git.sizes([n for _, n in use]), strict=True)], top)  # fmt: skip
        contents = git.read([n for _, n in use])

        def each() -> Iterator[tuple[str, int, Iterable[bytes]]]:
            for (path, _), (size, blocks) in zip(use, contents, strict=True):
                yield f"{name}/{path[len(top) + 1 if top else 0 :]}", size, blocks

        with closing(contents):  # git still runs when somebody stops before the last file
            yield each()
