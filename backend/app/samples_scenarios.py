"""More drives for the vehicle view: on a motorway, in a city, on a country road,
through roadworks, and in a car park.

They have the same messages as the vehicle sample, so the same DBC file and mapping fit to them.
Everything is invented. Each drive is a list of what the car and the others do at which second.
"""

import os
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from itertools import pairwise
from pathlib import Path

import numpy as np

from app import samples_car, samples_ecu, samples_functions, samples_sensors, samples_video
from app.samples import (
    BUMPER,
    CAMERA,
    MORE,
    OBJECTS,
    WHEELBASE,
    Moment,
    _measured,
    by_rear,
    closest,
    held_on,
    seen_by,
    softly,
    vehicle_lamps,
    vehicle_wheels,
    write_drive,
)
from app.samples_sight import AXLE, RANGE
from app.samples_traffic import (
    BICYCLE,
    CAR,
    MOTORCYCLE,
    PEDESTRIAN,
    POST,
    SIZES,
    TRUCK,
    Road,
    into_places,
)

START = 250.0  # m of road behind the car when the recording begins
HALF_WIDTH = 0.9  # m of the car
SOLID, DASHED = 1, 2
CURB, RAIL, GRASS = 1, 2, 3
RED, YELLOW, GREEN, RED_YELLOW = 1, 2, 3, 4
LEFT_ARROW = 1
OWN, LEFT, RIGHT, ALL = 1, 2, 3, 5  # lanes
CAMERA_SAYS, MAP_SAYS = 1, 2  # where the speed limit comes from
NO_VALUE = 255  # of a sign
Time = tuple[float, float]  # from and to, in seconds


@dataclass
class Scenario:
    """The road has the middle of the first own lane as its line. Left is positive."""

    speed: list[Time]  # m/s along the road, from this second on. It changes evenly between them
    side: list[Time]  # m to the left. It changes smoothly
    lines: list[tuple[float, int]]  # from the right to the left, with their types
    edges: dict[str, tuple[float, int]]
    bends: Callable[[Trip], list[tuple]]  # where, degrees to the left, radius, length of its ends
    others: Callable[[Trip], list[dict]]
    signs: Callable[[Trip], list[tuple]]
    limits: list[tuple[float, int, int]]  # from this second on: km/h, and where it comes from
    lights: Callable[[Trip], list[tuple]] = lambda _: []
    no_lines: Callable[[Trip], list[tuple]] = lambda _: []  # from and to, such as crossings
    faults: list[tuple[str, float, float]] = field(default_factory=list)  # which, from and to
    lamps: dict[str, list[Time]] = field(default_factory=dict)  # which, and from and to
    does: samples_functions.Plan = field(default_factory=samples_functions.Plan)
    car: samples_car.Car = field(default_factory=samples_car.Car)
    yellow: Callable[[Trip], list[tuple]] = lambda _: []  # from and to, where the lines are yellow
    # For a car park, where no road says how the car drives: how far the front wheels are turned (in
    # degrees), from this second on. After that it stays in its lane. It begins at this place, as
    # metres ahead and to the left, and degrees.
    wheels: list[Time] = field(default_factory=list)
    starts: tuple[float, float, float] = (0, 0, 0)
    gears: list[tuple[float, int]] = field(default_factory=lambda: [(0, 1)])
    seconds: float = 120
    seen: float = 60  # m, how far the camera sees signs
    reach: float = 45  # m, and lines
    signs_are: float = 1  # times as large as in a city


def smooth(t: np.ndarray, points: list[Time]) -> np.ndarray:
    """From point to point without a jerk."""
    at, v = np.array(points, float).T
    k = np.clip(np.searchsorted(at, t, side="right") - 1, 0, len(at) - 2)
    x = np.clip((t - at[k]) / (at[k + 1] - at[k]), 0, 1)
    return v[k] + (v[k + 1] - v[k]) * x**3 * (10 - 15 * x + 6 * x**2)


