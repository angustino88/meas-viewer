"""The source code of a repository on GitHub, GitHub Enterprise, Bitbucket Cloud or Data Center.

A repository often has the projects of many control units, so people first see its folders and files
and then choose which ones are loaded. Each step asks the server again: nothing is kept in between.
A token that somebody types is used once. One that somebody has saved comes from access_tokens.py,
as `saved`: the token for each server.
"""

import posixpath
import re
import tempfile
import threading
from collections import Counter
from collections.abc import Collection, Iterable, Iterator, Mapping
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from types import MappingProxyType
from urllib.parse import parse_qs, unquote, urlsplit

from app.core.config import get_settings
from app.services import source_code
from app.services.errors import ServiceError
from app.services.git import Git, GitError, NoAccess, Refs, Tree, explain, may
from app.services.source_code import MOST_FILES, why_not

AT_ONCE = 3  # repositories that one process of the API reads at the same time
MOST_LISTED = 200_000  # source files of a repository
MOST_MODULES = 100  # submodules, also those inside of others
MODULES_AT_ONCE = 6

_NAME = re.compile(r"[A-Za-z0-9._-]+")
_GITHUB, _BITBUCKET = "github.com", "bitbucket.org"
_PAGES = ("tree", "blob", "commit")  # of GitHub, before a branch
_turns = threading.BoundedSemaphore(AT_ONCE)


@dataclass(frozen=True)
class Repository:
    host: str
    owner: str
    name: str
    rest: str = ""  # after /tree/: a branch and maybe a folder. Both can have slashes
    # Before the owner, only in Bitbucket Data Center: "scm", or "bitbucket/scm" when it does not
    # have the server for itself
    base: str = ""

    @property
    def in_bitbucket(self) -> bool:
        return self.host == _BITBUCKET

    @property
    def user(self) -> str:
        """The name that git has to send with a token, the same for each kind of token. Bitbucket
        Data Center needs one that depends on the kind, or none as here."""
        if self.base:
            return ""
        return "x-token-auth" if self.in_bitbucket else "x-access-token"

    @property
    def address(self) -> str:
        return f"https://{self.host}/{self.path}"

    @property
    def path(self) -> str:
        return "/".join(filter(None, (self.base, self.owner, self.name)))


@dataclass
class Folder:
    path: str  # "" is the repository itself
    files: list[str]  # names of the source files directly in it


@dataclass
class Module:
    """A folder that is a repository of its own (submodule)"""

    path: str
    commit: str
    source: Repository | None = None
    why: str = ""  # it cannot be read
    needs_token: bool = False  # another token can perhaps read it

    @property
    def address(self) -> str:
        return self.source.address if self.source else ""


@dataclass
class _Part:
    """The repository itself, or one of its submodules"""

    path: str  # "" is the repository itself
    source: Repository
    git: Git
    tree: Tree

    def whole(self, path: str) -> str:
        return f"{self.path}/{path}" if self.path else path

    @property
    def files(self) -> list[tuple[str, str]]:
        return [(self.whole(p), n) for p, n in self.tree.files]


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
    modules: list[Module]


def find(address: str, around: Repository | None = None) -> Repository:
    """From https://github.com/owner/name, with /tree/branch/folder behind it or not. In Bitbucket,
    this is /src/branch/folder. `around`: the repository that has this one as a submodule."""
    text = address.strip().removeprefix("git clone ").strip()  # as Bitbucket copies it
    if match := re.match(r"git@([^:/]+):(.+)$", text):
        text = f"ssh://{match[1]}/{match[2]}"
    if "://" not in text:
        text = f"https://{text}"
    allowed = [h.lower() for h in get_settings().github_hosts]
    try:
        parts = urlsplit(text)
        host, port = (parts.hostname or "").removeprefix("www.").lower(), parts.port
    except ValueError:
        parts, host, port = urlsplit(""), "", None
    if parts.scheme == "ssh":  # its port is not the one of the web pages
        host = next((h for h in allowed if h.partition(":")[0] == host), host)
    elif port not in (None, 443):
        host = f"{host}:{port}"
    if host not in allowed:
        raise ServiceError(400, f"Only repositories on {', '.join(allowed)} can be read. An "
                                "administrator can allow another server with GITHUB_HOSTS."
                           if allowed else "This server does not read repositories.")  # fmt: skip
    path = [unquote(p) for p in parts.path.split("/") if p]
    if host not in (_GITHUB, _BITBUCKET):
        own_port = parts.scheme == "ssh" and port not in (None, 22)  # 7999, never in GitHub
        if found := _in_data_center(host, path, parse_qs(parts.query), own_port, around):
            return found
    if len(path) < 2:
        raise ServiceError(400, f"The address needs an owner and a repository, such as "
                                f"https://{host}/owner/name.")  # fmt: skip
    found = _named(host, path[0], path[1])
    pages = ("src", "branch", "commits") if found.in_bitbucket else _PAGES
    if len(path) <= 3 or path[2] not in pages:
        return found
    rest = path[3:]
    if found.in_bitbucket and (branch := parse_qs(parts.query).get("at")):
        rest[0] = branch[0]  # /src/<commit>/folder?at=feature/x is how it shows a branch
    return replace(found, rest="/".join(rest))


