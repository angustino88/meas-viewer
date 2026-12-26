"""The videos of a camera behind the windscreen, for the samples with a vehicle.

Each picture is drawn from the same calculated world as the recording: the road with its lines, all
others on it and beside it, signs, and traffic lights. So the video shows what the signals say. It
is a camera of its own: it goes on when the camera of the car is blocked or has failed.

Everything is made of flat areas, from the farthest to the closest. `Scene` is all that a drive has
to say about its world. In m, m/s, rad and s. Left is positive.
"""

import subprocess
from collections.abc import Iterator
from dataclasses import dataclass, field
from math import ceil, cos, exp, hypot, pi, sin
from pathlib import Path

import imageio_ffmpeg
import numpy as np

from app.samples_traffic import BICYCLE, CAR, MOTORCYCLE, PEDESTRIAN, POST, TRUCK

WIDTH, HEIGHT, RATE = 640, 360, 10  # px, px, pictures per second
FINER = 2  # it is drawn so much larger, and ffmpeg makes it smaller. That gives smooth edges
W, H = WIDTH * FINER, HEIGHT * FINER
HORIZON, ZOOM = 150 * FINER, 420.0 * FINER  # px
NEAR = 0.4  # m, closer things are not drawn
FAR = 200  # m
CODECS = {
    # The old codec is there on purpose. No browser can play it: the server converts it.
    ".avi": ["-c:v", "mpeg4", "-q:v", "7"],
    # The server only copies this one. With many whole pictures, it follows a probe fast.
    ".mp4": ["-c:v", "libx264", "-crf", "28", "-g", "15", "-movflags", "+faststart"],
}
Color = tuple[float, float, float]
Point = tuple[float, float, float]  # ahead of the camera, to its left, and above the road

WHITE, BLACK, GREY, STEEL = (238, 238, 234), (26, 27, 30), (150, 152, 155), (168, 172, 176)
RED, YELLOW, GREEN, BLUE = (205, 32, 34), (250, 200, 30), (40, 200, 90), (24, 84, 170)
ASPHALT, PAVED, GRASS, BALLAST = (92, 94, 98), (150, 147, 142), (98, 130, 74), (112, 98, 86)
SKY, HAZE, SUNNY = (116, 162, 214), (206, 218, 230), (252, 226, 176)
CARS = [(168, 44, 40), (52, 86, 142), (196, 198, 202), (58, 62, 68), (226, 226, 222),
        (46, 104, 84), (128, 132, 138), (206, 150, 52)]  # fmt: skip
TRUCKS = [(206, 208, 206), (70, 104, 148), (188, 92, 48), (92, 128, 92)]
COATS = [(196, 70, 60), (54, 92, 150), (222, 176, 62), (86, 134, 96), (122, 86, 140)]
DEER, LOST, TRAIN = (1.6, 0.5), (0.6, 1.1), (18.5, 2.9)  # m. What is special has its own size

# 5 rows of 3 points for each character
ROWS = {
    "0": (7, 5, 5, 5, 7), "1": (2, 6, 2, 2, 7), "2": (7, 1, 7, 4, 7), "3": (7, 1, 7, 1, 7),
    "4": (5, 5, 7, 1, 1), "5": (7, 4, 7, 1, 7), "6": (7, 4, 7, 5, 7), "7": (7, 1, 1, 1, 1),
    "8": (7, 5, 7, 5, 7), "9": (7, 5, 7, 1, 7), ".": (0, 0, 0, 0, 2), "s": (0, 7, 6, 3, 7),
    "k": (4, 5, 6, 6, 5), "m": (0, 0, 7, 7, 5), "/": (1, 1, 2, 4, 4), "h": (4, 4, 7, 5, 5),
    " ": (0, 0, 0, 0, 0), "S": (7, 4, 7, 1, 7), "T": (7, 2, 2, 2, 2), "O": (7, 5, 5, 5, 7),
    "P": (7, 5, 7, 4, 4),
}  # fmt: skip


@dataclass
class Scene:
    t: np.ndarray
    own: dict[str, np.ndarray]  # the rear axle: x, y, heading, speed
    along: np.ndarray  # where the rear axle is on the road
    road: tuple[np.ndarray, ...]  # its length, x, y, and direction
    others: list[dict]
    signs: list[tuple]  # as in `samples_sensors.Camera`
    lights: list[tuple]
    lines: list[tuple[float, int]]  # to the left, and 1 for solid or 2 for dashed
    edges: dict[str, tuple[float, int]]  # to the left, and 1 for a curb, 2 a guard rail, 3 grass
    camera: tuple[float, float]  # ahead of the rear axle, and above the road
    starts: float = 0  # the time of the first picture in the video
    signs_are: float = 1  # times as large as in a city
    no_lines: list[tuple[float, float]] = field(default_factory=list)  # from and to, on the road
    yellow: list[tuple[float, float]] = field(default_factory=list)
    other_side: tuple[float, ...] = ()  # the lines of the road beyond the guard rail
    bays: tuple[float, float] | None = None  # a car park: from and to
    place: tuple[float, float, float] | None = None  # to park beside the left edge: from, to, width
    fog: tuple[float, float] | None = None  # from and to, in seconds
    sun: float | None = None  # when the car drives towards the low sun


