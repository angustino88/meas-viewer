"""What must hold when connections drop, requests repeat and files are damaged."""

import base64
import hashlib
from concurrent.futures import ThreadPoolExecutor

import pytest
from conftest import API, upload, upload_ready, wait_for
from test_auth import entra, sign_in  # noqa: F401

from app.core.db import session_scope
from app.domain.models import Job, Measurement, UploadChunk
from app.services import uploads
from app.services.errors import ServiceError
from app.storage.local import get_storage

START = f"{API}/measurements/uploads"
CHUNK = 100_000  # set in conftest


def asc(size, seed=b"x"):
    return b"date Mon Jan 1 10:00:00 2024\n" + seed * (size - 29)


def begin(client, data, name="a.asc", **extra):
    r = client.post(START, json={"filename": name, "size_bytes": len(data), **extra})
    assert r.status_code in (200, 201), r.text
    return r.json()


def put(client, mid, index, data, digest=None):
    headers = {"Content-Digest": f"sha-256=:{base64.b64encode(digest).decode()}:"} if digest else {}
    part = data[index * CHUNK : (index + 1) * CHUNK]
    return client.put(f"{START}/{mid}/chunks/{index}", content=part, headers=headers)


def fingerprint_of(tmp_path, data):
    path = tmp_path / "file"
    path.write_bytes(data)
    return uploads.fingerprint(path)


def test_damaged_chunk_is_refused_and_can_be_sent_again(client):
    data = asc(150_000)
    mid = begin(client, data)["id"]
    right = hashlib.sha256(data[CHUNK:]).digest()
    r = put(client, mid, 1, data, digest=hashlib.sha256(b"other").digest())
    assert r.status_code == 422 and "damaged" in r.json()["detail"]
    assert client.get(f"{START}/{mid}").json()["received"] == []
    assert put(client, mid, 1, data, digest=right).status_code == 204
    assert client.get(f"{START}/{mid}").json()["received"][0]["sha256"] == right.hex()
    assert client.get(f"{API}/measurements/{mid}").json()["progress"] == 0.5


def test_a_chunk_that_fails_the_second_time_no_longer_counts(client):
    data = asc(150_000)
    mid = begin(client, data)["id"]
    assert put(client, mid, 1, data).status_code == 204
    assert client.put(f"{START}/{mid}/chunks/1", content=b"short").status_code == 400
    # The disk may now hold a mixture of both, so the file must not be completed with it.
    assert client.get(f"{START}/{mid}").json()["received"] == []


def test_wrong_file_is_refused_with_its_first_chunk(client):
    data = b"PK\3\4" + b"\0" * 300_000
    mid = begin(client, data, "fake.mf4")["id"]
    r = put(client, mid, 0, data)
    assert r.status_code == 400 and "valid MF4" in r.json()["detail"]
    assert client.get(f"{API}/measurements/{mid}").status_code == 404
    assert not get_storage().upload_path(mid).exists()
    assert put(client, mid, 1, data).status_code == 404


def test_complete_runs_once(client, samples):
    data = (samples / "sample.blf").read_bytes()
    state = begin(client, data, "twice.blf")
    mid = state["id"]
    for i in range(state["total_chunks"]):
        assert put(client, mid, i, data).status_code == 204
    with ThreadPoolExecutor(4) as pool:
        answers = list(pool.map(lambda _: client.post(f"{START}/{mid}/complete"), range(4)))
    assert [r.status_code for r in answers] == [202] * 4
    with session_scope() as s:
        assert s.query(Job).filter_by(measurement_id=mid, kind="ingest").count() == 1
        assert s.query(UploadChunk).filter_by(measurement_id=mid).count() == 0
    assert put(client, mid, 0, data).status_code == 409  # nothing can be written any more
    wait_for(lambda: client.get(f"{API}/measurements/{mid}").json()["status"] == "READY")
    assert get_storage().original_path(mid, "blf").read_bytes() == data


def test_complete_survives_a_crash_after_moving_the_file(client, samples):
    data = (samples / "sample.asc").read_bytes()[:150_000]
    mid = begin(client, data)["id"]
    for i in (0, 1):
        assert put(client, mid, i, data).status_code == 204
    get_storage().finalize_upload(mid, "asc")  # moved, but the database does not know it
    assert client.post(f"{START}/{mid}/complete").status_code == 202