class Trip:
    """A scenario, calculated for every 10 ms: the road, the own car, and all others."""

    def __init__(self, plan: Scenario) -> None:
        self.plan = plan
        self.t = t = np.arange(0, plan.seconds, 0.01)
        pace = softly(np.interp(t, *np.array(plan.speed, float).T))
        # Nobody holds the speed or the lane exactly.
        pace = pace + 0.1 * np.clip(pace / 10 - 0.5, 0, 1) * (np.sin(t * 0.9) + np.sin(t * 0.37))
        self.along = START + np.cumsum(pace) * 0.01
        self.side = smooth(t, plan.side)
        if plan.wheels:
            self._park(pace)
        else:
            way = self.along
            self.side = self.side + 0.06 * np.sin(way / 14) + 0.05 * np.sin(way / 9 + 1)
        self.road = self._road(plan.bends(self))
        self.own = self._own_parks(pace) if plan.wheels else self._own(pace)
        self.places = Road(t, self.road, self.along, self.own)
        self.no_lines, self.yellow = plan.no_lines(self), plan.yellow(self)
        self.camera = samples_sensors.Camera(
            CAMERA["x"], CAMERA["z"], self.road, plan.signs(self), plan.lights(self), plan.seen,
            plan.signs_are,
        )  # fmt: skip
        self.others = [x for x in plan.others(self) if x["active"].any()]
        self.camera.look(self.others, self.own)
        self.leaves = self._leaves()

    def _park(self, pace: np.ndarray) -> None:
        """The way of a car that is steered by hand, on a straight road."""
        plan, t = self.plan, self.t
        by_hand = np.radians(np.interp(t, *np.array(plan.wheels, float).T))
        x, y, h = START + plan.starts[0], plan.starts[1], np.radians(plan.starts[2])
        free = [(a[0], b[0]) for a, b in pairwise(plan.wheels) if a[1] == b[1] == 0]
        lane = np.any([(t >= a) & (t < b) & (pace > 0.5) for a, b in free], axis=0)
        places, now = np.zeros((len(t), 4)), 0.0
        for i, v in enumerate(pace):
            wanted = by_hand[i]
            if lane[i]:  # looks to a point some metres ahead in its lane
                aim = np.arctan2(self.side[i] - y, 6) - h
                wanted = np.clip(np.arctan(2 * WHEELBASE * np.sin(aim) / 6), -0.6, 0.6)
            now += np.clip(wanted - now, -0.0065, 0.0065) if abs(v) > 0.02 or not lane[i] else 0
            h += v * np.tan(now) / WHEELBASE * 0.01
            x, y = x + v * np.cos(h) * 0.01, y + v * np.sin(h) * 0.01
            places[i] = x, y, h, now
        self.along, self.side, self.turned, self.steers = places.T

    def _own_parks(self, pace: np.ndarray) -> dict[str, np.ndarray]:
        plan = self.plan
        since = np.array([when for when, _ in plan.gears])
        gear = np.array([x for _, x in plan.gears])[np.searchsorted(since, self.t, "right") - 1]
        accel = np.gradient(np.abs(pace), self.t)
        return {
            "speed": pace, "wheels": self.steers, "heading": self.turned, "off": self.turned,
            "yaw_rate": pace * np.tan(self.steers) / WHEELBASE,
            "brake": held_on((accel < -0.4) | (np.abs(pace) < 0.01)) & (gear != 0), "gear": gear,
            "x": np.interp(self.along, *self.road[:2]), "y": self.side,
        }  # fmt: skip

    def brakes(self) -> dict[str, np.ndarray]:
        """Who brakes, and with which pressure."""
        t, does = self.t, self.plan.does
        found = {"pedal": samples_functions.pedal(t, self.own, does),
                 "emergency": samples_functions.emergency(t, does)}  # fmt: skip
        helps = samples_functions.helped(t, does)
        return found | samples_car.pressures(t, self.own | found, helps, self.plan.car.electric)

    def at_time(self, when: float) -> float:
        """How far the car is on the road at this second."""
        return float(np.interp(when, self.t, self.along))

    def follow(self, when: float, gap: float, points: list[Time]) -> np.ndarray:
        """The way of another one with these speeds, which is `gap` ahead of the car at `when`."""
        way = np.cumsum(np.interp(self.t, *np.array(points, float).T)) * 0.01
        return way - np.interp(when, self.t, way) + self.at_time(when) + gap

    def between(self, *when: float) -> np.ndarray:
        return (self.t >= when[0]) & (self.t < when[1])

    def fault(self, name: str) -> np.ndarray:
        return np.any([self.between(0, 0)] + [
            self.between(*when) for one, *when in self.plan.faults if one == name
        ], axis=0)  # fmt: skip

    def _road(self, bends: list[tuple]) -> tuple[np.ndarray, ...]:
        way = np.arange(0, self.along[-1] + 400, 0.25)
        bent = np.zeros(len(way))
        for start, degrees, radius, ends in bends:
            whole = np.radians(abs(degrees)) * radius + ends  # as long as it needs for the angle
            shape = [start, start + ends, start + whole - ends, start + whole]
            assert shape[1] < shape[2], "The ends are too long for this bend"
            bent += np.sign(degrees) * np.interp(way, shape, [0, 1 / radius, 1 / radius, 0])
        turn = np.cumsum(bent) * 0.25
        return way, np.cumsum(np.cos(turn)) * 0.25, np.cumsum(np.sin(turn)) * 0.25, turn

    def _own(self, pace: np.ndarray) -> dict[str, np.ndarray]:
        """The car looks to where it drives, so it also turns when it changes the lane."""
        turn, x, y = (np.interp(self.along, self.road[0], self.road[k]) for k in (3, 1, 2))
        bend = np.interp(self.along, self.road[0], np.gradient(self.road[3], self.road[0]))
        forward, sideways = pace * (1 - bend * self.side), np.gradient(self.side, self.t)
        speed = np.hypot(forward, sideways)
        moves = speed > 0.3
        # The car and its front wheels stay turned as they are while it stands.
        first = int(np.argmax(moves))
        last = np.maximum.accumulate(np.where(moves, np.arange(len(speed)), first))
        heading = turn + np.arctan2(sideways, np.maximum(forward, 0.01))[last]
        yaw_rate = np.gradient(heading, self.t) * moves
        yaw_rate[:3], yaw_rate[-3:] = yaw_rate[3], yaw_rate[-4]  # no change is known before that
        wheels = softly(np.arctan(WHEELBASE * yaw_rate / np.maximum(speed, 0.3))[last], 0.15)
        accel = np.gradient(speed, self.t)
        return {
            "speed": speed, "wheels": wheels, "yaw_rate": yaw_rate, "heading": heading,
            "brake": held_on((accel < -0.8) | (speed < 0.01)), "gear": np.ones(len(speed)),
            "x": x - self.side * np.sin(turn), "y": y + self.side * np.cos(turn),
            "off": heading - turn,
        }  # fmt: skip

    def _leaves(self) -> dict[float, tuple[np.ndarray, ...]]:
        """For each line: whether the front is on it, and the seconds until it is."""
        front = self.side + BUMPER * np.sin(self.own["off"])
        moves = np.gradient(front, self.t)
        found = {}
        for offset, _ in self.plan.lines:
            to = offset - front
            left = np.maximum(np.abs(to) - HALF_WIDTH, 0)
            closer = moves * np.sign(to)
            time = np.where(closer > 0.1, left / np.maximum(closer, 0.1), samples_sensors.NO_TIME)
            on_it = left == 0
            found[offset] = on_it, np.where(on_it, 0, np.minimum(time, samples_sensors.NO_TIME))
        self.front = front
        return found

    def _lanes(self, i: int) -> tuple[dict, dict]:
        """The lines from the own lane, and whether the car leaves it."""
        lines, front = self.plan.lines, self.front[i]
        first = sum(offset <= front for offset, _ in lines)  # on the left
        found, leaves = {}, {}
        for name, k in (("Left", first), ("Right", first - 1), ("NextLeft", first + 1),
                        ("NextRight", first - 2)):  # fmt: skip
            if not 0 <= k < len(lines):
                continue
            # The lane beside this line, on the side of the own one
            other = k - 1 if "Left" in name else k + 1
            width = abs(lines[k][0] - lines[other][0]) if 0 <= other < len(lines) else 0
            found[name] = *lines[k], width
            if name in ("Left", "Right"):
                on_it, time = (x[i] for x in self.leaves[lines[k][0]])
                leaves[name] = int(on_it), (1 if name == "Left" else 2) * int(on_it), float(time)
        return found, leaves

    def at(self, i: int) -> Moment:
        p, plan = self.t[i], self.plan
        is_now = {name: True for name, start, end in plan.faults if start <= p < end}
        starting, blocked = is_now.get("camera starting", False), is_now.get("blocked", False)
        failed = is_now.get("camera failed", False)
        nothing, dirty = starting or blocked or failed, is_now.get("dirty", False)
        on_road = not any(a < self.along[i] + BUMPER < b for a, b in self.no_lines) and not nothing
        ends = [a - self.along[i] - BUMPER for a, _ in self.no_lines]  # the lines, at a crossing
        ends = [max(x, 2) for x in ends if x > 0]
        own = self.own["x"][i], self.own["y"][i], self.own["heading"][i]
        lines, leaves = self._lanes(i) if on_road else ({}, {})
        state = 0 if starting else 2 if dirty else 1
        yaw, pitch = (0.35 + np.degrees(self._turned()[i]), 1.9 if is_now.get("bumped") else -0.15)
        return Moment(
            road=self.road,
            along=self.along[i] + BUMPER,
            signs={} if nothing else self.camera.signs(own, i),
            lights={} if nothing else self.camera.lights(own, p, i),
            lines=lines,
            edges=plan.edges if on_road else {},
            limit=[(v, source) for start, v, source in plan.limits if start <= p][-1],
            radar={
                "Radar_Blind": int(is_now.get("blind", False)),
                "Radar_Fail": int(is_now.get("failed", False)),
                "Radar_Starting": int(is_now.get("radar starting", False)),
                "Radar_AziOutOfSpec": int(yaw > 2), "Radar_OrientYaw": yaw,
                "Radar_ElevOutOfSpec": int(pitch > 1.5), "Radar_OrientPitch": pitch,
            },
            camera={
                "Cam_SensorState": 3 if blocked or failed else state, "Cam_Blocked": int(blocked),
                "Cam_Starting": int(starting), "Cam_Fail": int(failed),
                "Cam_ObjectStatus": 2 if blocked or failed else state,
                "Cam_LaneStatus": state if on_road or starting else 3,
            },
            weak=dirty,
            reach=min([plan.reach, *ends]),
            leaves=leaves,
            color=2 if any(a < self.along[i] + BUMPER < b for a, b in self.yellow) else 1,
        )  # fmt: skip

    def _turned(self) -> np.ndarray:
        """How far the radar is turned from where it should look, in rad."""
        return np.radians(2.6) * self.fault("bumped")

    def radar(self) -> list[dict]:
        off = self.fault("blind") | self.fault("failed") | self.fault("radar starting")
        seen = [x | {"active": x["active"] & ~off} for x in self.others]
        places = into_places(seen, self.own, samples_sensors.OBJECTS)
        found = _measured(self.t, self.own, places, RANGE)
        c, s = np.cos(self._turned()), np.sin(self._turned())
        ahead = np.full(len(self.t), np.inf)
        off_road = 4
        lines = np.array([offset for offset, _ in self.plan.lines])
        lane_of = np.searchsorted(lines, self.side)
        for x in found:
            lane = np.searchsorted(lines, x["side"])
            beside = (lane == 0) | (lane == len(lines))
            x |= {
                "lane": np.select(
                    [beside, lane == lane_of, lane > lane_of], [off_road, OWN, LEFT], RIGHT
                ),
                "leads": (x["valid"] > 0) & (lane == lane_of) & (x["class"] != POST)
                & (x["against"] == 0) & (x["crosses"] == 0) & (len(lines) > 0),
            }  # fmt: skip
            # What it takes for straight on is not where the car drives.
            for name in ("distance", "speed"):
                a, b = x[f"{name}_x"], x[f"{name}_y"]
                x[f"{name}_x"], x[f"{name}_y"] = a * c + b * s, b * c - a * s
            x["turned"] = np.degrees(
                np.angle(np.exp(1j * (np.radians(x["turned"]) - self._turned())))
            )
            ahead = np.where(x["leads"], np.minimum(ahead, x["distance_x"]), ahead)
        for x in found:
            x["selected"] = x["leads"] & (x["distance_x"] == ahead)
        return found

    def functions(self, lamps: dict, radar: list[dict], more: dict) -> dict[str, dict]:
        """What the functions of the car do. They need the sensors."""
        moves = np.gradient(self.front, self.t)
        close = [on_it | (time < 0.3) for on_it, time in self.leaves.values()]
        leaves = {"Left": np.any(close, axis=0) & (moves > 0.1),
                  "Right": np.any(close, axis=0) & (moves < -0.1)}  # fmt: skip
        faults = {
            "blind": self.fault("blind") | self.fault("bumped") | self.fault("radar starting"),
            "failed": self.fault("failed"),
            "camera": self.fault("blocked") | self.fault("camera starting"),
            "camera failed": self.fault("camera failed"), "rear": self.fault("rear"),
        }  # fmt: skip
        opens = {
            side: np.any([self.between(*when) for door in doors
                          for when in self.plan.car.doors.get(door, [(0, 0)])], axis=0)
            for side, doors in (("Left", ("DoorFL_Open", "DoorRL_Open")),
                                ("Right", ("DoorFR_Open", "DoorRR_Open")))
        }  # fmt: skip
        return samples_functions.functions(
            self.t, self.own, self.plan.does, lamps, radar, by_rear(more), leaves, faults,
            closest(self.t, self.own, self.others), opens,
        )  # fmt: skip

    def seen_by_others(self) -> dict[str, list[dict]]:
        """The camera and the corner radars have short lists, so only for what moves."""
        off = self.fault("blocked") | self.fault("camera starting") | self.fault("camera failed")
        found = {}
        for sensor in MORE:
            seen = self.others
            if sensor is CAMERA:
                seen = [x | {"active": x["active"] & ~off} for x in seen]
            elif sensor["name"] in ("CrRL", "CrRR"):
                seen = [x | {"active": x["active"] & ~self.fault("rear")} for x in seen]
            places = into_places(seen, self.own, OBJECTS, sensor=sensor)
            there = _measured(self.t, self.own, places, RANGE)
            found[sensor["name"]] = [seen_by(sensor, x, self.t) for x in there]
        return found


