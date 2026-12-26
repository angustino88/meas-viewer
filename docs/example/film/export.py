"""The calculated world of a drive, for every picture, as plain numbers. Runs with the project."""

import pickle, sys
from pathlib import Path
import numpy as np
from app import samples_video as v
from app.samples import vehicle_drive, vehicle_scenes
from app.samples_scenarios import SCENARIOS, Trip, scene

O = Path(__file__).parent / "worlds"
O.mkdir(exist_ok=True)


def out(name, s):
    f = v.Film(s)
    k = np.arange(0, len(s.t), f.step)
    way, xs, ys, turn = s.road

    def place(at, side):
        h = float(np.interp(at, way, turn))
        return (
            float(np.interp(at, way, xs) - side * np.sin(h)),
            float(np.interp(at, way, ys) + side * np.cos(h)),
            h,
        )

    th = []
    for one, fa in zip(s.others, f.ways):
        kinds = fa["kinds"]
        # one place in a list can hold several things, one after the other
        dim = np.stack([one["length"], one["width"]], 1) if "size" not in one else None
        ids = one["id"] if "id" in one and dim is not None else np.zeros(len(s.t))
        for u in np.unique(ids[fa["active"]]):
            act = fa["active"] & (ids == u)
            i = int(np.argmax(act))
            th.append(
                dict(
                    kind=int(kinds[i]),
                    size=tuple(map(float, fa["size"] if dim is None else dim[i])),
                    active=act[k],
                    x=np.asarray(one["x"])[k],
                    y=np.asarray(one["y"])[k],
                    h=np.unwrap(np.asarray(one["heading"])[k]),
                    way=fa["way"][k],
                    brakes=fa["brakes"][k],
                    still=bool(
                        np.broadcast_to(
                            one["parked"] if "parked" in one else one["still"], len(s.t)
                        )[i]
                    ),
                    against=bool(np.broadcast_to(one["against"], len(s.t))[i]),
                    crosses=fa["crosses"] is not None,
                )
            )
    d = dict(
        name=name,
        t=s.t[k] + s.starts,
        cam=s.camera,
        x=s.own["x"][k],
        y=s.own["y"][k],
        h=np.unwrap(s.own["heading"][k]),
        speed=s.own["speed"][k],
        accel=np.gradient(s.own["speed"], 0.01)[k],
        along=s.along[k],
        road=tuple(map(np.asarray, s.road)),
        lines=s.lines,
        edges=s.edges,
        gaps=f.gaps,
        no_lines=s.no_lines,
        yellow=s.yellow,
        other_side=s.other_side,
        bays=s.bays,
        place=s.place,
        walks=f.walks,
        stops=f.stops,
        lanes=f.lanes,
        streets=[(train, *map(float, p)) for (_, train), p in f.streets.items()],
        signs=[(*place(x[0], x[1]), *map(float, x[1:])) for x in s.signs],
        signs_are=s.signs_are,
        lights=[
            dict(
                at=place(*x[2][:2]),
                side=x[2][1],
                up=x[2][2],
                color=np.array([int(x[3](np.array(p))) for p in s.t[k]]),
                flash=x[4],
                arrow=x[5],
                type=x[6],
                high=x[8],
            )
            for x in s.lights
        ],
        fog=s.fog,
        sun=None if s.sun is None else float(s.sun),
        things=th,
    )
    pickle.dump(d, open(O / f"{name}.pkl", "wb"))
    print(name, len(th), "things", len(k), "pictures")


if __name__ == "__main__":
    for n in sys.argv[1:] or ["vehicle", *SCENARIOS]:
        if n == "vehicle":
            t = np.arange(0, 120, 0.01)
            for j, s in enumerate(vehicle_scenes(t, vehicle_drive(t))):
                out(f"vehicle{j}", s)
        else:
            out(n, scene(n, Trip(SCENARIOS[n])))
