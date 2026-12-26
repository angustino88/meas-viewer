"""Downloads the surfaces, skies and models of Poly Haven (CC0): python assets.py"""

import json, os, sys, urllib.request
from concurrent.futures import ThreadPoolExecutor

R = os.path.dirname(os.path.abspath(__file__)) + "/assets"


def get(u, p):
    if os.path.exists(p):
        return
    os.makedirs(os.path.dirname(p), exist_ok=True)
    d = urllib.request.urlopen(
        urllib.request.Request(u, headers={"User-Agent": "scene-builder"}), timeout=120
    ).read()
    open(p, "wb").write(d)


def info(a):
    return json.load(
        urllib.request.urlopen(
            urllib.request.Request(
                f"https://api.polyhaven.com/files/{a}", headers={"User-Agent": "scene-builder"}
            ),
            timeout=60,
        )
    )


def one(x):
    kind, a, res = x
    try:
        f = info(a)
        if kind == "hdri":
            get(f["hdri"][res]["hdr"]["url"], f"{R}/{a}.hdr")
        elif kind == "tex":
            for k in ("Diffuse", "Rough", "nor_gl"):
                if k in f:
                    get(f[k][res]["jpg"]["url"], f"{R}/{a}/{k}.jpg")
        else:
            b = f["blend"][res]["blend"]
            get(b["url"], f"{R}/{a}/{a}.blend")
            for p, v in b["include"].items():
                get(v["url"], f"{R}/{a}/{p}")
        return a, "ok"
    except Exception as e:
        return a, repr(e)[:150]


W = [
    ("hdri", a, "4k")
    for a in ("kloofendal_48d_partly_cloudy_puresky", "citrus_orchard_road_puresky")
]
W += [
    ("tex", a, "2k")
    for a in (
        "asphalt_02",
        "brick_pavement_02",
        "brick_wall_006",
        "clean_asphalt",
        "concrete_pavement",
        "gravel_stones",
        "grey_plaster",
        "leafy_grass",
        "rectangular_paving",
        "red_brick",
        "white_plaster_02",
        "yellow_plaster",
    )
]
W += [
    ("model", a, "1k")
    for a in (
        "cardboard_box_01",
        "fir_tree_01",
        "grass_bermuda_01",
        "grass_medium_01",
        "island_tree_02",
        "street_lamp_01",
        "tree_small_02",
    )
]
if __name__ == "__main__":
    with ThreadPoolExecutor(8) as p:
        for r in p.map(one, W):
            print(*r)