# In a city: a car or a van that is parked, and how many of them are like this
VAN = (5.4, 2.0)
PARKED = [((4.4, 1.8), 4), ((3.8, 1.68), 4), ((4.7, 1.83), 4), ((4.5, 1.85), 3), (VAN, 1)]
# What stands there. The size says what it is.
TREE, LAMP, BIN, BOX = (0.3, 0.3), (0.2, 0.21), (0.5, 0.5), (0.92, 0.43)


def followed(trip: Trip, distance: float = 3.5, seconds: float = 1.8) -> np.ndarray:
    """The way of a car ahead that ACC follows: so many metres, and the time gap that is set."""
    way = trip.along + BUMPER + SIZES[CAR][0] / 2 + distance
    return np.maximum.accumulate(way + seconds * np.gradient(trip.along, trip.t))


def beside(road: Road, kind: int, where, side: float, against: bool = False) -> list[dict]:
    """Things that stand beside the road, or on it."""
    return [road.thing(kind, a, side, against, still=True) for a in where]


# On a motorway with three lanes


def _motorway_others(trip: Trip) -> list[dict]:
    road, t, side = trip.places, trip.t, 3.75
    found = []
    # The truck that the car overtakes, and the car that comes from behind before that
    truck = trip.follow(14, 48, [(0, 22.5), (62, 22.5), (70, 3), (80, 3), (92, 20)])
    found.append(road.thing(TRUCK, truck, 0, size=(16.0, 2.55)))
    passing = trip.follow(11, -1, [(0, 33), (20, 33), (24, 42), (75, 42)])
    found.append(road.thing(CAR, passing, smooth(t, [(0, side), (19, side), (23, 2 * side)]),
                            active=t < 50))  # fmt: skip
    # Changes into the own lane just ahead. Then it is the last one in the traffic jam
    cuts_in = trip.follow(39, 29, [(0, 28.5), (42, 28.5), (45, 31.2), (56, 31.2)])
    cuts_in = np.where(t < 55.5, cuts_in, followed(trip))
    drives_on = trip.follow(79, 0, [(0, 3), (79.5, 3), (89, 22)]) - trip.at_time(79)
    cuts_in = np.where(t < 79, cuts_in, float(np.interp(79, t, cuts_in)) + drives_on)
    found.append(road.thing(CAR, cuts_in, smooth(t, [(0, side), (37, side), (40.5, 0)]),
                            active=t > 15))  # fmt: skip
    for when in (3, 25, 45):
        fast = trip.follow(when, 0, [(0, 41), (75, 41)])
        found.append(road.thing(CAR, fast, 2 * side, active=t < 57))
    late = trip.follow(109, 0, [(0, 38), (120, 38)])
    found.append(road.thing(CAR, late, 2 * side, active=t > 95))
    slower = [x for x in trip.plan.speed if x[0] <= 82] + [(97, 20)]
    behind = trip.follow(75, -14, slower)
    found.append(road.thing(CAR, behind, 0, active=t > 55))
    # The traffic jam. It ends at the front first.
    last = float(np.interp(66, t, cuts_in))
    for lane, start, count in ((0, last + 9, 8), (1, last - 26, 11), (2, last - 20, 11)):
        for k in range(count):
            kind = TRUCK if lane == 0 and k % 3 == 1 else CAR
            place = start + k * 10.5 + (5 * (k > 1) + 5 * (k > 4)) * (lane == 0)
            begins, pace = (79.5, 74, 74)[lane] - (place - last) / 8, (22, 33, 36)[lane]
            way = trip.follow(66, 0, [(0, 3), (begins, 3), (begins + pace / 2 - 1.5, pace)])
            along, y = way - trip.at_time(66) + place, lane * side
            if lane == 0 and k == 1:  # drives around a car that has broken down
                y = smooth(t, [(0, 0), (100.5, 0), (103.5, side), (109, side), (112.5, 0)])
                broken = float(np.interp(107, t, along))
                found.append(road.thing(CAR, broken, -3.15))
            found.append(road.thing(kind, along, y, active=t > 45))
    rides = trip.follow(71, 0, [(0, 9), (80, 9), (90, 36)])  # between the lanes
    found.append(road.thing(MOTORCYCLE, rides, 1.95, active=t > 60))
    # The other side
    end = trip.along[-1] + 34 * trip.plan.seconds
    for k, start in enumerate(np.arange(300, end, 95)):
        kind = TRUCK if k % 4 == 2 else CAR
        found.append(road.thing(kind, start - 33 * t, 18.75 if k % 4 == 2 else 15, True))
    return found + beside(road, POST, np.arange(25, trip.along[-1] + 200, 50), -5.0)


