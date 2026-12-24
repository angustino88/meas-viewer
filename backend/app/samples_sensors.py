"""What the radar and the camera of the vehicle sample say besides distances: how sure they are,
traffic signs, a traffic light, the edges of the road, free space, and how they are themselves.

Everything is invented, and so are the names of the signals.
"""

import numpy as np

OBJECTS = 32  # in the list of the radar
FIRST = 1408  # the identifier of object 1 is the next one
CLASSES = {1: "Car", 2: "Truck", 3: "Pedestrian", 4: "Bicycle"}
RAYS = 12  # points of the free space
EDGES = {"Left": 5.4, "Right": -5.0}  # m from the middle of the own lane

# One CAN FD message for each object, with all that the radar says about it
_OBJECT = """BO_ {id} Object_{n}: 20 RADAR
 SG_ Obj{n}_DistX : 0|12@1+ (0.05,0) [0|204] "m" ESP
 SG_ Obj{n}_DistY : 12|12@1- (0.05,0) [-102|102] "m" ESP
 SG_ Obj{n}_RelVelX : 24|12@1- (0.05,0) [-102|102] "m/s" ESP
 SG_ Obj{n}_Class : 36|3@1+ (1,0) [0|7] "" ESP
 SG_ Obj{n}_Valid : 39|1@1+ (1,0) [0|1] "" ESP
 SG_ Obj{n}_ID : 40|8@1+ (1,0) [0|255] "" ESP
 SG_ Obj{n}_Length : 48|8@1+ (0.1,0) [0|25] "m" ESP
 SG_ Obj{n}_Width : 56|8@1+ (0.05,0) [0|12] "m" ESP
 SG_ Obj{n}_ExistProb : 64|7@1+ (1,0) [0|100] "%" ESP
 SG_ Obj{n}_Predicted : 71|1@1+ (1,0) [0|1] "" ESP
 SG_ Obj{n}_MotionType : 72|3@1+ (1,0) [0|7] "" ESP
 SG_ Obj{n}_RefPoint : 75|3@1+ (1,0) [0|7] "" ESP
 SG_ Obj{n}_Selected : 78|1@1+ (1,0) [0|1] "" ESP
 SG_ Obj{n}_RCS : 80|8@1- (0.5,0) [-50|52.3] "dBsm" ESP
 SG_ Obj{n}_AccelX : 88|10@1- (0.05,0) [-25|25] "m/s2" ESP
 SG_ Obj{n}_Age : 98|10@1+ (1,0) [0|1023] "" ESP
 SG_ Obj{n}_TTC : 108|8@1+ (0.1,0) [0|25.5] "s" ESP
 SG_ Obj{n}_DistXStd : 116|6@1+ (0.02,0) [0|1.26] "m" ESP
 SG_ Obj{n}_DistYStd : 122|6@1+ (0.02,0) [0|1.26] "m" ESP
 SG_ Obj{n}_RelVelY : 128|12@1- (0.05,0) [-102|102] "m/s" ESP
 SG_ Obj{n}_Heading : 140|10@1- (0.5,0) [-180|180] "deg" ESP

"""
_HEADER = """BO_ 1360 RadarHeader: 4 RADAR
 SG_ Radar_ObjNum : 0|6@1+ (1,0) [0|32] "" ESP
 SG_ Radar_Blind : 6|1@1+ (1,0) [0|1] "" ESP
 SG_ Radar_Fail : 7|1@1+ (1,0) [0|1] "" ESP
 SG_ Radar_AziOutOfSpec : 8|1@1+ (1,0) [0|1] "" ESP
 SG_ Radar_OrientYaw : 16|8@1- (0.05,0) [-6|6] "deg" ESP

BO_ 1361 CameraStatus: 2 CAMERA
 SG_ Cam_SensorState : 0|3@1+ (1,0) [0|7] "" ESP
 SG_ Cam_HighTemperature : 3|1@1+ (1,0) [0|1] "" ESP

BO_ 1362 CameraSpeedLimit: 2 CAMERA
 SG_ SpeedLimit_Value : 0|8@1+ (1,0) [0|255] "km/h" ESP
 SG_ SpeedLimit_Valid : 8|1@1+ (1,0) [0|1] "" ESP
 SG_ SpeedLimit_Source : 9|2@1+ (1,0) [0|3] "" ESP

"""
_SIGN = """BO_ {id} CameraSign_{n}: 8 CAMERA
 SG_ Sign{n}_ID : 0|8@1+ (1,0) [0|255] "" ESP
 SG_ Sign{n}_Valid : 8|1@1+ (1,0) [0|1] "" ESP
 SG_ Sign{n}_Type : 9|4@1+ (1,0) [0|15] "" ESP
 SG_ Sign{n}_Value : 13|8@1+ (1,0) [0|255] "km/h" ESP
 SG_ Sign{n}_DistX : 21|12@1- (0.05,0) [-102|102] "m" ESP
 SG_ Sign{n}_DistY : 33|12@1- (0.05,0) [-102|102] "m" ESP
 SG_ Sign{n}_DistZ : 45|8@1- (0.05,0) [-6|6] "m" ESP
 SG_ Sign{n}_Confidence : 53|7@1+ (1,0) [0|100] "%" ESP

"""
_LIGHT = """BO_ 1367 CameraLight_1: 8 CAMERA
 SG_ TrafficLight1_ID : 0|8@1+ (1,0) [0|255] "" ESP
 SG_ TrafficLight1_Valid : 8|1@1+ (1,0) [0|1] "" ESP
 SG_ TrafficLight1_Color : 9|3@1+ (1,0) [0|7] "" ESP
 SG_ TrafficLight1_Flashing : 12|1@1+ (1,0) [0|1] "" ESP
 SG_ TrafficLight1_DistX : 13|12@1- (0.05,0) [-102|102] "m" ESP
 SG_ TrafficLight1_DistY : 25|12@1- (0.05,0) [-102|102] "m" ESP
 SG_ TrafficLight1_DistZ : 37|8@1- (0.05,0) [-6|6] "m" ESP
 SG_ TrafficLight1_Confidence : 45|7@1+ (1,0) [0|100] "%" ESP
 SG_ TrafficLight1_Relevant : 52|1@1+ (1,0) [0|1] "" ESP

"""
_LINE = """BO_ {id} LaneInfo_{side}: 3 CAMERA
 SG_ Lane{side}_Type : 0|3@1+ (1,0) [0|7] "" ESP
 SG_ Lane{side}_Color : 3|3@1+ (1,0) [0|7] "" ESP
 SG_ Lane{side}_Confidence : 6|7@1+ (1,0) [0|100] "%" ESP
 SG_ Lane{side}_MarkingWidth : 13|6@1+ (0.01,0) [0|0.6] "m" ESP

"""
_EDGE = """BO_ {id} RoadEdge_{side}: 8 CAMERA
 SG_ RoadEdge{side}_C0 : 0|12@1- (0.01,0) [-20|20] "m" ESP
 SG_ RoadEdge{side}_C1 : 12|12@1- (0.0005,0) [-1|1] "-" ESP
 SG_ RoadEdge{side}_C2 : 24|16@1- (0.000005,0) [-0.15|0.15] "1/m" ESP
 SG_ RoadEdge{side}_C3 : 40|12@1- (0.000002,0) [-0.004|0.004] "1/m2" ESP
 SG_ RoadEdge{side}_ViewRange : 52|7@1+ (1,0) [0|127] "m" ESP
 SG_ RoadEdge{side}_Valid : 59|1@1+ (1,0) [0|1] "" ESP
 SG_ RoadEdge{side}_Type : 60|3@1+ (1,0) [0|7] "" ESP

"""
_RAYS = "BO_ {id} FreeSpace_{n}: 8 CAMERA\n{signals}\n"
_RAY = ' SG_ FreeSpace{k}_{axis} : {at}|8@1{sign} ({factor},0) [0|0] "m" ESP\n'


