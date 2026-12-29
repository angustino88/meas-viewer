"""Source code from GitHub and Bitbucket: a real repository on this computer takes their place."""

import os
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from conftest import API
from test_auth import entra  # noqa: F401
from test_source_code import SOFTWARE, clean, folder  # noqa: F401
from test_workspaces import create, person, share

from app.core.config import get_settings
from app.services import git, repositories
from app.services.errors import ServiceError
from app.services.git import Refs
from app.storage.local import get_storage

GITHUB = "https://github.com/owner/name"
LIST = f"{API}/code/repository/folders"


@pytest.fixture(scope="session")
def repository(tmp_path_factory):
    """Two projects in the branch feature/x, and a tag: (its folder, {name: commit})"""
    root = tmp_path_factory.mktemp("repository")

    def run(*words):
        names = [f"GIT_{a}_{b}" for a in ("AUTHOR", "COMMITTER") for b in ("NAME", "EMAIL")]
        kept = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        kept |= dict.fromkeys(names, "test") | {"GIT_CONFIG_GLOBAL": os.devnull}
        kept |= {"GIT_COMMITTER_DATE": "2026-03-04T12:00:00Z"}
        done = subprocess.run(["git", *words], cwd=root, env=kept, check=True, capture_output=True)
        return done.stdout.decode().strip()

    def write(path, content):
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_bytes(content)

    run("init", "--quiet", "--initial-branch=main")
    run("config", "uploadpack.allowFilter", "true")
    run("config", "uploadpack.allowAnySHA1InWant", "true")
    write("README.md", b"Two projects")
    run("add", ".")
    run("commit", "--quiet", "-m", "one")
    run("tag", "-a", "brake-1.0", "-m", "a tag with a text")
    commits = {"main": run("rev-parse", "HEAD")}
    run("checkout", "--quiet", "-b", "feature/x")
    for path, content in folder(SOFTWARE):
        write(f"projects/assist/{path.partition('/')[2]}", content)
    write("projects/brake/src/Brake.c", b"int Brake_Main(void) { return 1; }\n")
    write("projects/brake/src/deep/Abs.c", b"int Abs_Main(void) { return 2; }\n")
    write("projects/brake/inc/Brake.h", b"#define BRAKE_LIMIT 3\n")
    write("projects/brake/inc/table.h", b" " * 2_000_001)
    write("projects/brake/inc/secrets.json", b"{}")
    write("projects/brake/doc/picture.png", b"x")
    (root / "projects/brake/src/link.c").symlink_to("/etc/passwd")
    run("-c", "core.autocrlf=false", "add", ".")
    module = f"160000,{commits['main']},libs/other"
    run("update-index", "--add", "--cacheinfo", module)
    run("commit", "--quiet", "-m", "two")
    commits["feature/x"] = run("rev-parse", "HEAD")
    run("checkout", "--quiet", "--force", "main")
    return root, commits


@pytest.fixture
def server(monkeypatch, repository):
    """That repository instead of GitHub. Returns what was asked for: (address, user, token)"""
    seen = []

    class Local(git.Git):
        def __init__(self, address, user, token, work):
            seen.append((address, user, token))
            super().__init__(f"file://{repository[0]}", user, token, work)

    monkeypatch.setattr(git, "_PROTOCOL", "file")
    monkeypatch.setattr(repositories, "Git", Local)
    return seen


def listed(client, address, ref="", token="", status=200):
    r = client.post(LIST, json={"address": address, "ref": ref, "token": token})
    assert r.status_code == status, r.text
    return r.json()


def load(client, x, folders, version="1.0", token="", params=None):
    body = {"project": "Brake", "version": version}
    new = client.post(f"{API}/code", json=body, params=params).json()
    where = f"{API}/code/{new['id']}"
    body = {"address": x["address"], "commit": x["commit"], "folders": folders, "token": token}
    r = client.post(f"{where}/repository", json=body)
    return client.post(f"{where}/finish") if r.status_code == 204 else r


def test_the_folders_of_a_repository(client, server, repository):
    assert client.get(f"{API}/code/repository").json() == {"hosts": ["github.com", "bitbucket.org"]}
    x = listed(client, f"{GITHUB}/tree/feature/x/projects/brake/src", token=" very-secret ")
    assert server == [(f"{GITHUB}.git", "x-access-token", "very-secret")]
    assert (x["ref"], x["commit"]) == ("feature/x", repository[1]["feature/x"])
    assert (x["folder"], x["others"]) == ("projects/brake/src", ["libs/other"])
    assert (x["project"], x["version"]) == ("name", f"2026-03-04 {x['commit'][:8]}")
    count = {f["path"]: f["files"] for f in x["folders"]}
    assert count[""] == 1 and count["projects"] == count["projects/brake"] == 0
    assert count["projects/brake/src"] == 1 and count["projects/brake/inc"] == 2
    assert "projects/brake/doc" not in count, "nothing there can be used"
    file = listed(client, f"{GITHUB}/blob/feature/x/projects/brake/src/Brake.c")
    assert file["folder"] == "projects/brake/src"
    usual = listed(client, "github.com/owner/name.git")
    assert (usual["ref"], usual["folder"]) == ("main", "")
    tag = listed(client, GITHUB, "brake-1.0")
    assert (tag["version"], tag["commit"]) == ("brake-1.0", repository[1]["main"])