def _named(host: str, owner: str, name: str, base: str = "") -> Repository:
    name = name.removesuffix(".git")
    plain = owner.removeprefix("~") if base else owner  # ~ann has the repositories of a person
    words = [plain, name, *filter(None, base.split("/"))]
    if not all(_NAME.fullmatch(x) and x not in (".", "..") for x in words):
        raise ServiceError(400, "This is not the address of a repository.")
    return Repository(host, owner, name, base=base)


def _in_data_center(
    host: str, path: list[str], query: dict[str, list[str]], own_port: bool,
    around: Repository | None,
) -> Repository | None:  # fmt: skip
    """If it is an address of Bitbucket Data Center, on an own server:
    /scm/project/name.git to clone it, /projects/project/repos/name/browse/folder?at=branch in the
    browser, and ssh://git@host:7999/project/name.git. All can have a path of the server before."""
    if len(path) > 3 and path[2] in _PAGES:  # GitHub Enterprise, with any folders behind it
        return None
    if path[-3:-2] == ["scm"]:
        return _named(host, *path[-2:], "/".join(path[:-2]))
    kinds = ("projects", "users")
    start = next((i for i, x in enumerate(path) if x in kinds and path[i + 2 : i + 3] == ["repos"]
                  and len(path) > i + 3), None)  # fmt: skip
    if start is not None:
        kind, owner, _, name, *page = path[start:]
        owner = f"~{owner}" if kind == "users" else owner
        found = _named(host, owner, name, "/".join([*path[:start], "scm"]))
        if page[:1] == ["commits"]:
            return replace(found, rest="/".join(page[1:2]))
        folder = page[1:] if page[:1] == ["browse"] else []
        at = re.sub(r"^refs/(heads|tags)/", "", query.get("at", [""])[0])
        return replace(found, rest="/".join([at or "HEAD", *folder]) if at or folder else "")
    beside = around.base if around and around.host == host else ""
    if len(path) == 2 and (own_port or beside):
        return _named(host, *path, beside or "scm")
    return None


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
def _open(source: Repository, token: str, tmp: Path, wait: float = 0) -> Iterator[Git]:
    if not _turns.acquire(timeout=wait):
        raise ServiceError(429, "Other repositories are being read. Try again in a minute.")
    try:
        with tempfile.TemporaryDirectory(dir=tmp, ignore_cleanup_errors=True) as work:
            yield Git(f"{source.address}.git", source.user, token, Path(work))
    except GitError as e:
        raise explain(str(e), source.host, token) from None
    finally:
        _turns.release()


def _all_tokens(
    main: Repository, token: str, more: Iterable[tuple[str, str]], saved: Mapping[str, str]
) -> list[tuple[Repository, str]]:
    """`more`: for submodules that `token` cannot read, with the addresses of these"""
    typed = ((find(address), other) for address, other in more)
    return [(main, token), *typed, *((Repository(h, "", ""), t) for h, t in saved.items())]


def check_token(host: str, address: str, token: str) -> None:
    """Before one is saved for this server: it has to read this repository, and may not write into
    it. GitHub does not say what else a token may do, so only the kind is accepted that can be
    limited to reading."""
    if not address.strip():
        raise ServiceError(400, "Enter the address of a repository that the token can read.")
    source = find(address)
    if source.host != host:
        raise ServiceError(400, f"This repository is not on {host}.")
    if _in_github(source) and not token.startswith("github_pat_"):
        raise ServiceError(400, "Only a fine-grained token of GitHub can be limited to reading. It "
                                "begins with github_pat_.")  # fmt: skip
    if not may(f"{source.address}.git", source.user, token, "read"):
        raise NoAccess(400, "There is no such repository, or the token may not read it, or has "
                            "expired.")  # fmt: skip
    _need_only_reads(source, token)


def _in_github(source: Repository) -> bool:
    return not source.in_bitbucket and not source.base


def _need_only_reads(source: Repository, token: str) -> None:
    if may(f"{source.address}.git", source.user, token, "write"):
        raise ServiceError(400, f"This token for {source.host} can also write into the repository. "
                                "Make one that can only read, and save it instead.")  # fmt: skip


