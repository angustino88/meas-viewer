"""Builds the world of one drive in Blender, and takes pictures of it.

world.py NAME t=12.3,45   some pictures, into out/
world.py NAME part=1/1    all pictures that are not in frames/ yet
Also: res=640x360 spp=6 (samples) db=1 b=2 tb=4 (how often light bounces)
"""

import sys, os, math, time, pickle

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy
import numpy as np
from mathutils import Matrix, Vector
from kit import *

name, what = sys.argv[1:3]
opt = dict(x.split("=") for x in sys.argv[3:])
bpy.ops.wm.read_factory_settings(use_empty=True)
W = pickle.load(open(f"{R}/worlds/{name}.pkl", "rb"))
sc = bpy.context.scene
T = len(W["t"])
way, xs, ys, turn = W["road"]
M = common()
base = name.rstrip("01")
rng = np.random.default_rng(sum(map(ord, base)))


def place(at, side):
    h = np.interp(at, way, turn)
    return np.interp(at, way, xs) - side * np.sin(h), np.interp(at, way, ys) + side * np.cos(h), h


a0, a1 = float(W["along"].min()) - 60, min(float(W["along"].max()) + 260, way[-1] - 1)
a0 = max(a0, way[0])
al = np.arange(a0, a1, 1.0 if base in ("city", "parking", "vehicle") else 2.0)
right, left = W["edges"]["Right"][0], W["edges"]["Left"][0]
kr, kl = W["edges"]["Right"][1], W["edges"]["Left"][1]
town = base in ("city", "parking", "vehicle")
# --- ground
G = dict(
    asphalt=tex(
        "asphalt",
        "clean_asphalt" if town else "asphalt_02",
        3.2,
        tint=(1.0, 0.98, 0.95) if town else (0.8, 0.79, 0.77),
        big=0.22,
        sat=0.35,
        wheels=True,
        bump=0.7,
    ),
    grass=tex(
        "grass", "leafy_grass", 3.5, uv=False, tint=(0.33, 0.46, 0.25), big=0.4, bump=0, rough=0.95
    ),
    pave=tex(
        "pave",
        "rectangular_paving" if town else "concrete_pavement",
        2.0,
        tint=(0.85, 0.85, 0.85),
        big=0.12,
        sat=0.5,
    ),
    kerb=mat("kerb", (0.36, 0.36, 0.35), 0.8),
    stones=tex("stones", "gravel_stones", 2.0, tint=(0.6, 0.57, 0.54)),
)
LINE, YEL = paint("line", (0.68, 0.68, 0.66)), paint("yellow", (0.72, 0.43, 0.03))


def ribbon(n, at, r, l, z, m, only=None, cols=1, attrs=None):
    """From the right to the left offset, along the road."""
    sd = np.linspace(0, 1, cols + 1)
    at = np.asarray(at, float)
    r = np.broadcast_to(r, at.shape)
    l = np.broadcast_to(l, at.shape)
    s = r[:, None] + (l - r)[:, None] * sd
    AT = np.repeat(at[:, None], cols + 1, 1)
    x, y, _ = place(AT, s)
    if n == "road" and town:  # it can come to a place twice: then one part is a bit lower
        z = -0.004 * (AT - at[0]) / (at[-1] - at[0])
    v = np.stack([x, y, np.broadcast_to(z, x.shape)], -1).reshape(-1, 3)
    q = [
        (
            i * (cols + 1) + j,
            (i + 1) * (cols + 1) + j,
            (i + 1) * (cols + 1) + j + 1,
            i * (cols + 1) + j + 1,
        )
        for i in range(len(at) - 1)
        if only is None or only[i]
        for j in range(cols)
    ]
    return mesh(
        n,
        v,
        q,
        [m],
        uv=np.stack([s, AT], -1).reshape(-1, 2),
        attrs={k: f(s).ravel() for k, f in (attrs or {}).items()},
    )