def test_only_the_chosen_folders_are_imported(client, server):
    x = listed(client, GITHUB, "feature/x")
    brake = [f["path"] for f in x["folders"] if f["path"].startswith("projects/brake")]
    done = load(client, x, brake, token="very-secret").json()
    assert (done["files"], done["functions"]) == (3, 2)
    assert done["skipped"] == {"could have passwords or keys in them": 1, "larger than 2 MB": 1}
    paths = client.get(f"{API}/code/{done['id']}/paths").json()
    assert paths == ["inc/Brake.h", "src/Brake.c", "src/deep/Abs.c"]
    some = load(client, x, ["projects/brake/src"], "2").json()
    assert client.get(f"{API}/code/{some['id']}/paths").json() == ["Brake.c"], "not the one below"
    two = load(client, x, ["projects/brake/inc", "projects/assist/Aeb"], "3").json()
    paths = client.get(f"{API}/code/{two['id']}/paths").json()
    assert {p.split("/")[0] for p in paths} == {"brake", "assist"}
    whole = load(client, x, [f["path"] for f in x["folders"]], "4").json()
    paths = client.get(f"{API}/code/{whole['id']}/paths").json()
    assert "README.md" in paths and "projects/assist/Aeb/Aeb.c" in paths
    assert not list(get_storage().tmp.iterdir())
    for path in get_storage().root.rglob("*"):
        assert not path.is_file() or b"very-secret" not in path.read_bytes()


def test_it_is_the_same_as_the_folder_of_a_computer(client, server):
    x = listed(client, GITHUB, "feature/x")
    assist = [f["path"] for f in x["folders"] if f["path"].startswith("projects/assist")]
    done = load(client, x, assist).json()
    paths = client.get(f"{API}/code/{done['id']}/paths").json()
    assert paths == sorted(p.partition("/")[2] for p, _ in folder(SOFTWARE))


def test_limits_and_mistakes(client, server, monkeypatch):
    x = listed(client, GITHUB, "feature/x")
    assert load(client, x, []).status_code == 400
    assert load(client, x, ["nothing"]).json()["detail"] == "There are no source files in it."
    assert "commit any more" in load(client, x | {"commit": "c" * 40}, [""]).json()["detail"]
    assert load(client, x | {"commit": "--help"}, [""]).status_code == 422
    assert "no branch" in listed(client, GITHUB, "nothing", status=400)["detail"]
    assert "whole commit" in listed(client, GITHUB, "abcdef12", status=400)["detail"]
    with monkeypatch.context() as patch:
        patch.setattr(repositories, "MOST_FILES", 2)
        assert load(client, x, ["projects/brake/inc", "projects/assist/Aeb"]).status_code == 413
    with monkeypatch.context() as patch:
        patch.setattr(git, "MOST_LOADED", 1000)
        assert "too large" in listed(client, GITHUB, status=413)["detail"]
    with monkeypatch.context() as patch:
        patch.setattr(repositories, "_turns", threading.BoundedSemaphore(1))
        with repositories._turns:
            listed(client, GITHUB, status=429)
        listed(client, GITHUB)
    monkeypatch.setattr(get_settings(), "github_hosts", [])
    assert "does not read" in listed(client, GITHUB, status=400)["detail"]
    assert client.get(f"{API}/code").json() == [], "nothing is half there"


def test_only_who_can_edit(entra, server):  # noqa: F811
    (bob, _), (carla, carla_name) = person("Bob"), person("Carla")
    params = {"workspace": create(bob, "Brakes")}
    share(bob, params["workspace"], carla_name)
    body = {"address": GITHUB, "ref": "feature/x"}
    assert carla.post(LIST, json=body, params=params).status_code == 403
    x = bob.post(LIST, json=body, params=params).json()
    new = bob.post(f"{API}/code", json={"project": "P", "version": "1"}, params=params).json()
    body = {"address": GITHUB, "commit": x["commit"], "folders": [""]}
    asked = len(server)
    assert carla.post(f"{API}/code/{new['id']}/repository", json=body).status_code == 404
    assert len(server) == asked


@pytest.mark.parametrize(
    "text",
    [GITHUB, "github.com/owner/name.git", "git@github.com:owner/name.git",
     "git clone https://www.github.com/owner/name/", f"{GITHUB}/pull/1"],
)  # fmt: skip
def test_addresses(text):
    assert repositories.find(text) == repositories.Repository("github.com", "owner", "name")


