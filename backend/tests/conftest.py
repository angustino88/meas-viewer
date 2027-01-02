import hashlib
import os
import tempfile
import time
import uuid
from datetime import timedelta

# Settings are read when the app is imported, so the environment comes first.
_dir = tempfile.mkdtemp(prefix="meas-viewer-test-")
os.environ["DATA_DIR"] = _dir
# Not DATABASE_URL: it can be the one of another project, and the tests delete all tables.
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{_dir}/test.db"
os.environ["JOB_BACKEND"] = "thread"
os.environ["EXAMPLES"] = "false"  # see test_examples.py
os.environ["CHUNK_BYTES"] = "100000"
# The tests must not depend on how full the disk of this computer is.
os.environ["DISK_WARN_PERCENT"] = os.environ["DISK_BLOCK_PERCENT"] = "100"
# Most tests say what the AI does in each step. See test_better_answers.py for these two
os.environ["AI_FIRST_LOOK"], os.environ["AI_CORRECTIONS"] = "false", "0"
os.environ["AI_BACKGROUND"] = "0"  # the tests ask for each step. See test_agent_runs.py
os.environ["AI_BASE_URL"] = os.environ["AI_MODEL"] = ""  # never asks a real AI
os.environ["JIRA_URL"] = ""  # never asks a real Jira, see fake_jira.py
os.environ["METRICS_TOKEN"] = ""  # see test_tracing.py
os.environ["TOKEN_KEY"] = ""  # see test_access_tokens.py
os.environ["TOOL_AUTHOR"] = ""  # see test_auth.py
os.environ["AAD_TENANT_ID"], os.environ["AAD_CLIENT_ID"] = str(uuid.uuid4()), "tests"

import pytest  # noqa: E402
from fake_ai import endpoint  # noqa: E402, F401
from fake_jira import jira  # noqa: E402, F401
from fastapi.testclient import TestClient  # noqa: E402

from app import main  # noqa: E402
from app.core.db import get_engine, session_scope  # noqa: E402
from app.domain.models import (  # noqa: E402
    Base,
    Team,
    TeamMember,
    TeamRole,
    User,
    UserSession,
    utcnow,
)
from app.main import app  # noqa: E402
from app.processing import embedding, reranking  # noqa: E402
from app.samples import write_all  # noqa: E402
from app.services import auth, workspaces  # noqa: E402

API = "/api/v1"
# It would read and compare what the tests have just written, and ask the AI for it, whenever a run
# takes longer than half a minute. The tests start these jobs themselves.
main._development_loop = lambda stop: None
main._watch_loop = lambda stop: None  # see test_server_state.py


@pytest.fixture(autouse=True)
def _nothing_asked():
    """Some tests replace the model. The reranker is only there when a test wants it: most of them
    are about the rules of the search."""
    embedding._asked.clear()
    # Not the fixture `monkeypatch`: it would then be undone after the fixtures of each test.
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(reranking, "there", lambda: False)
        yield


@pytest.fixture(scope="session")
def samples(tmp_path_factory):
    folder = tmp_path_factory.mktemp("samples")
    write_all(folder, seconds=20)
    return folder


def give_team(s, user, role=TeamRole.MANAGER, team_id=None):
    """A team of its own, or this one"""
    if team_id is None:
        name = f"Team {user.display_name}"[:80]
        team = Team(tenant_id=user.tenant_id, name=name, cost_center="4711", quota_bytes=2**40)
        s.add(team)
        s.flush()
        team_id = team.id
    s.add(TeamMember(team_id=team_id, user_id=user.id, role=role))
    s.flush()
    s.expire(user, ["in_team"])


@pytest.fixture(scope="session")
def client():
    """Signed in as one user. The login itself is tested in test_auth.py."""
    Base.metadata.drop_all(get_engine())
    Base.metadata.create_all(get_engine())
    token = uuid.uuid4().hex
    with session_scope() as s:
        user = User(
            tenant_id="t",
            object_id="o",
            username="test@example.com",
            display_name="Test",
        )
        s.add(user)
        s.flush()
        workspaces.add_first(s, user)
        give_team(s, user)
        digest = hashlib.sha256(token.encode()).hexdigest()
        expires = utcnow() + timedelta(hours=1)
        s.add(UserSession(token_hash=digest, user_id=user.id, expires_at=expires))
    with TestClient(app, cookies={auth.COOKIE: token}) as c:
        yield c


def wait_for(check, timeout=30):
    end = time.time() + timeout
    while time.time() < end:
        if result := check():
            return result
        time.sleep(0.05)
    raise AssertionError("Timed out")


def upload(client, path, name=None, content=None, workspace=None):
    data = path.read_bytes() if content is None else content
    body = {"filename": name or path.name, "size_bytes": len(data), "workspace_id": workspace}
    r = client.post(f"{API}/measurements/uploads", json=body)
    assert r.status_code == 201, r.text
    state = r.json()
    size = state["chunk_bytes"]
    # Out of order on purpose: chunks may arrive in any order.
    for i in reversed(range(state["total_chunks"])):
        r = client.put(
            f"{API}/measurements/uploads/{state['id']}/chunks/{i}",
            content=data[i * size : (i + 1) * size],
        )
        assert r.status_code == 204, r.text
    r = client.post(f"{API}/measurements/uploads/{state['id']}/complete")
    return state["id"], r


def upload_ready(client, path, workspace=None):
    mid, r = upload(client, path, workspace=workspace)
    assert r.status_code == 202, r.text

    def done():
        m = client.get(f"{API}/measurements/{mid}").json()
        assert m["status"] != "FAILED", m["error"]
        return m if m["status"] == "READY" else None

    return wait_for(done)


@pytest.fixture(scope="session")
def mf4(client, samples):
    return upload_ready(client, samples / "sample.mf4")


@pytest.fixture(scope="session")
def blf(client, samples):
    """BLF with a DBC on channel 1 and a J1939 DBC on channel 2."""
    m = upload_ready(client, samples / "sample.blf")
    url = f"{API}/measurements/{m['id']}/databases"
    for x in client.get(url).json():  # attached by itself, after another test had the same file
        client.delete(f"{url}/{x['id']}")
    for name, channel in (("sample.dbc", 1), ("sample_j1939.dbc", 2)):
        r = client.post(f"{API}/databases", files={"file": (name, (samples / name).read_bytes())})
        assert r.status_code == 201, r.text
        r = client.post(
            f"{API}/measurements/{m['id']}/databases",
            json={"database_id": r.json()["id"], "can_channel": channel},
        )
        assert r.status_code == 201, r.text
    return m


def signals_by_name(client, mid):
    groups = client.get(f"{API}/measurements/{mid}/channels").json()
    return {(g["name"], s["name"]): s for g in groups for s in g["signals"]}


def query(client, mid, ids, **body):
    def ready():
        r = client.post(f"{API}/measurements/{mid}/signals/query", json={"signal_ids": ids, **body})
        assert r.status_code in (200, 202), r.text
        result = r.json()
        assert not [s for s in result["signals"] if s["status"] == "failed"], result
        return result if r.status_code == 200 else None

    return wait_for(ready)
