"""What the radars and the camera of the samples can see: how far, and past the others.

The numbers are not those of one product, but they have the size that data sheets of front radars
name: a target of 1 m² up to 70 m within 45° and up to 10 m at 60°, and one of 10 m² up to 250 m
straight ahead. A target that reflects less must be closer: the distance goes with the fourth root.

- Cars and trucks hide what is behind them. A camera looks over a car, but not over a truck.
- A radar also sees the car ahead of the car ahead, because its waves go through below the first
  one. That is only so for what drives, and not below a truck.
- A new object needs some cycles until it is in the list. When it gets lost, the sensor guesses for
  a moment where it is.
"""

import numpy as np

# As in the DBC file, and as in `samples_traffic`: unknown, car, truck, pedestrian, bicycle,
# motorcycle
RCS = np.array([0.0, 10, 25, -5, 2, 5])  # dBsm, how much each kind reflects
HEIGHTS = np.array([1.0, 1.5, 3.6, 1.8, 1.7, 1.4])  # m
CAR, TRUCK = 1, 2
STEP = 5  # samples of 10 ms between two messages
RANGE = 120  # m, more is not in the list of the front radar
FRONT = {"name": "Radar", "x": 3.65, "y": 0.0, "z": 0.2, "yaw": 0.0, "range": RANGE, "half": 60}
AXLE = 0.32  # m above the road. The heights of the sensors are from there
MARGIN = 6  # dB. What reflects changes all the time, and the radar should see it in most cycles
# Degrees from straight ahead, m where the front radar still sees 1 m², and m that it looks at most
WIDE = np.array([(0, 140, 250), (9, 140, 250), (10, 70, 70), (45, 70, 70), (60, 10, 20)], float).T
# The camera needs about 25 pixels for people. It finds cars and trucks with fewer
CAMERA_SEES = np.array([40.0, 80, 80, 55, 60, 65])  # m
BEGINS, STAYS = 0.35, 0.2  # the share that must be in sight for a new object, and for a known one
CYCLES = 3  # until something new is in the list
GUESSES = 0.5  # s, how long a sensor goes on without seeing the object
ACROSS, UP = np.linspace(-0.9, 0.9, 7), np.array([0.15, 0.4, 0.65, 0.9])  # rays to each object
BELOW = np.radians(12)  # how far a car may be turned for the waves to go through below it


def _numbers(all_things: list[dict], now: slice) -> dict[str, np.ndarray]:
    """One row for each thing, one column for each message."""
    n = len(all_things[0]["x"][now])

    def rows(name, of):
        return np.array([np.broadcast_to(np.asarray(of(x), float), len(x["x"]))[now]
                         for x in all_things]).reshape(-1, n)  # fmt: skip

    found = {k: rows(k, lambda x, k=k: x[k]) for k in ("x", "y", "heading", "active")}
    found["kind"] = rows("kind", lambda x: x["class"] if "class" in x else x["kind"]).astype(int)
    found["length"] = rows("length", lambda x: x["length"] if "length" in x else x["size"][0])
    found["width"] = rows("width", lambda x: x["width"] if "width" in x else x["size"][1])
    found["still"] = rows("still", lambda x: x["parked"] if "parked" in x else x["still"])
    found["top"] = HEIGHTS[found["kind"]]
    found["bottom"] = np.zeros_like(found["top"])
    return found


