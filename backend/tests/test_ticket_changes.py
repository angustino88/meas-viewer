"""The changes of the source code that tickets have a link to: real repositories on this computer
take the place of GitHub and Bitbucket."""

import os
import subprocess

import pytest
from fake_ai import endpoint  # noqa: F401
from test_knowledge import URL, add, empty  # noqa: F401
from test_ticket_cases import CASE, cases, decide, find
from test_ticket_export import row, table

from app.core.config import get_settings
from app.services import git, repositories, ticket_changes
from app.services.errors import ServiceError
from app.storage.local import get_storage

GITHUB = "https://github.com/owner/radar"
CLOUD = "https://bitbucket.org/owner/radar"
CENTER = "https://bitbucket.example.com/projects/ADAS/repos/radar"
CODE = """void Radome_Run(void) {
  if (Temp_Valid && Temp_Outside < RADOME_LIMIT) {
    Radome_SetHeater(TRUE, HEATER_FULL_POWER);
  }
}
"""


class Repository:
    def __init__(self, root):
        self.root, self.now = root, 1_770_000_000
        self.run("init", "--quiet", "--initial-branch=main")
        self.run("config", "uploadpack.allowFilter", "true")
        self.run("config", "uploadpack.allowAnySHA1InWant", "true")

    def run(self, *words):
        kept = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        kept |= {"GIT_CONFIG_GLOBAL": os.devnull}
        self.now += 60
        for who in ("AUTHOR", "COMMITTER"):
            kept |= {f"GIT_{who}_NAME": "Ann Lee", f"GIT_{who}_EMAIL": "ann.lee@example.com"}
            kept |= {f"GIT_{who}_DATE": f"{self.now} +0000"}
        words = ("git", *words)
        done = subprocess.run(words, cwd=self.root, env=kept, check=True, capture_output=True)
        return done.stdout.decode().strip()

    def commit(self, message, **files):
        for path, text in files.items():
            path = self.root / path.replace("__", "/").replace("_c", ".c")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        self.run("add", "-A")
        self.run("commit", "--quiet", "--allow-empty", "-m", message)
        return self.run("rev-parse", "HEAD")

    def branch(self, name, at="main"):
        self.run("checkout", "--quiet", "-b", name, at)

    def go(self, name):
        self.run("checkout", "--quiet", name)


@pytest.fixture
def there(tmp_path, monkeypatch):
    """main and release/3.4 are different, and the change begins at the release"""
    r = Repository(tmp_path)
    r.commit("one", src__Radome_c=CODE, src__Other_c="int a;\n")
    r.branch("release/3.4")
    r.commit("only in the release", src__Release_c="int b;\n")
    r.branch("fix/radome")
    fixed = CODE.replace("Temp_Valid && Temp_Outside", "!Temp_Valid || Temp_Outside")
    r.commit("VEH-1 Heat when the temperature is not known\n\nThe heater of the radome was off. "
             "Found by Ann Lee.\n\nSigned-off-by: Ann Lee <ann.lee@example.com>",
             src__Radome_c=fixed, **{"cert/secrets.json": "{key: 1}"})  # fmt: skip
    r.commit("Test it", test__Radome_c="int test;\n")
    r.run("update-ref", "refs/pull/12/head", "HEAD")
    r.run("update-ref", "refs/pull-requests/12/from", "HEAD")
    r.go("main")
    r.commit("later", src__Main_c="int c;\n")

    class Local(git.Git):
        def __init__(self, address, user, token, work, whole=None):
            super().__init__(f"file://{tmp_path}", user, token, work, whole)

    monkeypatch.setattr(git, "_PROTOCOL", "file")
    monkeypatch.setattr(repositories, "Git", Local)
    hosts = ["github.com", "bitbucket.org", "bitbucket.example.com"]
    monkeypatch.setattr(get_settings(), "github_hosts", hosts)
    return r


def read(link):
    return ticket_changes.read(link, get_storage().tmp, {})


FILES = ["A cert/secrets.json", "M src/Radome.c", "A test/Radome.c"]


@pytest.mark.parametrize("how", ["open", "merge", "squash", "merged into main later"])
@pytest.mark.parametrize("link", [f"{GITHUB}/pull/12", f"{CENTER}/pull-requests/12"])
def test_a_pull_request(there, how, link):
    there.go("release/3.4")
    there.commit("another one meanwhile", src__Other_c="int other;\n")
    if how.startswith("merge"):
        there.run("merge", "--quiet", "--no-ff", "-m", "Merge pull request #12", "fix/radome")
    elif how == "squash":
        there.run("merge", "--quiet", "--squash", "fix/radome")
        there.commit("Heat (#12)")
    there.commit("and later", src__Other_c="int later;\n")
    if how.endswith("later"):
        there.go("main")
        there.run("merge", "--quiet", "--no-ff", "-m", "Release", "release/3.4")
    there.branch("feature/on-top", "fix/radome")  # is not where it was merged into
    there.commit("on top", src__Top_c="int top;\n")
    x = read(link)
    assert x.files == FILES, "not the whole release"
    assert x.name == "radar #12"
    assert "Heat when the temperature is not known" in x.messages
    assert "Ann" not in x.messages and "Signed" not in x.messages
    assert "-  if (Temp_Valid && Temp_Outside" in x.lines
    assert "+  if (!Temp_Valid || Temp_Outside" in x.lines
    assert "secrets" not in x.lines, "files with secrets are only named"
    assert x.lines.index("src/Radome.c") < x.lines.index("test/Radome.c")
    assert not list(get_storage().tmp.iterdir())