class Picture:
    """Areas in perspective. The camera looks straight ahead."""

    def __init__(self, haze: Color, sight: float) -> None:
        self.haze, self.sight = haze, sight
        self.points = np.empty(W * H, np.uint32)
        rows = np.arange(H)
        depth = np.where(rows >= HORIZON, ZOOM * 1.25 / np.maximum(rows - HORIZON, 0.5), 1e9)
        clear = np.exp(-depth / sight)[:, None]
        up = np.clip((HORIZON - rows) / HORIZON, 0, 1)[:, None] * min(1, sight / 400)
        ground = np.array(GRASS) * clear + np.array(haze) * (1 - clear)
        sky = np.array(SKY) * up + np.array(haze) * (1 - up)
        colors = np.where((rows >= HORIZON)[:, None], ground, sky).astype(np.uint32)
        packed = colors[:, 0] << 16 | colors[:, 1] << 8 | colors[:, 2]
        self.points.reshape(H, W)[:] = packed[:, None]

    def color(self, color: Color, depth: float, light: float = 1) -> int:
        clear = exp(-depth / self.sight)
        r, g, b = (
            int(min(c * light, 255) * clear + h * (1 - clear))
            for c, h in zip(color, self.haze, strict=True)
        )
        return r << 16 | g << 8 | b

    def flat(self, corners: list[tuple[float, float]], color: int) -> None:
        """A convex area with these corners, in points of the picture."""
        ys = [y for _, y in corners]
        top, end = max(ceil(min(ys) - 0.5), 0), min(ceil(max(ys) - 0.5), H)
        if end <= top:
            return
        left, right = [1e9] * (end - top), [-1e9] * (end - top)
        x0, y0 = corners[-1]
        for x1, y1 in corners:
            (xa, ya), (xb, yb) = ((x0, y0), (x1, y1)) if y0 < y1 else ((x1, y1), (x0, y0))
            first, last = max(ceil(ya - 0.5), top), min(ceil(yb - 0.5), end)
            if last > first:
                slope = (xb - xa) / (yb - ya)
                x = xa + (first + 0.5 - ya) * slope
                for row in range(first - top, last - top):
                    if x < left[row]:
                        left[row] = x
                    if x > right[row]:
                        right[row] = x
                    x += slope
            x0, y0 = x1, y1
        points, start = self.points, top * W
        for a, b in zip(left, right, strict=True):
            if b > 0 and a < W:
                points[start + max(int(a + 0.5), 0) : start + min(int(b + 0.5), W)] = color
            start += W

    def area(self, corners: list[Point], color: Color, eye: float, light: float = 1,
             one_side: bool = False) -> None:  # fmt: skip
        """An area in the world. With `one_side` only when its corners go around to the left, as
        seen from outside."""
        if min(p[0] for p in corners) < NEAR:
            corners = _before(corners)
            if len(corners) < 3:
                return
        seen = [(W / 2 - left / ahead * ZOOM, HORIZON + (eye - up) / ahead * ZOOM)
                for ahead, left, up in corners]  # fmt: skip
        xs = [x for x, _ in seen]
        if max(xs) < 0 or min(xs) > W:
            return
        if one_side:
            turns = 0.0
            x0, y0 = seen[-1]
            for x1, y1 in seen:
                turns += x0 * y1 - x1 * y0
                x0, y0 = x1, y1
            if turns >= 0:
                return
        depth = sum(p[0] for p in corners) / len(corners)
        self.flat(seen, self.color(color, depth, light))


def _before(corners: list[Point]) -> list[Point]:
    """The part of an area that is in front of the camera."""
    found = []
    a = corners[-1]
    for b in corners:
        if (a[0] >= NEAR) != (b[0] >= NEAR):
            k = (NEAR - a[0]) / (b[0] - a[0])
            found.append((NEAR, a[1] + k * (b[1] - a[1]), a[2] + k * (b[2] - a[2])))
        if b[0] >= NEAR:
            found.append(b)
        a = b
    return found


class Thing:
    """Something that stands at one place, and its parts in its own coordinates."""

    def __init__(self, picture: Picture, eye: float, ahead: float, left: float, turned: float):
        self.picture, self.eye = picture, eye
        self.ahead, self.left, self.turned = ahead, left, turned
        self.c, self.s = cos(turned), sin(turned)
        self.far = hypot(ahead, left)

    def at(self, x: float, y: float, z: float) -> Point:
        return self.ahead + x * self.c - y * self.s, self.left + x * self.s + y * self.c, z

    def area(self, corners: list[Point], color: Color, one_side: bool = False, light: float = 1):
        self.picture.area([self.at(*p) for p in corners], color, self.eye, light, one_side)

    def block(self, x: tuple, y: float, z: tuple, color: Color, top: tuple = (), slim: float = 1):
        """From and to along it, half its width, and from and to above the road. Its upper side can
        be from and to somewhere else, and so many times as wide."""
        (x0, x1), (z0, z1) = x, z
        (a, b), w = top or x, y * slim
        light = 0.86 + 0.14 * cos(self.turned - 0.9)
        rear = [(x0, y, z0), (x0, -y, z0), (a, -w, z1), (a, w, z1)]
        front = [(x1, -y, z0), (x1, y, z0), (b, w, z1), (b, -w, z1)]
        side = [(x1, y, z0), (x0, y, z0), (a, w, z1), (b, w, z1)]
        other = [(x0, -y, z0), (x1, -y, z0), (b, -w, z1), (a, -w, z1)]
        self.area(rear, color, True, light * 0.86)
        self.area(front, color, True, light * 0.92)
        self.area(side, color, True, light)
        self.area(other, color, True, light * 0.78)
        if self.eye > z1:
            self.area([(a, w, z1), (a, -w, z1), (b, -w, z1), (b, w, z1)], color, light=1.08)

    def disc(self, x: float, z: float, size: float, color: Color, y: float = 0, n: int = 10):
        """A wheel."""
        turns = [2 * pi * k / n for k in range(n)]
        self.area([(x + size * cos(a), y, z + size * sin(a)) for a in turns], color)

    def board(self, y: float, z: float, corners: list[tuple[float, float]], color: Color):
        """A flat area across it, such as on a sign: to its left, and up."""
        self.area([(0, y + a, z + b) for a, b in corners], color)


