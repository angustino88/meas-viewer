# --- people from the CC0 data of MakeHuman, and what they ride
import gzip, json

MH = R + "/dl/mh/x"
MP = R + "/dl/mpfb/x/data"


def objfile(p):
    v, vt, f, ft, g = [], [], [], [], []
    cur = ""
    for l in open(p, errors="replace"):
        s = l.split()
        if not s:
            continue
        if s[0] == "v":
            v.append(tuple(map(float, s[1:4])))
        elif s[0] == "vt":
            vt.append(tuple(map(float, s[1:3])))
        elif s[0] == "g":
            cur = s[1] if len(s) > 1 else ""
        elif s[0] == "f":
            q = [x.split("/") for x in s[1:]]
            f.append([int(x[0]) - 1 for x in q])
            ft.append([int(x[1]) - 1 if len(x) > 1 and x[1] else 0 for x in q])
            g.append(cur)
    return np.array(v), np.array(vt or [(0, 0)]), f, ft, g


BV, BT, BF, BFT, BG = objfile(MP + "/3dobjs/base.obj")


def target(v, n, w=1.0):
    for l in gzip.open(f"{MP}/targets/macrodetails/{n}.target.gz", "rt"):
        s = l.split()
        if len(s) == 4 and not l.startswith("#"):
            v[int(s[0])] += w * np.array([float(x) for x in s[1:]])


RIG = json.load(open(MP + "/rigs/standard/rig.game_engine.json"))
WG = json.load(open(MP + "/rigs/standard/weights.game_engine.json"))["weights"]
BN = [b for b in RIG]
WM = np.zeros((len(BV), len(BN)), np.float32)
for j, b in enumerate(BN):
    for i, w in WG.get(b, []):
        WM[i, j] = w
WM /= np.maximum(WM.sum(1, keepdims=True), 1e-6)
JV = {}  # the joints are small cubes in the file
for f, g in zip(BF, BG):
    if g.startswith("joint"):
        JV.setdefault(g, set()).update(f)
if not JV:
    pass


def clothes(p, v):
    """Fits a piece of clothing to this body: its places, faces, and what it follows."""
    d, n = os.path.split(p)
    of = n.replace(".mhclo", ".obj")
    sc_ = {}
    rows = []
    dele = set()
    mode = ""
    for l in open(p, errors="replace"):
        s = l.split()
        if not s or s[0] == "#":
            continue
        if s[0] == "obj_file":
            of = s[1]
        elif s[0] in ("x_scale", "y_scale", "z_scale"):
            sc_[s[0][0]] = (int(s[1]), int(s[2]), float(s[3]))
        elif s[0] == "verts":
            mode = "v"
        elif s[0] == "delete_verts":
            mode = "d"
        elif mode == "v" and (s[0].isdigit()):
            rows.append([float(x) for x in s])
        elif mode == "d":
            k = 0
            s = [x for x in s]
            while k < len(s):
                if k + 2 < len(s) and s[k + 1] == "-":
                    dele.update(range(int(s[k]), int(s[k + 2]) + 1))
                    k += 3
                elif s[k].isdigit():
                    dele.add(int(s[k]))
                    k += 1
                else:
                    k += 1
        elif mode == "v" and rows:
            mode = ""
    S_ = np.array(
        [
            abs(v[sc_[a][0]][i] - v[sc_[a][1]][i]) / sc_[a][2] if a in sc_ else 1.0
            for i, a in enumerate("xyz")
        ]
    )
    out = np.empty((len(rows), 3))
    w = np.zeros((len(rows), len(BN)), np.float32)
    for k, r in enumerate(rows):
        if len(r) == 1:
            i = int(r[0])
            out[k] = v[i]
            w[k] = WM[i]
        else:
            i = [int(x) for x in r[:3]]
            c = np.array(r[3:6])
            out[k] = c @ v[i] + (np.array(r[6:9]) * S_ if len(r) > 8 else 0)
            w[k] = np.clip(c, 0, None) @ WM[i]
    w /= np.maximum(w.sum(1, keepdims=True), 1e-6)
    _, vt, f, ft, _ = objfile(f"{d}/{of}")
    return out, vt, f, ft, w, dele


