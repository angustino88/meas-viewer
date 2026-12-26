"""ZIP files with recordings."""

import io
import zipfile
import zlib

import inflate64
import pytest
from conftest import API, upload, wait_for
from test_auth import entra, sign_in  # noqa: F401
from test_uploads import begin, fingerprint_of

from app.core.config import get_settings
from app.core.db import session_scope
from app.domain.models import Measurement
from app.parsers.zip_file import DEFLATE64, UnpackError, ZipReader
from app.services import archives
from app.storage.local import get_storage


def make_zip(files, method=zipfile.ZIP_DEFLATED):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", method) as z:
        for name, content in files.items():
            z.writestr(name, content)
    return buffer.getvalue()


def deflate64_zip(name, content, crc=None):
    """Like Windows does it for large files. Python cannot write this method by itself."""
    deflater = inflate64.Deflater()
    packed = deflater.deflate(content) + deflater.flush()
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        z.writestr(name, packed)
        info = z.getinfo(name)
        info.compress_type, info.file_size = DEFLATE64, len(content)
        info.CRC = zlib.crc32(content) if crc is None else crc
    return buffer.getvalue()


def children(client, archive_id):
    rows = client.get(f"{API}/measurements").json()
    return {m["archive_path"]: m for m in rows if m["archive_id"] == archive_id}


def unpacked(client, data, name="drives.zip"):
    """Uploads a ZIP, waits until it is gone and its recordings can be opened."""
    mid, r = upload(client, None, name, data)
    assert r.status_code == 202, r.text

    def done():
        r = client.get(f"{API}/measurements/{mid}")
        assert r.status_code == 404 or r.json()["status"] != "FAILED", r.text
        found = children(client, mid)
        ready = all(m["status"] == "READY" for m in found.values())
        return found if r.status_code == 404 and ready else None

    return mid, wait_for(done)


def failed(client, mid):
    def done():
        m = client.get(f"{API}/measurements/{mid}").json()
        return m if m["status"] == "FAILED" else None

    return wait_for(done)


@pytest.fixture(scope="module")
def logs(samples):
    return {n: (samples / f"sample.{n}").read_bytes() for n in ("mf4", "blf", "asc", "dbc")}


def test_every_recording_in_a_zip_is_uploaded(client, logs):
    dbc = logs["dbc"] + b"\n"  # not in the library yet
    data = make_zip(
        {
            "drive.mf4": logs["mf4"],
            "monday/rec.blf": logs["blf"],
            "tuesday\\rec.BLF": logs["blf"],
            "../../evil.asc": logs["asc"],
            "bus/from_zip.dbc": dbc,
            "readme.txt": b"hello",
            "__MACOSX/monday/._rec.blf": b"junk",
        }
    )
    mid, found = unpacked(client, data)
    assert {path: m["filename"] for path, m in found.items()} == {
        "drives.zip/drive.mf4": "drive.mf4",
        "drives.zip/monday/rec.blf": "rec.blf",
        "drives.zip/tuesday/rec.BLF": "rec.BLF",
        "drives.zip/../../evil.asc": "evil.asc",
    }
    blf = found["drives.zip/tuesday/rec.BLF"]
    assert blf["format"] == "blf" and blf["size_bytes"] == len(logs["blf"])
    assert blf["frame_count"] > 0
    assert get_storage().original_path(blf["id"], "blf").read_bytes() == logs["blf"]
    assert "from_zip.dbc" in [d["filename"] for d in client.get(f"{API}/databases").json()]
    wait_for(lambda: not get_storage().original_path(mid, "zip").exists())


@pytest.mark.parametrize(
    "method",
    [zipfile.ZIP_STORED, zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA, zipfile.ZIP_ZSTANDARD, DEFLATE64],
)
def test_methods(tmp_path, logs, method):
    path = tmp_path / "a.zip"
    content = logs["asc"]
    path.write_bytes(
        deflate64_zip("a.asc", content)
        if method == DEFLATE64
        else make_zip({"a.asc": content}, method)
    )
    reader = ZipReader(path)
    sizes = []
    reader.extract(reader.entries()[0], tmp_path / "out", sizes.append)
    reader.close()
    assert (tmp_path / "out").read_bytes() == content and sum(sizes) == len(content)


def test_a_damaged_deflate64_file_is_noticed(tmp_path, logs):
    path = tmp_path / "a.zip"
    path.write_bytes(deflate64_zip("a.asc", logs["asc"], crc=1))
    reader = ZipReader(path)
    with pytest.raises(UnpackError, match="damaged"):
        reader.extract(reader.entries()[0], tmp_path / "out", lambda n: None)
    reader.close()


def test_a_wrong_size_does_not_fill_the_disk(tmp_path):
    path = tmp_path / "a.zip"
    data = bytearray(deflate64_zip("a.asc", b"x" * 5_000_000))
    at = data.rindex(b"PK\1\2") + 24  # size in the directory
    data[at : at + 4] = (1000).to_bytes(4, "little")
    path.write_bytes(data)
    reader = ZipReader(path)
    with pytest.raises(UnpackError):
        reader.extract(reader.entries()[0], tmp_path / "out", lambda n: None)
    reader.close()
    assert (tmp_path / "out").stat().st_size <= 1000