def _round(size: float, n: int = 14) -> list[tuple[float, float]]:
    return [(size * cos(2 * pi * (k + 0.5) / n), size * sin(2 * pi * (k + 0.5) / n))
            for k in range(n)]  # fmt: skip


def _square(wide: float, high: float) -> list[tuple[float, float]]:
    return [(-wide, -high), (wide, -high), (wide, high), (-wide, high)]


def _car(one: Thing, size: tuple, color: Color, brakes: bool) -> None:
    x, y = size[0] / 2, size[1] / 2
    one.block((-x + 0.1, x - 0.1), y * 0.94, (0.05, 0.4), BLACK)
    if one.far < 60:
        for at in (-x * 0.6, x * 0.62):
            for side in (-y, y):
                if (side > 0) == (one.c * one.left < one.s * one.ahead):
                    one.disc(at, 0.32, 0.32, BLACK, side)
    one.block((-x, x), y, (0.3, 0.88), color)
    cabin = (-x * 0.86, x * 0.42), (-x * 0.62, x * 0.08)
    one.block(cabin[0], y * 0.92, (0.88, 1.38), (54, 64, 74), cabin[1], 0.82)
    one.block(cabin[1], y * 0.76, (1.38, 1.45), color)
    for side in (-1, 1):  # its lamps
        wide = [(side * y * a) for a in (0.98, 0.62)]
        lamp = [(wide[0], 0.62), (wide[1], 0.62), (wide[1], 0.8), (wide[0], 0.8)]
        behind = one.c * one.ahead + one.s * one.left  # above 0: one sees its rear
        if behind > x:
            now = (255, 40, 30) if brakes else (132, 20, 22)
            one.area([(-x - 0.01, a, b) for a, b in lamp], now)
        elif behind < -x:
            one.area([(x + 0.01, a, b) for a, b in lamp], (252, 250, 226))
    if one.far < 45:
        for at in (-x - 0.02, x + 0.02):
            if (at < 0) == (one.c * one.ahead + one.s * one.left > 0):
                one.area([(at, a, b) for a, b in ((0.26, 0.42), (-0.26, 0.42), (-0.26, 0.53),
                                                  (0.26, 0.53))], WHITE)  # fmt: skip
    if brakes and one.c * one.ahead + one.s * one.left > x:
        high = [(-0.2, 1.3), (0.2, 1.3), (0.2, 1.35), (-0.2, 1.35)]
        one.area([(-x * 0.72, a, b) for a, b in high], (255, 40, 30))


def _truck(one: Thing, size: tuple, color: Color, brakes: bool) -> None:
    x, y = size[0] / 2, size[1] / 2
    cab = min(2.2, size[0] * 0.3)
    behind = one.c * one.ahead + one.s * one.left
    for part in ("load", "cab") if behind < 0 else ("cab", "load"):  # the closest one comes last
        if part == "cab":
            one.block((x - cab, x), y * 0.96, (0.4, 3.1), (120, 40, 38))
        else:
            one.block((-x + 0.2, x - cab), y * 0.9, (0.05, 0.95), BLACK)
            one.block((-x, x - cab - 0.3), y, (0.95, 3.6), color)
    glass = [(-y * 0.86, 1.8), (y * 0.86, 1.8), (y * 0.86, 2.7), (-y * 0.86, 2.7)]
    if behind < -x:
        one.area([(x + 0.01, a, b) for a, b in glass], (54, 64, 74))
    for side in (-1, 1):
        lamp = [(side * y * a, b) for a, b in ((0.95, 0.7), (0.7, 0.7), (0.7, 0.88), (0.95, 0.88))]
        if behind > x:
            now = (255, 40, 30) if brakes else (132, 20, 22)
            one.area([(-x - 0.01, a, b) for a, b in lamp], now)
        elif behind < -x:
            one.area([(x + 0.01, a, b) for a, b in lamp], (252, 250, 226))


def _person(one: Thing, coat: Color, way: float) -> None:
    step = 0.22 * sin(way * 4.2)  # the legs, by how far it has walked
    for swing in (step, -step):
        one.block((swing - 0.07, swing + 0.07), 0.08, (0, 0.85), (48, 52, 68), (-0.07, 0.07))
    one.block((-0.13, 0.13), 0.24, (0.82, 1.48), coat)
    one.block((-0.1, 0.1), 0.1, (1.52, 1.78), (206, 160, 132))


def _two_wheels(one: Thing, size: tuple, coat: Color, motor: bool, brakes: bool) -> None:
    x, r, wide = size[0] / 2, 0.32, 0.06 if motor else 0.025
    for at in (-x + r, x - r):
        for long, high in ((0.13, r), (0.27, 0.17)):
            one.block((at - long, at + long), wide, (r - high, r + high), BLACK)
        for side in (-wide, wide):
            one.disc(at, r, r, BLACK, side)
    one.block((-x + r, x - r), 0.16 if motor else 0.03, (0.4, 0.85), coat if motor else GREY)
    one.block((-0.35, 0.0), 0.2, (0.85, 1.42), coat, (-0.1, 0.15))
    one.block((0.0, 0.24), 0.11, (1.44, 1.7), WHITE if motor else (206, 160, 132))
    if one.c * one.ahead + one.s * one.left > 0:
        lamp = (255, 40, 30) if brakes or not motor else (150, 24, 24)
        one.area([(-x, a, b) for a, b in ((-0.08, 0.6), (0.08, 0.6), (0.08, 0.72), (-0.08, 0.72))],
                 lamp)  # fmt: skip