def skinmat(n, p, tint=(1, 1, 1), rough=0.7, alpha=False):
    if n in D.materials:
        return D.materials[n]
    m = mat(n, (1, 1, 1), rough)
    t = m.node_tree
    i = t.nodes.new("ShaderNodeTexImage")
    i.image = image(p)
    v = t.nodes.new("ShaderNodeVectorMath")
    v.operation = "MULTIPLY"
    v.inputs[1].default_value = tint
    t.links.new(i.outputs[0], v.inputs[0])
    t.links.new(v.outputs[0], t.nodes["Principled BSDF"].inputs["Base Color"])
    if alpha:
        t.links.new(i.outputs[1], t.nodes["Principled BSDF"].inputs["Alpha"])
    return m


def rotm(ax, a):
    a = math.radians(a)
    c, s = math.cos(a), math.sin(a)
    return np.array(
        {
            "x": ((1, 0, 0), (0, c, -s), (0, s, c)),
            "y": ((c, 0, s), (0, 1, 0), (-s, 0, c)),
            "z": ((c, -s, 0), (s, c, 0), (0, 0, 1)),
        }[ax]
    )


class Person:
    def __init__(s, n, sex, age, suit, shoe, skin, hair, height, tint=(1, 1, 1), pants=None):
        v = BV.copy()
        target(v, f"caucasian-{sex}-{age}")
        target(v, f"universal-{sex}-{age}-averagemuscle-averageweight")
        s.n = n
        parts = []
        dele = set()
        for kind, x, t in (
            ("clothes", suit, tint),
            ("clothes", shoe, (0.5, 0.5, 0.5)),
            ("hair", hair, (0.8, 0.7, 0.6)),
        ):
            if not x:
                continue
            p = f"{MH}/{kind}/{x}/{x}.mhclo"
            o, vt, f, ft, w, de = clothes(p, v)
            if kind == "clothes":
                dele |= de
            im = [
                l.split()[1]
                for l in open(
                    f"{MH}/{kind}/{x}/"
                    + [q for q in os.listdir(f"{MH}/{kind}/{x}") if q.endswith(".mhmat")][0]
                )
                if l.startswith("diffuseTexture")
            ][0]
            parts.append(
                (
                    o,
                    vt,
                    f,
                    ft,
                    w,
                    skinmat(f"{n}_{x}", f"{MH}/{kind}/{x}/{im}", t, 0.75, kind == "hair"),
                )
            )
        keepf = [
            k
            for k, (f, g) in enumerate(zip(BF, BG))
            if g == "body" and not all(i in dele for i in f)
        ]
        sk = [q for q in os.listdir(f"{MH}/skins/{skin}") if "diffuse" in q and q.endswith(".png")][
            0
        ]
        parts.insert(
            0,
            (
                v,
                BT,
                [BF[k] for k in keepf],
                [BFT[k] for k in keepf],
                WM,
                skinmat(f"skin_{skin}", f"{MH}/skins/{skin}/{sk}", rough=0.55),
            ),
        )
        ax = lambda q: np.stack([q[:, 2], q[:, 0], q[:, 1]], -1) * 0.1
        body = ax(v)
        lo = min(ax(p[0])[:, 2].min() for p in parts if p[4] is not WM)
        lo = min(lo, body[[i for k in keepf for i in BF[k]], 2].min())
        top = body[[i for k in keepf for i in BF[k]], 2].max()
        s.k = height / (top - lo)
        s.lo = lo
        s.parts = [((ax(p[0]) - (0, 0, lo)) * s.k,) + p[1:] for p in parts]
        s.J = {}
        for b in BN:
            h = RIG[b]["head"]
            c = h.get("cube_name")
            if c in JV:
                s.J[b] = (ax(v[list(JV[c])]).mean(0) - (0, 0, lo)) * s.k
            else:
                x, y, z = h["default_position"]
                s.J[b] = (np.array((-y, x, z)) - (0, 0, lo)) * s.k
        s.made = {}

    def pose(s, key, turns, ground=True, shift=(0, 0, 0)):
        """Turns the bones, each around its own joint. In degrees: y lets it swing, x to the side."""
        if key in s.made:
            return s.made[key]
        Gm = {}

        def g(b):
            if b in Gm:
                return Gm[b]
            p = RIG[b].get("parent")
            A_, t = g(p) if p else (np.eye(3), np.zeros(3))
            r = np.eye(3)
            for a, q in turns.get(b, ()):
                r = rotm(a, q) @ r
            j = s.J[b]
            Gm[b] = (A_ @ r, A_ @ (j - r @ j) + t)
            return Gm[b]

        A_ = np.stack([g(b)[0] for b in BN])
        T_ = np.stack([g(b)[1] for b in BN])
        V, F, U, FM, mats = [], [], [], [], []
        b0 = 0
        for v, vt, f, ft, w, m in s.parts:
            p = np.einsum("nj,jab,nb->na", w, A_, v) + w @ T_
            V.append(p)
            F += [[b0 + i for i in q] for q in f]
            U += [vt[i] for q in ft for i in q]
            FM += [len(mats)] * len(f)
            mats.append(m)
            b0 += len(v)
        V = np.concatenate(V)
        used = np.unique([i for q in F for i in q])
        V = V - (0, 0, V[used, 2].min()) if ground else V + np.array(shift)
        remap = np.full(len(V), -1)
        remap[used] = np.arange(len(used))
        me = D.meshes.new(s.n + str(key))
        me.from_pydata(V[used].tolist(), [], [[int(remap[i]) for i in q] for q in F])
        for m in mats:
            me.materials.append(m)
        me.uv_layers.new(name="UVMap").data.foreach_set("uv", np.asarray(U, np.float32).ravel())
        me.polygons.foreach_set("material_index", FM)
        me.polygons.foreach_set("use_smooth", [True] * len(F))
        me.update()
        s.made[key] = me
        return me

    def walk(s, k, n=12, fast=1.0):
        t = {}
        for sd, sg, o in (("l", 1, 0), ("r", -1, math.pi)):
            f = (2 * math.pi * k / n + o) % (2 * math.pi) if k is not None else 0
            g = lambda c, w_: math.exp(-(((f - c) / w_) ** 2))
            hip = (24 * math.cos(f) + 3) * fast if k is not None else 0
            knee = (
                (6 + 56 * g(1.42 * math.pi, 0.55) + 13 * g(0.3 * math.pi, 0.42))
                * (fast if fast > 1 else 1)
                if k is not None
                else 2
            )
            arm = -20 * math.cos(f) * fast if k is not None else 2
            t[f"thigh_{sd}"] = [("y", -hip)]
            t[f"calf_{sd}"] = [("y", knee)]
            t[f"foot_{sd}"] = [("y", (hip - knee) * 0.35 if k is not None else 0)]
            t[f"upperarm_{sd}"] = [("x", -36 * sg), ("y", -arm)]
            t[f"lowerarm_{sd}"] = [("y", (26 if k is not None else 30) if fast == 1 else -30)]
        t["spine_01"] = [("y", 2 * fast)]
        return s.pose(("w", k, fast), t)


