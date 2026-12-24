"""Everything around the road of the vehicle sample, for a radar that sends 32 objects.

Cars in both lanes, a queue at the traffic light, parked cars, people on the pavement, cyclists and
posts. All of it is invented. Each thing keeps its place in the list and its ID as long as the
radar sees it. Then the place is free for the next one.
"""

import numpy as np

# As in the DBC file. A post is "Unknown"
CAR, TRUCK, PEDESTRIAN, BICYCLE, MOTORCYCLE, POST = 1, 2, 3, 4, 5, 0
SIZES = {CAR: (4.4, 1.8), TRUCK: (10.0, 2.5), PEDESTRIAN: (0.5, 0.5), BICYCLE: (1.8, 0.6),
         MOTORCYCLE: (2.1, 0.8),
         POST: (0.2, 0.2)}  # fmt: skip
FIRST_ID = 20  # the smaller ones belong to the main objects
RANGE, HALF = 120, 60  # m, and degrees to each side
STEP = 5  # samples of 10 ms between two messages


class Road:
    """Places along the road, at the moments `p`."""

    def __init__(self, p: np.ndarray, road: tuple, way: np.ndarray, own: dict) -> None:
        self.p, self.way, self.own = p, way, own
        self.at, self.xs, self.ys, self.turn = road

    def thing(
        self, kind: int, along, side, against=False, active=True, still=False, **more
    ) -> dict:
        along = np.broadcast_to(np.asarray(along, float), self.p.shape)
        h = np.interp(along, self.at, self.turn)
        x = np.interp(along, self.at, self.xs) - side * np.sin(h)
        y = np.interp(along, self.at, self.ys) + side * np.cos(h)
        moves = not still and len(self.p) > 1
        return {
            "along": along, "x": x, "y": y, "heading": h + (np.pi if against else 0),
            "vx": np.gradient(x, self.p) if moves else np.zeros(len(x)),
            "vy": np.gradient(y, self.p) if moves else np.zeros(len(x)),
            "kind": kind, "still": still, "against": against,
            "side": np.broadcast_to(np.asarray(side, float), self.p.shape),
            "active": np.broadcast_to(active, self.p.shape) & (along > 0),
            "size": SIZES[kind], "crosses": False,
        } | more  # fmt: skip

    def crossing(self, kind: int, along: float, ahead, side, to_left: bool, **more) -> dict:
        """Moves across the road. `ahead` is straight on from `along`, where the road can turn."""
        h, x, y = (float(np.interp(along, self.at, v)) for v in (self.turn, self.xs, self.ys))
        side = np.broadcast_to(np.asarray(side, float), self.p.shape)
        x, y = x + ahead * np.cos(h) - side * np.sin(h), y + ahead * np.sin(h) + side * np.cos(h)
        one = self.thing(kind, along, side, **more)
        return one | {
            "x": x, "y": y, "heading": np.full(len(x), h + (np.pi / 2 if to_left else -np.pi / 2)),
            "vx": np.gradient(x, self.p), "vy": np.gradient(y, self.p), "crosses": True,
        }  # fmt: skip

    def alone(self, one: dict) -> np.ndarray:
        """When it is not on another part of the road, which comes back in curves."""
        some = slice(None, None, 50)
        x, y, along = one["x"][some], one["y"][some], one["along"][some]
        far = np.abs(self.at[None, ::20] - along[:, None]) > 25
        apart = np.hypot(self.xs[None, ::20] - x[:, None], self.ys[None, ::20] - y[:, None])
        return np.repeat(~(far & (apart < 8)).any(axis=1), 50)[: len(self.p)]

    def missed(self, one: dict) -> bool:
        """The own car never touches it."""
        c, s = np.cos(self.own["heading"]), np.sin(self.own["heading"])  # from its middle
        dx, dy = one["x"] - self.own["x"] - 1.4 * c, one["y"] - self.own["y"] - 1.4 * s
        length, width = one["size"]
        near = (np.abs(dx * c + dy * s) < 2.7 + length / 2) & (
            np.abs(dy * c - dx * s) < 1.2 + width / 2
        )
        return not (near & one["active"]).any()


def things(road: Road, end: float) -> list[dict]:
    """The car stops at `end`, at the traffic light."""
    p, way = road.p, road.way
    speed = road.own["speed"]
    found = []

    def oncoming(when, gap, pace):
        return np.interp(when, p, way) + gap - pace * (p - when)

    for k in (1, 2, 3):  # ahead of the car ahead. They drive on when the car becomes slower
        gap = (14 + speed) + k * (10 + speed)
        along = np.where(p < 55, way + gap, np.interp(55, p, way + gap) + 15 * (p - 55))
        found.append(road.thing(CAR, along, 0, active=(p > 5) & (p < 80)))
    for when, gap, pace, until, more in ((14, 220, 9, 44, 4), (43, 200, 8, 64, 3)):
        for k in range(1, more + 1):
            active = (p > when) & (p < until)
            along = oncoming(when, gap + 27 * k, pace)
            found.append(road.thing(CAR, along, 3.5, True, active))
    # Waits at the light on the other side of the road
    found += [road.thing(CAR, end + 23 + 7 * k, 3.5, True) for k in range(4)]

    blind = (p > 86) & (p < 92)  # the radar sees nothing
    last = end + 115
    beside = [
        *(road.thing(CAR, a, -7.4, still=True) for a in np.arange(12, last, 11.5)),
        *(road.thing(POST, a, 6.6, still=True) for a in np.arange(5, last, 22)),
        *(
            road.thing(PEDESTRIAN, a + (1.3 if k % 2 else -1.2) * p, side + (k % 2) * 1.5)
            for side, start, gap in ((-10.2, 20, 22), (10.2, 9, 17))
            for k, a in enumerate(np.arange(start, last, gap))
        ),
    ]
    beside = [x for x in beside if road.alone(x).all()]
    for a in np.arange(30, last, 75):  # rides over the crossing, and is not seen there
        one = road.thing(BICYCLE, a + 4.5 * p, 8.2)
        beside.append(one | {"active": one["active"] & road.alone(one)})
    found += [x for x in beside if road.missed(x)]
    return [x | {"active": x["active"] & ~blind} for x in found]