def _special(one: Thing, size: tuple, way: float, beacons: bool) -> None:
    """What a radar does not know: posts, deer, and what a truck has lost."""
    if size == DEER:
        brown = (126, 88, 58)
        for at in (-0.5, 0.4):
            swing = 0.2 * sin(way * 2 + at * 3)
            for side in (-0.12, 0.12):
                low = at + swing
                one.area([(at - 0.04, side, 0.7), (at + 0.04, side, 0.7), (low + 0.03, side, 0),
                          (low - 0.03, side, 0)], brown)  # fmt: skip
        one.block((-0.62, 0.5), 0.2, (0.65, 1.1), brown)
        one.block((0.42, 0.66), 0.08, (1.0, 1.42), brown, (0.6, 0.8))
        one.block((0.56, 0.95), 0.08, (1.38, 1.56), brown)
    elif size == LOST:
        one.block((-size[0] / 2, size[0] / 2), size[1] / 2, (0, 0.65), (172, 128, 78))
    elif beacons:  # as in roadworks
        for k in range(4):
            one.block((-0.03, 0.03), 0.12, (0.15 + k * 0.23, 0.38 + k * 0.23),
                      RED if k % 2 else WHITE)  # fmt: skip
        one.block((-0.2, 0.2), 0.2, (0, 0.15), BLACK)
    else:
        one.block((-0.05, 0.05), 0.07, (0, 1.0), WHITE)
        one.block((-0.052, 0.052), 0.072, (0.72, 0.88), BLACK)


def _train(one: Thing, size: tuple) -> None:
    x, y = size[0] / 2, size[1] / 2
    one.block((-x + 1, x - 1), y * 0.8, (0.2, 0.9), BLACK)
    one.block((-x, x), y, (0.9, 3.9), (196, 40, 44))
    for side in (-y - 0.01, y + 0.01):
        if (side > 0) == (one.c * one.left < one.s * one.ahead):
            for k in range(7):
                at = -x + 1.2 + k * 2.45
                one.area([(at, side, 2), (at + 1.8, side, 2), (at + 1.8, side, 3),
                          (at, side, 3)], (54, 64, 74))  # fmt: skip


def _text(one: Thing, z: float, text: str, high: float, color: Color) -> None:
    point = high / 5
    y = point * (4 * len(text) - 1) / 2  # the first one is on the left
    for c in text:
        for row, bits in enumerate(ROWS[c]):
            for column in range(3):
                if bits >> (2 - column) & 1:
                    left, up = y - (column + 0.5) * point, z + high / 2 - (row + 0.5) * point
                    one.board(left, up, _square(point / 2, point / 2), color)
        y -= 4 * point


def _sign(one: Thing, sign: tuple, size: float) -> None:
    _, side, kind, value, up, more, _ = sign
    r = 0.3 * size
    if up > 5:  # above the road
        one.board(0, up, _square(r * 1.35, r * 1.35), BLACK)
        if side == 0:  # what holds all of them
            one.area([(0.1, a, b) for a, b in ((-6, up + r), (10.6, up + r), (10.6, up + r + 0.3),
                                               (-6, up + r + 0.3))], STEEL)  # fmt: skip
            for at in (-5.9, 10.5):
                one.area([(0.1, at + a, b) for a, b in ((-0.1, 0), (0.1, 0), (0.1, up + r),
                                                        (-0.1, up + r))], STEEL)  # fmt: skip
    else:
        one.board(0, up / 2, _square(0.04, up / 2), GREY)
    if one.c * one.ahead + one.s * one.left < 0:  # from behind
        one.board(0, up, _round(r), GREY)
        return
    near = one.far < 45 * size
    if kind == 1:
        led = up > 5
        one.board(0, up, _round(r), RED)
        one.board(0, up, _round(r * 0.78), BLACK if led else WHITE)
        if near:
            _text(one, up, str(value), r * 0.72, WHITE if led else BLACK)
    elif kind in (2, 10):
        one.board(0, up, _round(r), BLACK)
        one.board(0, up, _round(r * 0.95), WHITE)
        if kind == 2 and near:
            _text(one, up, str(value), r * 0.72, GREY)
        w = r * 0.1
        one.board(0, up, [(r * 0.7 - w, -r * 0.7 - w), (r * 0.7 + w, -r * 0.7 + w),
                          (-r * 0.7 + w, r * 0.7 + w), (-r * 0.7 - w, r * 0.7 - w)],
                  BLACK)  # fmt: skip
    elif kind in (3, 9):  # it warns, or give way
        turned = 1 if kind == 3 else -1
        for k, color in ((1.5, RED), (0.95, WHITE)):
            corners = [(-r * k, -r * k * 0.58 * turned), (r * k, -r * k * 0.58 * turned),
                       (0, r * k * 1.15 * turned)]  # fmt: skip
            one.board(0, up, corners, color)
        if kind == 3 and near:
            one.board(0, up + r * 0.12, _square(r * 0.09, r * 0.3), BLACK)
            one.board(0, up - r * 0.33, _square(r * 0.09, r * 0.08), BLACK)
    elif kind == 4:
        one.board(0, up, _round(r), RED)
        one.board(0, up, _round(r * 0.78), WHITE)
        for at, color in ((r * 0.32, RED), (-r * 0.32, BLACK)):  # two cars
            one.board(at, up - r * 0.08, _square(r * 0.24, r * 0.13), color)
            one.board(at, up + r * 0.12, _square(r * 0.15, r * 0.1), color)
    elif kind == 5:
        one.board(0, up, _round(r), RED)
        one.board(0, up, _square(r * 0.7, r * 0.16), WHITE)
    elif kind == 6:
        for k, color in ((1.25, WHITE), (0.85, YELLOW)):
            one.board(0, up, [(0, -r * k), (r * k, 0), (0, r * k), (-r * k, 0)], color)
    elif kind == 7:
        one.board(0, up, _square(r, r), BLUE)
        one.board(0, up, [(-r * 0.75, -r * 0.6), (r * 0.75, -r * 0.6), (0, r * 0.75)], WHITE)
        one.board(0, up - r * 0.12, _square(r * 0.1, r * 0.35), BLACK)
    elif kind == 8:
        one.board(0, up, _round(r * 1.45, 8), WHITE)
        one.board(0, up, _round(r * 1.33, 8), RED)
        if near:
            _text(one, up, "STOP", r * 0.75, WHITE)
        else:
            one.board(0, up, _square(r * 0.95, r * 0.3), WHITE)
    if more:  # the small sign below it
        one.board(0, up - r * 2.1, _square(r * 1.05, r * 0.5), BLACK)
        one.board(0, up - r * 2.1, _square(r * 0.98, r * 0.43), WHITE)
        one.board(0, up - r * 2.1, _square(r * 0.6, r * 0.1), BLACK)