def _motorway_signs(trip: Trip) -> list[tuple]:
    def gantry(when: float, value: int) -> list[tuple]:
        lanes = (0, OWN), (3.75, LEFT), (7.5, LEFT)
        return [(trip.at_time(when), y, 1, value, 5.6, 0, lane) for y, lane in lanes]

    return [
        (trip.at_time(5), -5.4, 10, NO_VALUE, 2.4, 0, ALL),
        (trip.at_time(22), -5.4, 4, 0, 2.4, 4, ALL),
        (trip.at_time(36), -5.4, 1, 120, 2.4, 0, ALL),
        *gantry(50, 100),
        (trip.at_time(55), -5.4, 3, 0, 2.4, 1, ALL),
        *gantry(59, 80),
        (trip.at_time(92), -5.4, 10, NO_VALUE, 2.4, 0, ALL),
        (trip.at_time(100), -5.4, 3, 0, 2.4, 1, ALL),
    ]


MOTORWAY = Scenario(
    speed=[(0, 30.5), (5, 30.5), (9, 23), (14, 23), (20, 34), (31, 34), (38.5, 33), (41.5, 26),
           (46, 29), (57, 29), (59, 25), (66, 3), (81.3, 3), (90.8, 22), (92, 22),
           (97, 28), (102.3, 29), (105.3, 22), (112.5, 22), (118, 33)],
    side=[(0, 0), (14, 0), (18.5, 3.75), (28, 3.75), (32.5, 0), (48, 0), (52, 1.5), (54, 0),
          (94, 0), (98.5, 3.75), (120, 3.75)],
    lines=[(-1.875, SOLID), (1.875, DASHED), (5.625, DASHED), (9.375, SOLID)],
    edges={"Left": (10.4, RAIL), "Right": (-4.4, RAIL)},
    bends=lambda trip: [(START + 150, 14, 1400, 60), (START + 900, -18, 1200, 60),
                        (trip.at_time(95), 16, 1300, 60)],
    others=_motorway_others,
    signs=_motorway_signs,
    limits=[(0, 0, 0), (36, 120, CAMERA_SAYS), (50, 100, CAMERA_SAYS), (59, 80, CAMERA_SAYS),
            (92, 0, 0)],
    # It leaves the lane at 50 s without a signal. At the end of the traffic jam, it warns others.
    lamps={"left": [(12, 18), (92.5, 98)], "right": [(26.5, 32)], "hazard": [(60, 68)],
           "low": [(0, 120)]},
    does=samples_functions.MOTORWAY,
    car=samples_car.MOTORWAY,
    seen=95,
    reach=80,
    signs_are=samples_sensors.FASTER,
)  # fmt: skip


# In a city


def _city_others(trip: Trip) -> list[dict]:
    road, t = trip.places, trip.t
    first, crossing, light, last = (trip.at_time(x) for x in (0, 13, 28, 77))
    second = _second_light(trip)
    found = []
    # On the road that crosses at the stop sign: kind, ahead, second in the middle, m/s, to the left
    for at, kind, ahead, when, pace, to_left in (
        (first, CAR, 12, 1.2, 9, False), (first, TRUCK, 15.5, 2.6, 8, True),
        (light, CAR, 23, 29, 9, False), (light, CAR, 23, 31.5, 9, False),
        (light, CAR, 26.3, 29.8, 9, True), (light, MOTORCYCLE, 26.3, 32.3, 10, True),
        (last, CAR, 12, 76, 8, False), (last, CAR, 15.5, 78, 8, True),
        (second, CAR, 15, 112.5, 9, False), (second, TRUCK, 18.5, 113.5, 8, True),
        (second, CAR, 18.5, 115.8, 9, True), (second, BICYCLE, 13, 115, 5, False),
    ):  # fmt: skip
        side = pace * (t - when) * (1 if to_left else -1)
        seen = np.abs(side) < 50
        found.append(road.crossing(kind, at, ahead, side, to_left, active=seen))
    # Two children on the pedestrian crossing, and two people in front of each red light
    for at, when, pace, waits in ((crossing, 12, 1.5, 5), (crossing, 12, 1.5, 6),
                                  (light, 28.5, 1.4, 5), (light, 28.5, 1.4, 6.2),
                                  (second, 112.5, 1.6, 5), (second, 112.5, 1.6, 6.2)):  # fmt: skip
        side = np.clip(pace * (t - when) - waits, -waits, 12 - waits)
        found.append(road.crossing(PEDESTRIAN, at, 6.7, side, True, active=np.abs(t - when) < 9))
    # Wait on the other side for the green light
    for at, ahead, start, end in ((light, 40, 20, 44), (second, 30, 100, 120)):
        h = float(np.interp(at, trip.road[0], trip.road[3]))
        active = trip.between(start, end)
        waits = road.crossing(CAR, at, ahead, 3.3, True, active=active, against=True)
        found.append(waits | {"heading": np.full(len(t), h + np.pi), "crosses": False})
    found.append(road.thing(BICYCLE, trip.follow(49.5, 1.4, [(0, 4.2), (70, 4.2), (74, 0)]), -1.1,
                            active=t > 40))  # fmt: skip
    for when in (6, 9, 21, 23.4, 55, 57.5, 65.8, 68, 70, 72, 82.8, 85.5, 88, 91.5, 93.2, 106,
                 107.9):  # fmt: skip
        near = trip.at_time(when) - 7.5 * (t - when)
        found.append(road.thing(CAR, near, 3.3, True, active=np.abs(t - when) < 4.5))
    # Runs onto the road between two parked cars
    child = trip.at_time(61) + BUMPER + 1.9
    side = np.clip(3 * (t - 60.3), -4.6, 6.5)
    found.append(road.crossing(PEDESTRIAN, child, 0, side, True, active=trip.between(57.5, 67)))
    # Stands in the own lane, because somebody brings a parcel
    found.append(road.thing(TRUCK, trip.at_time(92) + BUMPER + 17, -1.4))
    # Leaves its place at the side of the road just in front of the car, then waits at the light
    leaves = trip.follow(113.5, 8.9, [(0, 0), (102.5, 0), (106, 9), (109, 9), (113, 0), (118.5, 0),
                                      (120, 3)])  # fmt: skip
    found.append(road.thing(CAR, leaves, smooth(t, [(0, -4.7), (102.5, -4.7), (105.5, 0),
                                                    (120, 0)])))  # fmt: skip
    free = [(START - 5, START + 30), (crossing - 2, crossing + 14), (light - 5, light + 52),
            (last - 5, last + 30), (second - 5, second + 28)]  # fmt: skip

    def allowed(where: np.ndarray) -> list[float]:
        return [a for a in where if not any(x < a < y for x, y in free)]

    end = trip.along[-1] + 90
    parked = _city_street(road, allowed, end, (child, leaves[0]))
    r = np.random.default_rng(3)
    for k, a in enumerate(allowed(np.cumsum(r.uniform(8, 26, 90)) + 185)):
        if a < end:
            pace, side = r.uniform(1.0, 1.5) * (1 if k % 3 else -1), (-7.6 if k % 2 else 9.1)
            way = a + pace * t  # walks over the crossings, and is not seen there
            away = ~np.any([(way > x) & (way < y) for x, y in free], axis=0)
            parked.append(road.thing(PEDESTRIAN, way, side + r.uniform(-0.6, 0.6), active=away))
    return found + [x for x in parked if road.alone(x).all() and road.missed(x)]