def _token_for(source: Repository, typed: str, saved: Mapping[str, str]) -> str:
    """The typed one, or the saved one if it can read this repository. Without one, everybody can
    perhaps read it."""
    if typed or not (token := saved.get(source.host, "")):
        return typed
    if not may(f"{source.address}.git", source.user, token, "read"):
        return ""
    _need_only_reads(source, token)
    return token


def _tokens_for(source: Repository, tokens: list[tuple[Repository, str]]) -> list[str]:
    """Which ones to try, the most likely one first. A token only goes to the server that it was
    entered for. One can often read all repositories of an owner, or of the server."""

    def distance(entered: Repository) -> int:
        if entered.path.lower() == source.path.lower():
            return 0
        same = (entered.base, entered.owner.lower()) == (source.base, source.owner.lower())
        return 1 if same else 2

    there = [x for x in tokens if x[0].host == source.host and x[1]]
    return list(dict.fromkeys(token for _, token in sorted(there, key=lambda x: distance(x[0]))))


def _parent(path: str) -> str:
    return path.rpartition("/")[0]


def _parts(
    git: Git, source: Repository, commit: str, tokens: list[tuple[Repository, str]],
    needed: Collection[str] | None = None,
) -> tuple[list[_Part], list[Module]]:  # fmt: skip
    """The repository with its submodules, and with those inside of them. `needed`: only the
    submodules in these folders."""
    git.fetch(commit)
    parts, modules = [_Part("", source, git, git.tree(commit))], []
    level = parts
    while level:
        there = [m for part in level for m in _modules(part) if needed is None or m.path in needed]
        for m in there[max(MOST_MODULES - len(modules), 0) :]:
            m.why = f"Only {MOST_MODULES} submodules can be read at once."
        with ThreadPoolExecutor(MODULES_AT_ONCE) as pool:
            level = [x for x in pool.map(lambda m: _submodule(git, m, tokens), there) if x]
        parts, modules = [*parts, *level], [*modules, *there]
    return parts, modules


def _modules(part: _Part) -> list[Module]:
    if not part.tree.others:
        return []
    number = next((n for p, n in part.tree.files if p == ".gitmodules"), None)
    addresses = part.git.addresses(number) if number else {}
    found = []
    for path, commit in part.tree.others:
        found.append(module := Module(part.whole(path), commit))
        if not (address := addresses.get(path)):
            module.why = "The file .gitmodules does not have its address."
            continue
        if address.startswith(("./", "../")):  # from the address of the repository around it
            x = part.source
            address = f"{x.host}/{posixpath.normpath(f'{x.path}/{address}')}"
        try:
            module.source = replace(find(address, part.source), rest="")
        except ServiceError as e:
            module.why = e.message
    return found


def _submodule(git: Git, module: Module, tokens: list[tuple[Repository, str]]) -> _Part | None:
    """When no token can be used for this repository, everybody can perhaps read it."""
    source = module.source
    if module.why or not source:
        return None
    given = _tokens_for(source, tokens)
    problems: list[ServiceError] = []
    for own in (*given, ""):
        work = Path(tempfile.mkdtemp(dir=git.work))
        try:
            there = Git(f"{source.address}.git", source.user, own, work, git)
            there.fetch(module.commit)
            return _Part(module.path, source, there, there.tree(module.commit))
        except GitError as e:
            problems.append(explain(str(e), source.host, given[0] if given else ""))
        except ServiceError as e:
            problems.append(e)
            break
    # One that could open it says more than those that could not.
    problem = next((x for x in problems if not isinstance(x, NoAccess)), problems[-1])
    module.why, module.needs_token = problem.message, isinstance(problem, NoAccess)
    return None


@contextmanager
def _said_of_saved(source: Repository, token: str, saved: Mapping[str, str]) -> Iterator[None]:
    """The saved token could not read this repository, so it was tried without one."""
    try:
        yield
    except NoAccess as e:
        if token or source.host not in saved:
            raise
        raise NoAccess(400, f"There is no such repository, or your saved token for {source.host} "
                            "may not read it, or has expired.") from e  # fmt: skip


@contextmanager
def opened(
    source: Repository, tmp: Path, saved: Mapping[str, str], wait: float
) -> Iterator[Git]:  # fmt: skip
    """For services/ticket_changes.py. `wait`: seconds, when others are being read"""
    token = _token_for(source, "", saved)
    with _said_of_saved(source, token, saved), _open(source, token, tmp, wait) as git:
        yield git


