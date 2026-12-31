"""Runs git to read a repository on a server: its folders, and only the files that are asked for.
There is never a checkout, so nothing of a repository is run here, and no name in it becomes a path.

First come the commit and its folders, without what is in the files ("blob:none"). Then git asks for
the files by their numbers, many at once. The tool doc-parse does it in the same way. A server that
cannot leave them out, such as an old Bitbucket Data Center, sends all files of the commit.
"""

import base64
import http.client
import math
import os
import re
import signal
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO, Literal
from urllib.parse import urlsplit

from app.core.tls import tls_bundle, tls_context
from app.services.errors import ServiceError

MOST_LOADED = 500_000_000  # bytes on the disk, for one repository
LONGEST = 540  # seconds for git. Nginx waits for 900, because the files are read after it
FIRST_ANSWER = 60  # seconds. If a firewall swallows the question, git itself waits for minutes
_AT_ONCE = 10_000  # files in one question to the server
_BLOCK = 1 << 20
_PROTOCOL = "https"


class GitError(Exception):
    """What git wrote before it gave up"""


class NoAccess(ServiceError):
    """There is no such repository, or it needs another token. Servers do not say which."""


@dataclass
class Refs:
    commits: dict[str, str] = field(default_factory=dict)  # of refs/heads/main, refs/tags/v1, HEAD
    default: str = ""  # the branch that HEAD is


@dataclass
class Tree:
    files: list[tuple[str, str]] = field(default_factory=list)  # path and number
    # Path and commit of the repositories inside of it (submodules)
    others: list[tuple[str, str]] = field(default_factory=list)