def _city_street(road: Road, allowed: Callable, end: float, taken: tuple) -> list[dict]:
    """What stands beside the road. The cars are in lanes for parking, 2.1 m wide, and not on the
    pavement. After a few places there is a tree, and many places are free. On the pavement, close
    to the curb, there are street lamps, bins, and boxes with cables."""
    r, found = np.random.default_rng(12), []
    child, leaves = taken

    def put(kind: int, at: float, side: float, size=None, against=False) -> None:
        if allowed([at]):
            more = {"size": size} if size else {}
            found.append(road.thing(kind, at, side, against, still=True, **more))

    for middle, curb, first, chance in ((-4.7, -6.35, 181, 0.45), (6.2, 7.9, 186, 0.36)):
        right, at, last = middle < 0, first, None
        while at < end:
            many = int(r.integers(3, 6))  # places from tree to tree
            for k in range(many):
                here = at + 3 + 6 * k + r.uniform(-0.45, 0.45)
                if right and (abs(here - child) < 8 or -7 < here - leaves < 16):
                    continue
                if r.random() < chance:
                    kinds = [k for k in range(len(PARKED)) if k != last]
                    last = int(r.choice(kinds, p=_share(kinds)))
                    size = PARKED[last][0]
                    kind = TRUCK if size == VAN else CAR
                    put(kind, here, middle + r.uniform(-0.07, 0.07), size, not right)
            at += 6 * many + 2.4
            if not right or (abs(at - 1.2 - child) > 8 and not -7 < at - 1.2 - leaves < 16):
                put(POST, at - 1.2, middle, TREE)
        for k, a in enumerate(np.arange(first + 9, end, 27)):
            put(POST, a, curb, LAMP)
            if k % 3 == 1:
                put(POST, a + 1.6, curb, BIN)
            if k % 4 == 2:
                put(POST, a + 11, curb - 0.1 if right else curb + 0.1, BOX)
    # The child comes from between these two.
    put(CAR, child - 3.6, -4.68, PARKED[2][0])
    put(CAR, child + 3.9, -4.74, PARKED[0][0])
    return found


def _share(kinds: list[int]) -> np.ndarray:
    share = np.array([PARKED[k][1] for k in kinds], float)
    return share / share.sum()


def _second_light(trip: Trip) -> float:
    """Where the car would stop if there was no other one ahead."""
    return trip.at_time(114) + 7.5


def _city_light(p: np.ndarray) -> np.ndarray:
    return np.select([p < 25, p < 26, p < 34, p < 35], [GREEN, YELLOW, RED, RED_YELLOW], GREEN)


def _city_walkers(p: np.ndarray) -> np.ndarray:
    return np.where((p > 28) & (p < 32), GREEN, RED)


def _city_second_light(p: np.ndarray) -> np.ndarray:
    return np.select([p < 109, p < 110, p < 117, p < 118], [GREEN, YELLOW, RED, RED_YELLOW], GREEN)


def _city_second_walkers(p: np.ndarray) -> np.ndarray:
    return np.where((p > 112) & (p < 115), GREEN, RED)


def _city_lights(trip: Trip) -> list[tuple]:
    light, second = trip.at_time(28), _second_light(trip)
    return [  # place in the list, ID, where, color, flashing, arrow, type, lane, height
        (1, 7, (light + 9, -4.3, 2.8), _city_light, 0, LEFT_ARROW, 1, OWN, 0.9),
        (3, 9, (light + 10.5, 5.6, 2.3), _city_walkers, 0, 0, 2, 0, 0.6),
        (1, 11, (second + 9, -4.3, 2.8), _city_second_light, 0, 0, 1, OWN, 0.9),
        (3, 13, (second + 9, 5.6, 2.3), _city_second_walkers, 0, 0, 2, 0, 0.6),
    ]


CITY = Scenario(
    speed=[(0, 0), (4, 0), (8, 8.3), (10, 8.3), (13, 0), (18, 0), (21.5, 8.3), (24.5, 8.3),
           (28, 0), (35, 0), (38, 5), (43, 5), (46, 8.3), (60, 8.3), (61, 0), (66, 0), (69, 8.3),
           (74, 8.3), (77, 0), (80, 0), (83.5, 8.3), (87.5, 11), (92, 0), (94.5, 0), (98.5, 8),
           (100, 8), (101.5, 11), (102.7, 11), (105, 6), (107, 9), (109.5, 9), (114, 0), (119.2, 0),
           (120, 1.5)],
    side=[(0, 0), (45, 0), (47.5, 1.4), (51.5, 1.4), (54, 0), (95.9, 0), (99.3, 2.4),
          (100.2, 2.4), (102.6, 0), (120, 0)],
    lines=[(-3.3, SOLID), (-1.65, DASHED), (1.65, DASHED), (4.95, SOLID)],
    edges={"Left": (5.1, CURB), "Right": (-3.6, CURB)},
    bends=lambda trip: [(trip.at_time(28) + 13.5, 90, 11, 5), (trip.at_time(84), -30, 45, 8)],
    others=_city_others,
    signs=lambda trip: [
        (trip.at_time(0) + 5.2, -4.3, 8, 0, 2.2, 0, ALL),
        (trip.at_time(8), -4.3, 1, 30, 2.2, 0, ALL),
        (trip.at_time(13) + 5.2, -4.3, 7, 0, 2.2, 2, ALL),
        (trip.at_time(47), 5.7, 5, 0, 2.2, 0, LEFT),
        (trip.at_time(57), -4.3, 3, 0, 2.3, 2, ALL),
        (trip.at_time(77) + 5.2, -4.3, 9, 0, 2.2, 0, ALL),
        (trip.at_time(85), -4.3, 2, 30, 2.2, 0, ALL),
        (trip.at_time(106), -4.3, 6, 0, 2.2, 0, ALL),
    ],
    lights=_city_lights,
    limits=[(0, 50, MAP_SAYS), (8, 30, CAMERA_SAYS), (85, 50, MAP_SAYS)],
    no_lines=lambda trip: [
        (trip.at_time(0) + 6, trip.at_time(0) + 20), (trip.at_time(28) + 10, trip.at_time(28) + 37),
        (trip.at_time(77) + 6, trip.at_time(77) + 20),
        (_second_light(trip) + 10, _second_light(trip) + 24),
    ],
    lamps={"left": [(24, 43.4), (44.2, 47.5), (92.5, 98.5)], "right": [(51, 53.5), (100, 102.4)],
           "low": [(0, 120)]},
    does=samples_functions.CITY,
    car=samples_car.CITY,
)  # fmt: skip


