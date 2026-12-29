"""Videos of recordings: how they find their recording, and what the browser gets."""

import subprocess

import imageio_ffmpeg
import pytest
from conftest import API, upload, upload_ready, wait_for
from test_admin import finished
from test_archives import make_zip
from test_auth import entra, sign_in  # noqa: F401
from test_uploads import fingerprint_of

from app.parsers import video
from app.storage.local import get_storage


def film(path, *codec, seconds=2):
    """A small video. Each call has another content, so none is a duplicate."""
    source = ["-f", "lavfi", "-i", f"testsrc=size=160x90:rate=10:duration={seconds}"]
    command = [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", *source, *codec]
    subprocess.run([*command, str(path)], check=True)
    return path.read_bytes()


@pytest.fixture(scope="module")
def avi(tmp_path_factory):
    return film(tmp_path_factory.mktemp("films") / "a.avi", "-c:v", "mjpeg")


@pytest.fixture
def space(client):
    made = client.post(f"{API}/workspaces", json={"name": "Videos"}).json()["id"]
    yield made
    client.delete(f"{API}/workspaces/{made}")


def send(client, name, content, **body):
    body = {"filename": name, "size_bytes": len(content), **body}
    r = client.post(f"{API}/measurements/uploads", json=body)
    assert r.status_code == 201, r.text
    state = r.json()
    for i in range(state["total_chunks"]):
        part = content[i * state["chunk_bytes"] : (i + 1) * state["chunk_bytes"]]
        url = f"{API}/measurements/uploads/{state['id']}/chunks/{i}"
        assert client.put(url, content=part).status_code == 204
    r = client.post(f"{API}/measurements/uploads/{state['id']}/complete")
    assert r.status_code == 202, r.text
    return state["id"]


def status(client, mid, *wanted):
    def reached():
        r = client.get(f"{API}/measurements/{mid}")
        now = "GONE" if r.status_code == 404 else r.json()["status"]
        return (r.json() if now != "GONE" else now) if now in wanted else None

    return wait_for(reached)


def state_of(client, mid):
    return client.get(f"{API}/measurements/{mid}/video").json()


def test_a_video_goes_to_the_recording_with_its_name(client, space, samples, avi):
    log = (samples / "sample.asc").read_bytes()
    mid = send(client, "Drive_01.asc", log, workspace_id=space)
    before = status(client, mid, "READY")
    assert before["video"] is None
    vid = send(client, "drive_01.avi", avi, workspace_id=space)
    assert status(client, vid, "GONE", "FAILED") == "GONE"

    now = client.get(f"{API}/measurements/{mid}").json()
    found = {"id": vid, "filename": "drive_01.avi", "duration_ns": 2 * 10**9, "start_ns": 0}
    assert now["video"] == found
    assert now["processed_bytes"] > before["processed_bytes"]  # it counts for the storage
    listed = client.get(f"{API}/measurements").json()
    assert next(m for m in listed if m["id"] == mid)["video"] == found
    assert not any(m["id"] == vid for m in listed)

    r = client.get(f"{API}/measurements/{mid}/video/{vid}", headers={"Range": "bytes=0-99"})
    assert r.status_code == 206 and len(r.content) == 100
    assert r.headers["content-type"] == "video/mp4" and r.content[4:8] == b"ftyp"
    assert client.get(f"{API}/measurements/{mid}/video/{mid}").status_code == 404

    # There is one for each recording
    second = send(client, "drive_01.avi", avi, workspace_id=space)
    assert "already has a video" in status(client, second, "FAILED")["error"]


def test_a_video_waits_for_its_recording(client, space, samples, avi):
    vid = send(client, "late.avi", avi, workspace_id=space)
    status(client, vid, "WAITING")
    mid = send(client, "late.asc", (samples / "sample.asc").read_bytes(), workspace_id=space)
    status(client, vid, "GONE")
    assert state_of(client, mid)["video"]["id"] == vid


def test_a_waiting_video_goes_to_a_recording_with_a_new_name(client, space, samples, avi):
    mid = send(client, "wrong.asc", (samples / "sample.asc").read_bytes(), workspace_id=space)
    vid = send(client, "right.avi", avi, workspace_id=space)
    status(client, mid, "READY")
    status(client, vid, "WAITING")
    r = client.patch(f"{API}/measurements/{vid}", json={"name": "wrong"})
    assert r.status_code == 409, "it is no recording"
    assert client.patch(f"{API}/measurements/{mid}", json={"name": "Right"}).status_code == 200
    status(client, vid, "GONE")
    assert state_of(client, mid)["video"]["id"] == vid


def test_of_two_files_of_a_drive_the_bus_log_gets_the_video(client, space, samples, avi):
    log = send(client, "drive.asc", (samples / "sample.asc").read_bytes(), workspace_id=space)
    status(client, log, "READY")
    ecu = send(client, "drive.mf4", (samples / "sample.mf4").read_bytes(), workspace_id=space)
    status(client, ecu, "READY")
    vid = send(client, "drive.avi", avi, workspace_id=space)
    status(client, vid, "GONE")
    assert state_of(client, log)["video"]["id"] == vid
    assert state_of(client, ecu)["video"] is None


def test_a_waiting_video_can_be_given_to_a_recording(client, space, samples, avi):
    mid = send(client, "one.asc", (samples / "sample.asc").read_bytes(), workspace_id=space)
    status(client, mid, "READY")
    vid = send(client, "camera.avi", avi, workspace_id=space)
    status(client, vid, "WAITING")
    assert [v["id"] for v in state_of(client, mid)["waiting"]] == [vid]
    url = f"{API}/measurements/{mid}/video"
    assert client.post(url, json={"video_id": mid}).status_code == 404
    assert client.post(url, json={"video_id": vid}).json()["coming"]["id"] == vid
    status(client, vid, "GONE")
    assert state_of(client, mid)["video"]["filename"] == "camera.avi"
    assert client.post(url, json={"video_id": vid}).status_code == 404


def test_change_replace_and_remove(client, space, samples, avi, tmp_path):
    mid = send(client, "x.asc", (samples / "sample.asc").read_bytes(), workspace_id=space)
    status(client, mid, "READY")
    wait_for(lambda: finished(mid))  # the automatic checks go on after READY, and write files
    before = client.get(f"{API}/measurements/{mid}").json()
    url = f"{API}/measurements/{mid}/video"
    assert client.patch(url, json={"start_ns": 1}).status_code == 404
    first = send(client, "front.avi", avi, video_of=mid)
    status(client, first, "GONE")
    assert client.patch(url, json={"start_ns": -1_500_000_000}).status_code == 200
    assert state_of(client, mid)["video"]["start_ns"] == -1_500_000_000

    other = film(tmp_path / "b.mp4", "-c:v", "libx264", "-pix_fmt", "yuv420p", seconds=3)
    second = send(client, "rear.mp4", other, video_of=mid)
    status(client, second, "GONE")
    now = state_of(client, mid)["video"]
    assert (now["id"], now["duration_ns"], now["start_ns"]) == (second, 3 * 10**9, 0)
    assert not get_storage().video_path(mid, first).exists()

    path = get_storage().video_path(mid, second)
    assert path.exists()
    assert client.delete(url).status_code == 204
    assert state_of(client, mid)["video"] is None and not path.exists()
    after = client.get(f"{API}/measurements/{mid}").json()
    assert after["processed_bytes"] == before["processed_bytes"]
    assert client.delete(url).status_code == 204


def test_what_is_refused(client, space, samples, avi):
    mid = send(client, "y.asc", (samples / "sample.asc").read_bytes(), workspace_id=space)
    status(client, mid, "READY")
    body = {"filename": "a.asc", "size_bytes": 5, "video_of": mid}
    assert client.post(f"{API}/measurements/uploads", json=body).status_code == 400

    def first_part(name, content):
        body = {"filename": name, "size_bytes": len(content), "workspace_id": space}
        vid = client.post(f"{API}/measurements/uploads", json=body).json()["id"]
        return client.put(f"{API}/measurements/uploads/{vid}/chunks/0", content=content)

    assert first_part("y.mp4", b"#EXTM3U\nfile:///etc/passwd\n").status_code == 400
    broken = send(client, "y.avi", avi[:200] + bytes(5000), workspace_id=space)
    assert "damaged" in status(client, broken, "FAILED")["error"]
    assert state_of(client, mid)["video"] is None


def test_the_same_video_again_is_noticed(client, space, samples, tmp_path):
    mid = send(client, "z.asc", (samples / "sample.asc").read_bytes(), workspace_id=space)
    content = film(tmp_path / "z.avi", "-c:v", "mpeg4")
    vid = send(client, "z.avi", content, workspace_id=space)
    status(client, vid, "GONE")
    body = {"filename": "z.avi", "size_bytes": len(content), "workspace_id": space}
    body["fingerprint"] = fingerprint_of(tmp_path, content)
    r = client.post(f"{API}/measurements/uploads", json=body)
    assert r.status_code == 200 and r.json()["measurement"]["id"] == mid


def test_videos_in_a_zip(client, samples, avi):
    log = (samples / "sample.asc").read_bytes()
    data = make_zip(
        {
            "monday/a.asc": log,
            "monday/a.avi": avi,
            "monday/b.asc": log,
            "monday/unknown_name.avi": avi,  # two recordings: which one?
            "tuesday/log.asc": log,
            "tuesday/camera.avi": avi,  # the only ones in their folder
        }
    )
    zid, r = upload(client, None, "films.zip", data)
    assert r.status_code == 202, r.text

    def done():
        rows = [m for m in client.get(f"{API}/measurements").json() if m["archive_id"] == zid]
        left = {m["filename"]: m["status"] for m in rows if m["format"] == "avi"}
        ready = {m["archive_path"]: m["video"] for m in rows if m["status"] == "READY"}
        full = len(ready) == 3 and left == {"unknown_name.avi": "WAITING"}
        return ready if full else None

    found = wait_for(done)
    names = {path: v and v["filename"] for path, v in found.items()}
    assert names == {
        "films.zip/monday/a.asc": "a.avi",
        "films.zip/monday/b.asc": None,
        "films.zip/tuesday/log.asc": "camera.avi",
    }


def test_others_can_only_watch(entra, samples, avi):  # noqa: F811
    ann, bob = sign_in("Ann"), sign_in("Bob")
    m = upload_ready(ann, samples / "sample.mf4")
    vid = send(ann, "any.avi", avi, video_of=m["id"])
    status(ann, vid, "GONE")
    url = f"{API}/measurements/{m['id']}/video"
    assert bob.get(url).status_code == bob.get(f"{url}/{vid}").status_code == 404
    ann.patch(f"{API}/measurements/{m['id']}", json={"shared": True})
    assert bob.get(url).json()["video"]["id"] == vid
    assert bob.get(f"{url}/{vid}").status_code == 200
    assert bob.patch(url, json={"start_ns": 5}).status_code == 403
    assert bob.delete(url).status_code == 403
    body = {"filename": "b.avi", "size_bytes": 5, "video_of": m["id"]}
    assert bob.post(f"{API}/measurements/uploads", json=body).status_code == 403


@pytest.mark.parametrize(
    ("name", "codec"),
    [
        ("a.mp4", ["-c:v", "libx264", "-pix_fmt", "yuv420p"]),
        ("a.mkv", ["-c:v", "libx264", "-pix_fmt", "yuv444p"]),
        ("a.mov", ["-c:v", "mjpeg"]),
        ("a.wmv", ["-c:v", "wmv2"]),
        ("a.mpg", ["-c:v", "mpeg2video", "-r", "25"]),
        ("a.webm", ["-c:v", "libvpx-vp9"]),
        ("h264.avi", ["-c:v", "libx264", "-pix_fmt", "yuv420p"]),
    ],
)
def test_every_format_becomes_a_video_that_browsers_play(tmp_path, name, codec):
    source, target = tmp_path / name, tmp_path / "out.mp4"
    head = film(source, *codec)[:4096]
    fmt = name.rsplit(".", 1)[-1]
    assert video.signature_ok(head, fmt)
    length = video.convert(source, fmt, target, lambda _: None)
    assert abs(length - 2 * 10**9) <= 10**8
    codec, pixels, _ = video._about(target, "mp4")
    assert codec == "h264" and pixels in ("yuv420p", "yuvj420p")  # all browsers play both


def test_stopping_a_video_ends_ffmpeg(tmp_path):
    film(tmp_path / "a.avi", "-c:v", "mjpeg", seconds=30)

    def stop(_):
        raise KeyboardInterrupt

    slow = ["-re", *video._input(tmp_path / "a.avi", "avi")[4:]]  # as fast as it was recorded
    command = [imageio_ffmpeg.get_ffmpeg_exe(), *slow, "-f", "null", "-"]
    with pytest.raises(KeyboardInterrupt):
        video._run(command, 30 * 10**9, stop)