PEOPLE = None


def folk():
    global PEOPLE
    if PEOPLE is None:
        PEOPLE = dict(
            adult=[
                Person(
                    "a",
                    "male",
                    "young",
                    "male_casualsuit04",
                    "shoes01",
                    "young_caucasian_male",
                    "short02",
                    1.78,
                ),
                Person(
                    "b",
                    "female",
                    "young",
                    "female_casualsuit01",
                    "shoes03",
                    "young_caucasian_female",
                    "bob02",
                    1.67,
                    (1.5, 0.75, 0.6),
                ),
                Person(
                    "c",
                    "male",
                    "old",
                    "male_casualsuit02",
                    "shoes02",
                    "middleage_caucasian_male",
                    "short01",
                    1.76,
                    (0.75, 0.75, 0.7),
                ),
                Person(
                    "d",
                    "female",
                    "young",
                    "female_elegantsuit01",
                    "shoes04",
                    "young_african_female",
                    "ponytail01",
                    1.70,
                    (0.6, 0.7, 0.9),
                ),
                Person(
                    "e",
                    "male",
                    "young",
                    "male_casualsuit06",
                    "shoes05",
                    "young_asian_male",
                    "short03",
                    1.74,
                    (1.3, 1.1, 0.7),
                ),
                Person(
                    "f",
                    "male",
                    "young",
                    "male_worksuit01",
                    "shoes06",
                    "middleage_caucasian_male",
                    "short04",
                    1.8,
                ),
            ],
            child=[
                Person(
                    "g",
                    "male",
                    "child",
                    "male_casualsuit03",
                    "shoes01",
                    "young_caucasian_male2",
                    "short02",
                    1.28,
                ),
                Person(
                    "h",
                    "female",
                    "child",
                    "male_casualsuit01",
                    "shoes03",
                    "young_caucasian_female2",
                    "long01",
                    1.22,
                ),
            ],
        )
    return PEOPLE