# On a country road, with sensors that fail


def _country_others(trip: Trip) -> list[dict]:
    road, t = trip.places, trip.t
    tractor = trip.follow(18, 22, [(0, 8.5), (66, 8.5)])
    found = [road.thing(TRUCK, tractor, 0, size=(6.0, 2.4))]
    for when, pace in ((7, 21), (12, 20), (24.6, 20), (41, 22), (44, 21), (49, 20), (51, 20),
                       (63, 21), (70, 21), (92, 21), (97, 18)):  # fmt: skip
        near = trip.at_time(when) - pace * (t - when)
        found.append(road.thing(CAR, near, 3.4, True, active=np.abs(t - when) < 6.5))
    where = trip.at_time(56.5) + 9.5
    for late in (0, 0.8):  # two deer
        side = 5 * (t - 56 - late)
        found.append(road.crossing(POST, where, 0, side, True, active=np.abs(side) < 14,
                                   size=(1.6, 0.5)))  # fmt: skip
    # Comes over the line in the middle, because it is too fast for the curve
    cuts = trip.at_time(79.5) - 15 * (t - 79.5)
    found.append(road.thing(CAR, cuts, smooth(t, [(0, 3.4), (77, 3.4), (79, 2.1), (80, 2.1),
                                                  (82, 3.4), (120, 3.4)]), True,
                            active=np.abs(t - 79.5) < 6))  # fmt: skip
    for gap, side in ((14, -1.2), (17, -0.8), (20.5, -1.2)):
        found.append(road.thing(BICYCLE, trip.follow(97, gap, [(0, 6), (120, 6)]), side,
                                active=t > 84))  # fmt: skip
    # The train, and a car that waits behind it
    rails = trip.at_time(114)
    for k in range(4):
        side = 15 * (t - 113.5 - 1.3 * k)
        found.append(road.crossing(TRUCK, rails, 13, side, True, active=np.abs(side) < 58,
                                   size=(18.5, 2.9)))  # fmt: skip
    found.append(road.thing(CAR, rails + 22, 3.4, True, active=t > 104))
    where = np.arange(10, trip.along[-1] + 200, 25)
    where = where[np.abs(where + 6 - rails - 13) > 12]  # none on the rails
    return found + beside(road, POST, where, -3.3) + beside(road, POST, where + 12, 6.8)


def _country_lights(trip: Trip) -> list[tuple]:
    """At the rails. They are only on for the train."""
    rails = trip.at_time(114) + 7

    def color(p: np.ndarray) -> np.ndarray:
        return np.where((p > 108) & (p < 118.7), RED, 0)

    return [
        (n, 20 + n, (rails, side, 2.6), color, 1, 0, 3, lane, 0.6)
        for n, side, lane in ((1, -2.9, OWN), (2, 6.2, LEFT))
    ]


COUNTRY = Scenario(
    speed=[(0, 20), (6, 22), (10, 22), (15, 9), (18, 9), (20.5, 11.5), (23, 8), (27, 8), (31, 19),
           (37, 22), (54, 20), (56.5, 5), (58, 5), (62, 18), (66, 18), (70, 22), (72.5, 22),
           (76, 13), (84, 13), (89, 21), (93, 21), (96, 6.5), (98.5, 6.5), (102, 14), (107, 20),
           (109.5, 20), (114, 0), (119, 0), (120, 1.5)],
    side=[(0, 0), (18.5, 0), (20.7, 1.9), (21.2, 1.9), (23.4, 0), (27.5, 0), (30, 3.4),
          (35.5, 3.4), (38.5, 0), (77.5, 0), (79, -0.9), (80.2, -0.9), (82.5, 0), (98.5, 0),
          (101, 2.6), (104.5, 2.6), (107, 0), (120, 0)],
    lines=[(-1.7, SOLID), (1.7, DASHED), (5.1, SOLID)],
    edges={"Left": (5.8, GRASS), "Right": (-2.4, GRASS)},
    bends=lambda trip: [
        (START + 40, 35, 220, 25),
        (trip.at_time(12), -20, 260, 25), (trip.at_time(46), 30, 200, 25),
        (trip.at_time(67), 20, 300, 25), (trip.at_time(75), -70, 60, 15),
    ],
    others=_country_others,
    signs=lambda trip: [
        (trip.at_time(4), -3.6, 1, 70, 2.1, 3, ALL),
        (trip.at_time(11), -3.6, 3, 0, 2.2, 1, ALL),
        (trip.at_time(38), -3.6, 6, 0, 2.1, 0, ALL),
        (trip.at_time(52), -3.6, 3, 0, 2.2, 5, ALL),
        (trip.at_time(72), -3.6, 3, 0, 2.2, 1, ALL),
        (trip.at_time(74), -3.6, 1, 50, 2.1, 0, ALL),
        (trip.at_time(85), -3.6, 2, 50, 2.1, 0, ALL),
        (trip.at_time(108), -3.6, 3, 0, 2.2, 1, ALL),
    ],
    lights=_country_lights,
    limits=[(0, 100, MAP_SAYS), (4, 70, CAMERA_SAYS), (40, 100, MAP_SAYS), (74, 50, CAMERA_SAYS),
            (85, 100, MAP_SAYS)],
    no_lines=lambda trip: [(trip.at_time(114) + 9, trip.at_time(114) + 17)],
    faults=[
        ("camera starting", 0, 1.5), ("radar starting", 0, 0.8), ("dirty", 38, 47),
        ("blocked", 40, 45), ("bumped", 47, 53), ("failed", 60, 66), ("radar starting", 66, 67.5),
        ("rear", 68, 74), ("dirty", 86, 93),  # low sun
    ],
    lamps={  # the high beam only while nobody is ahead, and a patch of fog
        "left": [(18, 20.5), (27, 30), (98, 101)],
        "right": [(21.1, 23.4), (35, 38.4), (104.3, 107)],
        "low": [(0, 120)], "high": [(31.5, 34.5), (54, 57)], "fog_front": [(38, 48)],
        "fog_rear": [(39, 47)],
    },
    does=samples_functions.COUNTRY,
    car=samples_car.COUNTRY,
    signs_are=samples_sensors.FASTER,
)  # fmt: skip


