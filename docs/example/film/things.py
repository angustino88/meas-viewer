# --- all others, and how they move
CARS = [
    ((0.42, 0.42, 0.43), 1),
    ((0.012, 0.013, 0.015), 1),
    ((0.62, 0.62, 0.61), 1),
    ((0.09, 0.1, 0.11), 1),
    ((0.3, 0.012, 0.012), 1),
    ((0.015, 0.04, 0.13), 1),
    ((0.2, 0.21, 0.22), 1),
    ((0.03, 0.06, 0.05), 1),
    ((0.25, 0.2, 0.13), 1),
    ((0.08, 0.13, 0.2), 1),
]
# in a town: gray, black and white ones, and only now and then another color
TOWN = [0, 1, 2, 3, 5, 6, 2, 1, 9, 0, 3, 2, 4, 6, 1, 0, 7, 2, 3, 1, 5, 0, 8, 2, 6, 3, 1]
import shape

CARM = shape.kinds(car(M).data, M)


def fcurves(o, paths):
    """path -> array over all pictures. The first picture is 1."""
    ac = D.actions.new(o.name)
    ad = o.animation_data_create()
    ad.action = ac
    sl = ac.slots.new(o.id_type, o.name)
    ad.action_slot = sl
    cb = ac.layers.new("l").strips.new(type="KEYFRAME").channelbag(sl, ensure=True)
    fr = np.arange(1, T + 1, dtype=np.float32)
    for (p, i), v, inter in paths:
        v = np.asarray(v, np.float32)
        keepk = np.ones(T, bool)
        keepk[1:-1] = (v[1:-1] != v[:-2]) | (v[1:-1] != v[2:])
        f = fr[keepk]
        u = v[keepk]
        c = cb.fcurves.new(p, index=i) if i is not None else cb.fcurves.new(p)
        c.keyframe_points.add(len(f))
        c.keyframe_points.foreach_set("co", np.stack([f, u], -1).ravel())
        c.keyframe_points.foreach_set(
            "interpolation", [{"CONSTANT": 0, "LINEAR": 1}[inter]] * len(f)
        )
        c.update()


def move(o, th, z=0.0, sc_=1.0):
    act = th["active"]
    o.rotation_mode = "XYZ"
    if th["still"]:
        i = int(np.argmax(act))
        o.location = (th["x"][i], th["y"][i], z)
        o.rotation_euler[2] = th["h"][i]
        P = []
    else:
        P = [
            (("location", 0), th["x"], "LINEAR"),
            (("location", 1), th["y"], "LINEAR"),
            (("rotation_euler", 2), th["h"], "LINEAR"),
        ]
        o.location[2] = z
    if not act.all():
        P.append((("hide_render", None), ~act, "CONSTANT"))
    if th["brakes"].any() and "brake" in o:
        P.append((('["brake"]', None), th["brakes"] & act, "CONSTANT"))
    if P:
        fcurves(o, P)


trucks = {}


def near_enough(th):
    """Whether it is ever where the camera could see it."""
    d = np.hypot(th["x"] - W["x"], th["y"] - W["y"])
    return (d[th["active"]] < 450).any()


