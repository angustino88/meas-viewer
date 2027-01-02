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
from app.services import git, repositories, source_code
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
        def __init__(self, address, user, token, work, whole=None):
            seen.append((address, user, token))
            super().__init__(f"file://{repository[0]}", user, token, work, whole)

    monkeypatch.setattr(git, "_PROTOCOL", "file")
    monkeypatch.setattr(repositories, "Git", Local)
    return seen


def listed(client, address, ref="", token="", status=200, tokens=()):
    body = {"address": address, "ref": ref, "token": token, "tokens": list(tokens)}
    r = client.post(LIST, json=body)
    assert r.status_code == status, r.text
    return r.json()


def inside(x, *folders):
    """The paths of all files in these folders"""
    paths = [f"{f['path']}/{name}".lstrip("/") for f in x["folders"] for name in f["files"]]
    return [p for p in paths if any(f"/{p}".startswith(f"/{y}/") or not y for y in folders)]


def load(client, x, files, top="", version="1.0", token="", params=None, tokens=()):
    body = {"project": "Brake", "version": version}
    new = client.post(f"{API}/code", json=body, params=params).json()
    where = f"{API}/code/{new['id']}"
    body = {
        "address": x["address"],
        "commit": x["commit"],
        "files": files,
        "top": top,
        "token": token,
        "tokens": list(tokens),
    }
    r = client.post(f"{where}/repository", json=body)
    return client.post(f"{where}/finish") if r.status_code == 204 else r


def test_the_folders_of_a_repository(client, server, repository):
    assert client.get(f"{API}/code/repository").json() == {"hosts": ["github.com", "bitbucket.org"]}
    x = listed(client, f"{GITHUB}/tree/feature/x/projects/brake/src", token=" very-secret ")
    assert server == [(f"{GITHUB}.git", "x-access-token", "very-secret")]
    assert (x["ref"], x["commit"]) == ("feature/x", repository[1]["feature/x"])
    assert x["folder"] == "projects/brake/src"
    assert [(m["path"], m["address"]) for m in x["modules"]] == [("libs/other", "")]
    assert ".gitmodules" in x["modules"][0]["why"]
    assert (x["project"], x["version"]) == ("name", f"2026-03-04 {x['commit'][:8]}")
    there = {f["path"]: f["files"] for f in x["folders"]}
    assert there[""] == ["README.md"] and "projects/brake" not in there
    assert there["projects/brake/src"] == ["Brake.c"]
    assert there["projects/brake/inc"] == ["Brake.h", "table.h"]
    assert "projects/brake/doc" not in there, "nothing there can be used"
    assert x["skipped"] == {"no source files": 1, "could have passwords or keys in them": 1}
    around = listed(client, f"{GITHUB}/tree/feature/x/projects/brake")
    assert around["folder"] == "projects/brake", "also when its files are deeper inside"
    file = listed(client, f"{GITHUB}/blob/feature/x/projects/brake/src/Brake.c")
    assert file["folder"] == "projects/brake/src"
    usual = listed(client, "github.com/owner/name.git")
    assert (usual["ref"], usual["folder"]) == ("main", "")
    tag = listed(client, GITHUB, "brake-1.0")
    assert (tag["version"], tag["commit"]) == ("brake-1.0", repository[1]["main"])


def test_only_the_chosen_files_are_imported(client, server):
    x = listed(client, GITHUB, "feature/x")
    brake = "projects/brake"

    def paths(done):
        return client.get(f"{API}/code/{done['id']}/paths").json()

    done = load(client, x, inside(x, brake), brake, token="very-secret").json()
    assert (done["files"], done["functions"]) == (3, 2)
    assert done["skipped"] == {"larger than 2 MB": 1}
    assert paths(done) == ["inc/Brake.h", "src/Brake.c", "src/deep/Abs.c"]
    one = load(client, x, [f"{brake}/src/Brake.c"], brake, "2").json()
    assert paths(one) == ["src/Brake.c"], "the paths do not depend on what was left out"
    two = load(client, x, inside(x, f"{brake}/inc", "projects/assist/Aeb"), "projects", "3").json()
    assert {p.split("/")[0] for p in paths(two)} == {"brake", "assist"}
    whole = load(client, x, inside(x, ""), "", "4").json()
    assert {"README.md", "projects/assist/Aeb/Aeb.c"} < set(paths(whole))
    assert not list(get_storage().tmp.iterdir())
    for path in get_storage().root.rglob("*"):
        assert not path.is_file() or b"very-secret" not in path.read_bytes()