@pytest.mark.parametrize("text, rest", [
    ("https://bitbucket.org/team/name", ""), ("https://bitbucket.org/team/name/src", ""),
    ("git clone https://ann@bitbucket.org/team/name.git", ""),
    ("git@bitbucket.org:team/name.git", ""),
    ("https://bitbucket.org/team/name/src/main/Demo/bsw/", "main/Demo/bsw"),
    ("https://bitbucket.org/team/name/src/feature%2Fx/Demo", "feature/x/Demo"),
    (f"https://bitbucket.org/team/name/src/{'c' * 40}/Demo?at=feature%2Fx", "feature/x/Demo"),
    ("https://bitbucket.org/team/name/branch/feature/x", "feature/x"),
    (f"https://bitbucket.org/team/name/commits/{'c' * 40}", "c" * 40),
])  # fmt: skip
def test_addresses_of_bitbucket(text, rest):
    found = repositories.find(text)
    assert found == repositories.Repository("bitbucket.org", "team", "name", rest)
    assert found.user == "x-token-auth"


@pytest.mark.parametrize(
    "text",
    ["https://evil.example/owner/name", "http://169.254.169.254/latest/meta", "github.com/a",
     "https://github.com@evil.example/a/b", "https://github.com/a/..",
     "https://[github.com/a/b", "owner/name", "file:///etc/passwd", ""],
)  # fmt: skip
def test_other_addresses_are_refused(text):
    with pytest.raises(ServiceError):
        repositories.find(text)


def test_branches_tags_and_commits():
    refs = Refs({"HEAD": "1", "refs/heads/main": "1", "refs/heads/a/b": "2", "refs/tags/v1": "3"},
                "main")  # fmt: skip
    full = "c" * 40

    def found(rest="", ref=""):
        return repositories.resolve(refs, repositories.Repository("h", "o", "n", rest), ref)

    assert found() == ("main", "1", "") and found("a/b/x/y") == ("a/b", "2", "x/y")
    assert found("main/x", "v1") == ("v1", "3", "x"), "the folder of the link in another version"
    assert found(f"{full}/x") == (full, full, "x") and found(ref=full) == (full, full, "")
    with pytest.raises(ServiceError, match="no branch"):
        found("gone/x")
    with pytest.raises(ServiceError, match="empty"):
        repositories.resolve(Refs(), repositories.Repository("h", "o", "n"), "")


@pytest.mark.parametrize("chosen, top", [
    ([""], ""), (["a"], "a"), (["a/b", "a/b/c"], "a/b"), (["a/b", "a/bc"], "a"),
    (["a/b", "c"], ""), (["", "a"], ""),
])  # fmt: skip
def test_where_the_paths_begin(chosen, top):
    assert repositories.inside(chosen) == top


def test_the_token_goes_to_one_address_only(tmp_path, monkeypatch):
    seen, status = [], [401]

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append((self.path, self.headers.get("Authorization")))
            self.send_response(status[0])
            self.send_header("Location", f"http://127.0.0.1:{web.server_port}/elsewhere")
            self.send_header("WWW-Authenticate", "Basic")
            self.end_headers()

        def log_message(self, *_words):
            pass

    web = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=web.serve_forever, daemon=True).start()
    monkeypatch.setattr(git, "_PROTOCOL", "http")
    for name in ("http_proxy", "HTTP_PROXY", "all_proxy", "ALL_PROXY"):
        monkeypatch.delenv(name, raising=False)
    commands = []
    real = subprocess.Popen
    monkeypatch.setattr(subprocess, "Popen", lambda c, **k: (commands.append(c), real(c, **k))[1])

    def refused(token):
        work = tmp_path / f"work{len(commands)}"
        work.mkdir()
        with pytest.raises(git.GitError) as error:
            address = f"http://127.0.0.1:{web.server_port}/owner/name.git"
            git.Git(address, "x-access-token", token, work).refs()
        assert not any(b"secret" in p.read_bytes() for p in work.rglob("*") if p.is_file())
        return git.explain(str(error.value), "github.com", token).message

    try:
        assert "needs a token" in refused("") and seen[-1][1] is None
        assert "the token may not read it" in refused("secret")
        assert seen[-1][1].startswith("Basic ") and "secret" not in str(commands)
        status[0] = 302
        assert "another address now" in refused("secret")
        assert not any(path.startswith("/elsewhere") for path, _ in seen)
    finally:
        web.shutdown()
        web.server_close()


@pytest.mark.parametrize("text, meaning", [
    ("fatal: Could not resolve host: github.com", "cannot be found"),
    ("server certificate verification failed", "COMPANY_CA_FILE"),
    ("CONNECT tunnel failed, response 403", "proxy of the company"),
    ("Operation too slow", "in time"), ("The requested URL returned error: 429", "too many"),
    ("one\nfatal: something else", "something else"),
])  # fmt: skip
def test_what_git_says(text, meaning):
    assert meaning in git.explain(text, "github.com", "").message