def _light(one: Thing, light: tuple, p: float) -> None:
    """The colors are red, yellow, green, and red and yellow, from 1 on."""
    _, _, (_, _, up), color, flashes, arrow, kind, _, high = light
    now = int(color(np.array(p)))
    if flashes and p % 1 > 0.5:
        now = 0
    r = high / 2
    one.board(0, (up - r) / 2, _square(0.05, (up - r) / 2), GREY)
    one.board(0, up, _square(r * (0.42 if kind == 1 else 0.6), r * 1.05), BLACK)
    if one.c * one.ahead + one.s * one.left < 0:
        return
    on = {0: "", 1: "r", 2: "y", 3: "g", 4: "ry"}[now]
    lamps = {1: "ryg", 2: "rg", 3: "y" if on == "y" else "r"}[kind]
    space = 2 * r / len(lamps)
    for k, c in enumerate(lamps):
        shown = {"r": (255, 52, 40), "y": (255, 196, 30), "g": (40, 235, 120)}[c]
        z, size = up + r - (k + 0.5) * space, min(space, 2 * r * 0.5) * 0.42
        lit = c in on
        if arrow and lit:
            to = {1: 1, 2: 0, 3: -1}[arrow]
            tip = [(size, 0), (-size * 0.7, size), (-size * 0.7, -size)]
            corners = [(a * to, b) for a, b in tip] if to else [(b, a) for a, b in tip]
            one.board(0, z, corners, shown)
        else:
            one.board(0, z, _round(size, 10), shown if lit else (58, 60, 62))


