"""What the radar and the camera of the vehicle sample say besides distances: how sure they are,
traffic signs and lights, the road and its edges, free space, and how they are themselves.

Everything is invented, and so are the names of the signals.
"""

import numpy as np

from app.samples_sight import RCS, in_picture

OBJECTS = 32  # in the list of the radar
FIRST = 1408  # the identifier of object 1 is the next one
CLASSES = {1: "Car", 2: "Truck", 3: "Pedestrian", 4: "Bicycle", 5: "Motorcycle"}
NO_TIME = 25.5  # s. This number means that there is no time
RAYS = 12  # points of the free space
EDGES = {"Left": 5.4, "Right": -5.0}  # m from the middle of the own lane
# The lines of the own lane, then the outer ones of the lanes beside it
LINES = {"Left": 1.75, "Right": -1.75, "NextLeft": 5.25, "NextRight": -4.85}

# One CAN FD message for each object, with all that the radar says about it
_OBJECT = """BO_ {id} Object_{n}: 32 RADAR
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
 SG_ Obj{n}_Direction : 150|2@1+ (1,0) [0|3] "" ESP
 SG_ Obj{n}_Lane : 152|3@1+ (1,0) [0|7] "" ESP
 SG_ Obj{n}_Occlusion : 155|2@1+ (1,0) [0|3] "" ESP
 SG_ Obj{n}_ClassProb : 157|7@1+ (1,0) [0|100] "%" ESP
 SG_ Obj{n}_ObstacleProb : 164|7@1+ (1,0) [0|100] "%" ESP
 SG_ Obj{n}_RelVelXStd : 171|5@1+ (0.02,0) [0|0.62] "m/s" ESP
 SG_ Obj{n}_RelVelYStd : 176|5@1+ (0.02,0) [0|0.62] "m/s" ESP
 SG_ Obj{n}_YawRate : 181|11@1- (0.1,0) [-102|102] "deg/s" ESP
 SG_ Obj{n}_AccelY : 192|10@1- (0.05,0) [-25|25] "m/s2" ESP
 SG_ Obj{n}_AccelXStd : 202|5@1+ (0.05,0) [0|1.55] "m/s2" ESP
 SG_ Obj{n}_AccelYStd : 207|5@1+ (0.05,0) [0|1.55] "m/s2" ESP

"""
_HEADER = """BO_ 1360 RadarHeader: 5 RADAR
 SG_ Radar_ObjNum : 0|6@1+ (1,0) [0|32] "" ESP
 SG_ Radar_Blind : 6|1@1+ (1,0) [0|1] "" ESP
 SG_ Radar_Fail : 7|1@1+ (1,0) [0|1] "" ESP
 SG_ Radar_AziOutOfSpec : 8|1@1+ (1,0) [0|1] "" ESP
 SG_ Radar_OrientYaw : 16|8@1- (0.05,0) [-6|6] "deg" ESP
 SG_ Radar_ObjListFull : 24|1@1+ (1,0) [0|1] "" ESP
 SG_ Radar_ElevOutOfSpec : 25|1@1+ (1,0) [0|1] "" ESP
 SG_ Radar_Starting : 26|1@1+ (1,0) [0|1] "" ESP
 SG_ Radar_OrientPitch : 32|8@1- (0.05,0) [-6|6] "deg" ESP

BO_ 1361 CameraStatus: 2 CAMERA
 SG_ Cam_SensorState : 0|3@1+ (1,0) [0|7] "" ESP
 SG_ Cam_HighTemperature : 3|1@1+ (1,0) [0|1] "" ESP
 SG_ Cam_ObjectStatus : 4|3@1+ (1,0) [0|7] "" ESP
 SG_ Cam_LaneStatus : 7|3@1+ (1,0) [0|7] "" ESP
 SG_ Cam_Blocked : 10|1@1+ (1,0) [0|1] "" ESP
 SG_ Cam_Fail : 11|1@1+ (1,0) [0|1] "" ESP
 SG_ Cam_Starting : 12|1@1+ (1,0) [0|1] "" ESP

BO_ 1362 CameraSpeedLimit: 3 CAMERA
 SG_ SpeedLimit_Value : 0|8@1+ (1,0) [0|255] "km/h" ESP
 SG_ SpeedLimit_Valid : 8|1@1+ (1,0) [0|1] "" ESP
 SG_ SpeedLimit_Source : 9|2@1+ (1,0) [0|3] "" ESP
 SG_ SpeedLimit_Confidence : 11|7@1+ (1,0) [0|100] "%" ESP

BO_ 1374 RoadInfo: 5 CAMERA
 SG_ Road_Width : 0|8@1+ (0.1,0) [0|25.5] "m" ESP
 SG_ Road_Curvature : 8|16@1- (0.00001,0) [-0.3|0.3] "1/m" ESP
 SG_ Road_Heading : 24|12@1- (0.0005,0) [-1|1] "rad" ESP

BO_ 1379 FreeSpaceStatus: 1 CAMERA
 SG_ FreeSpace_Valid : 0|1@1+ (1,0) [0|1] "" ESP
 SG_ FreeSpace_Confidence : 1|7@1+ (1,0) [0|100] "%" ESP

"""
_SIGN = """BO_ {id} CameraSign_{n}: 12 CAMERA
 SG_ Sign{n}_ID : 0|8@1+ (1,0) [0|255] "" ESP
 SG_ Sign{n}_Valid : 8|1@1+ (1,0) [0|1] "" ESP
 SG_ Sign{n}_Type : 9|4@1+ (1,0) [0|15] "" ESP
 SG_ Sign{n}_Value : 13|8@1+ (1,0) [0|255] "km/h" ESP
 SG_ Sign{n}_DistX : 21|12@1- (0.05,0) [-102|102] "m" ESP
 SG_ Sign{n}_DistY : 33|12@1- (0.05,0) [-102|102] "m" ESP
 SG_ Sign{n}_DistZ : 45|8@1- (0.05,0) [-6|6] "m" ESP
 SG_ Sign{n}_Confidence : 53|7@1+ (1,0) [0|100] "%" ESP
 SG_ Sign{n}_ExistProb : 64|7@1+ (1,0) [0|100] "%" ESP
 SG_ Sign{n}_Passed : 71|1@1+ (1,0) [0|1] "" ESP
 SG_ Sign{n}_Supplement : 72|3@1+ (1,0) [0|7] "" ESP
 SG_ Sign{n}_Lane : 75|3@1+ (1,0) [0|7] "" ESP
 SG_ Sign{n}_Country : 78|2@1+ (1,0) [0|3] "" ESP
 SG_ Sign{n}_Width : 80|5@1+ (0.05,0) [0|1.55] "m" ESP
 SG_ Sign{n}_Height : 88|5@1+ (0.05,0) [0|1.55] "m" ESP
 SG_ Sign{n}_Unit : 93|2@1+ (1,0) [0|3] "" ESP

"""
_LIGHT = """BO_ {id} CameraLight_{n}: 12 CAMERA
 SG_ TrafficLight{n}_ID : 0|8@1+ (1,0) [0|255] "" ESP
 SG_ TrafficLight{n}_Valid : 8|1@1+ (1,0) [0|1] "" ESP
 SG_ TrafficLight{n}_Color : 9|3@1+ (1,0) [0|7] "" ESP
 SG_ TrafficLight{n}_Flashing : 12|1@1+ (1,0) [0|1] "" ESP
 SG_ TrafficLight{n}_DistX : 13|12@1- (0.05,0) [-102|102] "m" ESP
 SG_ TrafficLight{n}_DistY : 25|12@1- (0.05,0) [-102|102] "m" ESP
 SG_ TrafficLight{n}_DistZ : 37|8@1- (0.05,0) [-6|6] "m" ESP
 SG_ TrafficLight{n}_Confidence : 45|7@1+ (1,0) [0|100] "%" ESP
 SG_ TrafficLight{n}_Relevant : 52|1@1+ (1,0) [0|1] "" ESP
 SG_ TrafficLight{n}_ExistProb : 64|7@1+ (1,0) [0|100] "%" ESP
 SG_ TrafficLight{n}_Arrow : 72|3@1+ (1,0) [0|7] "" ESP
 SG_ TrafficLight{n}_Type : 75|2@1+ (1,0) [0|3] "" ESP
 SG_ TrafficLight{n}_Lane : 77|3@1+ (1,0) [0|7] "" ESP
 SG_ TrafficLight{n}_Height : 80|5@1+ (0.05,0) [0|1.55] "m" ESP

"""
_LINE = """BO_ {id} LaneInfo_{side}: 6 CAMERA
 SG_ Lane{side}_Type : 0|3@1+ (1,0) [0|7] "" ESP
 SG_ Lane{side}_Color : 3|3@1+ (1,0) [0|7] "" ESP
 SG_ Lane{side}_Confidence : 6|7@1+ (1,0) [0|100] "%" ESP
 SG_ Lane{side}_MarkingWidth : 13|6@1+ (0.01,0) [0|0.6] "m" ESP
 SG_ Lane{side}_Quality : 19|2@1+ (1,0) [0|3] "" ESP
 SG_ Lane{side}_LaneWidth : 21|7@1+ (0.05,0) [0|6.35] "m" ESP
 SG_ Lane{side}_RangeStart : 28|5@1+ (0.5,0) [0|15.5] "m" ESP
 SG_ Lane{side}_ID : 33|4@1+ (1,0) [0|15] "" ESP
 SG_ Lane{side}_Crossing : 37|1@1+ (1,0) [0|1] "" ESP
 SG_ Lane{side}_DepartureSide : 38|2@1+ (1,0) [0|3] "" ESP
 SG_ Lane{side}_TLC : 40|8@1+ (0.1,0) [0|25.5] "s" ESP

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


SIGN_TYPES = {
    1: "Speed limit", 2: "End of speed limit", 3: "Warning", 4: "No overtaking", 5: "No entry",
    6: "Priority road", 7: "Pedestrian crossing", 8: "Stop", 9: "Give way",
    10: "End of all limits",
}  # fmt: skip
LANES = {0: "Unknown", 1: "Own", 2: "Left", 3: "Right", 4: "Beside the road", 5: "All"}
# The identifiers of the messages for the things in each list
SIGN_IDS, LIGHT_IDS = (1364, 1365, 1380, 1381), (1367, 1382, 1383)
LINE_IDS = dict(zip(LINES, (1368, 1369, 1372, 1373), strict=True))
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
            "Direction": {0: "Unknown", 1: "Same", 2: "Oncoming", 3: "Crossing"},
            "Lane": LANES,
            "Occlusion": {0: "Not hidden", 1: "Partly hidden", 2: "Mostly hidden"},
        }.items()
    },
    (1361, "Cam_SensorState"): {0: "Init", 1: "OK", 2: "Reduced", 3: "Blocked"},
    (1361, "Cam_ObjectStatus"): {0: "Init", 1: "OK", 2: "Reduced"},
    (1361, "Cam_LaneStatus"): {0: "Init", 1: "OK", 2: "Reduced", 3: "No lines"},
    (1362, "SpeedLimit_Source"): {1: "Camera", 2: "Map"},
    (1374, "Road_Width"): {255: "Not available"},
    (1374, "Road_Curvature"): {-32768: "Not available"},
    (1374, "Road_Heading"): {-2048: "Not available"},
    **{
        (i, f"Sign{n}_{name}"): texts
        for n, i in enumerate(SIGN_IDS, 1)
        for name, texts in {
            "Type": SIGN_TYPES,
            "Value": {255: "Not available"},
            "Supplement": {
                0: "None",
                1: "In 100 m",
                2: "Children",
                3: "When wet",
                4: "Trucks only",
                5: "Wild animals",
            },
            "Lane": LANES,
            "Unit": {0: "None", 1: "km/h", 2: "mph"},
            "Country": {0: "Unknown", 1: "Germany"},
        }.items()
    },
    **{
        (i, f"TrafficLight{n}_{name}"): texts
        for n, i in enumerate(LIGHT_IDS, 1)
        for name, texts in {
            "Color": {0: "Unknown", 1: "Red", 2: "Yellow", 3: "Green", 4: "Red and yellow"},
            "Arrow": {0: "None", 1: "Left", 2: "Straight on", 3: "Right"},
            "Type": {0: "Unknown", 1: "Cars", 2: "Pedestrians", 3: "Warning light"},
            "Lane": LANES,
        }.items()
    },
    **{
        (i, f"Lane{side}_{name}"): texts
        for side, i in LINE_IDS.items()
        for name, texts in {
            "Type": {0: "Unknown", 1: "Solid", 2: "Dashed"},
            "Color": {0: "Unknown", 1: "White", 2: "Yellow"},
            "Quality": {0: "Unknown", 1: "Low", 2: "Medium", 3: "High"},
            "DepartureSide": {0: "None", 1: "Left", 2: "Right"},
            "TLC": {255: "Not available"},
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
    + "".join(_SIGN.format(id=i, n=n) for n, i in enumerate(SIGN_IDS, 1))
    + "".join(_LIGHT.format(id=i, n=n) for n, i in enumerate(LIGHT_IDS, 1))
    + "".join(_LINE.format(id=i, side=x) for x, i in LINE_IDS.items())
    + "".join(_EDGE.format(id=1370 + k, side=x) for k, x in enumerate(EDGES))
    + _ray_messages()
)
TEXTS = "".join(
    f"VAL_ {i} {name} " + " ".join(f'{k} "{v}"' for k, v in texts.items()) + " ;\n"
    for (i, name), texts in _VALUES.items()
)

# When the car passes it, on which side it is, its type, its value, how high it is, the small sign
# below it, and its lane
SIGNS = [
    (9, -5.5, 6, 0, 2.2, 0, 5), (15.5, -5.5, 1, 50, 2.2, 0, 5), (20, -5.5, 4, 0, 2.2, 0, 5),
    (25, -5.5, 1, 30, 2.2, 2, 5), (39, -5.5, 2, 30, 2.2, 0, 5), (47, -5.5, 3, 0, 2.3, 1, 5),
    (52, 6.1, 5, 0, 2.2, 0, 2), (59, -5.5, 1, 30, 2.2, 0, 5), (67.5, -5.5, 7, 0, 2.2, 0, 5),
]  # fmt: skip
# m, as in Germany where one drives 21 to 80 km/h. The others are as wide as they are high. They are
# larger on faster roads, and the largest above a motorway
SIGN_SIZES = {3: (0.9, 0.8), 8: (0.9, 0.9), 9: (0.9, 0.8)}
FASTER, ABOVE = 1.25, 2.0  # times larger
LIMITS = [(0, 0), (15.5, 50), (25, 30), (39, 50), (59, 30)]  # km/h from this second on
# In m behind the place where the car stops, to the side, and up: the light for the own car, the one
# for those who turn left, on the other side of the crossing, and the one for pedestrians
LIGHTS = [(8.0, -5.5, 2.8), (20.0, 5.9, 2.8), (10.5, 5.9, 2.3)]
WARNING_LIGHT = (47, -5.5, 3.2)  # above the sign that the car passes then. It flashes
SEEN = 60  # m


def light_color(p: np.ndarray) -> np.ndarray:
    """Red for the pedestrian that walks across."""
    return np.select([p < 65, p < 66, p < 73, p < 74], [3, 2, 1, 4], 3)


def left_color(p: np.ndarray) -> np.ndarray:
    """The same a second later, for those who turn left."""
    return light_color(p - 1)


def walkers_color(p: np.ndarray) -> np.ndarray:
    """Green a bit later than the cars have red, and red again before they drive."""
    return np.where((p > 67.5) & (p < 71), 3, 1)


def about(t: np.ndarray, one: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    """All that the radar says about one object of its list."""
    there, guessed = one["valid"] > 0, one["guessed"]
    starts = np.flatnonzero(np.diff(one["id"] * there, prepend=0) != 0)
    first = np.zeros(len(t), int)
    first[starts] = starts
    age = (np.arange(len(t)) - np.maximum.accumulate(first)) // 5
    closer = np.maximum(-one["speed_x"], 1e-3)
    over_ground = np.abs(one["speed_x"] + one["own"])
    still = (over_ground < 0.4) & (np.abs(one["speed_y"]) < 0.4)
    accel, sideways = np.gradient(one["speed_x"], t), np.gradient(one["speed_y"], t)
    turns = np.gradient(np.unwrap(one["heading"]), t)
    changes = np.diff(one["id"] * there, prepend=0, append=0) != 0
    for x in (accel, sideways, turns):
        x[changes[1:] | changes[:-1]] = 0  # the speed of another one is no acceleration
    # Only what is in front of the car. 25.5 means that there is no time.
    hits = (np.abs(one["distance_y"]) < 1.8) & (one["distance_x"] < 25 * closer)
    far = one["distance_x"].clip(0, 130)
    along = one["speed_x"] + one["own"]
    across = np.abs(one["speed_y"]) > np.abs(along)
    way = np.select([one["parked"] > 0, one["crosses"] > 0, one["class"] != 3, still, across],
                    [0, 3, 1 + one["against"], 0, 3], np.where(along < 0, 2, 1))  # fmt: skip
    likely = np.where(guessed > 0, 95 - guessed * 30, 60 + np.minimum(age, 38))
    return {
        "DistX": one["distance_x"], "DistY": one["distance_y"],
        "RelVelX": one["speed_x"], "RelVelY": one["speed_y"], "Heading": one["turned"],
        "Class": one["class"], "Valid": there, "ID": one["id"],
        "Length": one["length"], "Width": one["width"],
        "ExistProb": likely, "Predicted": guessed > 0,
        "MotionType": np.where(one["parked"] > 0, 4, np.where(still, 3, 2)),
        "RefPoint": np.where(one["against"] > 0, 4, 0),
        "Selected": one["selected"],
        "RCS": RCS[one["class"].astype(int)],
        "AccelX": np.clip(accel, -25, 25), "AccelY": np.clip(sideways, -25, 25),
        "AccelXStd": 0.15 + far * 0.005, "AccelYStd": 0.2 + far * 0.008,
        "Age": np.minimum(age, 1023),
        "TTC": np.where(hits, one["distance_x"] / closer, NO_TIME),
        "DistXStd": 0.1 + far * 0.003, "DistYStd": 0.1 + far * 0.008,
        "RelVelXStd": 0.04 + far * 0.002, "RelVelYStd": 0.1 + far * 0.004,
        "Direction": way, "Lane": one["lane"], "Occlusion": one["hidden"],
        "ClassProb": np.where(one["class"] > 0, 50 + np.minimum(age, 45), 30),
        "ObstacleProb": np.where(one["class"] > 0, 98, 70) * likely / 100,
        "YawRate": np.clip(np.degrees(turns), -100, 100),
    }  # fmt: skip


def stands(p: np.ndarray, way: np.ndarray) -> tuple[list, list]:
    """The signs and lights beside the road that the car drives."""
    signs = [(np.interp(when, p, way) + 2, *more) for when, *more in SIGNS]
    end = float(np.interp(68, p, way)) + 2.7
    car, left, walkers = LIGHTS
    when, *more = WARNING_LIGHT
    return (
        signs,
        [  # place in the list, ID, where, color, flashing, arrow, type, lane, height
            (1, 7, (end + car[0], *car[1:]), light_color, 0, 2, 1, 1, 0.9),
            (2, 8, (end + left[0], *left[1:]), left_color, 0, 1, 1, 2, 0.9),
            (3, 9, (end + walkers[0], *walkers[1:]), walkers_color, 0, 0, 2, 0, 0.6),
            (3, 10, (float(np.interp(when, p, way)) + 2, *more), lambda _: 2, 1, 0, 3, 5, 0.3),
        ],
    )


class Camera:
    """Signs, the light, the edges and the free space, from a camera at this place on the car."""

    def __init__(
        self, x: float, z: float, road: tuple, signs: list, lights: list, seen: float = SEEN,
        larger: float = 1,
    ) -> None:  # fmt: skip
        self.x, self.z, self.seen, self.larger = x, z, seen, larger
        self.stands, self.lamps = signs, lights
        self.way, self.xs, self.ys, self.turn = self.road = road
        self.look([], {"x": np.zeros(1)})

    def look(self, others: list[dict], own: dict) -> None:
        """A truck can be in front of the signs and lights."""
        place = {"name": "Cam", "x": self.x, "y": 0.0, "z": self.z}
        lamps = [at for _, _, at, *_ in self.lamps]
        boards = [(at, side, up) for at, side, _, _, up, *_ in self.stands] + lamps
        free = in_picture(boards, self.road, others, own, place)
        self.free, self.lit = free[: len(self.stands)], free[len(self.stands) :]

    def _place(self, at: float, side: float, own: tuple[float, float, float]):
        h = np.interp(at, self.way, self.turn)
        dx = np.interp(at, self.way, self.xs) - side * np.sin(h) - own[0]
        dy = np.interp(at, self.way, self.ys) + side * np.cos(h) - own[1]
        c, s = np.cos(own[2]), np.sin(own[2])
        return dx * c + dy * s - self.x, dy * c - dx * s

    def signs(self, own: tuple, now: int) -> dict[int, dict[str, float]]:
        """Each sign keeps its place in the list and its ID, until it is some metres behind."""
        found = {n: {} for n in range(1, len(SIGN_IDS) + 1)}
        for i, (at, side, kind, value, up, more, lane) in enumerate(self.stands):
            x, y = self._place(at, side, own)
            ahead = abs(y) < x < self.seen
            if ahead and not self.free[i][now]:
                continue
            if ahead or (-8 < x < self.seen and abs(y) < 10):  # still known for a moment
                larger = ABOVE if up > 5 else self.larger
                width, height = (v * larger for v in SIGN_SIZES.get(kind, (0.6, 0.6)))
                found[i % len(found) + 1] = {
                    "ID": 20 + i, "Valid": 1, "Type": kind, "Value": value,
                    "DistX": x, "DistY": y, "DistZ": up - 0.32 - self.z,
                    "Confidence": min(99, 110 - max(x, 0)), "ExistProb": 98 if ahead else 60,
                    "Passed": x < 0, "Supplement": more, "Lane": lane, "Country": 1,
                    "Width": width, "Height": height, "Unit": int(kind in (1, 2)),
                }  # fmt: skip
        return found

    def lights(self, own: tuple, p: float, now: int) -> dict[int, dict[str, float]]:
        found = {n: {} for n in range(1, len(LIGHT_IDS) + 1)}
        for free, one in zip(self.lit, self.lamps, strict=True):
            n, number, (at, side, up), color, flashing, arrow, kind, lane, height = one
            x, y = self._place(at, side, own)
            if 1 < x < self.seen and abs(y) < x and free[now]:
                found[n] = {
                    "ID": number, "Valid": 1, "Color": int(color(np.array(p))),
                    "Flashing": flashing,
                    "DistX": x, "DistY": y, "DistZ": up - 0.32 - self.z,
                    "Confidence": 97, "ExistProb": 99, "Relevant": int(n == 1),
                    "Arrow": arrow, "Type": kind, "Lane": lane, "Height": height,
                }  # fmt: skip
        return found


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