mid = (al[1:] + al[:-1]) / 2
free = np.zeros(len(mid), bool)
for a, b in W["no_lines"]:
    free |= (mid > a) & (mid < b)
lanes = sorted(x for x, _ in W["lines"])
cent = [(a + b) / 2 for a, b in zip(lanes, lanes[1:]) if b - a > 2.4]
tracks = lambda s: np.clip(
    sum(np.exp(-(((s - c - o) / 0.32) ** 2)) for c in cent for o in (-0.78, 0.78)), 0, 1
)
ribbon(
    "road",
    al,
    right,
    left,
    0,
    G["asphalt"],
    cols=36 if len(al) < 2500 else 24,
    attrs={"tracks": tracks},
)


def paved(n, r, l, side):
    ribbon(n, al, r, l, 0.11, G["pave"], ~free)
    e = l if side < 0 else r
    ribbon(
        n + "k",
        al,
        e - 0.07 if side > 0 else e - 0.09,
        e + 0.09 if side > 0 else e + 0.07,
        0.125,
        G["kerb"],
        ~free,
    )
    b = [place(al, e + (0.0))]
    x, y, _ = b[0]
    x2, y2, _ = place(al, e)
    v = np.concatenate(
        [np.stack([x, y, np.zeros_like(x)], -1), np.stack([x, y, np.full_like(x, 0.125)], -1)]
    )
    k = len(al)
    mesh(
        n + "f", v, [(i, i + 1, k + i + 1, k + i) for i in range(k - 1) if not free[i]], [G["kerb"]]
    )


if kr == 1 and not town:
    paved("pr", right - 5.4, right, -1)
if kl == 1 and not town:
    paved("pl", left, left + 5.4, 1)
if W["bays"]:
    a, b = W["bays"]
    q = np.arange(a, b, 2.0)
    f0 = float(W["along"][0])
    for r, l, o in ((-7.6, -2.5, 1.35), (5.0, 10.1, 2.15)):
        for k in range(-11, 16):
            u = f0 + 2.7 * k + o
            if a < u < b:
                ribbon("bay", [u - 0.05, u + 0.05], r, l, 0.004, LINE)
if W["place"]:
    a, b, w = W["place"]
    ribbon(
        "bay",
        np.linspace(a, b, 12),
        left - 0.05,
        left + w,
        0.006,
        tex("pav2", "brick_pavement_02", 1.6, tint=(0.8, 0.8, 0.8)),
    )
if W["other_side"]:
    o = W["other_side"]
    ribbon(
        "road2",
        al,
        o[0] - 0.7,
        o[-1] + 2.2,
        0,
        G["asphalt"],
        cols=14,
        attrs={
            "tracks": lambda s: np.clip(
                sum(
                    np.exp(-(((s - (p + q) / 2 - u) / 0.35) ** 2))
                    for p, q in zip(o, o[1:])
                    for u in (-0.8, 0.8)
                ),
                0,
                1,
            )
        },
    )
for tr, x, y, h in W["streets"]:
    r = np.linspace(-90, 90, 60)
    c, s = math.cos(h), math.sin(h)

    def strip(n, a, b, z, m):
        P = [(x + u * c - w * s, y + u * s + w * c, z) for u in r for w in (a, b)]
        mesh(
            n,
            P,
            [(2 * i, 2 * i + 2, 2 * i + 3, 2 * i + 1) for i in range(len(r) - 1)],
            [m],
            uv=[(w, u) for u in r for w in (a, b)],
        )

    if tr:
        strip("bed", -2.1, 2.1, -0.02, G["stones"])
        for w in (-0.75, 0.75):
            b = Build()
            p, q = (
                Vector((x - 90 * c - w * s, y - 90 * s + w * c, 0.03)),
                Vector((x + 90 * c - w * s, y + 90 * s + w * c, 0.03)),
            )
            d = Vector((-s, c, 0)) * 0.035
            b.raw(
                [
                    p - d,
                    q - d,
                    q + d,
                    p + d,
                    p - d + Vector((0, 0, -0.1)),
                    q - d + Vector((0, 0, -0.1)),
                ],
                [(0, 1, 2, 3), (4, 5, 1, 0)],
                M["steel"],
            )
            b.done("rail", True)
    elif not town:
        strip("street", -3.0, 3.0, -0.006, G["asphalt"])