def walker(th, n):
    d = np.hypot(th["x"] - W["x"], th["y"] - W["y"])
    act = th["active"]
    step = np.hypot(np.diff(th["x"], prepend=th["x"][0]), np.diff(th["y"], prepend=th["y"][0])) * 10
    goes = step > 0.25
    young = (
        base == "city"
        and th["crosses"]
        and (np.abs(W["t"][np.argmax(act)] - 3) < 1 or abs(W["t"][np.argmax(act)] - 57.5) < 1)
    )
    fam = folk()["child" if young else "adult"]
    p = fam[n % len(fam)]
    run = young and step.max() > 2.5
    stride = (1.45 if not run else 2.2) * p.k / 10 * 10 / 10 * 1.0
    stride = (2.1 if run else 1.42) * (p.J["head"][2] / 1.5)
    ph = np.floor(th["way"] / stride * 12 + n * 5).astype(int) % 12
    ph = np.where(goes, ph, -1)
    near = (d < 70) & act
    if not near.any():
        near = act
    use = np.unique(ph[near])
    ph = np.where(near | ~act, ph, use[0]) if len(use) else ph
    for u in np.unique(ph[act]):
        o = link(
            D.objects.new(f"p{n}_{u}", p.walk(None if u < 0 else int(u), fast=1.5 if run else 1.0))
        )
        q = dict(th)
        q["active"] = act & (ph == u)
        q["brakes"] = np.zeros(T, bool)
        q["still"] = False
        move(o, q, 0.0 if th["crosses"] or abs(0) > 0 else 0.0)


def bicycle():
    b = Build()
    red = mat("frame", (0.05, 0.16, 0.3), 0.3, coat=0.7)
    r = 0.335
    w0, w1 = -0.52, 0.52
    hub = lambda x: (x, 0, r)
    for x in (w0, w1):
        b.ring(hub(x), (0, 1, 0), r - 0.018, 0.019, M["rubber"], 36, 8)
        b.ring(hub(x), (0, 1, 0), r - 0.042, 0.011, M["rim"], 36, 6)
        b.tube((x, -0.05, r), (x, 0.05, r), 0.02, M["rim"], 10)
        for k in range(14):
            a = 2 * math.pi * k / 14
            b.tube(
                (x, 0.012 * (-1) ** k, r),
                (x + (r - 0.05) * math.cos(a), 0, r + (r - 0.05) * math.sin(a)),
                0.0018,
                M["rim"],
                4,
                caps=False,
            )
    bb = (-0.08, 0, 0.3)
    seat = (-0.24, 0, 0.86)
    hd = (0.36, 0, 0.86)
    hl = (0.4, 0, 0.72)
    for p, q, k in (
        (bb, seat, 0.017),
        (seat, hd, 0.017),
        (bb, hl, 0.02),
        ((w0, 0.04, r), (-0.21, 0.02, 0.76), 0.009),
        ((w0, -0.04, r), (-0.21, -0.02, 0.76), 0.009),
        ((w0, 0.045, r), bb, 0.011),
        ((w0, -0.045, r), bb, 0.011),
        (hl, (w1, 0.05, r), 0.013),
        (hl, (w1, -0.05, r), 0.013),
        (hd, (0.33, 0, 1.0), 0.016),
    ):
        b.tube(p, q, k, red, 10)
    b.tube((0.33, -0.3, 1.03), (0.33, 0.3, 1.03), 0.012, M["black"], 8)
    b.tube((0.33, 0, 0.98), (0.33, 0, 1.04), 0.015, M["black"], 8)
    for s in (-1, 1):
        b.tube((0.33, s * 0.3, 1.03), (0.24, s * 0.31, 1.02), 0.016, M["black"], 8)
    b.box((-0.38, -0.1), (-0.075, 0.075), (0.9, 0.95), M["black"], 0.022)
    b.box((-0.62, -0.58), (-0.03, 0.03), (0.62, 0.68), M["tail"])
    b.ring(bb, (0, 1, 0), 0.09, 0.008, M["black"], 24, 6)
    for x in (w0, w1):
        v = []
        for a in np.linspace(0.25, 2.4 if x == w0 else 1.9, 12):
            v += [
                (
                    x + (r + 0.03) * math.cos(math.pi - a if x == w0 else a + 0.6),
                    s * 0.028,
                    r + (r + 0.03) * math.sin(math.pi - a if x == w0 else a + 0.6),
                )
                for s in (-1, 1)
            ]
        b.raw(v, [(2 * i, 2 * i + 2, 2 * i + 3, 2 * i + 1) for i in range(11)], M["black"])
    return b.done("bicycle").data