# Through roadworks on a motorway, to the end of a traffic jam


def _roadworks_others(trip: Trip) -> list[dict]:
    road, t, side = trip.places, trip.t, 3.75
    found = []
    # Passes on the right while the car waits to change to that lane
    fast = trip.follow(3.2, -3, [(0, 36.5), (40, 36.5)])
    found.append(road.thing(CAR, fast, smooth(t, [(0, 0), (9.5, 0), (12, side), (120, side)]),
                            active=t < 30))  # fmt: skip
    # The truck that the car overtakes, and the one that is beside it when it wants to
    truck = trip.follow(17, 61, [(0, 23.5), (45, 23.5)])
    found.append(road.thing(TRUCK, truck, 0, size=(16.0, 2.55), active=t < 44))
    beside_it = trip.follow(15.5, -3, [(0, 27), (14, 28), (17, 28.5), (20.5, 38), (40, 38)])
    found.append(road.thing(CAR, beside_it, side, active=t < 36))
    # Beside the car in the roadworks, a bit slower and then faster
    slow = trip.follow(45, 34, [(0, 21), (57, 21), (60, 18), (70, 21), (86, 21), (91, 0)])
    found.append(road.thing(TRUCK, slow, side + 0.1, active=(t > 36) & (t < 57)))
    # Something that a truck has lost
    lost = trip.at_time(59.6) + BUMPER + 1.5
    found.append(road.thing(POST, lost, 0.15, still=True, size=(0.6, 1.1)))
    # The last one of the traffic jam, which the car follows, and all others ahead of it
    ahead = followed(trip)
    found.append(road.thing(CAR, ahead, 0, active=t > 74))
    stands = float(np.interp(97, t, ahead))

    def rolls(sooner: float) -> np.ndarray:  # it stands at 91, and moves a bit from 106 on
        return np.maximum(np.interp(t + sooner, t, ahead) - stands, 0)

    for k in range(1, 9):
        kind = TRUCK if k in (2, 5) else CAR
        place = stands + 7.6 * k + 6 * (k > 1) + 6 * (k > 2) + 6 * (k > 4) + 6 * (k > 5)
        found.append(road.thing(kind, place + rolls(k), 0, active=t > 74))
    for k in range(12):
        kind = TRUCK if k % 5 == 3 else CAR
        found.append(
            road.thing(kind, stands - 14 + 14 * k + 0.7 * rolls(k / 2), side, active=t > 74)
        )
    # Sees the end of the traffic jam late, and just stops in time
    behind = trip.at_time(97) - 0.85 - 2.2 - 1.6
    late = np.interp(t, [0, 95.2, 97.9, 120], [0, 0, 1, 1])
    way = behind - np.where(t < 95.2, 19 * (95.2 - t) + 25.65, 25.65 * (1 - late) ** 2)
    way = way + np.interp(t, [108, 114], [0, trip.along[-1] - trip.at_time(97)])
    found.append(road.thing(CAR, way, 0.1, active=t > 88))
    # The other side
    end = trip.along[-1] + 34 * trip.plan.seconds
    for k, start in enumerate(np.arange(300, end, 110)):
        kind = TRUCK if k % 4 == 1 else CAR
        found.append(road.thing(kind, start - 27 * t, 15 if k % 4 == 1 else 11.5, True))
    return found + beside(road, POST, np.arange(trip.at_time(38), trip.along[-1] + 200, 20), -2.9)


ROADWORKS = Scenario(
    speed=[(0, 32), (13, 32), (16, 28), (21, 28), (25.5, 33), (33, 33), (39.5, 22), (58, 22),
           (59.3, 17.5), (61, 17.5), (66, 22), (80, 22), (91, 0), (106, 0), (108.5, 4), (112, 4),
           (115, 0), (120, 0)],
    side=[(0, 3.75), (6.8, 3.75), (10.8, 0), (21, 0), (25, 3.75), (31, 3.75), (35, 0),
          (45, 0), (48, 1.15), (50, 0), (58.1, 0), (59.6, 2.3), (61.3, 2.3), (64.5, 0), (120, 0)],
    lines=[(-1.875, SOLID), (1.875, DASHED), (5.625, SOLID)],
    edges={"Left": (6.4, RAIL), "Right": (-3.4, RAIL)},
    bends=lambda trip: [(START + 300, -12, 1300, 60), (trip.at_time(68), 10, 900, 50)],
    others=_roadworks_others,
    signs=lambda trip: [
        (trip.at_time(12), -5.0, 1, 120, 2.4, 0, ALL),
        (trip.at_time(31), -5.0, 3, 0, 2.4, 1, ALL),
        (trip.at_time(35), -5.0, 1, 100, 2.4, 0, ALL),
        (trip.at_time(39), -5.0, 1, 80, 2.4, 0, ALL),
        (trip.at_time(43), -5.0, 4, 0, 2.4, 4, ALL),
        (trip.at_time(66), -5.0, 1, 80, 2.4, 0, ALL),
        (trip.at_time(76), -5.0, 3, 0, 2.4, 1, ALL),
    ],
    limits=[(0, 0, 0), (12, 120, CAMERA_SAYS), (35, 100, CAMERA_SAYS), (39, 80, CAMERA_SAYS),
            (70, 80, MAP_SAYS), (82, 80, CAMERA_SAYS)],
    yellow=lambda trip: [(trip.at_time(38), trip.along[-1] + 300)],
    faults=[("camera failed", 70, 80), ("camera starting", 80, 82)],
    # It waits twice until there is room. It has no time to signal before it steers around the box.
    lamps={"right": [(1.2, 10.2), (29.5, 34.5), (60.8, 64)], "left": [(14, 24.5)],
           "hazard": [(85, 101)], "low": [(0, 120)]},
    does=samples_functions.ROADWORKS,
    car=samples_car.ROADWORKS,
    seen=85,
    reach=70,
    signs_are=samples_sensors.FASTER,
)  # fmt: skip


# In a car park, and then beside a street