def into_places(
    all_things: list[dict], own: dict, places: int, k: int = 0, sensor: dict | None = None
) -> list[dict[str, np.ndarray]]:
    """The list of the radar in round `k`, or of another sensor. When there is no place for all, the
    closest of the new things come first."""
    n = len(own["x"])
    names = "x y heading vx vy class length width id active parked against side crosses".split()
    found = [{k: np.zeros(n) for k in names} for _ in range(places)]
    c, s = np.cos(own["heading"]), np.sin(own["heading"])
    seen, far = [], []
    for one in all_things:
        dx, dy = one["x"] - own["x"], one["y"] - own["y"]
        x, y = dx * c + dy * s - 3.65, dy * c - dx * s
        distance = np.hypot(x, y)
        ahead = x - one["size"][0] / 2
        inside = (ahead > 0) & (distance < RANGE) & (np.abs(y) < np.tan(np.radians(HALF)) * x)
        if sensor:
            x, y = x + 3.65 - sensor["x"], y - sensor["y"]
            to = np.angle(np.exp(1j * (np.arctan2(y, x) - np.radians(sensor["yaw"]))))
            distance = np.hypot(x, y)
            inside = (distance < sensor["range"]) & (np.abs(to) < np.radians(sensor["half"]))
        seen.append(one["active"] & inside)
        far.append(distance)

    number = FIRST_ID + 118 * (k % 2)
    in_place: list[tuple[int, int, int] | None] = [None] * places  # which one, from when, its ID

    def leave(place: int, until: int) -> None:
        i, start, own_id = in_place[place]
        one, part, to = all_things[i], slice(start, until), found[place]
        for name in ("x", "y", "heading", "vx", "vy", "side"):
            to[name][part] = one[name][part]
        to["class"][part], to["id"][part], to["active"][part] = one["kind"], own_id, 1
        to["length"][part], to["width"][part] = one["size"]
        to["parked"][part], to["against"][part] = one["still"], one["against"]
        to["crosses"][part] = one["crosses"]
        in_place[place] = None

    for i in range(0, n, STEP):
        for place, here in enumerate(in_place):
            if here and not seen[here[0]][i]:
                leave(place, i)
        inside = {here[0] for here in in_place if here}
        free = [place for place, here in enumerate(in_place) if here is None]
        new = [j for j in range(len(all_things)) if seen[j][i] and j not in inside]
        new.sort(key=lambda j: far[j][i])  # noqa: B023
        for place, j in zip(free, new, strict=False):
            in_place[place] = (j, i, number)
            number = FIRST_ID if number == 255 else number + 1
    for place, here in enumerate(in_place):
        if here:
            leave(place, n)
    return found


def hidden(objects: list[dict[str, np.ndarray]]) -> list[np.ndarray]:
    """How much of each object is behind a closer one: 0 is nothing, 1 a part, 2 most of it."""
    names = ("ahead", "left", "turned", "length", "width", "valid")
    ahead, left, turned, length, width, valid = (np.array([x[k] for x in objects]) for k in names)
    far, to = np.hypot(ahead - 3.65, left), np.arctan2(left, ahead - 3.65)
    seen_from = np.radians(turned) - to
    wide = np.abs(length * np.sin(seen_from)) + np.abs(width * np.cos(seen_from))
    half = np.arctan(wide / 2 / np.maximum(far, 0.1))
    found = []
    for i in range(len(objects)):
        both = np.minimum(to + half, to[i] + half[i]) - np.maximum(to - half, to[i] - half[i])
        part = np.where((valid > 0) & (far < far[i]), both, 0).max(axis=0) / np.maximum(
            2 * half[i], 1e-6
        )
        found.append(np.select([valid[i] == 0, part > 0.7, part > 0.1], [0, 2, 1], 0))
    return found


def packed(message, values: dict[str, np.ndarray]) -> list[bytes]:
    """The data of many frames at once. No signal crosses a limit of 8 bytes."""
    parts = np.zeros((len(next(iter(values.values()))), 3), "<u8")
    for x in message.signals:
        low, high = (-(1 << x.length - 1), (1 << x.length - 1) - 1) if x.is_signed else (
            0, (1 << x.length) - 1)  # fmt: skip
        v = (np.asarray(values[x.name], float) - float(x.offset)) / float(x.scale)
        raw = np.round(v).clip(low, high).astype("int64").astype("uint64")
        raw &= np.uint64((1 << x.length) - 1)
        parts[:, x.start // 64] |= raw << np.uint64(x.start % 64)
    data = parts.tobytes()
    return [data[i : i + message.length] for i in range(0, len(data), 24)]