def motorbike():
    b = Build()
    r = 0.31
    c = mat("mbpaint", (0.35, 0.02, 0.02), 0.2, coat=1)
    for x, w in ((-0.72, 0.085), (0.74, 0.06)):
        b.ring((x, 0, r), (0, 1, 0), r - w, w, M["rubber"], 36, 12)
        b.ring((x, 0, r), (0, 1, 0), r - w * 2 + 0.01, 0.018, M["black"], 30, 6)
        b.tube((x, -0.06, r), (x, 0.06, r), 0.12, M["steel"], 16)
    b.box((-0.3, 0.3), (-0.17, 0.17), (0.3, 0.68), M["black"], 0.08)
    b.box((-0.12, 0.38), (-0.17, 0.17), (0.66, 1.0), c, 0.1, (-0.05, 0.3))
    b.box((-0.85, -0.05), (-0.14, 0.14), (0.72, 0.86), M["black"], 0.05)
    b.box((-1.02, -0.55), (-0.11, 0.11), (0.74, 0.92), c, 0.05)
    b.box((0.3, 0.75), (-0.19, 0.19), (0.7, 1.12), c, 0.1, (0.3, 0.55))
    b.box((0.5, 0.7), (-0.13, 0.13), (1.1, 1.34), M["glass"], 0.04, (0.42, 0.5))
    for s in (-1, 1):
        b.tube((0.74, s * 0.1, r), (0.48, s * 0.11, 1.02), 0.028, M["steel"], 10)
        b.tube((0.44, s * 0.1, 1.05), (0.34, s * 0.38, 1.04), 0.018, M["black"], 8)
        b.tube((0.4, s * 0.36, 1.06), (0.36, s * 0.42, 1.24), 0.008, M["black"], 6)
        b.box((0.34, 0.38), (s * 0.44 - 0.07, s * 0.44 + 0.07), (1.2, 1.29), M["black"], 0.015)
        b.tube((-0.72, s * 0.1, r), (-0.2, s * 0.1, 0.45), 0.03, M["black"], 8)
    b.tube((-0.25, -0.2, 0.35), (-0.95, -0.22, 0.5), 0.055, M["steel"], 14)
    b.box((-1.05, -1.01), (-0.09, 0.09), (0.8, 0.87), M["tail"])
    b.box((-1.08, -1.05), (-0.1, 0.1), (0.52, 0.66), M["plate"])
    b.box((-1.05, -0.9), (-0.02, 0.02), (0.55, 0.8), M["black"])
    b.box((0.74, 0.78), (-0.12, 0.12), (0.86, 0.98), M["head"])
    return b.done("motorbike").data


RIDE = {}


