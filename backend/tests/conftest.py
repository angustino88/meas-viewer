import os
import tempfile
import time

# Settings are read when the app is imported, so the environment comes first.
_dir = tempfile.mkdtemp(prefix="meas-viewer-test-")
os.environ["MV_DATA_DIR"] = _dir
os.environ.setdefault("MV_DATABASE_URL", f"sqlite:///{_dir}/test.db")
os.environ["MV_JOB_BACKEND"] = "thread"
os.environ["MV_CHUNK_BYTES"] = "100000"
os.environ["MV_DISK_BLOCK_PERCENT"] = "100"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core.db import get_engine  # noqa: E402
from app.domain.models import Base  # noqa: E402
from app.main import app  # noqa: E402
from app.samples import write_all  # noqa: E402

API = "/api/v1"


@pytest.fixture(scope="session")
def samples(tmp_path_factory):
    folder = tmp_path_factory.mktemp("samples")
    write_all(folder, seconds=20)
    return folder


@pytest.fixture(scope="session")
def client():
    Base.metadata.drop_all(get_engine())
    Base.metadata.create_all(get_engine())
    with TestClient(app) as c:
        yield c


def wait_for(check, timeout=30):
    end = time.time() + timeout
    while time.time() < end:
        if result := check():
            return result
        time.sleep(0.05)
    raise AssertionError("Timed out")


def upload(client, path, name=None, content=None):
    data = path.read_bytes() if content is None else content
    r = client.post(
        f"{API}/measurements/uploads", json={"filename": name or path.name, "size_bytes": len(data)}
    )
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


def upload_ready(client, path):
    mid, r = upload(client, path)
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