def test_one_bad_file_does_not_stop_the_others(client, logs):
    data = bytearray(
        make_zip(
            {
                "damaged.blf": logs["blf"],
                "fake.mf4": b"not an MF4 file",
                "empty.asc": b"",
                "more.zip": b"PK",
                "good.blf": logs["blf"],
            },
            zipfile.ZIP_STORED,
        )
    )
    data[5000] ^= 1  # in the content of damaged.blf
    data = bytes(data)
    mid, _ = upload(client, None, "mixed.zip", data)
    m = failed(client, mid)
    assert m["error"] == (
        "4 of 5 files could not be used: more.zip (packed again inside of the ZIP); "
        "damaged.blf (damaged); fake.mf4 (not a valid MF4 file); and 1 more."
    )
    good = children(client, mid)
    assert list(good) == ["mixed.zip/good.blf"]
    # Trying again does not unpack the good file a second time.
    assert client.post(f"{API}/measurements/{mid}/retry").status_code == 202
    failed(client, mid)
    assert [c["id"] for c in children(client, mid).values()] == [c["id"] for c in good.values()]


@pytest.mark.parametrize(
    "data, message",
    [
        (make_zip({"readme.txt": b"hello"}), "There is no MF4, MDF, BLF, ASC, BS or BYTESOUP file"),
        (make_zip({"a.mf4": b"MDF "})[:-10], "damaged or incomplete"),
    ],
)
def test_unusable_zip(client, data, message):
    mid, _ = upload(client, None, "useless.zip", data)
    assert message in failed(client, mid)["error"]


def test_password(client, logs):
    data = bytearray(make_zip({"secret.blf": logs["blf"]}))
    data[data.rindex(b"PK\1\2") + 8] |= 1
    mid, _ = upload(client, None, "secret.zip", bytes(data))
    assert "secret.blf (protected with a password)" in failed(client, mid)["error"]


def test_too_many_files(client, logs, monkeypatch):
    monkeypatch.setattr(get_settings(), "max_archive_files", 1)
    mid, _ = upload(client, None, "many.zip", make_zip({"a.asc": b"", "b.asc": b""}))
    assert "more than 1 files" in failed(client, mid)["error"]


def test_a_crash_while_unpacking_leaves_no_second_copy(client, logs, monkeypatch):
    original, calls = archives._add_recording, []

    def crash(reader, entry, *rest):
        calls.append(entry.name)
        if calls == ["a.blf", "b.blf"]:
            raise RuntimeError("Power failure")
        original(reader, entry, *rest)

    monkeypatch.setattr(archives, "_add_recording", crash)
    mid, _ = upload(
        client, None, "crash.zip", make_zip({"a.blf": logs["blf"], "b.blf": logs["blf"]})
    )
    failed(client, mid)
    client.post(f"{API}/measurements/{mid}/retry")
    wait_for(lambda: client.get(f"{API}/measurements/{mid}").status_code == 404)
    assert calls == ["a.blf", "b.blf", "b.blf"]
    assert len(children(client, mid)) == 2


def test_the_same_zip_is_recognized(client, logs, tmp_path):
    data = make_zip({"x/again.blf": logs["blf"]})
    mark = fingerprint_of(tmp_path, data)
    _, found = unpacked(client, data, "first.zip")
    again = begin(client, data, "renamed.zip", fingerprint=mark)
    assert again["status"] == "duplicate"
    assert again["measurement"]["id"] == found["first.zip/x/again.blf"]["id"]


def test_recordings_belong_to_the_user_and_count_for_the_quota(
    entra,  # noqa: F811
    logs,
    monkeypatch,
):
    ann, bob = sign_in("Ann"), sign_in("Bob")
    data = make_zip({"a.asc": b"date Mon Jan 1\n" + b" " * 1_000_000 + logs["asc"]})
    monkeypatch.setattr(get_settings(), "member_quota_bytes", 1_000_000)
    used = ann.get(f"{API}/storage/usage").json()["own_bytes"]
    monkeypatch.setattr(get_settings(), "member_quota_bytes", used + 1_000_000)
    mid, r = upload(ann, None, "large.zip", data)
    assert r.status_code == 202
    assert "exceed your limit" in failed(ann, mid)["error"]
    monkeypatch.setattr(get_settings(), "member_quota_bytes", 100_000_000_000)
    assert ann.post(f"{API}/measurements/{mid}/retry").status_code == 202
    wait_for(lambda: ann.get(f"{API}/measurements/{mid}").status_code == 404)
    assert len(children(ann, mid)) == 1 and not children(bob, mid)
    with session_scope() as s:
        m = s.query(Measurement).filter_by(archive_id=mid).one()
        assert m.workspace_id is not None


def test_nothing_is_left_in_the_temporary_folder(client, logs):
    before = set(get_storage().tmp.iterdir())
    data = make_zip({"a.blf": logs["blf"], "bad.mf4": b"no"})
    mid, _ = upload(client, None, "tmp.zip", data)
    failed(client, mid)
    wait_for(lambda: all(m["status"] == "READY" for m in children(client, mid).values()))
    # The automatic checks of the recordings may still be writing theirs.
    wait_for(lambda: set(get_storage().tmp.iterdir()) <= before)