POSTM = None
exec(open(R + "/people.py").read())
for n_, th in enumerate(W["things"]):
    if not near_enough(th):
        continue
    k, size = th["kind"], th["size"]
    r = np.random.default_rng(n_ + 11)
    if k == 1:
        body = (0, 1, 2, 1, 0, 2, 1)[n_ * 3 % 7]
        body = {3.8: 1, 4.7: 3, 4.5: 2}.get(size[0], body)  # by its length
        if town and size[0] == 4.4 and body == 0 and n_ % 3:
            body = 3
        o = link(D.objects.new(f"car{n_}", CARM[body]))
        c = CARS[int(r.integers(len(CARS)))][0]
        if town:  # never the same color twice in a row
            c = CARS[TOWN[n_ % len(TOWN)]][0]
        o.color = (*c, 1)
        o["brake"] = 0.0
        tall = (1.0, 1.03, 1.05)[n_ % 3]
        o.scale = (size[0] / 4.4, size[1] / 1.8 * 0.98, tall)
        move(o, th)
    elif k == 2 and size == (18.5, 2.9):
        if "train" not in trucks:
            b = Build()
            red = mat("trainred", (0.5, 0.012, 0.014), 0.3, coat=0.6)
            L, w = 18.5, 1.45
            b.box((-L / 2 + 0.1, L / 2 - 0.1), (-w, w), (1.0, 3.85), red, 0.18)
            b.box((-L / 2 + 0.3, L / 2 - 0.3), (-w * 0.9, w * 0.9), (3.75, 4.05), M["gray"], 0.1)
            b.box((-L / 2 + 1, L / 2 - 1), (-w * 0.8, w * 0.8), (0.35, 1.05), M["black"])
            for s in (-1, 1):
                b.box(
                    (-L / 2 + 0.9, L / 2 - 0.9),
                    (s * (w + 0.002) - 0.006, s * (w + 0.002) + 0.006),
                    (2.05, 3.05),
                    M["glass"],
                )
                b.box(
                    (-L / 2 + 0.2, L / 2 - 0.2),
                    (s * (w + 0.002) - 0.004, s * (w + 0.002) + 0.004),
                    (1.25, 1.4),
                    M["white"],
                )
                for q in (-5, 4):
                    b.box(
                        (q - 0.65, q + 0.65),
                        (s * (w + 0.004) - 0.008, s * (w + 0.004) + 0.008),
                        (1.05, 3.25),
                        M["white"],
                    )
                    b.box(
                        (q - 0.5, q + 0.5),
                        (s * (w + 0.008) - 0.008, s * (w + 0.008) + 0.008),
                        (2.0, 3.1),
                        M["glass"],
                    )
                for q in (-7, -5, 5, 7):
                    b.tube((q, s * 0.7, 0.45), (q, s * 0.85, 0.45), 0.45, M["steel"], 24)
            trucks["train"] = b.done("train").data
        move(link(D.objects.new("train", trucks["train"])), th)
    elif k == 2 and size == (5.4, 2.0):
        if size not in trucks:
            trucks[size] = van(M).data
        o = link(D.objects.new(f"van{n_}", trucks[size]))
        o.color = (*[(0.66, 0.66, 0.65), (0.05, 0.08, 0.15), (0.4, 0.41, 0.42)][n_ % 3], 1)
        o["brake"] = 0.0
        move(o, th)
    elif k == 2:
        if size not in trucks:
            trucks[size] = truck(M, *size, M["tarp"] if size[0] > 9 else M["white"]).data
        o = link(D.objects.new(f"truck{n_}", trucks[size]))
        o.color = (
            *[
                (0.5, 0.51, 0.5),
                (0.02, 0.07, 0.2),
                (0.45, 0.02, 0.015),
                (0.55, 0.3, 0.02),
                (0.03, 0.12, 0.07),
            ][n_ % 5],
            1,
        )
        o["brake"] = 0.0
        move(o, th)
    elif k == 0 and size == (1.6, 0.5):
        move(link(D.objects.new("deer", deer())), th)
    elif k == 0 and size == (0.6, 1.1):
        b = models("cardboard_box_01", ["cardboard_box_01"])
        if b:
            o = link(b[0])
            v_ = np.array([x.co for x in o.data.vertices])
            d = Vector(np.ptp(v_, 0))
            o.scale = (0.6 / max(d.x, 0.01), 1.1 / max(d.y, 0.01), 0.6 / max(d.z, 0.01))
            move(o, th)
    elif k == 0 and size == (0.3, 0.3):
        pass  # a tree, in street.py
    elif k == 0 and town:
        furniture(th)
    elif k == 0:
        if POSTM is None:
            b = Build()
            if W["yellow"]:
                b.box((-0.3, 0.3), (-0.2, 0.2), (-0.0, 0.1), M["black"], 0.03)
                b.box((-0.02, 0.02), (-0.125, 0.125), (0.1, 1.1), SM["w"])
                for q in range(4):
                    z = 0.14 + q * 0.25
                    b.raw(
                        [
                            (-0.024, -0.125, z),
                            (-0.024, 0.125, z + 0.12),
                            (-0.024, 0.125, z + 0.24),
                            (-0.024, -0.125, z + 0.12),
                        ],
                        [(3, 2, 1, 0)],
                        SM["r"],
                    )
                b.tube(
                    (0, 0, 1.1), (0, 0, 1.28), 0.08, mat("amber", (1, 0.45, 0.02), 0.3, emit=3), 12
                )
            else:
                b.box((-0.05, 0.05), (-0.06, 0.06), (-0.1, 1.0), M["white"], 0.02, (-0.03, 0.05))
                b.box((-0.058, 0.056), (-0.066, 0.066), (0.68, 0.88), M["black"], 0.005)
                b.box(
                    (-0.062, -0.05),
                    (-0.025, 0.025),
                    (0.7, 0.86),
                    mat("reflector", (0.8, 0.8, 0.8), 0.15, emit=0.4),
                )
            POSTM = b.done("post").data
        move(link(D.objects.new("post", POSTM)), th)
    elif k == 3:
        walker(th, n_)
    else:
        rider(th, n_, k == 5)
