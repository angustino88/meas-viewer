"""The video of a camera behind the windscreen of the vehicle sample, drawn as simply as possible.

It is an AVI file with an old codec on purpose, which no browser can play: the server converts it.
"""

import subprocess
from pathlib import Path

import imageio_ffmpeg
import numpy as np

WIDTH, HEIGHT, RATE = 640, 360, 10  # px, px, pictures per second
HORIZON, ZOOM, CAMERA = 150, 480.0, 1.3  # px, px, m above the road
BONNET = 1.5  # m from the middle of the car to the camera
TALL = {1: 1.5, 2: 3.4, 3: 1.75}  # m, by the class of the radar: car, truck, person
COLORS = {1: (150, 50, 45), 2: (70, 95, 130), 3: (235, 190, 60)}
# A digit is 5 rows of 3 points
ROWS = {
    "0": (7, 5, 5, 5, 7), "1": (2, 6, 2, 2, 7), "2": (7, 1, 7, 4, 7), "3": (7, 1, 7, 1, 7),
    "4": (5, 5, 7, 1, 1), "5": (7, 4, 7, 1, 7), "6": (7, 4, 7, 5, 7), "7": (7, 1, 1, 1, 1),
    "8": (7, 5, 7, 5, 7), "9": (7, 5, 7, 1, 7), ".": (0, 0, 0, 0, 2), "s": (0, 7, 6, 3, 7),
}  # fmt: skip


def _write(picture: np.ndarray, text: str, x: int, y: int, size: int = 4) -> None:
    for c in text:
        for row, bits in enumerate(ROWS[c]):
            for column in range(3):
                if bits >> (2 - column) & 1:
                    top, left = y + row * size, x + column * size
                    picture[top : top + size, left : left + size] = 255
        x += 4 * size


def _ground(way: float, bend: float) -> np.ndarray:
    """Sky, grass and the road. `bend` is its curvature in 1/m."""
    picture = np.empty((HEIGHT, WIDTH, 3), np.uint8)
    sky = np.linspace(0, 1, HORIZON)[:, None, None]
    picture[:HORIZON] = (120, 165, 215) * (1 - sky) + (215, 228, 240) * sky
    rows = np.arange(HORIZON, HEIGHT)[:, None] + 0.5
    ahead = ZOOM * CAMERA / (rows - HORIZON)
    left = (WIDTH / 2 - np.arange(WIDTH)[None] - 0.5) * ahead / ZOOM - bend * ahead**2 / 2
    along = ahead + way
    picture[HORIZON:] = np.where((along % 16 < 8)[..., None], (96, 128, 72), (90, 121, 68))
    picture[HORIZON:][(left > -5.4) & (left < 5.4)] = (92, 94, 98)
    wide = np.maximum(0.07, ahead / ZOOM * 0.6)  # a line is never thinner than a point
    for side in (-1.75, 1.75, 5.25):
        dashed = along % 9 < 5 if side == 1.75 else True
        picture[HORIZON:][(np.abs(left - side) < wide) & dashed] = (238, 238, 232)
    return picture


def _box(picture: np.ndarray, kind: int, ahead: float, left: float, width: float) -> None:
    scale = ZOOM / ahead
    middle, bottom = WIDTH / 2 - left * scale, HORIZON + CAMERA * scale
    x0, x1 = (int(np.clip(middle + v * width * scale, 0, WIDTH)) for v in (-0.5, 0.5))
    y0, y1 = (int(np.clip(v, 0, HEIGHT)) for v in (bottom - TALL[kind] * scale, bottom))
    if x1 <= x0 or y1 <= y0:
        return
    picture[y0:y1, x0:x1] = COLORS[kind]
    if kind == 1:  # its rear window
        inset, down = (x1 - x0) // 7, (y1 - y0) // 10
        picture[y0 + down : y0 + 4 * down, x0 + inset : x1 - inset] = (45, 55, 65)


def pictures(t: np.ndarray, d: dict[str, np.ndarray], others: list[dict[str, np.ndarray]]):
    way = np.cumsum(d["speed"]) * (t[1] - t[0])
    step = round(1 / RATE / (t[1] - t[0]))
    for i in range(0, len(t), step):
        speed = d["speed"][i]
        picture = _ground(way[i], d["yaw_rate"][i] / speed if abs(speed) > 0.5 else 0.0)
        c, s = np.cos(d["heading"][i]), np.sin(d["heading"][i])
        seen = []
        for x in others:
            if x["active"][i] <= 0 or int(x["class"][i]) not in TALL:
                continue
            dx, dy = x["x"][i] - d["x"][i], x["y"][i] - d["y"][i]
            ahead = dx * c + dy * s - BONNET - x["length"][i] / 2
            if 1 < ahead < 150:
                seen.append((ahead, int(x["class"][i]), dy * c - dx * s, x["width"][i]))
        for ahead, kind, left, width in sorted(seen, reverse=True):
            _box(picture, kind, ahead, left, width)
        picture[HEIGHT - 30 :, :110] = (30, 32, 36)
        _write(picture, f"{t[i]:.1f}s", 10, HEIGHT - 25)
        yield picture


def write_video(path: Path, t: np.ndarray, d: dict, others: list[dict]) -> None:
    form = ["-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{WIDTH}x{HEIGHT}", "-r", str(RATE)]
    command = [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", *form, "-i", "-"]
    command += ["-c:v", "mpeg4", "-q:v", "4", "-f", "avi", str(path)]
    with subprocess.Popen(command, stdin=subprocess.PIPE) as process:
        for picture in pictures(t, d, others):
            process.stdin.write(picture.tobytes())
        process.stdin.close()
        if process.wait():
            raise RuntimeError("ffmpeg could not write the video of the sample.")