# markings
def line(side, dashed, only=None):
    at = al
    if dashed:
        k = np.arange(a0 // 12 * 12, a1, 12.0)
        at = np.sort(np.concatenate([k, k + 2, k + 4]))
    m = (at[1:] + at[:-1]) / 2
    ok = (m % 12 < 4) if dashed else np.ones(len(m), bool)
    if only is None:
        for a, b in W["gaps"]:
            ok &= (m < a) | (m > b)
    y = np.zeros(len(m), bool)
    if only is None:
        for a, b in W["yellow"]:
            y |= (m > a) & (m < b)
    for sel, mm in ((ok & ~y, LINE), (ok & y, YEL)):
        if sel.any():
            ribbon("line", at, side - 0.065, side + 0.065, 0.005, mm, sel)


for s, k in W["lines"]:
    line(s, k == 2)
for s in W["other_side"]:
    line(s, s not in (W["other_side"][0], W["other_side"][-1]), True)
for w in W["walks"]:
    for k in range(int(left - right)):
        ribbon("zebra", [w - 1.6, w + 1.6], right + 0.25 + k, right + 0.75 + k, 0.005, LINE)
neg = [x for x in lanes if x < 0]
pos = [x for x in lanes if x > 0]
for w in W["stops"]:
    ribbon("stop", [w - 0.2, w + 0.2], max(neg), min(pos), 0.0055, LINE)
# --- the land around
cx, cy = np.mean(xs[(way > a0) & (way < a1)]), np.mean(ys[(way > a0) & (way < a1)])
n = 60
g = np.linspace(-2600, 2600, n)
RX, RY, _ = place(np.arange(a0, a1, 8.0), (left + right) / 2)


def far(x, y):
    """How far a point is from the road."""
    x, y = np.atleast_1d(x), np.atleast_1d(y)
    d = np.full(len(x), 1e9)
    for k in range(0, len(x), 4000):
        d[k : k + 4000] = np.hypot(x[k : k + 4000, None] - RX, y[k : k + 4000, None] - RY).min(1)
    return d


X, Y = np.meshgrid(cx + g, cy + g)
d = far(X.ravel(), Y.ravel())
hill = np.clip((d - 260) / 900, 0, 1) ** 1.3 * (
    26 + 22 * np.sin(X.ravel() / 310) * np.cos(Y.ravel() / 270)
)
mesh(
    "land",
    np.stack([X.ravel(), Y.ravel(), hill - 0.05], -1),
    [
        (i * n + j, i * n + j + 1, (i + 1) * n + j + 1, (i + 1) * n + j)
        for i in range(n - 1)
        for j in range(n - 1)
    ],
    [G["grass"]],
    smooth=True,
)
# --- many of the same thing
hid = D.collections.new("hidden")
sc.collection.children.link(hid)


def keep(o):
    if o.name not in hid.objects:
        for c in list(o.users_collection):
            c.objects.unlink(o)
        hid.objects.link(o)
    o.location = (0, 0, -500)
    o.hide_render = True
    return o


def scatter(n, o, P, rot, scl):
    if not len(P):
        return
    keep(o)
    me = D.meshes.new(n)
    me.from_pydata([tuple(p) for p in P], [], [])
    me.attributes.new("rot", "FLOAT_VECTOR", "POINT").data.foreach_set(
        "vector", np.stack([np.zeros(len(P)), np.zeros(len(P)), rot], -1).astype(np.float32).ravel()
    )
    me.attributes.new("scl", "FLOAT", "POINT").data.foreach_set(
        "value", np.asarray(scl, np.float32)
    )
    ob = link(D.objects.new(n, me))
    t = D.node_groups.new(n, "GeometryNodeTree")
    t.interface.new_socket("G", in_out="INPUT", socket_type="NodeSocketGeometry")
    t.interface.new_socket("G", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    N = t.nodes
    i, u = N.new("NodeGroupInput"), N.new("NodeGroupOutput")
    q = N.new("GeometryNodeInstanceOnPoints")
    s = N.new("GeometryNodeObjectInfo")
    s.inputs["Object"].default_value = o
    s.inputs["As Instance"].default_value = True
    s.transform_space = "ORIGINAL"
    ra = N.new("GeometryNodeInputNamedAttribute")
    ra.data_type = "FLOAT_VECTOR"
    ra.inputs[0].default_value = "rot"
    sa = N.new("GeometryNodeInputNamedAttribute")
    sa.inputs[0].default_value = "scl"
    l = t.links
    l.new(i.outputs[0], q.inputs["Points"])
    l.new(s.outputs["Geometry"], q.inputs["Instance"])
    l.new(ra.outputs[0], q.inputs["Rotation"])
    l.new(sa.outputs[0], q.inputs["Scale"])
    l.new(q.outputs[0], u.inputs[0])
    ob.modifiers.new("g", "NODES").node_group = t


def models(a, names):
    r = load(f"{A}/{a}/{a}.blend", names)
    for o in r:
        # to its own middle, because some stand beside each other in the file
        o.matrix_world = Matrix()
        v = np.empty(len(o.data.vertices) * 3, np.float32)
        o.data.vertices.foreach_get("co", v)
        v = v.reshape(-1, 3)
        low = v[v[:, 2] < v[:, 2].min() + 0.06 * np.ptp(v[:, 2])]
        o.data.transform(Matrix.Translation((-low[:, 0].mean(), -low[:, 1].mean(), 0)))
        for m in o.data.materials:
            if m:
                for nd in m.node_tree.nodes:
                    if nd.type == "TEX_IMAGE" and nd.image:
                        nd.image.filepath = (
                            bpy.path.abspath(nd.image.filepath, library=None)
                            if os.path.exists(bpy.path.abspath(nd.image.filepath))
                            else f"{A}/{a}/textures/"
                            + os.path.basename(nd.image.filepath.replace("\\", "/"))
                        )
    return r


def around(x, y):
    """Not on one of the roads that cross."""
    ok = np.ones(len(x), bool)
    for tr, sx, sy, h in W["streets"]:
        ok &= (np.abs(-(x - sx) * math.sin(h) + (y - sy) * math.cos(h)) > 7) | (
            np.abs((x - sx) * math.cos(h) + (y - sy) * math.sin(h)) > 92
        )
    return ok


outer = max(left, W["other_side"][-1] + 2.2 if W["other_side"] else 0, 12.2 if W["bays"] else 0) + (
    5.4 if kl == 1 else 0
)
inner = min(right - (5.4 if kr == 1 else 0), -10.2 if W["bays"] else 0)
TREES = (
    []
    if "notrees" in opt or town
    else models("tree_small_02", ["tree_small_02_LOD1"])
    + models("island_tree_02", ["island_tree_02_LOD1"])
    + models("fir_tree_01", ["fir_tree_01_a_LOD1", "fir_tree_01_b_LOD1", "fir_tree_01_c_LOD1"])
)
FAR = {}
for o_ in TREES:
    for m_ in o_.data.materials:
        m_.use_transparent_shadow = False


def wood(count, dmin, dmax, kinds, lo, hi, sides=(-1, 1), clump=0):
    at = rng.uniform(a0, a1, count)
    sd = np.where(rng.random(count) < 0.5, -1, 1)
    s = np.where(
        sd < 0, inner - rng.uniform(dmin, dmax, count), outer + rng.uniform(dmin, dmax, count)
    )
    x, y, _ = place(at, s)
    if clump:
        k = np.sin(at / 37 + sd) * np.sin(at / 83 + s / 40) + 0.6 * np.sin(s / 23) > clump
        x, y = x[k], y[k]
    k = (far(x, y) > dmin + min(-inner, outer) - 1) & around(x, y)
    x, y = x[k], y[k]
    c = rng.integers(0, len(kinds), len(x))
    z = np.clip((far(x, y) - 260) / 900, 0, 1) ** 1.3 * 26 - 0.1
    for j, i in enumerate(kinds):
        w = c == j
        if count >= 1500 and i not in FAR:  # far trees: seen, but they do not light or shade others
            q = TREES[i].copy()
            D.collections[0].objects.link(q) if len(D.collections) else sc.collection.objects.link(
                q
            )
            q.visible_diffuse = q.visible_shadow = q.visible_glossy = False
            FAR[i] = q
        scatter(
            f"wood{i}_{count}",
            FAR[i] if count >= 1500 else TREES[i],
            np.stack([x, y, z], -1)[w],
            rng.uniform(0, 6.28, w.sum()),
            rng.uniform(lo, hi, w.sum()),
        )


if TREES:
    if base in ("motorway", "roadworks"):
        wood(1499, 5, 30, (0, 1, 0, 2), 1.5, 2.6, clump=0.1)
        wood(3600, 60, 420, (0, 1, 2, 3, 4), 1.8, 3.2, clump=0.2)
    elif base == "country_road":
        wood(260, 3, 8, (0, 1), 1.7, 2.8, clump=0.0)
        wood(3600, 30, 420, (0, 2, 3, 4, 1), 1.6, 3.0, clump=0.25)
if "grass" in opt:
    tuft = models(
        "grass_medium_01",
        [
            f"grass_medium_01_geonodes_{x}_LOD2"
            for x in ("large_a", "large_b", "large_c", "mid_a", "mid_b", "mid_c")
        ],
    ) + models("grass_bermuda_01", [])
    # lit like the lawn below it, so that both have one colour
    old = tuft[0].data.materials[0]

    def imgs(t):
        for n_ in t.nodes:
            if n_.type == "TEX_IMAGE" and n_.image:
                yield n_.image
            if n_.type == "GROUP" and n_.node_tree:
                yield from imgs(n_.node_tree)

    im = {i_.name.lower(): i_ for i_ in imgs(old.node_tree)}
    print("GRASS", list(im))
    col = next(v for q, v in im.items() if "diff" in q)
    alp = next((v for q, v in im.items() if "alpha" in q), None)
    gm = mat("turfgrass", (0.1, 0.15, 0.05), 0.9)
    t_ = gm.node_tree
    p_ = t_.nodes["Principled BSDF"]
    ti = t_.nodes.new("ShaderNodeTexImage")
    ti.image = col
    v_ = t_.nodes.new("ShaderNodeVectorMath")
    v_.operation = "MULTIPLY"
    v_.inputs[1].default_value = (1.5, 1.75, 1.1)
    t_.links.new(ti.outputs[0], v_.inputs[0])
    t_.links.new(v_.outputs[0], p_.inputs["Base Color"])
    ta = ti
    if alp:
        ta = t_.nodes.new("ShaderNodeTexImage")
        ta.image = alp
        ta.image.colorspace_settings.name = "Non-Color"
    t_.links.new(ta.outputs[0] if alp else ta.outputs[1], p_.inputs["Alpha"])
    c_ = t_.nodes.new("ShaderNodeCombineXYZ")
    c_.inputs[2].default_value = 1
    t_.links.new(c_.outputs[0], p_.inputs["Normal"])
    p_.inputs["Specular IOR Level"].default_value = 0.1
    for k in range(3):
        bm = bmesh.new()
        mt = []
        for _ in range(170):
            m_ = tuft[rng.integers(len(tuft))].data.copy()
            m_.transform(
                Matrix.Translation((rng.uniform(-1, 1), rng.uniform(-1, 1), -0.03))
                @ Matrix.Rotation(rng.uniform(0, 6.28), 4, "Z")
                @ Matrix.Scale(rng.uniform(0.45, 1.0), 4)
            )
            bm.from_mesh(m_)
        o = D.objects.new("turf", D.meshes.new("turf"))
        bm.to_mesh(o.data)
        bm.free()
        o.data.materials.append(gm)
        o.data.polygons.foreach_set("material_index", [0] * len(o.data.polygons))
        at, s = np.meshgrid(
            np.arange(a0 + k * 2 / 3, a1, 2.0), np.arange(1, 14 if not town else 9, 2.0)
        )
        P = []
        for sg, e in (
            (-1, inner if kr == 1 or W["bays"] else right),
            (1, outer if kl == 1 or W["bays"] or W["other_side"] else left),
        ):
            if sg > 0 or k >= 0:
                x, y, _ = place(
                    at.ravel() + rng.uniform(-0.4, 0.4, at.size), e + sg * (s.ravel() + 0.15)
                )
                P.append(np.stack([x, y], -1))
        if W["other_side"]:
            for s2 in np.arange(left + 1.2, W["other_side"][0] - 1.2, 1.6):
                x, y, _ = place(np.arange(a0 + k * 2 / 3, a1, 2.0), s2)
                P.append(np.stack([x, y], -1))
        P = np.concatenate(P)
        q = (far(P[:, 0], P[:, 1]) > min(-right, left) - 0.5) & around(P[:, 0], P[:, 1])
        P = P[q]
        if W["place"]:
            u_ = np.arange(W["place"][0] - 1, W["place"][1] + 1.5, 0.5)
            zz = np.concatenate(
                [np.stack(place(u_, left + w_)[:2], -1) for w_ in (0, 0.8, 1.6, 2.4, 3.2)]
            )
            P = P[
                np.hypot(P[:, None, 0] - zz[None, :, 0], P[:, None, 1] - zz[None, :, 1]).min(1)
                > 1.1
            ]
        pick = rng.random(len(P)) < 0.6
        scatter(
            f"turf{k}",
            o,
            np.column_stack([P, np.full(len(P), -0.05)])[pick],
            rng.uniform(0, 6.28, pick.sum()),
            rng.uniform(0.8, 1.25, pick.sum()),
        )


# --- guard rails
def rail(e, sg):
    b = Build()
    at = np.arange(a0, a1, 2.0)
    prof = [
        (0, 0.44),
        (0.05, 0.47),
        (0.05, 0.53),
        (0, 0.57),
        (0, 0.62),
        (0.05, 0.66),
        (0.05, 0.72),
        (0, 0.75),
    ]
    v = []
    for o, z in prof:
        x, y, _ = place(at, e - sg * o)
        v += list(np.stack([x, y, np.full_like(x, z)], -1))
    k = len(at)
    b.raw(
        v,
        [
            (j * k + i, j * k + i + 1, (j + 1) * k + i + 1, (j + 1) * k + i)
            for j in range(len(prof) - 1)
            for i in range(k - 1)
        ],
        M["steel"],
        smooth=True,
    )
    b.done("rail", True)
    p = Build()
    p.box((-0.05, 0.05), (-0.03, 0.03), (-0.1, 0.7), M["steel"])
    x, y, h = place(at[::2], e + sg * 0.1)
    scatter(f"posts{e}", p.done("post"), np.stack([x, y, 0 * x], -1), h, np.ones(len(x)))


if kr == 2:
    rail(right, -1)
if kl == 2:
    rail(left, 1)
    rail(W["other_side"][0] - 1.1, -1)
if town:
    exec(open(R + "/street.py").read())
exec(open(R + "/town.py").read())
exec(open(R + "/things.py").read())
exec(open(R + "/shoot.py").read())