# --- traffic lights
for li in W["lights"]:
    x, y, h = li["at"]
    up, hi = li["up"], li["high"]
    ped = li["type"] == 2
    names = (
        "ryg"
        if li["type"] == 1
        else "rg"
        if ped
        else "y"
        if li["type"] == 3 and (li["color"] == 2).any()
        else "r"
    )
    b = Build()
    half = hi / 2
    w = 0.17 if li["type"] == 1 else 0.14
    sp = hi / len(names)
    b.tube((0.1, 0, -0.1), (0.1, 0, up + half), 0.055, M["steel"], 14)
    b.box((-0.12, 0.05), (-w, w), (up - half - 0.03, up + half + 0.03), M["black"], 0.03)
    if li["type"] == 1:
        b.box(
            (-0.1, -0.08), (-w - 0.13, w + 0.13), (up - half - 0.18, up + half + 0.18), M["black"]
        )
    for k, c in enumerate(names):
        z = up + half - (k + 0.5) * sp
        rr = min(sp * 0.42, 0.12)
        n = 20
        v = [
            (-0.12 - q, rr * 1.1 * math.cos(a), z + rr * 1.1 * math.sin(a))
            for q in (0, 0.16)
            for a in np.linspace(-0.35, math.pi + 0.35, n)
        ]
        b.raw(v, [(i, i + 1, n + i + 1, n + i) for i in range(n - 1)], M["black"])
        m = D.materials.new("lamp")
        m.use_nodes = True
        p = m.node_tree.nodes["Principled BSDF"]
        cc = {"r": (1, 0.02, 0.01), "y": (1, 0.45, 0.01), "g": (0.02, 1, 0.35)}[c]
        p.inputs["Base Color"].default_value = (*[q * 0.12 for q in cc], 1)
        p.inputs["Emission Color"].default_value = (*cc, 1)
        p.inputs["Roughness"].default_value = 0.2
        attr(m, "Emission Strength", "on", (0.0, 7))
        L = Build()
        L.raw(
            [
                (-0.125, rr * math.cos(a), z + rr * math.sin(a))
                for a in np.linspace(0, 2 * math.pi, 24, endpoint=False)
            ],
            [tuple(range(24))[::-1]],
            m,
        )
        if li["arrow"] and c != "_":
            q = {1: 1, 2: 0, 3: -1}[li["arrow"]]
            ar = [
                (-0.8, -0.13),
                (0.1, -0.13),
                (0.1, -0.5),
                (0.8, 0),
                (0.1, 0.5),
                (0.1, 0.13),
                (-0.8, 0.13),
            ]
            ar = [(a * q, cc_) if q else (cc_, a) for a, cc_ in ar]
            ar = ar if q >= 0 and q else ar[::-1]
            L = Build()
            L.raw(
                [
                    (-0.125, rr * math.cos(a), z + rr * math.sin(a))
                    for a in np.linspace(0, 2 * math.pi, 24, endpoint=False)
                ],
                [tuple(range(24))[::-1]],
                M["black"],
            )
            pp = [(-0.13, a * rr, z + cc_ * rr) for a, cc_ in ar]
            L.raw(pp, [tuple(range(7))], m)
        o = L.done("lamp", True)
        o["on"] = 0.0
        o.matrix_world = Matrix.Translation((x, y, 0)) @ Matrix.Rotation(h, 4, "Z")
        on = np.isin(li["color"], {"r": (1, 4), "y": (2, 4), "g": (3,)}[c])
        if li["flash"]:
            on = on & (W["t"] % 1 < 0.5)
        fcurves(o, [(('["on"]', None), on, "CONSTANT")])
    o = b.done("light", True)
    o.matrix_world = Matrix.Translation((x, y, 0)) @ Matrix.Rotation(h, 4, "Z")