class Film:
    """Draws the pictures of one scene."""

    def __init__(self, scene: Scene) -> None:
        self.scene, self.step = scene, round(1 / RATE / 0.01)
        self.ways = [self._facts(x) for x in scene.others]
        edges = scene.edges
        self.right, self.left = edges["Right"][0], edges["Left"][0]
        # Where cars cross the road, there is a road. Trains have rails.
        self.streets = {}
        for one, facts in zip(scene.others, self.ways, strict=True):
            wheels = facts["kind"] in (CAR, TRUCK, BICYCLE, MOTORCYCLE)
            if facts["crosses"] is not None and wheels:
                i = facts["crosses"]
                h = one["heading"][i] % pi
                train = facts["size"] == TRAIN
                place = one["x"][i], one["y"][i], h
                self.streets[tuple(round(float(v), 1) for v in place), train] = place
        # Where people walk across: behind this sign, or before the light for them
        lights = [at - 2.0 for _, _, (at, *_), _, _, _, kind, *_ in scene.lights if kind == 2]
        signs = [at + 1.5 for at, _, kind, *_ in scene.signs if kind == 7]
        self.walks = lights + [x for x in signs if all(abs(x - y) > 25 for y in lights)]
        self.stops = [x - 2.4 for x in self.walks]
        self.gaps = [*scene.no_lines, *((x - 2.6, x + 2) for x in self.walks)]
        self.stops += [at - 0.9 for at, _, kind, *_ in scene.signs if kind in (8, 9)]
        self.lanes = self._lanes_to_park()

    def _lanes_to_park(self) -> list[tuple[float, float, float, float]]:
        """Cars that stand beyond the curb are in a lane for parking, and not on the pavement: from
        and to, and from the right to the left."""
        found = []
        for side, edge in ((-1, -self.right), (1, self.left)):
            if self.scene.edges["Left" if side > 0 else "Right"][1] != 1:
                continue
            at, wide = [], []
            for one, facts in zip(self.scene.others, self.ways, strict=True):
                if facts["kind"] not in (CAR, TRUCK) or "along" not in one:
                    continue
                if facts["crosses"] is not None:
                    continue
                n = len(self.scene.t)
                along, beside = (np.broadcast_to(one[k], n) for k in ("along", "side"))
                stands = facts["active"] & (np.abs(np.gradient(along)) < 1e-4)
                stands &= (beside * side > edge) & (beside * side < edge + 4)
                if self.scene.bays:
                    a, b = self.scene.bays
                    stands &= (along < a) | (along > b)
                if stands.any():
                    i, (length, width) = int(np.argmax(stands)), facts["size"]
                    at.append((float(along[i]) - length / 2 - 1, float(along[i]) + length / 2 + 1))
                    wide.append(abs(float(beside[i])) + width / 2 + 0.15)
            parts: list[list[float]] = []
            for a, b in sorted(at):
                crossing = parts and any(parts[-1][1] - 2 < y and x < a + 2 for x, y in self.gaps)
                if parts and a - parts[-1][1] < 26 and not crossing:
                    parts[-1][1] = max(b, parts[-1][1])
                else:
                    parts.append([a, b])
            for a, b in parts:
                sides = sorted((side * edge, side * max(wide)))
                found.append((a, b, *sides))
        return found

    @staticmethod
    def _facts(one: dict) -> dict:
        """The same words for all things, and what one sees of how they move."""
        n = len(one["x"])
        active = np.broadcast_to(np.asarray(one["active"]) > 0, n)
        kind = np.broadcast_to(one["class"] if "class" in one else one["kind"], n)
        if "size" in one:
            size = tuple(one["size"])
        else:
            i = int(np.argmax(active))
            size = float(one["length"][i]), float(one["width"][i])
        still = np.broadcast_to(one["parked"] if "parked" in one else one["still"], n)
        # A place in the list can hold several things, one after the other.
        dx, dy = (np.gradient(one[k], 0.01) for k in "xy")
        speed = np.hypot(dx, dy)
        speed = np.where(active & (speed < 60), speed, 0)
        soft = np.convolve(np.pad(speed, 15, mode="edge"), np.ones(31) / 31, "valid")
        crosses = (np.broadcast_to(one["crosses"], n) > 0) & active
        return {
            "active": active, "kind": int(kind[np.argmax(active)]), "kinds": kind, "size": size,
            "way": np.cumsum(speed) * 0.01,
            "brakes": ((np.gradient(soft, 0.01) < -0.8) | (soft < 0.05)) & ~still.astype(bool),
            "crosses": int(np.argmax(crosses)) if crosses.any() else None,
        }  # fmt: skip

    def pictures(self) -> Iterator[Picture]:
        for i in range(0, len(self.scene.t), self.step):
            yield self.picture(i)

    def picture(self, i: int) -> Picture:
        scene, p = self.scene, float(self.scene.t[i])
        x, y, h = (float(scene.own[k][i]) for k in ("x", "y", "heading"))
        self.eye = scene.camera[1]
        self.place = x + scene.camera[0] * cos(h), y + scene.camera[0] * sin(h), h
        sight, haze, thick = 900.0, HAZE, 0.0
        if scene.fog:
            a, b = scene.fog
            thick = float(np.interp(p, [a - 2, a + 1, b - 1, b + 2], [0, 1, 1, 0]))
            sight = exp((1 - thick) * np.log(900) + thick * np.log(28))
        if scene.sun is not None:
            low = float(np.interp(abs(p - scene.sun), [2.5, 4.5], [1, 0]))
            haze = tuple(a + low * (b - a) for a, b in zip(HAZE, SUNNY, strict=True))
            sight *= 1 - 0.88 * low
        self.now = Picture(haze, sight)
        if scene.sun is not None:
            self._sun(200 * thick)
        self._ground(float(scene.along[i]))
        self._stands(i, p)
        self._clock(i)
        return self.now

    def _to(self, x: float, y: float) -> tuple[float, float]:
        """Ahead of the camera, and to its left."""
        a, b, h = self.place
        c, s = cos(h), sin(h)
        return (x - a) * c + (y - b) * s, (y - b) * c - (x - a) * s

    def _on_road(self, along, side):
        """The same for places on the road."""
        way, xs, ys, turn = self.scene.road
        h = np.interp(along, way, turn)
        return (
            *self._to(np.interp(along, way, xs) - side * np.sin(h),
                      np.interp(along, way, ys) + side * np.cos(h)),
            h - self.place[2],
        )  # fmt: skip

    def _sun(self, far: float) -> None:
        turned = float(np.interp(self.scene.sun, self.scene.t, self.scene.own["heading"]))
        off = (turned - self.place[2] + pi) % (2 * pi) - pi
        if abs(off) < 0.9:
            x, y = W / 2 - ZOOM * sin(off) / cos(off), HORIZON - 62 * FINER
            shine = (24, (253, 236, 196)), (16, (255, 246, 222)), (10, (255, 255, 250))
            for size, color in shine:
                corners = [(x + a, y + b) for a, b in _round(size * FINER, 24)]
                self.now.flat(corners, self.now.color(color, far))

    def _strip(self, along: np.ndarray, right: float, left: float, color: Color,
               only=None, tone: bool = False, thin: bool = False) -> None:  # fmt: skip
        """A part of the ground, along the road. `only` says for each piece whether it is there."""
        x, y, _ = self._on_road(along, right)
        a, b, _ = self._on_road(along, left)
        there = (np.maximum(x[1:], x[:-1]) > NEAR) | (np.maximum(a[1:], a[:-1]) > NEAR)
        if only is not None:
            there &= only
        if thin:  # a line is never thinner than a point
            middle, half = (y + b) / 2, np.maximum((left - right) / 2, x / ZOOM * 0.55)
            y, b = middle - half, middle + half
        x, y, a, b = (v.tolist() for v in (x, y, a, b))
        for k in np.flatnonzero(there)[::-1].tolist():
            light = 1.03 if tone and int(along[k] // 8) % 2 else 1
            corners = [(x[k], y[k], 0), (x[k + 1], y[k + 1], 0), (a[k + 1], b[k + 1], 0),
                       (a[k], b[k], 0)]  # fmt: skip
            self.now.area(corners, color, self.eye, light)

    def _ground(self, here: float) -> None:
        scene, right, left = self.scene, self.right, self.left
        start = here // 8 * 8 - 32
        along = np.append(start + np.arange(0, 104, 2), start + np.arange(104, 104 + FAR, 8))
        middle = (along[1:] + along[:-1]) / 2
        free = np.zeros(len(middle), bool)  # of lines
        for a, b in scene.no_lines:
            free |= (middle > a) & (middle < b)
        curb = 1 in (scene.edges["Right"][1], scene.edges["Left"][1])
        if curb:  # with a pavement
            self._strip(along, right - 5.5, right, PAVED, ~free, True)
            if scene.edges["Left"][1] == 1:
                self._strip(along, left, left + 5.5, PAVED, ~free, True)
            for a, b, *sides in self.lanes:
                if a < start + 104 + FAR and b > start:
                    self._strip(np.linspace(a, b, int((b - a) / 4) + 2), *sides, ASPHALT)
        for (_, train), (x, y, h) in self.streets.items():
            self._street(x, y, h, train)
        if scene.other_side:
            first, *_, last = scene.other_side
            self._strip(along, first - 0.6, last + 2, ASPHALT, None, True)
            for side in scene.other_side:
                dashed = side not in (first, last)
                self._line(along, here, side, dashed, WHITE, None)
        self._strip(along, right, left, ASPHALT, None, True)
        if scene.place:
            self._strip(np.linspace(*scene.place[:2], 4), left, left + scene.place[2], PAVED)
        if scene.bays:
            self._bays(along, middle)
        if curb:
            self._strip(along, right - 0.12, right, STEEL, ~free, thin=True)
            if scene.edges["Left"][1] == 1:
                self._strip(along, left, left + 0.12, STEEL, ~free, thin=True)
        for side, kind in scene.lines:
            self._line(along, here, side, kind == 2, WHITE, self.gaps, scene.yellow)
        near = lambda at: here - 10 < at < here + 90  # noqa: E731
        for at in filter(near, self.walks):
            for k in range(int((left - right) / 1.0)):
                side = right + 0.5 + k
                self._strip(np.array([at - 1.6, at + 1.6]), side - 0.25, side + 0.25, WHITE)
        own = [x for x, _ in scene.lines if x < 0]
        middle = [x for x, _ in scene.lines if x > 0]
        for at in filter(near, self.stops):
            self._strip(np.array([at - 0.2, at + 0.2]), max(own), min(middle), WHITE)

    def _line(self, along, here: float, side: float, dashed: bool, color: Color, gaps, yellow=()):
        at = along
        if dashed:  # 4 m of each 12 m
            first = here // 12 * 12 - 24
            at = np.sort(np.concatenate([first + 12 * np.arange(14) + k for k in (0, 2, 4)]))
        middle = (at[1:] + at[:-1]) / 2
        there = middle < here + 150
        if dashed:
            there &= middle % 12 < 4
        for a, b in gaps or ():
            there &= (middle < a) | (middle > b)
        other = np.zeros(len(middle), bool)
        for a, b in yellow:
            other |= (middle > a) & (middle < b)
        for color, those in ((color, there & ~other), (YELLOW, there & other)):  # noqa: B020
            if those.any():
                self._strip(at, side - 0.07, side + 0.07, color, those, thin=True)

    def _bays(self, along: np.ndarray, middle: np.ndarray) -> None:
        """The places of a car park, on both sides."""
        a, b = self.scene.bays
        self._strip(along, -10, 12, ASPHALT, (middle > a) & (middle < b), True)
        first = float(self.scene.along[0])
        for right, left, off in ((-7.6, -2.5, 1.35), (5.0, 10.1, 2.15)):
            for at in first + 2.7 * np.arange(-11, 16) + off:
                if a < at < b:
                    self._strip(np.array([at - 0.05, at + 0.05]), right, left, WHITE)

    def _street(self, x: float, y: float, h: float, train: bool) -> None:
        """A road that crosses, or rails."""
        far = hypot(*self._to(x, y))
        if far > 130:
            return
        at = np.arange(-64, 65, 8.0)
        parts = [(-1.7, 1.7, BALLAST), (-0.8, -0.7, STEEL), (0.7, 0.8, STEEL)]
        for right, left, color in parts if train else [(-2.3, 2.3, ASPHALT)]:
            (a, b), (c, d) = (
                self._to(x + at * cos(h) - side * sin(h), y + at * sin(h) + side * cos(h))
                for side in (right, left)
            )
            for k in range(len(at) - 1):
                corners = [(a[k], b[k], 0), (a[k + 1], b[k + 1], 0), (c[k + 1], d[k + 1], 0),
                           (c[k], d[k], 0)]  # fmt: skip
                self.now.area(corners, color, self.eye)

    def _stands(self, i: int, p: float) -> None:
        """All that stands above the ground. What is behind a guard rail is drawn before it."""
        scene, found = self.scene, []
        here = float(scene.along[i])
        sides = {name: self.scene.edges[name][1] == 2 for name in ("Left", "Right")}

        def add(ahead, left, turned, draw, side=None, size=(0.2, 0.2)) -> None:
            length = abs(size[0] * cos(turned)) + abs(size[1] * sin(turned))
            if ahead + length / 2 < NEAR or ahead > FAR or abs(left) > 8 + 1.1 * max(ahead, 8):
                return
            behind = side is not None and (
                (sides["Left"] and side > self.left) or (sides["Right"] and side < self.right)
            )
            wide = abs(size[0] * sin(turned)) + abs(size[1] * cos(turned))
            close = hypot(max(ahead - length / 2, 0), max(abs(left) - wide / 2, 0))
            one = Thing(self.now, self.eye, float(ahead), float(left), float(turned))
            found.append((not behind, -close, len(found), one, draw))

        for n, (one, facts) in enumerate(zip(scene.others, self.ways, strict=True)):
            if not facts["active"][i]:
                continue
            ahead, left = self._to(one["x"][i], one["y"][i])
            if -12 < ahead < FAR:
                side = None if facts["crosses"] is not None else float(one["side"][i])
                size = facts["size"]
                if "size" not in one:  # a place in the list of the main ones
                    size = float(one["length"][i]), float(one["width"][i])
                turned = one["heading"][i] - self.place[2]
                add(ahead, left, turned, self._one(n, facts, i, size), side, size)
        for sign in scene.signs:
            if -5 < sign[0] - here < FAR:
                draw = lambda x, sign=sign: _sign(  # noqa: E731
                    x, sign, 2 if sign[4] > 5 else scene.signs_are
                )
                add(*map(float, self._on_road(sign[0], sign[1])), draw, sign[1])
        for light in scene.lights:
            at, side, _ = light[2]
            if -5 < at - here < 130:
                add(*map(float, self._on_road(at, side)),
                    lambda x, light=light: _light(x, light, p), side)  # fmt: skip
        found.sort(key=lambda x: x[:3])
        rails = [name for name, there in sides.items() if there]
        for inside, _, _, one, draw in found:
            if inside:
                while rails:
                    self._rail(here, scene.edges[rails.pop()][0])
            draw(one)
        while rails:
            self._rail(here, scene.edges[rails.pop()][0])

    def _one(self, n: int, facts: dict, i: int, size: tuple):
        kind, way = int(facts["kinds"][i]), float(facts["way"][i])
        brakes = bool(facts["brakes"][i])
        if size == TRAIN:
            return lambda one: _train(one, size)
        if kind == CAR:
            return lambda one: _car(one, size, CARS[n * 5 % len(CARS)], brakes)
        if kind == TRUCK:
            return lambda one: _truck(one, size, TRUCKS[n % len(TRUCKS)], brakes)
        if kind == PEDESTRIAN:
            return lambda one: _person(one, COATS[n % len(COATS)], way)
        if kind in (BICYCLE, MOTORCYCLE):
            color, motor = COATS[n % len(COATS)], kind == MOTORCYCLE
            return lambda one: _two_wheels(one, size, color, motor, brakes)
        assert kind == POST
        return lambda one: _special(one, size, way, bool(self.scene.yellow))

    def _rail(self, here: float, side: float) -> None:
        at = here // 4 * 4 - 8 + 4 * np.arange(38)
        x, y, _ = self._on_road(at, side)
        x, y = x.tolist(), y.tolist()
        for k in range(len(at) - 2, -1, -1):
            a, b = (x[k], y[k]), (x[k + 1], y[k + 1])
            if max(a[0], b[0]) < NEAR:
                continue
            if a[0] < 60:
                post = [(a[0], a[1] - 0.05, 0), (a[0], a[1] + 0.05, 0), (a[0], a[1] + 0.05, 0.6),
                        (a[0], a[1] - 0.05, 0.6)]  # fmt: skip
                self.now.area(post, GREY, self.eye, 0.8)
            for z0, z1, light in ((0.45, 0.6, 0.9), (0.6, 0.76, 1.08)):
                self.now.area([(*a, z0), (*b, z0), (*b, z1), (*a, z1)], STEEL, self.eye, light)

    def _clock(self, i: int) -> None:
        """The time of the video and the speed, as cameras for cars write them into the picture."""
        time = self.scene.starts + float(self.scene.t[i])
        speed = f"{abs(float(self.scene.own['speed'][i])) * 3.6:.0f} km/h"
        size, points = 3 * FINER, self.now.points.reshape(H, W)
        points[H - 9 * size :, : 66 * size] = 0x1E2024
        for text, x in ((f"{time:.1f}s", 2), (speed, 34)):
            for n, c in enumerate(text):
                for row, bits in enumerate(ROWS[c]):
                    for column in range(3):
                        if bits >> (2 - column) & 1:
                            y0, x0 = H - (7 - row) * size, (x + n * 4 + column) * size
                            points[y0 : y0 + size, x0 : x0 + size] = 0xFFFFFF


def write_video(path: Path, *scenes: Scene) -> None:
    """One video of these scenes, one after the other. The name says which format it gets."""
    form = ["-f", "rawvideo", "-pix_fmt", "bgr0", "-s", f"{W}x{H}", "-r", str(RATE)]
    command = [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", *form, "-i", "-"]
    command += ["-vf", f"scale={WIDTH}:{HEIGHT}:flags=area", "-pix_fmt", "yuv420p"]
    command += [*CODECS[path.suffix], str(path)]
    with subprocess.Popen(command, stdin=subprocess.PIPE) as process:
        for scene in scenes:
            for picture in Film(scene).pictures():
                process.stdin.write(picture.points.tobytes())
        process.stdin.close()
        if process.wait():
            raise RuntimeError(f"ffmpeg could not write {path.name}.")