def test_fingerprint_reads_start_middle_and_end(tmp_path):
    # The same values are expected in frontend/src/features/files/digest.test.ts
    small = bytes(range(256)) * 10
    large = bytes(i * 7 % 251 for i in range(251)) * 20_000
    assert fingerprint_of(tmp_path, small) == (
        hashlib.sha256(str(len(small)).encode() + small).hexdigest()
    )
    first = fingerprint_of(tmp_path, large)
    for at in (0, len(large) // 2, len(large) - 1):
        changed = bytearray(large)
        changed[at] ^= 1
        assert fingerprint_of(tmp_path, changed) != first
    assert fingerprint_of(tmp_path, large + b"\0") != first


def test_the_same_file_is_recognized(client, samples, tmp_path):
    data = (samples / "sample.asc").read_bytes() + b"\n"  # not used by another test
    path = tmp_path / "drive.asc"
    path.write_bytes(data)
    m = upload_ready(client, path)
    mark = uploads.fingerprint(path)
    again = begin(client, data, "renamed.asc", fingerprint=mark)
    assert again["status"] == "duplicate" and again["measurement"]["id"] == m["id"]
    wanted = begin(client, data, "copy.asc", fingerprint=mark, allow_duplicate=True)
    assert wanted["status"] == "uploading" and wanted["id"] != m["id"]


def test_an_interrupted_upload_continues_from_any_browser(client, tmp_path):
    data = asc(350_000, b"y")
    mark = fingerprint_of(tmp_path, data)
    first = begin(client, data, fingerprint=mark)
    assert put(client, first["id"], 2, data).status_code == 204
    second = begin(client, data, "renamed.asc", fingerprint=mark)
    assert second["id"] == first["id"]
    assert [c["index"] for c in second["received"]] == [2]


def test_a_claimed_fingerprint_is_not_trusted(client, samples, tmp_path):
    data = (samples / "sample.asc").read_bytes()[:140_000]
    state = begin(client, data, fingerprint="0" * 64)
    for i in (0, 1):
        assert put(client, state["id"], i, data).status_code == 204
    assert client.post(f"{START}/{state['id']}/complete").status_code == 202
    with session_scope() as s:
        stored = s.get(Measurement, state["id"]).fingerprint
    assert stored == fingerprint_of(tmp_path, data)


def test_files_of_others_are_never_offered(entra, samples, tmp_path):  # noqa: F811
    ann, bob = sign_in("Ann"), sign_in("Bob")
    data = (samples / "sample.asc").read_bytes()
    mark = fingerprint_of(tmp_path, data)
    mid, _ = upload(ann, samples / "sample.asc")
    assert begin(ann, data, fingerprint=mark)["status"] == "duplicate"
    theirs = begin(bob, data, fingerprint=mark)
    assert theirs["status"] == "uploading" and theirs["received"] == []
    assert put(ann, theirs["id"], 0, data).status_code == 404
    assert put(bob, mid, 0, data).status_code == 404


def test_stopping_an_upload_removes_it(client):
    data = asc(150_000)
    mid = begin(client, data)["id"]
    path = get_storage().upload_path(mid)
    assert path.exists()
    assert client.delete(f"{API}/measurements/{mid}").status_code == 202
    assert put(client, mid, 1, data).status_code == 404
    wait_for(lambda: not path.exists())


@pytest.mark.parametrize(
    "header, found",
    [
        (None, False),
        ("sha-512=:AAAA:", False),
        ("sha-256=:tooshort=:", False),
        ("sha-512=:AAAA:, sha-256=:" + base64.b64encode(b"a" * 32).decode() + ":", True),
    ],
)
def test_digest_header(header, found):
    assert uploads.parse_digest(header) == ((b"a" * 32).hex() if found else None)


def test_writer_never_writes_past_its_chunk(tmp_path):
    path = tmp_path / "f"
    path.write_bytes(b"." * 10)
    writer = uploads.ChunkWriter(path, 2, 3)
    writer.write(b"ab")
    with pytest.raises(ServiceError):
        writer.write(b"cd")
    writer.close()
    assert path.read_bytes()[4:] == b"." * 6
