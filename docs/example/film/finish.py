"""Makes the videos out of the rendered pictures: the glare of the low sun, the camera, the clock.

Runs with the Python of the backend: python finish.py FOLDER [NAME ...]
"""

import pickle
import subprocess
import sys
from pathlib import Path

import imageio_ffmpeg
import numpy as np

HERE = Path(__file__).parent
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
W, H, RATE = 640, 360, 10  # as in app/samples_video.py
HORIZON, ZOOM = 150, 420.0  # px
SUN_AT, SUN_HIGH = np.radians(5), np.radians(9)  # to the left of the road, above it. As in shoot.py
CODECS = {
    # The old codec is there on purpose. No browser can play it: the server converts it.
    ".avi": ["-c:v", "mpeg4", "-q:v", "6"],
    # The server only copies this one. With many whole pictures, it follows a probe fast.
    ".mp4": ["-c:v", "libx264", "-preset", "slow", "-crf", "31", "-g", "15"],
}
FILMS = {"vehicle.avi": ("vehicle0", "vehicle1")} | {
    f"{name}.mp4": (name,) for name in ("city", "motorway", "country_road", "roadworks", "parking")
}
y, x = np.mgrid[:H, :W].astype(np.float32)
SHADE = 1 - 0.2 * (((x - W / 2) / (W / 2)) ** 2 + ((y - H / 2) / (H / 2)) ** 2) / 2


def glare(world: dict, i: int) -> np.ndarray | float:
    """What the low sun does to the lens while the car drives towards it."""
    if world["sun"] is None:
        return 0.0
    t = world["t"]
    turned = float(np.interp(world["sun"], t, world["h"])) + SUN_AT - world["h"][i]
    turned = (turned + np.pi) % (2 * np.pi) - np.pi
    if abs(turned) > 0.9:
        return 0.0
    strong = np.interp(abs(t[i] - world["sun"]), [2.5, 5], [1, 0.12])
    if world["fog"]:
        start, end = world["fog"]
        strong *= np.interp(t[i], [start - 2.5, start + 1.5, end - 2, end + 2], [1, 0, 0, 1])
    far = np.hypot(x - (W / 2 - ZOOM * np.tan(turned)), y - (HORIZON - ZOOM * np.tan(SUN_HIGH)))
    shine = 330 * np.exp(-((far / 20) ** 2)) + 150 * np.exp(-far / 60) + 60 * np.exp(-far / 260)
    return strong * shine[..., None] * np.array((1, 0.86, 0.66), np.float32)


def clock(path: Path, worlds: list[dict]) -> None:
    """The time and the speed, as cameras for cars write them into the picture."""
    lines = [
        f"[Script Info]\nPlayResX: {W}\nPlayResY: {H}\n[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BorderStyle, Outline, "
        "Shadow, Alignment, MarginL, MarginR, MarginV",
        "Style: A,DejaVu Sans Mono,15,&H00F4F4F4,&H80101010,1,1.2,0,1,10,10,8",
        "[Events]\nFormat: Layer, Start, End, Style, Text",
    ]
    at = lambda k: f"0:{k // 600:02d}:{k % 600 / 10:05.2f}"  # noqa: E731
    k = 0
    for world in worlds:
        for t, speed in zip(world["t"], world["speed"], strict=True):
            text = f"{t:5.1f} s   {abs(speed) * 3.6:3.0f} km/h"
            lines.append(f"Dialogue: 0,{at(k)},{at(k + 1)},A,{text}")
            k += 1
    path.write_text("\n".join(lines))


def make(folder: Path, name: str) -> None:
    parts = FILMS[name]
    worlds = [pickle.loads((HERE / "worlds" / f"{part}.pkl").read_bytes()) for part in parts]
    missing = [
        f"{part}/{i:04d}"
        for part, world in zip(parts, worlds, strict=True)
        for i in range(len(world["t"]))
        if not (HERE / "frames" / part / f"{i:04d}.jpg").exists()
    ]
    if missing:
        raise SystemExit(f"{name}: {len(missing)} pictures are missing, such as {missing[0]}")
    words, path = HERE / f"{name}.ass", folder / name
    clock(words, worlds)
    raw = ["-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(RATE)]
    write = [FFMPEG, "-y", "-loglevel", "error", *raw, "-i", "-", "-vf", f"ass={words.name}"]
    write += ["-pix_fmt", "yuv420p", *CODECS[path.suffix]]
    write += ["-movflags", "+faststart"] if path.suffix == ".mp4" else []
    rng = np.random.default_rng(1)
    with subprocess.Popen([*write, str(path.resolve())], stdin=subprocess.PIPE, cwd=HERE) as out:
        for part, world in zip(parts, worlds, strict=True):
            files = str(HERE / "frames" / part / "%04d.jpg")
            read = [FFMPEG, "-loglevel", "error", "-i", files, "-f", "rawvideo"]
            with subprocess.Popen(
                [*read, "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE
            ) as pipe:
                for i in range(len(world["t"])):
                    one = np.frombuffer(pipe.stdout.read(W * H * 3), np.uint8).reshape(H, W, 3)
                    one = (one + glare(world, i)) * SHADE[..., None]
                    one = one + rng.normal(0, 0.8, (H, W, 1))  # the noise of a small camera
                    out.stdin.write(np.clip(one, 0, 255).astype(np.uint8).tobytes())
        out.stdin.close()
        if out.wait():
            raise SystemExit(f"ffmpeg could not write {name}")
    words.unlink()
    print(name, round(path.stat().st_size / 1e6, 1), "MB")


if __name__ == "__main__":
    for one in sys.argv[2:] or FILMS:
        make(Path(sys.argv[1]), one)