def _first(mask: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The rows that are set in each column come first. Only as many as there are at most."""
    order = np.argsort(~mask, axis=0, kind="stable")[: mask.sum(axis=0).max(initial=0)]
    return order, np.take_along_axis(mask, order, axis=0)


def open_share(
    targets: dict, blockers: dict, own: dict, sensor: dict, wanted: np.ndarray, same: bool
) -> tuple[np.ndarray, np.ndarray]:
    """How much of each target the sensor sees. The second one is with the way below one car.

    The `targets` and the `blockers` are the same ones if `same` is set. Only for what is `wanted`.
    """
    c, s = np.cos(own["heading"]), np.sin(own["heading"])
    sx, sy = (
        own["x"] + sensor["x"] * c - sensor["y"] * s,
        own["y"] + sensor["x"] * s + sensor["y"] * c,
    )
    height = sensor["z"] + AXLE

    def seen_from(x):
        dx, dy = x["x"] - sx, x["y"] - sy
        return np.hypot(dx, dy), np.arctan2(dy, dx)

    def half(x, to):  # how wide it looks, to each side of its middle
        turned = x["heading"] - to
        return (np.abs(x["length"] * np.sin(turned)) + np.abs(x["width"] * np.cos(turned))) / 2

    far, to = seen_from(targets)
    wide = half(targets, to)
    b_far, b_to = seen_from(blockers)
    size = np.hypot(blockers["length"], blockers["width"]) / 2
    can_hide = (blockers["active"] > 0) & np.isin(blockers["kind"], (CAR, TRUCK))
    # First only those that can be between the sensor and a target at this moment
    can_hide &= b_far - size < np.where(wanted, far, 0).max(axis=0, initial=0)
    (i, there), (b, hides) = _first(wanted), _first(can_hide)
    k = np.arange(far.shape[1])
    i, there, b, hides = i[:, None], there[:, None], b[None], hides[None]
    seems = np.arcsin(np.clip(size / np.maximum(b_far, 0.1), 0, 1))
    apart = np.abs((b_to[b, k] - to[i, k] + np.pi) % (2 * np.pi) - np.pi)
    near = there & hides & (b_far[b, k] - size[b, k] < far[i, k])
    near &= apart < np.arctan2(wide[i, k], far[i, k]) + seems[b, k]
    if same:
        near &= i != b
    ti, bi, k = np.nonzero(near)
    i, b = i[ti, 0, k], b[0, bi, k]

    # From the sensor to points of the target, in the coordinates of the box that can be between.
    # A ray is x = sensor + u * way with u from 0 to 1.
    side = (ACROSS[None, :] * wide[i, k][:, None])[:, :, None]
    top, bottom = targets["top"][i, k], targets["bottom"][i, k]
    ends = (bottom[:, None] + UP[None, :] * (top - bottom)[:, None])[:, None, :]
    look = to[i, k][:, None, None]
    way_x = far[i, k][:, None, None] * np.cos(look) - side * np.sin(look)
    way_y = far[i, k][:, None, None] * np.sin(look) + side * np.cos(look)
    h = blockers["heading"][b, k][:, None, None]
    from_x = (sx[k] - blockers["x"][b, k])[:, None, None]
    from_y = (sy[k] - blockers["y"][b, k])[:, None, None]
    enters, leaves = np.zeros(way_x.shape), np.full(way_x.shape, 0.999)
    for a, reach in ((h, "length"), (h + np.pi / 2, "width")):
        start = from_x * np.cos(a) + from_y * np.sin(a)
        way = way_x * np.cos(a) + way_y * np.sin(a)
        way = np.where(np.abs(way) < 1e-9, 1e-9, way)
        limit = blockers[reach][b, k][:, None, None] / 2
        one, two = (-limit - start) / way, (limit - start) / way
        enters = np.maximum(enters, np.minimum(one, two))
        leaves = np.minimum(leaves, np.maximum(one, two))
    lowest = height + np.where(ends > height, enters, leaves) * (ends - height)
    stops = (enters < leaves) & (lowest < blockers["top"][b, k][:, None, None])
    rays = len(ACROSS) * len(UP)
    bits = (stops.reshape(len(i), rays) << np.arange(rays)).sum(axis=1)

    # Below one car that drives in the direction in which the radar looks
    turned = np.abs(np.sin(blockers["heading"][b, k] - to[i, k])) < np.sin(BELOW)
    below = turned & (blockers["kind"][b, k] == CAR) & (blockers["still"][b, k] == 0)
    below &= (targets["still"][i, k] == 0) & np.isin(targets["kind"][i, k], (CAR, TRUCK))
    all_bits, others = np.zeros((2, *far.shape), np.int64)
    cars = np.zeros(far.shape, int)
    np.bitwise_or.at(all_bits, (i, k), bits)
    np.bitwise_or.at(others, (i[~below], k[~below]), bits[~below])
    np.add.at(cars, (i[below], k[below]), bits[below] > 0)
    share = 1 - np.bitwise_count(all_bits) / rays
    around = np.where(cars == 1, 1 - np.bitwise_count(others) / rays, share)
    return share, around


def in_reach(things: dict, own: dict, sensor: dict) -> np.ndarray:
    """What is close enough, and where the sensor looks."""
    c, s = np.cos(own["heading"]), np.sin(own["heading"])
    dx, dy = things["x"] - own["x"], things["y"] - own["y"]
    x, y = dx * c + dy * s - sensor["x"], dy * c - dx * s - sensor["y"]
    far = np.hypot(x, y)
    to = np.abs(np.degrees(np.angle(np.exp(1j * (np.arctan2(y, x) - np.radians(sensor["yaw"]))))))
    weaker = 10 ** ((RCS[things["kind"]] - MARGIN) / 40)
    if sensor["name"] == "Cam":
        limit = np.minimum(sensor["range"], CAMERA_SEES[things["kind"]])
    elif sensor["name"] == FRONT["name"]:
        limit = np.minimum(np.interp(to, WIDE[0], WIDE[1]) * weaker, np.interp(to, *WIDE[[0, 2]]))
        limit = np.minimum(limit, sensor["range"])
        far = np.where(x - things["length"] / 2 > 0, far, np.inf)  # nothing beside the bumper
    else:  # the range of a corner radar is for a car
        limit = sensor["range"] * np.minimum(weaker / 10 ** ((RCS[CAR] - MARGIN) / 40), 1)
    return (things["active"] > 0) & (far < limit) & (to < sensor["half"])


def sight(
    all_things: list[dict], own: dict, sensor: dict = FRONT, still: bool = True
) -> list[dict[str, np.ndarray]]:
    """When each thing is in the list of the sensor, for how many seconds it has only been
    `guessed`, and how much of it is `hidden`: 0 is nothing, 1 a part, 2 most of it. What stands can
    be left out. It still hides others."""
    n, now = len(own["x"]), slice(None, None, STEP)
    if not all_things:
        return []
    things = _numbers(all_things, now)
    here = {k: own[k][now] for k in ("x", "y", "heading")}
    inside = in_reach(things, here, sensor)
    if not still:
        inside &= things["still"] == 0
    share, around = open_share(things, things, here, sensor, inside, same=True)
    if sensor["name"] == "Cam":
        around = share  # light does not go through below a car
    seen, known = inside & (around >= BEGINS), inside & (around >= STAYS)
    there, lost = np.zeros((2, *inside.shape))
    cycles, is_there, since = np.zeros((3, len(all_things)))
    for k in range(inside.shape[1]):
        cycles = np.where(seen[:, k], cycles + 1, 0)
        since = np.where(known[:, k], 0, since + STEP * 0.01)
        goes_on = (is_there > 0) & inside[:, k] & (since < GUESSES)
        is_there = goes_on | (cycles >= CYCLES) | (seen[:, k] & (k < CYCLES))
        there[:, k], lost[:, k] = is_there, since * is_there
    hidden = np.select([share > 0.9, share > BEGINS], [0, 1], 2)

    def whole(x):
        return np.repeat(x, STEP)[:n]

    return [
        {"seen": whole(there[j]) > 0, "guessed": whole(lost[j]), "hidden": whole(hidden[j])}
        for j in range(len(all_things))
    ]


def in_picture(boards: list[tuple], road: tuple, all_things: list[dict], own: dict, camera: dict):
    """For each sign or light, when no truck is in front of it. They are given as how far along the
    road, how far to the left, and how high above it."""
    n, now = len(own["x"]), slice(None, None, STEP)
    if not boards or not all_things:
        return [np.ones(n, bool) for _ in boards]
    at, side, up = np.array(boards, float).T[:, :, None]
    way, xs, ys, turn = road
    here = {k: own[k][now] for k in ("x", "y", "heading")}
    h = np.interp(at, way, turn)
    whole = np.ones((1, len(here["x"])))
    signs = {
        "x": (np.interp(at, way, xs) - side * np.sin(h)) * whole,
        "y": (np.interp(at, way, ys) + side * np.cos(h)) * whole,
        "heading": h * whole, "length": 0.1 * whole + 0 * h, "width": 0.6 * whole + 0 * h,
        "bottom": (up - 0.3) * whole, "top": (up + 0.3) * whole,
        "still": whole + 0 * h, "kind": np.zeros((len(at), whole.shape[1]), int),
    }  # fmt: skip
    near = np.hypot(signs["x"] - here["x"], signs["y"] - here["y"]) < 110
    share, _ = open_share(signs, _numbers(all_things, now), here, camera, near, same=False)
    return [np.repeat(x >= BEGINS, STEP)[:n] for x in share]