def test_it_is_the_same_as_the_folder_of_a_computer(client, server):
    x = listed(client, GITHUB, "feature/x")
    done = load(client, x, inside(x, "projects/assist"), "projects/assist").json()
    paths = client.get(f"{API}/code/{done['id']}/paths").json()
    assert paths == sorted(p.partition("/")[2] for p, _ in folder(SOFTWARE))


def test_limits_and_mistakes(client, server, monkeypatch):
    x = listed(client, GITHUB, "feature/x")
    assert load(client, x, []).status_code == 400
    one, secret = ["README.md"], ["projects/brake/inc/secrets.json"]
    for wrong in (["nothing.c"], secret, [*one, "../x.c"]):
        assert "Show the folders again" in load(client, x, wrong).json()["detail"]
    assert "not in this folder" in load(client, x, one, "projects").json()["detail"]
    assert (
        "no longer contains this commit"
        in load(client, x | {"commit": "c" * 40}, one).json()["detail"]
    )
    assert load(client, x | {"commit": "--help"}, one).status_code == 422
    assert "no branch" in listed(client, GITHUB, "nothing", status=400)["detail"]
    assert "whole commit" in listed(client, GITHUB, "abcdef12", status=400)["detail"]
    with monkeypatch.context() as patch:
        patch.setattr(repositories, "MOST_FILES", 2)
        assert load(client, x, inside(x, "projects")).status_code == 413
    with monkeypatch.context() as patch:
        patch.setattr(repositories, "MOST_LISTED", 2)
        assert "too many" in listed(client, GITHUB, "feature/x", status=413)["detail"]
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
    body = {"address": GITHUB, "commit": x["commit"], "files": ["README.md"]}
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


OWN = "bitbucket.example.com"  # Bitbucket Data Center, on an own server


@pytest.fixture
def own(monkeypatch):
    hosts = ["github.com", "bitbucket.org", OWN, "git.example.com:8443"]
    monkeypatch.setattr(get_settings(), "github_hosts", hosts)


@pytest.mark.parametrize("text, path, rest", [
    (f"https://{OWN}/scm/ecu_x/brake_1.git", "scm/ecu_x/brake_1", ""),
    (f"git clone https://ann@{OWN}/scm/~ann/brake.git", "scm/~ann/brake", ""),
    (f"https://{OWN}/bitbucket/scm/ecu/brake", "bitbucket/scm/ecu/brake", ""),
    (f"https://{OWN}/projects/ECU/repos/brake", "scm/ECU/brake", ""),
    (f"https://{OWN}/projects/ECU/repos/brake/browse", "scm/ECU/brake", ""),
    (f"https://{OWN}/users/ann/repos/brake/browse/src/x", "scm/~ann/brake", "HEAD/src/x"),
    (f"https://{OWN}/x/projects/ECU/repos/brake/browse/src?at=refs%2Fheads%2Ffeature%2Fy",
     "x/scm/ECU/brake", "feature/y/src"),
    (f"https://{OWN}/projects/ECU/repos/brake/browse?at=v1", "scm/ECU/brake", "v1"),
    (f"https://{OWN}/projects/ECU/repos/brake/commits/{'c' * 40}", "scm/ECU/brake", "c" * 40),
    (f"https://{OWN}/projects/ECU/repos/brake/pull-requests", "scm/ECU/brake", ""),
    (f"ssh://git@{OWN}:7999/ecu/brake.git", "scm/ecu/brake", ""),
])  # fmt: skip
def test_addresses_of_bitbucket_data_center(own, text, path, rest):
    found = repositories.find(text)
    assert (found.address, found.rest) == (f"https://{OWN}/{path}", rest)
    assert found.user == "" and repositories.find(found.address).address == found.address


def test_the_port_of_a_server_counts(own):
    found = repositories.find("https://git.example.com:8443/scm/ecu/brake.git")
    assert found.address == "https://git.example.com:8443/scm/ecu/brake"
    assert repositories.find("ssh://git@git.example.com:7999/ecu/brake.git") == found
    for text in ("https://git.example.com/scm/a/b.git", "https://github.com:8443/a/b",
                 f"https://{OWN}/../scm/a/b.git", f"https://{OWN}/scm/~../b.git"):  # fmt: skip
        with pytest.raises(ServiceError):
            repositories.find(text)
    # A name of GitHub Enterprise stays one, also with these words in it.
    assert repositories.find(f"https://{OWN}/owner/name/tree/main/scm/a/b").owner == "owner"
    assert repositories.find(f"https://{OWN}/owner/scm/tree/main").name == "scm"
    assert repositories.find("https://github.com/scm/a/tree/x").path == "scm/a"