def BIKER():
    if "biker" not in RIDE:
        RIDE["biker"] = Person(
            "k",
            "male",
            "young",
            "male_casualsuit03",
            "shoes06",
            "middleage_caucasian_male",
            "",
            1.8,
            (0.16, 0.16, 0.18),
        )
    return RIDE["biker"]


def helmet(m, p, c, key):
    """Puts a helmet on the head of this pose."""
    return


def rider(th, n, motor):
    kind = "m" if motor else "b"
    if kind not in RIDE:
        RIDE[kind] = motorbike() if motor else bicycle()
    o = link(D.objects.new("ride", RIDE[kind]))
    q = dict(th)
    if motor:
        o["brake"] = 0.0
    q["brakes"] = th["brakes"] if motor else np.zeros(T, bool)
    move(o, q)
    fam = folk()["adult"]
    p = BIKER() if motor else fam[(0, 4, 2, 1)[n % 4]]
    N = 8
    ph = np.full(T, 0) if motor else np.floor(th["way"] / 4.6 * N).astype(int) % N
    seat = np.array((-0.42, 0, 0.9) if motor else (-0.23, 0, 0.99))
    L1 = np.linalg.norm(p.J["calf_l"] - p.J["thigh_l"])
    L2 = np.linalg.norm(p.J["foot_l"] - p.J["calf_l"])
    lean = 24 if motor else 30
    for u in np.unique(ph[th["active"]]):
        t = {
            "pelvis": [("y", lean * 0.45)],
            "spine_01": [("y", lean * 0.3)],
            "spine_02": [("y", lean * 0.25)],
            "neck_01": [("y", -lean * 0.35)],
            "head": [("y", -lean * 0.35)],
        }
        hipz = seat[2] + 0.03
        for sd, sg, o_ in (("l", 1, 0), ("r", -1, math.pi)):
            a = 2 * math.pi * u / N + o_
            foot = (
                np.array((-0.08 + 0.17 * math.cos(-a), 0.3 + 0.17 * math.sin(-a) + 0.1))
                if not motor
                else np.array((-0.25, 0.42))
            )
            hj = np.array((seat[0] + 0.02, hipz))
            v = foot - hj
            dd = min(np.linalg.norm(v), L1 + L2 - 0.01)
            A1 = math.degrees(math.acos((L1 * L1 + dd * dd - L2 * L2) / (2 * L1 * dd)))
            K = 180 - math.degrees(math.acos((L1 * L1 + L2 * L2 - dd * dd) / (2 * L1 * L2)))
            base_ = math.degrees(math.atan2(v[0], -v[1]))
            fl = base_ + A1
            t[f"thigh_{sd}"] = [("y", -fl - lean * 0.45)]
            t[f"calf_{sd}"] = [("y", K)]
            t[f"foot_{sd}"] = [("y", (fl - K) * 0.8)]
            t[f"upperarm_{sd}"] = [("x", -33 * sg), ("y", -(40 if motor else 22) - lean)]
            t[f"lowerarm_{sd}"] = [("y", 22 if motor else 14)]
        J = p.J["thigh_l"] * (1, 0, 1)
        me = p.pose(("ride", kind, int(u)), t, False, (0, 0, 0))
        if "moved" not in me:
            # the pelvis turned around its joint, so take the hip back to the seat
            pj = p.J["pelvis"]
            r_ = rotm("y", lean * 0.45)
            hip = pj + r_ @ (J - pj)
            me.transform(Matrix.Translation(Vector((seat[0] + 0.02 - hip[0], 0, hipz - hip[2]))))
            me["moved"] = 1
        x = link(D.objects.new("rider", me))
        z = dict(q)
        z["brakes"] = np.zeros(T, bool)
        z["active"] = th["active"] & (ph == u)
        move(x, z)
    if True:
        # a helmet, where the head is in this pose
        key = ("helmet", kind)
        if key not in RIDE:
            t = {"pelvis": lean * 0.45, "spine_01": lean * 0.3, "spine_02": lean * 0.25}
            pos = p.J["head"].copy()
            for b_ in ("spine_02", "spine_01", "pelvis"):
                j = p.J[b_]
                pos = j + rotm("y", t[b_]) @ (pos - j)
            J = p.J["thigh_l"] * (1, 0, 1)
            pj = p.J["pelvis"]
            hip = pj + rotm("y", lean * 0.45) @ (J - pj)
            pos = pos + np.array((seat[0] + 0.02 - hip[0], 0, hipz - hip[2]))
            b = Build()
            bm = bmesh.new()
            bmesh.ops.create_uvsphere(bm, u_segments=28, v_segments=18, radius=1)
            for v in bm.verts:
                v.co = Vector(
                    (
                        v.co.x * (0.165 if motor else 0.15) + pos[0] + 0.045,
                        v.co.y * (0.135 if motor else 0.115),
                        max(v.co.z, -1 if motor else -0.05) * (0.165 if motor else 0.12)
                        + pos[2]
                        + (0.1 if motor else 0.13),
                    )
                )
            bm.verts.index_update()
            b.raw(
                [v.co[:] for v in bm.verts],
                [[v.index for v in f.verts] for f in bm.faces],
                mat("helmet" + kind, (0.6, 0.6, 0.6) if motor else (0.7, 0.7, 0.68), 0.2, coat=1),
                smooth=True,
            )
            RIDE[key] = b.done("helmet").data
        z = dict(q)
        z["brakes"] = np.zeros(T, bool)
        move(link(D.objects.new("helmet", RIDE[key])), z)