class Git:
    """One bare repository in the empty folder `work`, which has to be deleted afterwards. That of a
    submodule is in a folder inside of the one of `whole`, and shares its time and its space."""

    def __init__(self, address: str, user: str, token: str, work: Path, whole: Git | None = None):
        self.work, self.repository = work, work / "repository"
        self.measured: Path = whole.measured if whole else work
        self.end: float = whole.end if whole else time.monotonic() + LONGEST
        self.environment = _environment(user, token, work)
        self.complete = False  # all files are loaded
        self._run("init", "--quiet", "--bare", str(self.repository), there=False)
        self._run("remote", "add", "origin", address)

    def refs(self, *more: str) -> Refs:
        found = Refs()
        names = ("HEAD", "refs/heads/*", "refs/tags/*", *more)
        with self._output("ls-remote", "--symref", "origin", *names, seconds=FIRST_ANSWER) as out:
            for line in out.read().decode("utf-8", "replace").splitlines():
                commit, _, name = line.partition("\t")
                if commit.startswith("ref: "):
                    found.default = commit.removeprefix("ref: refs/heads/")
                else:
                    # A tag with a text has a second line, with the commit that it means
                    found.commits[name.removesuffix("^{}")] = commit
        return found

    def fetch(self, commit: str, depth: int = 1) -> None:
        """The commit with its folders, without what is in the files"""
        said = self._run("fetch", "--quiet", "--no-tags", f"--depth={depth}", "--filter=blob:none",
                         "origin", commit)  # fmt: skip
        self.complete = "filtering not recognized" in said

    def fetch_history(self, *names: str) -> None:
        """Only the commits of all branches and of these references, without their folders"""
        same = [f"+{x}:{x}" for x in ("refs/heads/*", *names)]
        said = self._run("fetch", "--quiet", "--no-tags", "--filter=tree:0", "origin", *same)
        self.complete = "filtering not recognized" in said

    def ask(self, *words: str) -> str:
        """What git says about what is loaded"""
        with self._output(*words) as out:
            return out.read().decode("utf-8", "replace").strip()

    def changed(self, old: str, new: str) -> list[tuple[str, str, str, str]]:
        """Between the folders of two commits: what (A, D or M), the path, and the numbers of the
        old and the new file"""
        words = ("diff-tree", "-r", "-z", "--raw", "--no-renames", "--no-abbrev", old, new)
        with self._output(*words) as out:
            about, *rest = out.read().split(b"\0")
        found = []
        while about:
            (path, *rest), (was, now, a, b, what) = rest, about.decode().lstrip(":").split()
            if "100" in (was[:3], now[:3]):  # no links and no submodules
                found.append((what[0], path.decode("utf-8", "replace"), a, b))
            about, *rest = rest
        return found

    def difference(self, old: str, new: str, around: int) -> bytes:
        """The lines that are different in two files that are loaded, with their numbers"""
        words = ("diff", "--no-ext-diff", "--no-textconv", "--no-color", "--text")
        with self._output(*words, f"--unified={around}", old, new) as out:
            return out.read()

    def day(self, commit: str) -> str:
        """2026-12-29, when it was committed"""
        with self._output("log", "-1", "--format=%cs", commit) as out:
            return out.read().decode().strip()

    def tree(self, commit: str) -> Tree:
        found = Tree()
        with self._output("ls-tree", "-r", "-z", commit) as out:
            for entry in out.read().split(b"\0"):
                about, _, path = entry.partition(b"\t")
                name = path.decode("utf-8", "replace")
                if about.startswith(b"100"):  # no links
                    found.files.append((name, about.split()[2].decode()))
                elif about.startswith(b"160000"):
                    found.others.append((name, about.split()[2].decode()))
        return found

    def addresses(self, number: str) -> dict[str, str]:
        """Of the submodules, by their paths. `number`: that of the file .gitmodules"""
        self.load([number])
        if self.sizes([number])[0] > 1_000_000:
            return {}
        try:
            with self._output("config", "--blob", number, "-z", "--list") as out:
                lines = out.read().decode("utf-8", "replace").split("\0")
        except GitError:  # it has mistakes
            return {}
        values = dict(line.split("\n", 1) for line in lines if "\n" in line)
        return {
            path: values[f"{key.removesuffix('.path')}.url"]
            for key, path in values.items()
            if re.fullmatch(r"submodule\..*\.path", key, re.DOTALL)
            and f"{key.removesuffix('.path')}.url" in values
        }

    def load(self, numbers: Iterable[str]) -> None:
        """What is in these files, from the server"""
        numbers = [] if self.complete else list(dict.fromkeys(numbers))
        for start in range(0, len(numbers), _AT_ONCE):
            with self._list(numbers[start : start + _AT_ONCE]) as asked:
                self._run(
                    "-c", "fetch.negotiationAlgorithm=noop", "fetch", "--quiet", "--no-tags",
                    "--no-write-fetch-head", "--filter=blob:none", "--stdin", "origin", given=asked,
                )  # fmt: skip

    def sizes(self, numbers: list[str]) -> list[int]:
        """Of files that are loaded, in the same order"""
        with (
            self._list(numbers) as asked,
            self._output("cat-file", "--batch-check=%(objectsize)", given=asked) as out,
        ):
            return [int(line) for line in out.read().split(b"\n") if line]

    def read(self, numbers: list[str]) -> Iterator[tuple[int, Iterator[bytes]]]:
        """The size and the blocks of each file, in the same order. They are only there until the
        next file."""
        with self._list(numbers) as asked:
            process = self._start("cat-file", "--batch", given=asked, out=subprocess.PIPE)
            try:
                for number in numbers:
                    about = process.stdout.readline().split()
                    if len(about) != 3 or about[1] != b"blob":
                        raise GitError(f"The file {number} is missing.")
                    blocks = _blocks(process.stdout, int(about[2]))
                    yield int(about[2]), blocks
                    for _ in blocks:  # what nobody wanted to read
                        pass
                    process.stdout.read(1)
            finally:
                _stop(process)
                process.stdout.close()

    def _list(self, numbers: list[str]) -> IO[bytes]:
        asked = tempfile.TemporaryFile(dir=self.work)
        asked.write("".join(f"{n}\n" for n in numbers).encode())
        asked.seek(0)
        return asked

    def _start(self, *words: str, there: bool = True, given=None, out=None, errors=None):
        place = ["--git-dir", str(self.repository)] if there else []
        return subprocess.Popen(
            ["git", *place, *words], env=self.environment, cwd=self.work, start_new_session=True,
            stdin=given or subprocess.DEVNULL, stdout=out or subprocess.DEVNULL,
            stderr=errors or subprocess.DEVNULL,
        )  # fmt: skip

    def _run(self, *words: str, there: bool = True, given=None, out=None,
             seconds: float = math.inf) -> str:  # fmt: skip
        """Waits for git, and stops it when it takes too long or loads too much. Returns what it
        has said beside its output, such as warnings."""
        end = min(self.end, time.monotonic() + seconds)
        with tempfile.TemporaryFile(dir=self.work) as errors:
            process = self._start(*words, there=there, given=given, out=out, errors=errors)
            try:
                while True:
                    try:
                        code = process.wait(0.5)
                        break
                    except subprocess.TimeoutExpired:
                        self._check_size()
                        if time.monotonic() > end:
                            raise GitError("timed out") from None
            finally:
                _stop(process)
            self._check_size()
            errors.seek(0)
            said = errors.read().decode("utf-8", "replace")
            if code:
                raise GitError(said)
            return said

    def _output(self, *words: str, given=None, seconds: float = math.inf) -> IO[bytes]:
        out = tempfile.TemporaryFile(dir=self.work)
        try:
            self._run(*words, given=given, out=out, seconds=seconds)
        except BaseException:
            out.close()
            raise
        out.seek(0)
        return out

    def _check_size(self) -> None:
        size = 0
        for folder, _, names in os.walk(self.measured):
            for name in names:
                try:
                    size += os.stat(os.path.join(folder, name)).st_size
                except FileNotFoundError:  # git has just renamed it
                    pass
        if size > MOST_LOADED:
            raise ServiceError(413, "This is too large. Choose fewer folders.")


def _blocks(stream: IO[bytes], left: int) -> Iterator[bytes]:
    while left:
        block = stream.read(min(_BLOCK, left))
        if not block:
            raise GitError("A file ended too early.")
        left -= len(block)
        yield block