@pytest.mark.parametrize("address, there", [
    ("../common.git", "x/scm/ecu/common"), ("../../bsw/common.git", "x/scm/bsw/common"),
    (f"ssh://git@{OWN}:7999/bsw/common.git", "x/scm/bsw/common"),
    (f"ssh://git@{OWN}/bsw/common.git", "x/scm/bsw/common"),
    (f"https://{OWN}/x/scm/bsw/common.git", "x/scm/bsw/common"),
])  # fmt: skip
def test_submodules_in_bitbucket_data_center(own, address, there):
    class Fake:
        def addresses(self, _number):
            return {"libs/common": address}

    tree = git.Tree([(".gitmodules", "1")], [("libs/common", "c" * 40)])
    main = repositories.find(f"https://{OWN}/x/scm/ecu/brake.git")
    [module] = repositories._modules(repositories._Part("", main, Fake(), tree))
    assert (module.why, module.address) == ("", f"https://{OWN}/{there}")


def test_a_folder_of_the_usual_branch(client, server, own):
    link = f"https://{OWN}/projects/ECU/repos/brake/browse/projects/brake"
    x = listed(client, f"{link}?at=refs%2Fheads%2Ffeature%2Fx", token="secret")
    assert (x["ref"], x["folder"], x["project"]) == ("feature/x", "projects/brake", "brake")
    assert server == [(f"https://{OWN}/scm/ECU/brake.git", "", "secret")]
    done = load(client, x, inside(x, "projects/brake"), "projects/brake", token="secret").json()
    assert done["files"] == 3 and server[-1] == server[0]
    x = listed(client, link)  # without a branch: this folder is not in main
    assert (x["ref"], x["folder"]) == ("main", "")


def test_a_server_that_cannot_leave_out_files(client, server, repository, monkeypatch):
    """Old ones of Bitbucket, or when an administrator does not want it"""
    config = repository[0] / ".git" / "config"
    before = config.read_text()
    words = []
    real = subprocess.Popen
    monkeypatch.setattr(subprocess, "Popen", lambda c, **k: (words.append(c), real(c, **k))[1])
    try:
        config.write_text(before.replace("allowFilter = true", "allowFilter = false"))
        x = listed(client, GITHUB, "feature/x")
        words.clear()
        done = load(client, x, inside(x, "projects/brake"), "projects/brake").json()
    finally:
        config.write_text(before)
    assert done["files"] == 3
    assert sum("fetch" in c for c in words) == 1, "all is there already"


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


@pytest.fixture
def modules(monkeypatch, tmp_path):
    """owner/name has submodules in several places. Returns what was asked for: {address: tokens}"""
    kept = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    names = [f"GIT_{a}_{b}" for a in ("AUTHOR", "COMMITTER") for b in ("NAME", "EMAIL")]
    kept |= dict.fromkeys(names, "test") | {"GIT_CONFIG_GLOBAL": os.devnull}

    def make(name, files, inside=()):
        root = tmp_path / name

        def run(*words):
            done = subprocess.run(["git", *words], cwd=root, env=kept, check=True,
                                  capture_output=True)  # fmt: skip
            return done.stdout.decode().strip()

        root.mkdir(parents=True)
        run("init", "--quiet", "--initial-branch=main")
        run("config", "uploadpack.allowFilter", "true")
        run("config", "uploadpack.allowAnySHA1InWant", "true")
        for path, text in files.items():
            (root / path).write_text(text)
        about = (f'[submodule "the.{p}"]\n\tpath = {p}\n\turl = {url}\n' for p, url, _ in inside)
        (root / ".gitmodules").write_text("".join(about))
        run("add", ".")
        for path, _, commit in inside:
            run("update-index", "--add", "--cacheinfo", f"160000,{commit},{path}")
        run("commit", "--quiet", "-m", "one")
        commit = run("rev-parse", "HEAD")
        (root / "later.c").write_text("int later;")  # not in the commit that is used
        run("add", "later.c")
        run("commit", "--quiet", "-m", "two")
        return commit

    hub, bucket = "github.com/owner", "bitbucket.org/team"
    deep = make(f"{bucket}/deep.git", {"deep.c": "int Deep(void) { return 1; }"})
    common = make(f"{hub}/common.git", {"common.h": "#define COMMON 1"},
                  [("ext/deep", "git@bitbucket.org:team/deep.git", deep)])  # fmt: skip
    make(f"{hub}/name.git", {"main.c": "int Main(void) { return 0; }"}, [
        ("libs/common", "../common.git", common),
        ("libs/gone", "https://github.com/owner/gone", common),
        ("libs/inside", "http://127.0.0.1/a/b.git", common),
        ("libs/old", "../common.git", "c" * 40),
    ])  # fmt: skip
    hidden = make("github.com/partner/hidden.git", {"hidden.c": "int Hidden(void) { return 3; }"})
    secret = make("github.com/partner/secret.git", {"secret.c": "int Secret(void) { return 2; }"},
                  [("more", "../hidden.git", hidden)])  # fmt: skip
    make(f"{hub}/umbrella.git", {}, [("ecu", "git@github.com:partner/secret.git", secret)])
    seen: dict[str, list[str]] = {}

    class Local(git.Git):
        def __init__(self, address, user, token, work, whole=None):
            seen.setdefault(address.removeprefix("https://"), []).append(token)
            if "partner" in address and token != "partner-token":  # noqa: S105
                raise git.GitError("Authentication failed")
            if token and "common" in address:  # as with a token for one repository only
                raise git.GitError("Authentication failed")
            place = tmp_path / address.removeprefix("https://")
            super().__init__(f"file://{place}", user, token, work, whole)

    monkeypatch.setattr(git, "_PROTOCOL", "file")
    monkeypatch.setattr(repositories, "Git", Local)
    return seen


