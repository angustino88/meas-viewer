"""Videos that belong to a recording. ffmpeg makes an MP4 file of them that every browser can play.

ffmpeg comes with the package imageio-ffmpeg. IMAGEIO_FFMPEG_EXE names another one.
"""

import re
import subprocess
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

import imageio_ffmpeg

# With the reader of ffmpeg for each of them. It must not guess: some formats, such as playlists,
# would let a file name other files of the server.
READERS = {
    "mp4": "mov",
    "m4v": "mov",
    "mov": "mov",
    "avi": "avi",
    "mkv": "matroska",
    "webm": "matroska",
    "wmv": "asf",
    "mpg": "mpeg",
    "mpeg": "mpeg",
}
FORMATS = set(READERS)
_MP4_BOXES = {b"ftyp", b"moov", b"mdat", b"wide", b"free", b"skip"}
_STREAM = re.compile(r"Stream #.*?: Video: (\w+).*?, (\w+)")
_DURATION = re.compile(r"Duration: (\d+):(\d+):(\d+)\.(\d+)")
# One picture in this many can be shown without those before it, so the video follows a probe fast.
KEY_PICTURES = 15


class VideoError(ValueError):
    """The reason why a video cannot be used, for the user."""


def signature_ok(head: bytes, fmt: str) -> bool:
    match READERS[fmt]:
        case "mov":
            return head[4:8] in _MP4_BOXES
        case "avi":
            return head.startswith(b"RIFF") and head[8:11] == b"AVI"
        case "matroska":
            return head.startswith(b"\x1a\x45\xdf\xa3")
        case "asf":
            return head.startswith(b"\x30\x26\xb2\x75")
        case _:
            return head.startswith((b"\0\0\1\xba", b"\0\0\1\xb3"))


def _input(path: Path, fmt: str) -> list[str]:
    reader = ["-protocol_whitelist", "file,pipe", "-f", READERS[fmt], "-i", str(path)]
    return [imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-nostdin", "-y", *reader]


def _about(path: Path, fmt: str) -> tuple[str | None, str | None, int | None]:
    """Codec, pixel format and length in ns."""
    r = subprocess.run(_input(path, fmt), capture_output=True, timeout=300)
    text = r.stderr.decode(errors="replace")  # without an output, it only describes the file
    stream, length = _STREAM.search(text), _DURATION.search(text)
    ns = None
    if length:
        h, m, s = (int(x) for x in length.groups()[:3])
        ns = (h * 3600 + m * 60 + s) * 10**9 + int(length[4].ljust(9, "0")[:9])
    return (stream[1], stream[2], ns) if stream else (None, None, ns)


def convert(path: Path, fmt: str, target: Path, report: Callable[[float | None], None]) -> int:
    """Writes the MP4 file and returns its length in ns. The time of each picture stays as it is.

    Sound is left out. H.264 is only copied, which is quick and loses nothing.
    """
    codec, pixels, length = _about(path, fmt)
    if codec is None:
        raise VideoError("There is no video in this file, or it is damaged.")
    even = "scale=trunc(iw/2)*2:trunc(ih/2)*2"
    encode = ["-vf", even, "-c:v", "libx264", "-preset", "veryfast", "-crf", "23"]
    encode += ["-pix_fmt", "yuv420p", "-g", str(KEY_PICTURES), "-threads", "4"]
    ways = [encode]
    if codec == "h264" and pixels in ("yuv420p", "yuvj420p"):
        ways.insert(0, ["-c:v", "copy"])
    for way in ways:
        out = ["-map", "0:V:0", "-an", "-sn", "-dn", *way, "-fps_mode", "passthrough"]
        out += ["-movflags", "+faststart", "-f", "mp4", str(target)]
        # A copy fails when the file does not say the times of its pictures. Then they are encoded.
        if _run([*_input(path, fmt), *out], length, report):
            made = _about(target, "mp4")
            if made[0] and made[2]:
                return made[2]
    raise VideoError("This video cannot be read. It is damaged, or its codec is not supported.")


def _run(command: list[str], length: int | None, report: Callable[[float | None], None]) -> bool:
    options = ["-nostats", "-loglevel", "error", "-progress", "pipe:1"]
    last = 0.0
    with (
        tempfile.TemporaryFile() as errors,
        subprocess.Popen(
            [command[0], *options, *command[1:]], stdout=subprocess.PIPE, stderr=errors, text=True
        ) as process,
    ):
        try:
            for line in process.stdout:
                key, _, value = line.strip().partition("=")
                if key != "out_time_us" or time.monotonic() - last < 1:
                    continue
                last = time.monotonic()
                known = length and value.lstrip("-").isdigit()
                # Stops here when the user has stopped it
                report(min(max(int(value) * 1000 / length, 0.0), 1.0) if known else None)
        except BaseException:
            process.kill()
            raise
        return process.wait() == 0