def _ray_messages() -> str:
    text = ""
    for n in range(RAYS // 4):
        rows = ""
        for i in range(4):
            k = n * 4 + i + 1
            rows += _RAY.format(k=k, axis="X", at=i * 16, sign="+", factor=0.25)
            rows += _RAY.format(k=k, axis="Y", at=i * 16 + 8, sign="-", factor=0.25)
        text += _RAYS.format(id=1376 + n, n=n + 1, signals=rows)
    return text


SIGN_TYPES = {1: "Speed limit", 2: "End of speed limit", 3: "Warning"}
_VALUES = {
    **{
        (FIRST + n, f"Obj{n:02}_{name}"): texts
        for n in range(1, OBJECTS + 1)
        for name, texts in {
            "Class": {0: "Unknown"} | CLASSES,
            "Predicted": {0: "Measured", 1: "Predicted"},
            "MotionType": {0: "Init", 1: "Unknown", 2: "Drive", 3: "Stopped", 4: "Stand"},
            "RefPoint": {0: "Rear", 4: "Front"},
            "TTC": {255: "Not available"},
        }.items()
    },
    (1361, "Cam_SensorState"): {0: "Init", 1: "OK", 2: "Reduced", 3: "Blocked"},
    (1362, "SpeedLimit_Source"): {1: "Camera", 2: "Map"},
    **{(1363 + n, f"Sign{n}_Type"): SIGN_TYPES for n in (1, 2)},
    (1367, "TrafficLight1_Color"): {0: "Unknown", 1: "Red", 2: "Yellow", 3: "Green"},
    **{
        (i, f"Lane{side}_{name}"): texts
        for i, side in ((1368, "Left"), (1369, "Right"))
        for name, texts in {
            "Type": {0: "Unknown", 1: "Solid", 2: "Dashed"},
            "Color": {0: "Unknown", 1: "White", 2: "Yellow"},
        }.items()
    },
    **{
        (i, f"RoadEdge{side}_Type"): {0: "Unknown", 1: "Curb", 2: "Guard rail", 3: "Grass"}
        for i, side in ((1370, "Left"), (1371, "Right"))
    },
}
MESSAGES = (
    "".join(_OBJECT.format(id=FIRST + n, n=f"{n:02}") for n in range(1, OBJECTS + 1))
    + _HEADER
    + "".join(_SIGN.format(id=1363 + n, n=n) for n in (1, 2))
    + _LIGHT
    + "".join(_LINE.format(id=1368 + k, side=x) for k, x in enumerate(EDGES))
    + "".join(_EDGE.format(id=1370 + k, side=x) for k, x in enumerate(EDGES))
    + _ray_messages()
)
TEXTS = "".join(
    f"VAL_ {i} {name} " + " ".join(f'{k} "{v}"' for k, v in texts.items()) + " ;\n"
    for (i, name), texts in _VALUES.items()
)

# When the car passes it, on which side it is, its type, its value and how high it is
SIGNS = [
    (15.5, -5.5, 1, 50, 2.2), (25, -5.5, 1, 30, 2.2), (39, -5.5, 2, 30, 2.2),
    (47, -5.5, 3, 0, 2.3), (59, -5.5, 1, 30, 2.2),
]  # fmt: skip
LIMITS = [(0, 0), (15.5, 50), (25, 30), (39, 50), (59, 30)]  # km/h from this second on
LIGHT = (8.0, -5.5, 2.8)  # m behind the place where the car stops, to the side, and up
SEEN = 60  # m


def light_color(p: np.ndarray) -> np.ndarray:
    """Red for the pedestrian that walks across."""
    return np.where(p < 65, 3, np.where(p < 66, 2, np.where(p < 74, 1, 3)))


def about(t: np.ndarray, one: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    """All that the radar says about one object of its list."""
    p, there = t % 100, one["valid"] > 0
    starts = np.flatnonzero(np.diff(one["id"] * there, prepend=0) != 0)
    first = np.zeros(len(t), int)
    first[starts] = starts
    age = (np.arange(len(t)) - np.maximum.accumulate(first)) // 5
    closer = np.maximum(-one["speed_x"], 1e-3)
    # The car ahead is hidden for a moment, and the radar only guesses where it is.
    guessed = (one["id"] == 11) & (p > 30) & (p < 31.5)
    over_ground = np.abs(one["speed_x"] + one["own"])
    still = (over_ground < 0.4) & (np.abs(one["speed_y"]) < 0.4)
    accel = np.gradient(one["speed_x"], t)
    changes = np.diff(one["id"] * there, prepend=0, append=0) != 0
    accel[changes[1:] | changes[:-1]] = 0  # the speed of another one is no acceleration
    # Only what is in front of the car. 25.5 means that there is no time.
    hits = (np.abs(one["distance_y"]) < 1.8) & (one["distance_x"] < 25 * closer)
    far = one["distance_x"].clip(0, 130)
    likely = np.where(guessed, np.clip(95 - (p - 30) * 30, 0, 100), 60 + np.minimum(age, 38))
    return {
        "DistX": one["distance_x"], "DistY": one["distance_y"],
        "RelVelX": one["speed_x"], "RelVelY": one["speed_y"], "Heading": one["turned"],
        "Class": one["class"], "Valid": there, "ID": one["id"],
        "Length": one["length"], "Width": one["width"],
        "ExistProb": likely, "Predicted": guessed,
        "MotionType": np.where(one["parked"] > 0, 4, np.where(still, 3, 2)),
        "RefPoint": np.where(one["against"] > 0, 4, 0),
        "Selected": one["id"] == 11,
        "RCS": np.choose(one["class"].astype(int), [0, 10, 25, -5, 2]),
        "AccelX": np.clip(accel, -25, 25),
        "Age": np.minimum(age, 1023),
        "TTC": np.where(hits, one["distance_x"] / closer, 25.5),
        "DistXStd": 0.1 + far * 0.003, "DistYStd": 0.1 + far * 0.008,
    }  # fmt: skip


class Camera:
    """Signs, the light, the edges and the free space, from a camera at this place on the car."""

    def __init__(self, x: float, z: float, road: tuple, way: np.ndarray, p: np.ndarray) -> None:
        self.x, self.z = x, z
        self.way, self.xs, self.ys, self.turn = road
        self.stands = [(np.interp(when, p, way) + 2, *more) for when, *more in SIGNS]
        self.light = float(np.interp(68, p, way)) + LIGHT[0] + 2.7

    def _place(self, at: float, side: float, own: tuple[float, float, float]):
        h = np.interp(at, self.way, self.turn)
        dx = np.interp(at, self.way, self.xs) - side * np.sin(h) - own[0]
        dy = np.interp(at, self.way, self.ys) + side * np.cos(h) - own[1]
        c, s = np.cos(own[2]), np.sin(own[2])
        return dx * c + dy * s - self.x, dy * c - dx * s

    def signs(self, own: tuple) -> dict[int, dict[str, float]]:
        """Each sign keeps its place in the list and its ID, as long as it is seen."""
        found = {n: {} for n in (1, 2)}
        for i, (at, side, kind, value, up) in enumerate(self.stands):
            x, y = self._place(at, side, own)
            if 1 < x < SEEN and abs(y) < x:
                found[i % 2 + 1] = {
                    "ID": 20 + i, "Valid": 1, "Type": kind, "Value": value,
                    "DistX": x, "DistY": y, "DistZ": up - 0.32 - self.z,
                    "Confidence": min(99, 110 - x),
                }  # fmt: skip
        return found

    def lights(self, own: tuple, p: float) -> dict[str, float]:
        x, y = self._place(self.light, LIGHT[1], own)
        if not (1 < x < SEEN and abs(y) < x):
            return {}
        return {
            "ID": 7, "Valid": 1, "Color": int(light_color(np.array(p))), "Flashing": 0,
            "DistX": x, "DistY": y, "DistZ": LIGHT[2] - 0.32 - self.z, "Confidence": 97,
            "Relevant": 1,
        }  # fmt: skip


def free_space(edges: dict[str, dict], boxes: list[tuple], ahead: float) -> dict[str, float]:
    """How far the road is free, in directions from the right to the left.

    The edges start `ahead` of the camera. The boxes are x, y, length and width from the camera.
    """
    a = np.radians(np.linspace(-48, 48, RAYS))[:, None]
    r = np.arange(0.5, 40.5, 0.5)[None, :]
    x, y = r * np.cos(a), r * np.sin(a)
    at = np.maximum(x - ahead, 0)
    free = np.ones(x.shape, bool)
    for side, c in edges.items():
        if c:
            line = c["C0"] + c["C1"] * at + c["C2"] * at**2 + c["C3"] * at**3
            free &= (y < line if side == "Left" else y > line) & (at <= c["ViewRange"])
    for bx, by, length, width in boxes:
        free &= (np.abs(x - bx) > length / 2) | (np.abs(y - by) > width / 2)
    blocked = np.where(free.all(axis=1), r.shape[1] - 1, np.argmin(free, axis=1) - 1).clip(0)
    k = np.arange(RAYS)
    return {
        f"FreeSpace{i + 1}_{axis}": float(v[i, blocked[i]])
        for axis, v in (("X", x), ("Y", y))
        for i in k
    }