def folders(
    address: str, ref: str, token: str, tmp: Path, more: Iterable[tuple[str, str]] = (),
    saved: Mapping[str, str] = MappingProxyType({}),
) -> Listing:  # fmt: skip
    """All folders with source files, and the names of these. `more`: addresses of submodules, with
    tokens for them"""
    source, ref = find(address), ref.strip()
    token = _token_for(source, token, saved)
    tokens = _all_tokens(source, token, more, saved)
    with _said_of_saved(source, token, saved), _open(source, token, tmp) as git:
        refs = git.refs()
        name, commit, link = resolve(refs, source, ref)
        parts, modules = _parts(git, source, commit, tokens)
        day = git.day(commit)
    there: dict[str, list[str]] = {}
    skipped = Counter[str]()
    for path, _ in (x for part in parts for x in part.files):
        if why := why_not(path, 0):
            skipped[why] += 1
        else:
            there.setdefault(_parent(path), []).append(path.rpartition("/")[2])
    if not there and not any(m.needs_token for m in modules):
        raise ServiceError(400, "There are no source files in this repository.")
    if sum(map(len, there.values())) > MOST_LISTED:
        raise ServiceError(413, f"This repository has more than {MOST_LISTED:,} source files, "
                                "which are too many to choose from.")  # fmt: skip
    link = link.strip("/")
    if any(path == link for path, _ in parts[0].files):  # a link to a file
        link = _parent(link)
    is_tag = f"refs/tags/{name}" in refs.commits and f"refs/heads/{name}" not in refs.commits
    return Listing(
        address=source.address, ref=name, commit=commit, project=source.name,
        # The day first, so that versions are in the right order
        version=name[:100] if is_tag else f"{day} {commit[:8]}",
        folder=link if any(f"{p}/".startswith(f"{link}/") for p in there) else "",
        folders=[Folder(p, sorted(there[p])) for p in sorted(there)], skipped=dict(skipped),
        modules=sorted(modules, key=lambda m: m.path),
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
    address: str, commit: str, chosen: Collection[str], top: str, token: str, tmp: Path,
    more: Iterable[tuple[str, str]] = (), saved: Mapping[str, str] = MappingProxyType({}),
) -> Iterator[Iterator[tuple[str, int, Iterable[bytes]]]]:  # fmt: skip
    """The chosen files, for `source_code.add_files`. `top`: the folder that their paths begin at,
    as when somebody chooses this folder on a computer. "" is the repository itself. `more`: as in
    `folders`"""
    source, wanted, top = find(address), set(chosen), top.strip("/")
    token = _token_for(source, token, saved)
    tokens = _all_tokens(source, token, more, saved)
    if not wanted:
        raise ServiceError(400, "Choose a file.")
    if top and not all(p.startswith(f"{top}/") for p in wanted):
        raise ServiceError(400, "Some of the files are not in this folder.")
    if len(wanted) > MOST_FILES:
        raise ServiceError(413, f"A version can have {MOST_FILES:,} files. Choose fewer.")
    name = top.rpartition("/")[2] or source.name  # `finish` takes it away again
    with _open(source, token, tmp) as git:
        parts, modules = _parts(git, source, commit, tokens, set().union(*map(_around, wanted)))
        if bad := next((m for m in modules if m.why), None):
            raise ServiceError(400, f"The submodule {bad.path} cannot be read. {bad.why}")
        use = [(x, [(p, n) for p, n in x.files if p in wanted and not why_not(p, 0)])
               for x in parts]  # fmt: skip
        if sum(len(there) for _, there in use) < len(wanted):
            raise ServiceError(400, "Some of the files are not in the repository, or are no source "
                                    "files. Show the folders again.")  # fmt: skip
        with ThreadPoolExecutor(MODULES_AT_ONCE) as pool:
            list(pool.map(lambda x: x[0].git.load(n for _, n in x[1]), use))
        sizes = []
        for x, there in use:
            found = x.git.sizes([n for _, n in there])
            sizes += [(p, size) for (p, _), size in zip(there, found, strict=True)]
        _check_sizes(sizes, top)

        def each() -> Iterator[tuple[str, int, Iterable[bytes]]]:
            for x, there in use:
                # git still runs when somebody stops before the last file
                with closing(x.git.read([n for _, n in there])) as contents:
                    for (path, _), (size, blocks) in zip(there, contents, strict=True):
                        yield f"{name}/{path[len(top) + 1 if top else 0 :]}", size, blocks

        with closing(each()) as some:
            yield some


def _around(path: str) -> list[str]:
    """All folders around a file"""
    parts = path.split("/")
    return ["/".join(parts[:i]) for i in range(1, len(parts))]