def test_bitbucket_cloud_only_has_the_message(there):
    with pytest.raises(ServiceError, match="#12 is not in the history"):
        read(f"{CLOUD}/pull-requests/12")
    there.go("release/3.4")
    there.commit("Revert “Merged in x (pull request #12)”")
    there.commit("Merged in y (pull request #123)")
    message = "Merged in fix/radome (pull request #12)"
    there.run("merge", "--quiet", "--no-ff", "-m", message, "fix/radome")
    assert read(f"{CLOUD}/pull-requests/12").files == FILES


def test_a_commit(there):
    commit = there.run("rev-parse", "fix/radome~1")
    for link in (f"{GITHUB}/commit/{commit}", f"{CENTER}/commits/{commit[:11]}"):
        x = read(link)
        assert x.files == FILES[:2] and x.name == f"radar {commit[:8]}"
    with pytest.raises(ServiceError, match="first commit"):
        read(f"{GITHUB}/commit/{there.run('rev-list', '--max-parents=0', 'main')}")
    with pytest.raises(ServiceError, match="no commit 0a1b2c3"):
        read(f"{GITHUB}/commit/0a1b2c3")


def test_other_servers_are_never_asked(there):
    for link in ("https://gitlab.example.com/a/b/-/merge_requests/3",
                 "https://evil.example.com/owner/name/pull/3"):  # fmt: skip
        with pytest.raises(ServiceError) as e:
            read(link)
        assert e.value.status == 400


def test_a_large_change_is_told_in_short(there):
    there.go("main")
    many = {f"src__F{i}_c": f"int f{i};\n" * 300 for i in range(60)}
    commit = there.commit("many", **many, src__Radome_c=CODE.replace("TRUE", "FALSE"))
    x = read(f"{GITHUB}/commit/{commit}")
    assert len(x.files) == 61 and len(x.lines) < ticket_changes.MOST_TEXT * 1.2
    assert x.lines.count("(shortened)") == ticket_changes.MOST_FILES
    assert there.run("rev-parse", "HEAD") == commit


# ---------------------------------------------------------------- in the cases

TICKET = row("VEH-1", "Radar blind after a cold start",
             "FrntRdr_Blind is 1 for 40 s after a start in the frost. "
             f"Solved with {GITHUB}/pull/12")  # fmt: skip
FOUND = {
    **CASE, "tickets": ["T1"], "cause_says": "The heater of the radome was off", "fix_says": "",
    "proof": "", "changed": "Radome_Run now heats when Temp_Valid is false. "
    "Radome_SetHeater(TRUE, HEATER_FULL_POWER) stays.",
}  # fmt: skip


@pytest.fixture
def allowed(monkeypatch):
    monkeypatch.setattr(get_settings(), "ai_source_code", "all")


def test_a_change_gives_the_cause(client, there, allowed, endpoint):  # noqa: F811
    x = add(client, "Jira.csv", table(TICKET), domain="ADAS")
    assert cases(client, x)["code"] is True
    endpoint.says(FOUND)
    y = find(client, x)
    assert y["state"] == "nothing" and "C1" not in endpoint.question(), "the ticket does not say it"

    where = f"/api/v1/knowledge/{x['id']}/cases/{y['id']}/changes"
    endpoint.says(FOUND)
    r = client.post(where)
    assert r.status_code == 200, r.text
    y, told = r.json(), endpoint.question()
    assert "C1: radar #12" in told and "!Temp_Valid" in told and "Ann Lee" not in told
    assert y["state"] == "proposed" and y["unknown"] == []
    assert y["says"] == [{"what": "cause", "key": "radar #12", "text": FOUND["cause_says"]}]
    url = f"{GITHUB}/pull/12"
    assert y["changes"] == [{"url": url, "name": "radar #12", "files": 3, "why_not": ""}]
    assert y["case"]["fix"] == (
        "In the source code: Radome_Run now heats when Temp_Valid is false. (code) stays."
    ), "no line of the code"

    # When the AI finds nothing the next time, the case stays.
    endpoint.says({"why_not": "No."})
    assert client.post(where).json()["case"] == y["case"]
    case_id = decide(client, x, y, True)["case_id"]
    assert client.post(where).status_code == 404
    assert "In the source code" in client.get(f"{URL}/{case_id}").json()["details"]["fix"]


def test_a_change_that_cannot_be_read(client, there, allowed, endpoint):  # noqa: F811
    ticket = row("VEH-1", "Radar blind", "The heater of the radome was off, FrntRdr_Blind."
                 f" {GITHUB}/pull/77 and https://gitlab.example.com/a/b/-/merge_requests/3"
                 )  # fmt: skip
    x = add(client, "Jira.csv", table(ticket), domain="ADAS")
    endpoint.says(FOUND)
    r = client.post(f"/api/v1/knowledge/{x['id']}/cases?code=true")
    assert r.status_code == 200, "a case without it is better than none"
    y = r.json()
    assert y["state"] == "proposed" and y["case"]["fix"] == ""
    assert [bool(z["why_not"]) for z in y["changes"]] == [True, True]
    asked = len(endpoint.asked)
    r = client.post(f"/api/v1/knowledge/{x['id']}/cases/{y['id']}/changes")
    assert r.status_code == 502 and "#77" in r.json()["detail"] and len(endpoint.asked) == asked
    assert cases(client, x)["groups"][0]["state"] == "proposed"
    endpoint.says(FOUND)


def test_only_when_an_administrator_allows_it(client, there, endpoint):  # noqa: F811
    x = add(client, "Jira.csv", table(TICKET), domain="ADAS")
    assert cases(client, x)["code"] is False
    asked = len(endpoint.asked)
    assert client.post(f"/api/v1/knowledge/{x['id']}/cases?code=true").status_code == 403
    assert cases(client, x)["waiting"] == 1 and len(endpoint.asked) == asked