def _stop(process: subprocess.Popen) -> None:
    """If it still runs, with all that it has started"""
    if process.poll() is None:
        os.killpg(process.pid, signal.SIGKILL)
        process.wait()


def login_header(user: str, token: str) -> str:
    text = base64.b64encode(f"{user}:{token}".encode()).decode()
    return f"Basic {text}" if user else f"Bearer {token}"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """The token would go to the other address too."""

    def redirect_request(self, *_args):
        return None


def may(address: str, user: str, token: str, what: Literal["read", "write"]) -> bool:
    """Whether this token may read or write a repository. It is only asked, as git does before it
    loads or sends something, so nothing is changed there."""
    service = "git-receive-pack" if what == "write" else "git-upload-pack"
    request = urllib.request.Request(
        f"{address}/info/refs?service={service}",
        headers={"Authorization": login_header(user, token), "User-Agent": "git/2.40"},
    )
    opener = urllib.request.build_opener(
        _NoRedirect, urllib.request.HTTPSHandler(context=tls_context())
    )
    host = urlsplit(address).netloc
    try:
        with opener.open(request, timeout=FIRST_ANSWER / 2) as response:
            kind = response.headers.get_content_type()
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 404):
            return False
        raise explain(f"error: {e.code}", host, token) from e
    except TimeoutError as e:
        raise explain("timed out", host, token) from e
    except (OSError, http.client.HTTPException) as e:  # also URLError
        raise explain(str(e), host, token) from e
    if kind != f"application/x-{service}-advertisement":  # a page to sign in, or of a proxy
        raise ServiceError(502, f"{host} gave an answer that cannot be read.")
    return True


def _environment(user: str, token: str, work: Path) -> dict[str, str]:
    """Only these settings count, not those of the computer. The token is in no file and in no
    command, where other programs could read it."""
    settings = {
        "protocol.allow": "never", f"protocol.{_PROTOCOL}.allow": "always",
        "http.followRedirects": "false",  # the token would go to the other address too
        "http.lowSpeedLimit": "1", "http.lowSpeedTime": "60",
        "credential.helper": "", "core.askPass": "", "core.hooksPath": os.devnull,
        "gc.auto": "0", "maintenance.auto": "false",
    }  # fmt: skip
    if token:
        settings["http.extraHeader"] = f"Authorization: {login_header(user, token)}"
    if certificates := tls_bundle(work / "certificates.pem"):
        settings["http.sslCAInfo"] = str(certificates)
    kept = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    kept |= {
        "HOME": str(work), "XDG_CONFIG_HOME": str(work), "LC_ALL": "C", "GIT_TERMINAL_PROMPT": "0",
        "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_COUNT": str(len(settings)),
    }  # fmt: skip
    for i, (key, value) in enumerate(settings.items()):
        kept |= {f"GIT_CONFIG_KEY_{i}": key, f"GIT_CONFIG_VALUE_{i}": value}
    return kept


def explain(text: str, host: str, token: str) -> ServiceError:
    """What the messages of git mean here"""

    def problem(message: str) -> ServiceError:
        return ServiceError(400, message)

    if found := re.search(r"Could not resolve (proxy|host): ([^\s;]+)", text):
        what = "The proxy" if found[1] == "proxy" else "The server"
        return problem(f"{what} “{found[2]}” cannot be found. An administrator has to check "
                       "“Proxy” in README.md.")  # fmt: skip
    if "certificate" in text.lower():
        return problem(f"The certificate of {host} is not trusted. An administrator has to set "
                       "ROOT_CA_FILE, see “Proxy” in README.md.")  # fmt: skip
    if re.search(r"(?:response |code )(407|403) from proxy|CONNECT.*?(407|403)", text):
        return problem(f"The proxy does not allow {host}.")
    if re.search(r"too slow|timed out|timeout", text, re.IGNORECASE):
        return problem(f"{host} did not answer in time. Try again, or choose fewer folders.")
    if re.search(r"error: 429|rate limit", text, re.IGNORECASE):
        return problem(f"{host} refused this: too many requests. Try again later.")
    if re.search(r"error: 30\d|unable to update url base", text):
        return problem("The repository has another address now. Open it in the browser, and copy "
                       "the address from there.")  # fmt: skip
    if "not our ref" in text:
        return problem("The repository does not have this commit any more.")
    if re.search(r"could not read Username|Authentication failed|not found|error: 40[134]", text):
        if token:
            return NoAccess(400, "There is no such repository, or the token may not read it, or "
                                 "has expired.")  # fmt: skip
        return NoAccess(400, "There is no such repository, or it is private and needs a token.")
    lines = [line for line in text.splitlines() if line.strip()]
    last = next((x for x in reversed(lines) if x.startswith("fatal:")), lines[-1] if lines else "")
    return problem(f"{host} cannot be read: {last.removeprefix('fatal:').strip()[:300]}")