def deer():
    if "deer" in D.meshes:
        return D.meshes["deer"]
    bm = bmesh.new()

    def ell(c, s, rot=0):
        n = len(bm.verts)
        bmesh.ops.create_icosphere(bm, subdivisions=3, radius=1)
        bm.verts.ensure_lookup_table()
        m = Matrix.Translation(c) @ Matrix.Rotation(rot, 4, "Y") @ Matrix.Diagonal((*s, 1))
        for v in bm.verts[n:]:
            v.co = m @ v.co

    def limb(p, q, a, b):
        for k in range(12):
            u = k / 11
            c = [p[i] + (q[i] - p[i]) * u for i in range(3)]
            r = a + (b - a) * u
            ell(c, (r, r, max(r, math.dist(p, q) / 16)))

    ell((-0.05, 0, 0.92), (0.52, 0.17, 0.2))
    ell((-0.42, 0, 0.95), (0.24, 0.17, 0.22))
    ell((0.32, 0, 0.93), (0.26, 0.16, 0.24))
    limb((0.45, 0, 1.02), (0.7, 0, 1.42), 0.13, 0.075)
    ell((0.8, 0, 1.5), (0.15, 0.065, 0.075), 0.35)
    ell((0.92, 0, 1.455), (0.07, 0.04, 0.042), 0.35)
    for s in (-1, 1):
        ell((0.7, s * 0.085, 1.6), (0.03, 0.045, 0.09))
    for x, s, f in ((0.35, 1, 0.18), (0.35, -1, -0.12), (-0.45, 1, -0.2), (-0.45, -1, 0.16)):
        kn = (x + f * 0.5 + (0.02 if x > 0 else -0.06), s * 0.085, 0.48)
        limb((x, s * 0.09, 0.85), kn, 0.085 if x > 0 else 0.11, 0.036)
        limb(kn, (x + f * 1.2, s * 0.085, 0.03), 0.032, 0.022)
    ell((-0.64, 0, 1.0), (0.045, 0.05, 0.09))
    me = D.meshes.new("deer")
    bm.to_mesh(me)
    bm.free()
    o = link(D.objects.new("deer0", me))
    m = o.modifiers.new("r", "REMESH")
    m.mode = "VOXEL"
    m.voxel_size = 0.016
    s = o.modifiers.new("s", "SMOOTH")
    s.iterations = 5
    bpy.context.view_layer.update()
    r = D.meshes.new_from_object(o.evaluated_get(bpy.context.evaluated_depsgraph_get()))
    D.objects.remove(o)
    me.name = "x"
    r.name = "deer"
    r.materials.clear()
    fur = mat("fur", (0.115, 0.075, 0.045), 0.95)
    r.materials.append(fur)
    r.polygons.foreach_set("use_smooth", [True] * len(r.polygons))
    return r