def test_submodules_are_in_the_tree(client, modules):
    x = listed(client, GITHUB, token="secret")
    assert set(inside(x, "")) == {
        "main.c", "later.c", "libs/common/common.h", "libs/common/ext/deep/deep.c",
    }, "each one in the commit that the repository uses"  # fmt: skip
    found = {m["path"]: m for m in x["modules"]}
    assert found["libs/common"]["address"] == "https://github.com/owner/common"
    assert found["libs/old"]["commit"] == "c" * 40, "also when it cannot be read"
    assert len(found["libs/common"]["commit"]) == 40
    needs = {path for path, m in found.items() if m["needs_token"]}
    assert needs <= {"libs/gone"}, "another token does not help the others"
    assert found["libs/common/ext/deep"]["why"] == found["libs/common"]["why"] == ""
    assert "token" in found["libs/gone"]["why"] or "cannot be read" in found["libs/gone"]["why"]
    assert "Only repositories on" in found["libs/inside"]["why"]
    assert "no longer contains this commit" in found["libs/old"]["why"]
    asked = sorted(modules["github.com/owner/common.git"])  # for two submodules
    assert asked == ["", "", "secret", "secret"], "with the token, and then without"
    assert modules["bitbucket.org/team/deep.git"] == [""], "the token is not for this server"


def test_files_of_submodules_are_imported(client, modules, monkeypatch):
    x = listed(client, GITHUB)
    modules.clear()
    done = load(client, x, ["main.c", "later.c"]).json()
    assert done["files"] == 2 and list(modules) == ["github.com/owner/name.git"], "only if needed"
    done = load(client, x, inside(x, "libs"), "libs/common", "2").json()
    assert client.get(f"{API}/code/{done['id']}/paths").json() == ["common.h", "ext/deep/deep.c"]
    assert not any("gone" in address for address in modules)
    assert load(client, x, inside(x, ""), "", "3").json()["files"] == 4
    r = load(client, x, ["libs/gone/a.c"], "", "4")
    assert r.status_code == 400 and "The submodule libs/gone cannot be read" in r.json()["detail"]
    monkeypatch.setattr(repositories, "MOST_MODULES", 1)
    why = {m["path"]: m["why"] for m in listed(client, GITHUB)["modules"]}
    assert why["libs/common"] == "" and "Only 1 submodules" in why["libs/common/ext/deep"]