def _parking_others(trip: Trip) -> list[dict]:
    road, t = trip.places, trip.t
    found = []

    def bay(along: float, side: float, turned: float) -> None:
        one = road.thing(CAR, along, side, still=True)
        found.append(one | {"heading": np.full(len(t), np.radians(turned))})

    for k in range(-9, 16):
        if k not in (0, 1, 9):
            bay(START + 2.7 * k, -4.95 - 0.12 * (k % 3), 90 if k % 4 == 1 else -90)
        if k not in (-4, 2, 7):
            bay(START + 2.7 * k + 0.8, 7.4 + 0.1 * (k % 4), 90 if k % 3 else -90)
    # Behind the car while it wants to leave: a car from its right, and a bicycle from its left
    found.append(road.thing(CAR, START + 3.6 * (t - 9.0), 1.75, active=t < 14))
    found.append(road.thing(BICYCLE, START - 3.6 * (t - 12.6), 3.5, True, active=t < 19))
    # At the barrier, the next one comes from behind.
    waits = trip.at_time(37) - 0.85 - 2.2 - 1.4
    follows = waits - np.where(t < 38, (38 - t) ** 2 * 0.35, 0) + np.interp(t, [41.5, 46], [0, 8])
    found.append(road.thing(CAR, follows, 0.1, active=(t > 33) & (t < 47)))
    for k, a in enumerate(np.arange(-20, 40, 9)):
        pace = 1.2 if k % 2 else -1.1
        found.append(road.thing(PEDESTRIAN, START + a + pace * t, -9.2 if k % 2 else 10.6))
    # In the street
    stop, slot = trip.at_time(60), trip.at_time(110)
    # Comes from behind on the right while the passenger opens the door, waits, and goes on
    rides = trip.follow(62.3, -3.0, [(0, 5), (61.2, 5), (62.4, 0), (66.8, 0), (68.5, 4), (90, 4)])
    found.append(road.thing(BICYCLE, rides, smooth(t, [(0, -1.75), (68, -1.75), (71.5, -5.2),
                                                       (120, -5.2)]), active=t > 50))  # fmt: skip
    out = np.clip(1.2 * (t - 63.6), 0, 7)  # the passenger gets out, and goes away
    found.append(road.thing(PEDESTRIAN, stop + 1.4, -1.6 - out, active=t > 63.6))
    passes = trip.at_time(110) + 8.5 * (t - 98.0)
    found.append(road.thing(CAR, passes, 0.35, active=t > 90))
    parked = [slot - 0.85 - 2.2 - 0.95, slot + BUMPER + 2.2 + 3.35]
    parked += [parked[0] - 5.6, parked[1] + 5.7, parked[1] + 11.6, parked[1] + 17.4]
    found += beside(road, CAR, parked, -2.7)
    walk = trip.at_time(75) + 1.5  # where people cross, nobody parks
    places = np.arange(stop - 14, slot + 60, 6.1)
    found += beside(road, CAR, places[np.abs(places - walk) > 6], 7.1, True)
    for when, pace in ((49, 9), (58, 9), (66, 10), (74.5, 9), (104, 9)):
        near = trip.at_time(when) - pace * (t - when)
        found.append(road.thing(CAR, near, 3.6, True, active=np.abs(t - when) < 3.5))
    # The driver gets out, goes to the front, and looks below the hood.
    walks = np.array([(0, 1.0, -0.95), (101.8, 1.0, -0.95), (104.4, 4.4, -0.95), (105.6, 4.4, -2.5),
                      (120, 4.4, -2.5)]).T  # fmt: skip
    found.append(road.thing(PEDESTRIAN, slot + np.interp(t, walks[0], walks[1]),
                            np.interp(t, walks[0], walks[2]), active=t > 101.8))  # fmt: skip
    return found + beside(road, POST, np.arange(stop - 20, slot + 70, 24), -5.8)


PARKING = Scenario(
    speed=[(0, 0), (5.6, 0), (7, -1.6), (7.9, -1.6), (8.3, 0), (14, 0), (15, -1.2), (20.8, -1.2),
           (21.6, 0), (23.4, 0), (26, 4), (31, 4), (33.5, 0), (41, 0), (43.5, 3), (46, 8), (51, 8),
           (54.5, 0), (69.5, 0), (72, 6), (75.5, 6), (78.5, 0), (80.5, 0), (81.5, -1.1),
           (88.62, -1.1), (89.42, 0), (91, 0), (91.6, 0.5), (92.2, 0.5), (92.8, 0), (120, 0)],
    side=[(0, 0), (120, 0)],
    starts=(0, -3.75, -90),
    wheels=[(0, 0), (14.1, 0), (15.3, -34), (19.45, -34), (20.75, 0), (80.4, 0), (81.6, -34),
            (83.25, -34), (85.15, 34), (86.58, 34), (87.88, 0), (120, 0)],
    gears=[(0, 15), (4, 14), (22.4, 1), (34.6, 0), (40.2, 1), (55.4, 15), (68.2, 1), (79.3, 14),
           (90.2, 1), (93.4, 15)],
    lines=[(-1.7, SOLID), (1.7, DASHED), (5.1, SOLID)],
    edges={"Left": (5.9, CURB), "Right": (-3.7, CURB)},
    bends=lambda _: [],
    others=_parking_others,
    signs=lambda trip: [
        (trip.at_time(33.5) + 5, -3.4, 8, 0, 2.2, 0, ALL),
        (trip.at_time(47), -4.4, 1, 30, 2.2, 0, ALL),
        (trip.at_time(75), -4.4, 7, 0, 2.2, 0, ALL),
    ],
    limits=[(0, 0, 0), (47, 30, CAMERA_SAYS)],
    no_lines=lambda trip: [(0, trip.at_time(45))],
    lamps={"left": [(42, 46)], "hazard": [(53, 69)], "right": [(76.5, 92)], "low": [(1, 97)]},
    does=samples_functions.PARKING,
    car=samples_car.PARKING,
)  # fmt: skip

WITH_ECU = ("city",)  # there is also a file from inside the control unit
SCENARIOS = {
    "motorway": MOTORWAY,
    "city": CITY,
    "country_road": COUNTRY,
    "roadworks": ROADWORKS,
    "parking": PARKING,
}


def scene(name: str, trip: Trip) -> samples_video.Scene:
    """What there is to see in a drive, for its video."""
    plan, extra = trip.plan, {}
    if name == "motorway":
        extra["other_side"] = 13.1, 16.9, 20.7
    elif name == "roadworks":
        extra["other_side"] = 9.7, 13.25, 16.9
    elif name == "country_road":
        # The driver uses the fog lamps, and later the low sun makes it hard for the camera.
        extra |= {"fog": plan.lamps["fog_front"][0], "sun": np.mean(plan.faults[-1][1:])}
    elif name == "parking":
        extra["bays"] = START - 40, START + 46
    return samples_video.Scene(
        t=trip.t, own=trip.own, along=trip.along, road=trip.road, others=trip.others,
        signs=trip.camera.stands, lights=trip.camera.lamps, lines=plan.lines, edges=plan.edges,
        camera=(CAMERA["x"], CAMERA["z"] + AXLE), signs_are=plan.signs_are,
        no_lines=trip.no_lines, yellow=trip.yellow, **extra,
    )  # fmt: skip


def write_scenario(path: Path, plan: Scenario) -> None:
    trip = Trip(plan)
    wheels, lamps = vehicle_wheels(trip.t, trip.own, locks=False), vehicle_lamps(trip.t, plan.lamps)
    more, radar = trip.seen_by_others(), trip.radar()
    does = trip.functions(lamps, radar, more)
    trip.own |= trip.brakes()
    car = samples_car.messages(trip.t, trip.own, plan.car)
    write_drive(path, trip.t, trip.own, wheels, lamps, more, radar, trip, does, car)


def _write_both(folder: Path, name: str) -> None:
    plan = SCENARIOS[name]
    write_scenario(folder / f"{name}.blf", plan)
    if name in WITH_ECU:
        samples_ecu.write_ecu(folder / f"{name}.mf4", Trip(plan))
    samples_video.write_video(folder / f"{name}.mp4", scene(name, Trip(plan)))


def write_all(folder: Path) -> None:
    """Each recording and its video. They need a while, so several are written at a time."""
    with ProcessPoolExecutor(min(4, os.process_cpu_count() or 1)) as pool:
        for done in [pool.submit(_write_both, folder, name) for name in SCENARIOS]:
            done.result()