def test_a_submodule_with_a_token_of_its_own(client, modules):
    address = "https://github.com/owner/umbrella"  # it has nothing but a private submodule
    x = listed(client, address, token="main")
    assert inside(x, "") == ["later.c"]
    [ecu] = x["modules"]
    assert (ecu["path"], ecu["needs_token"]) == ("ecu", True)
    assert ecu["address"] == "https://github.com/partner/secret"
    assert modules["github.com/partner/secret.git"] == ["main", ""]
    modules.clear()
    tokens = [{"address": ecu["address"], "token": " partner-token "}]
    x = listed(client, address, x["commit"], token="main", tokens=tokens)
    assert set(inside(x, "ecu")) == {"ecu/secret.c", "ecu/more/hidden.c"}
    assert [(m["path"], m["why"], m["needs_token"]) for m in x["modules"]] == [
        ("ecu", "", False), ("ecu/more", "", False),
    ]  # fmt: skip
    assert modules["github.com/partner/hidden.git"] == ["partner-token"], "of the same owner first"
    assert modules["github.com/owner/umbrella.git"] == ["main"]
    r = load(client, x, inside(x, "ecu"), "ecu", token="main")
    assert "The submodule ecu cannot be read" in r.json()["detail"]
    done = load(client, x, inside(x, "ecu"), "ecu", "2", token="main", tokens=tokens).json()
    assert client.get(f"{API}/code/{done['id']}/paths").json() == ["more/hidden.c", "secret.c"]
    wrong = [{"address": "https://evil.example/a/b", "token": "x"}]
    assert "Only repositories on" in listed(client, address, tokens=wrong, status=400)["detail"]


def test_a_repository_with_nothing_but_private_submodules(client, modules, monkeypatch):
    monkeypatch.setattr(repositories, "why_not", lambda *_: "no source files")
    x = listed(client, "https://github.com/owner/umbrella")
    assert x["folders"] == [] and x["modules"][0]["needs_token"], "a token can still be entered"


def test_a_token_only_goes_to_its_server():
    def at(address):
        return repositories.find(address)

    tokens = [(at("github.com/a/x"), "main"), (at("github.com/b/y"), "b"), (at(GITHUB), "own"),
              (at("bitbucket.org/b/y"), "bucket"), (at("github.com/c/z"), "")]  # fmt: skip
    assert repositories._tokens_for(at("github.com/B/other"), tokens) == ["b", "main", "own"]
    assert repositories._tokens_for(at(GITHUB), tokens) == ["own", "main", "b"]
    assert repositories._tokens_for(at("bitbucket.org/c/z"), tokens) == ["bucket"]


def test_too_much_text_says_what_is_large(client, server, monkeypatch):
    x = listed(client, GITHUB, "feature/x")
    chosen = inside(x, "")
    monkeypatch.setattr(source_code, "MOST_TEXT", 1000)
    r = load(client, x, chosen)
    assert r.status_code == 413
    assert "a version can have 0.001 MB" in r.json()["detail"]
    assert "projects (" in r.json()["detail"] and "*.c (" in r.json()["detail"]
    r = load(client, x, inside(x, "projects/assist"), "projects/assist")
    assert "projects/assist/" in r.json()["detail"], "as in the tree"
    assert "table.h" not in r.json()["detail"]
    # What is left out because of its size does not count
    assert load(client, x, inside(x, "projects/brake"), "projects/brake").status_code == 200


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

    def refused(token, user="x-access-token"):
        work = tmp_path / f"work{len(commands)}"
        work.mkdir()
        with pytest.raises(git.GitError) as error:
            address = f"http://127.0.0.1:{web.server_port}/owner/name.git"
            git.Git(address, user, token, work).refs()
        assert not any(b"secret" in p.read_bytes() for p in work.rglob("*") if p.is_file())
        return git.explain(str(error.value), "github.com", token).message

    try:
        assert "needs a token" in refused("") and seen[-1][1] is None
        assert "the token may not read it" in refused("secret")
        assert seen[-1][1].startswith("Basic ") and "secret" not in str(commands)
        assert "the token may not read it" in refused("secret", "")
        assert seen[-1][1] == "Bearer secret" and "secret" not in str(commands)
        status[0] = 302
        assert "another address now" in refused("secret")
        assert not any(path.startswith("/elsewhere") for path, _ in seen)
    finally:
        web.shutdown()
        web.server_close()


@pytest.mark.parametrize("text, meaning", [
    ("fatal: Could not resolve host: github.com", "cannot be found"),
    ("server certificate verification failed", "ROOT_CA_FILE"),
    ("CONNECT tunnel failed, response 403", "The proxy does not allow"),
    ("Operation too slow", "in time"), ("The requested URL returned error: 429", "too many"),
    ("one\nfatal: something else", "something else"),
])  # fmt: skip
def test_what_git_says(text, meaning):
    assert meaning in git.explain(text, "github.com", "").message
