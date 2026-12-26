"""Materials, meshes and models for the scenes. Runs in Blender."""

import bpy, bmesh, math, os
import numpy as np
from mathutils import Matrix, Vector

R = os.path.dirname(os.path.abspath(__file__))
A = R + "/assets"
D = bpy.data
rng = np.random.default_rng(7)


def link(o, col=None):
    (col or bpy.context.scene.collection).objects.link(o)
    return o


def mat(name, color=(0.8, 0.8, 0.8), rough=0.5, metal=0, emit=0, coat=0, spec=0.5, alpha=1):
    if name in D.materials:
        return D.materials[name]
    m = D.materials.new(name)
    m.use_nodes = True
    p = m.node_tree.nodes["Principled BSDF"]
    p.inputs["Base Color"].default_value = (*color, 1)
    p.inputs["Roughness"].default_value = rough
    p.inputs["Metallic"].default_value = metal
    p.inputs["Coat Weight"].default_value = coat
    p.inputs["Coat Roughness"].default_value = 0.03
    p.inputs["Specular IOR Level"].default_value = spec
    if emit:
        p.inputs["Emission Color"].default_value = (*color, 1)
        p.inputs["Emission Strength"].default_value = emit
    return m


def image(p, data=False):
    i = D.images.load(p, check_existing=True)
    if data:
        i.colorspace_settings.name = "Non-Color"
    return i


def tex(name, a, size, uv=True, tint=(1, 1, 1), bump=1.0, big=0, sat=1.0, rough=None, wheels=False):
    """A photographed surface. It repeats every `size` m, and a coarse noise hides that."""
    m = D.materials.new(name)
    m.use_nodes = True
    t = m.node_tree
    n, l = t.nodes, t.links
    p = n["Principled BSDF"]
    p.inputs["Specular IOR Level"].default_value = 0.22
    co = n.new("ShaderNodeUVMap" if uv else "ShaderNodeNewGeometry")
    src = co.outputs["UV" if uv else "Position"]
    mp = n.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (1 / size,) * 3
    l.new(src, mp.inputs["Vector"])

    def im(k, data):
        x = n.new("ShaderNodeTexImage")
        x.image = image(f"{A}/{a}/{k}.jpg", data)
        l.new(mp.outputs[0], x.inputs[0])
        return x

    c = im("Diffuse", False).outputs[0]
    h = n.new("ShaderNodeHueSaturation")
    h.inputs["Saturation"].default_value = sat
    l.new(c, h.inputs["Color"])
    c = h.outputs[0]
    mx = n.new("ShaderNodeVectorMath")
    mx.operation = "MULTIPLY"
    mx.inputs[1].default_value = tint
    l.new(c, mx.inputs[0])
    c = mx.outputs[0]
    if big:
        ns = n.new("ShaderNodeTexNoise")
        ns.inputs["Scale"].default_value = 0.13
        ns.inputs["Detail"].default_value = 5
        l.new(src, ns.inputs["Vector"])
        r = n.new("ShaderNodeMapRange")
        r.inputs[1].default_value = 0.3
        r.inputs[2].default_value = 0.7
        r.inputs[3].default_value = 1 - big
        r.inputs[4].default_value = 1 + big
        l.new(ns.outputs[0], r.inputs[0])
        s = n.new("ShaderNodeVectorMath")
        s.operation = "SCALE"
        l.new(c, s.inputs[0])
        l.new(r.outputs[0], s.inputs["Scale"])
        c = s.outputs[0]
    if wheels:  # darker where the wheels go: the attribute says how much
        at = n.new("ShaderNodeAttribute")
        at.attribute_name = "tracks"
        r = n.new("ShaderNodeMapRange")
        r.inputs[3].default_value = 1.06
        r.inputs[4].default_value = 0.82
        l.new(at.outputs["Fac"], r.inputs[0])
        s = n.new("ShaderNodeVectorMath")
        s.operation = "SCALE"
        l.new(c, s.inputs[0])
        l.new(r.outputs[0], s.inputs["Scale"])
        c = s.outputs[0]
    l.new(c, p.inputs["Base Color"])
    if rough is None:
        l.new(im("Rough", True).outputs[0], p.inputs["Roughness"])
    else:
        p.inputs["Roughness"].default_value = rough
    if uv and bump:
        nm = n.new("ShaderNodeNormalMap")
        nm.inputs["Strength"].default_value = bump
        l.new(im("nor_gl", True).outputs[0], nm.inputs["Color"])
        l.new(nm.outputs[0], p.inputs["Normal"])
    p.inputs["Specular IOR Level"].default_value = 0.35
    return m


def paint(name, color):
    """Road markings, worn a bit."""
    m = mat(name, color, 0.6)
    t = m.node_tree
    n, l = t.nodes, t.links
    p = n["Principled BSDF"]
    g = n.new("ShaderNodeNewGeometry")
    ns = n.new("ShaderNodeTexNoise")
    ns.inputs["Scale"].default_value = 14
    ns.inputs["Detail"].default_value = 8
    ns.inputs["Roughness"].default_value = 0.75
    l.new(g.outputs["Position"], ns.inputs["Vector"])
    r = n.new("ShaderNodeMapRange")
    r.inputs[1].default_value = 0.36
    r.inputs[2].default_value = 0.5
    l.new(ns.outputs[0], r.inputs[0])
    mix = n.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.inputs[6].default_value = (0.17, 0.17, 0.17, 1)
    mix.inputs[7].default_value = (*color, 1)
    l.new(r.outputs[0], mix.inputs[0])
    l.new(mix.outputs[2], p.inputs["Base Color"])
    return m


def mesh(name, v, f, mats=(), uv=None, smooth=False, fm=None, attrs=None, col=None, add=True):
    me = D.meshes.new(name)
    me.from_pydata([tuple(x) for x in v], [], [tuple(x) for x in f])
    for m in mats:
        me.materials.append(m)
    if uv is not None:
        u = me.uv_layers.new(name="UVMap")
        idx = np.empty(len(me.loops), np.int32)
        me.loops.foreach_get("vertex_index", idx)
        u.data.foreach_set("uv", np.asarray(uv, np.float32)[idx].ravel())
    if fm is not None:
        me.polygons.foreach_set("material_index", np.asarray(fm, np.int32))
    for k, a in (attrs or {}).items():
        me.attributes.new(k, "FLOAT", "POINT").data.foreach_set("value", np.asarray(a, np.float32))
    if smooth:
        me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    me.update()
    o = D.objects.new(name, me)
    return link(o, col) if add else o


class Build:
    """Boxes, tubes and plates that become one mesh."""

    def __init__(s):
        s.v, s.f, s.m, s.mats, s.uv, s.sm = [], [], [], [], [], []

    def _m(s, m):
        if m not in s.mats:
            s.mats.append(m)
        return s.mats.index(m)

    def raw(s, v, f, m, uv=None, smooth=False):
        b = len(s.v)
        s.v += [tuple(x) for x in v]
        s.f += [tuple(b + i for i in q) for q in f]
        s.m += [s._m(m)] * len(f)
        s.uv += list(uv) if uv is not None else [(x[0] + x[1], x[2]) for x in v]
        s.sm += [smooth] * len(f)

    def box(s, x, y, z, m, bevel=0, top=None):
        if bevel:
            bm = bmesh.new()
            bmesh.ops.create_cube(bm, size=1)
            for v in bm.verts:
                v.co = Vector(
                    (
                        x[0] if v.co.x < 0 else x[1],
                        y[0] if v.co.y < 0 else y[1],
                        z[0] if v.co.z < 0 else z[1],
                    )
                )
            if top:
                for v in bm.verts:
                    if abs(v.co.z - z[1]) < 1e-6:
                        v.co.x = top[0] if abs(v.co.x - x[0]) < 1e-6 else top[1]
            bmesh.ops.bevel(
                bm, geom=bm.edges[:], offset=bevel, segments=3, affect="EDGES", profile=0.5
            )
            bm.verts.index_update()
            s.raw(
                [v.co[:] for v in bm.verts],
                [[v.index for v in f.verts] for f in bm.faces],
                m,
                smooth=True,
            )
            bm.free()
            return
        a, b = x
        c, d = y
        e, g = z
        ta, tb = top or x
        v = [
            (a, c, e),
            (b, c, e),
            (b, d, e),
            (a, d, e),
            (ta, c, g),
            (tb, c, g),
            (tb, d, g),
            (ta, d, g),
        ]
        for q, ax in (
            ((3, 2, 1, 0), 2),
            ((4, 5, 6, 7), 2),
            ((0, 1, 5, 4), 1),
            ((2, 3, 7, 6), 1),
            ((1, 2, 6, 5), 0),
            ((3, 0, 4, 7), 0),
        ):
            p = [v[i] for i in q]
            s.raw(
                p,
                [(0, 1, 2, 3)],
                m,
                [
                    (c_[1], c_[2]) if ax == 0 else (c_[0], c_[2]) if ax == 1 else (c_[0], c_[1])
                    for c_ in p
                ],
            )

    def tube(s, a, b, r, m, n=12, r2=None, caps=True):
        a, b = Vector(a), Vector(b)
        q = (b - a).to_track_quat("Z", "Y")
        r2 = r if r2 is None else r2
        v = []
        for p, rr in ((a, r), (b, r2)):
            v += [
                p
                + q
                @ Vector(
                    (rr * math.cos(2 * math.pi * k / n), rr * math.sin(2 * math.pi * k / n), 0)
                )
                for k in range(n)
            ]
        s.raw(v, [(k, (k + 1) % n, n + (k + 1) % n, n + k) for k in range(n)], m, smooth=True)
        if caps:
            s.raw(v[:n], [tuple(range(n))[::-1]], m)
            s.raw(v[n:], [tuple(range(n))], m)

    def ring(s, c, axis, R1, r, m, n=28, k=10):
        q = Vector(axis).to_track_quat("Z", "Y")
        c = Vector(c)
        v = []
        for i in range(n):
            a = 2 * math.pi * i / n
            for j in range(k):
                b = 2 * math.pi * j / k
                v.append(
                    c
                    + q
                    @ Vector(
                        (
                            (R1 + r * math.cos(b)) * math.cos(a),
                            (R1 + r * math.cos(b)) * math.sin(a),
                            r * math.sin(b),
                        )
                    )
                )
        s.raw(
            v,
            [
                (
                    i * k + j,
                    ((i + 1) % n) * k + j,
                    ((i + 1) % n) * k + (j + 1) % k,
                    i * k + (j + 1) % k,
                )
                for i in range(n)
                for j in range(k)
            ],
            m,
            smooth=True,
        )

    def plate(s, pts, m, thick=0):
        s.raw(pts, [tuple(range(len(pts)))], m)

    def add(s, o, mw=Matrix()):
        me = o.data
        v = [(mw @ x.co)[:] for x in me.vertices]
        b = len(s.v)
        s.v += v
        s.uv += [(0, 0)] * len(v)
        ms = [s._m(m) for m in me.materials] or [0]
        for p in me.polygons:
            s.f.append(tuple(b + i for i in p.vertices))
            s.m.append(ms[p.material_index])
            s.sm.append(p.use_smooth)

    def done(s, name, add=False):
        o = mesh(name, s.v, s.f, s.mats, uv=s.uv, fm=s.m, add=add)
        o.data.polygons.foreach_set("use_smooth", s.sm)
        return o


def load(path, names):
    with D.libraries.load(path) as (a, b):
        b.objects = [n for n in a.objects if n in names]
    return [o for o in b.objects if o]


def attr(m, sock, prop, fn=None):
    """A value that each object says for itself."""
    t = m.node_tree
    n = t.nodes.new("ShaderNodeAttribute")
    n.attribute_type = "OBJECT"
    n.attribute_name = prop
    out = n.outputs["Fac"]
    if fn:
        r = t.nodes.new("ShaderNodeMapRange")
        r.inputs[3].default_value, r.inputs[4].default_value = fn
        t.links.new(out, r.inputs[0])
        out = r.outputs[0]
    t.links.new(out, t.nodes["Principled BSDF"].inputs[sock])


def common():
    M = {}
    M["paint"] = m = mat("carpaint", (0.5, 0.5, 0.5), 0.32, 0.25, coat=1)
    t = m.node_tree
    oi = t.nodes.new("ShaderNodeObjectInfo")
    t.links.new(oi.outputs["Color"], t.nodes["Principled BSDF"].inputs["Base Color"])
    M["glass"] = mat("carglass", (0.012, 0.016, 0.018), 0.03, 0, spec=0.8, coat=0.5)
    M["rubber"] = mat("rubber", (0.018, 0.018, 0.018), 0.75)
    M["black"] = mat("blackplastic", (0.025, 0.025, 0.027), 0.5)
    M["rim"] = mat("rim", (0.55, 0.56, 0.58), 0.3, 0.9)
    M["chrome"] = mat("chrome", (0.8, 0.8, 0.8), 0.12, 1)
    M["plate"] = mat("plate", (0.8, 0.8, 0.78), 0.4)
    M["steel"] = mat("galvanised", (0.42, 0.44, 0.45), 0.42, 0.85)
    M["tail"] = m = mat("taillamp", (0.35, 0.008, 0.008), 0.15, coat=1)
    m.node_tree.nodes["Principled BSDF"].inputs["Emission Color"].default_value = (
        1,
        0.012,
        0.006,
        1,
    )
    attr(m, "Emission Strength", "brake", (0.1, 5))
    M["head"] = mat("headlamp", (1, 0.96, 0.88), 0.1, emit=7, coat=1)
    M["white"] = mat("whitepaint", (0.75, 0.75, 0.73), 0.4)
    M["red"] = mat("redpaint", (0.55, 0.012, 0.014), 0.4)
    M["gray"] = mat("grayplate", (0.33, 0.34, 0.35), 0.45, 0.5)
    M["cab"] = m = mat("cabpaint", (0.5, 0.5, 0.5), 0.3, coat=0.8)
    t = m.node_tree
    oi = t.nodes.new("ShaderNodeObjectInfo")
    t.links.new(oi.outputs["Color"], t.nodes["Principled BSDF"].inputs["Base Color"])
    M["tarp"] = mat("tarp", (0.62, 0.63, 0.63), 0.55)
    M["pavblack"] = mat("signblack", (0.02, 0.02, 0.02), 0.5)
    return M


def car(M):
    o = load(R + "/car_raw.blend", ["car"])[0]
    to = {
        "CarShellNew": "paint",
        "MatteBlack": "black",
        "Chrome": "chrome",
        "Interior": "black",
        "BlackPlastic": "black",
        "HeadLightGlass": "head",
        "HeadlightGlass": "glass",
        "HeadlightChrome": "chrome",
        "HeadlightMatte": "black",
        "ChromeMatte": "rim",
        "Plate": "plate",
        "TireRubber": "rubber",
        "Tailight": "tail",
        "Glass": "glass",
    }
    for i, m in enumerate(o.data.materials):
        o.data.materials[i] = M[to.get(m.name.split(".")[0], "black")] if m else M["black"]
    # the cover of the headlight must be clear: simply leave it out
    bm = bmesh.new()
    bm.from_mesh(o.data)
    k = [i for i, m in enumerate(o.data.materials)]
    names = [m for m in to]
    bm.to_mesh(o.data)
    bm.free()
    return o


def truck(M, length, width, color_load):
    b = Build()
    x = length / 2
    y = width / 2
    cab = min(2.3, length * 0.33)
    H = 3.75 if length > 9 else 3.0 if length > 7 else 2.7
    l0 = -x
    l1 = x - cab - 0.45
    b.box((l0, l1), (-y, y), (1.05, H), color_load, 0.03)
    for k in np.arange(l0 + 0.6, l1, 0.6 if length > 9 else 1.2):
        for s in (-1, 1):
            b.box((k - 0.02, k + 0.02), (s * y - 0.012, s * y + 0.012), (1.06, H - 0.02), M["gray"])
    # rear doors
    b.box((l0 - 0.03, l0), (-y + 0.03, y - 0.03), (1.0, H - 0.03), color_load)
    for s in (-1, 1):
        for q in (0.28, 0.75):
            b.tube(
                (l0 - 0.05, s * y * q, 1.05), (l0 - 0.05, s * y * q, H - 0.1), 0.018, M["steel"], 8
            )
        for z in (1.35, 2.1, H - 0.4):
            b.box(
                (l0 - 0.05, l0 - 0.02),
                (s * y - 0.02 * s - 0.09, s * y - 0.02 * s + 0.09),
                (z, z + 0.06),
                M["black"],
            )
        b.box(
            (l0 - 0.06, l0 - 0.01),
            (s * y * 0.93 - 0.19, s * y * 0.93 + 0.0) if s > 0 else (-y * 0.93, -y * 0.93 + 0.19),
            (0.82, 0.96),
            M["tail"],
        )
        b.box(
            (l0 - 0.055, l0 - 0.015),
            (s * y * 0.62 - 0.16, s * y * 0.62 + 0.16),
            (0.82, 0.96),
            M["red"],
        )
    b.box((l0 - 0.04, l0 + 0.02), (-0.012, 0.012), (1.0, H - 0.05), M["black"])
    b.box((l0 - 0.05, l0 + 0.08), (-y * 0.96, y * 0.96), (0.78, 1.0), M["black"])
    b.box((l0 + 0.1, l0 + 0.2), (-y * 0.92, y * 0.92), (0.45, 0.6), M["gray"])
    b.box((l0 - 0.065, l0 - 0.02), (-0.26, 0.26), (0.64, 0.75), M["plate"])
    for q in (-0.5, 0.5):
        b.box((l0 + 0.3, l0 + 0.36), (q - 0.05, q + 0.05), (0.5, 1.0), M["black"])
    b.box((l0 + 0.2, x - 0.4), (-0.45, 0.45), (0.55, 1.05), M["black"])
    if length > 9:
        for s in (-1, 1):
            b.box(
                (-x * 0.35, x * 0.25),
                (s * y * 0.97 - 0.02, s * y * 0.97 + 0.02),
                (0.5, 0.95),
                M["gray"],
            )
    # cab
    f = x
    c0 = x - cab
    b.box((c0, f), (-y * 0.98, y * 0.98), (0.45, 1.62), M["cab"], 0.09)
    b.box(
        (c0, f - 0.02),
        (-y * 0.96, y * 0.96),
        (1.5, 3.05 if length > 7 else 2.5),
        M["cab"],
        0.14,
        (c0, f - 0.28),
    )
    top = 2.75 if length > 7 else 2.3
    b.raw(
        [
            (f - 0.035, -y * 0.88, 1.62),
            (f - 0.035, y * 0.88, 1.62),
            (f - 0.25, y * 0.84, top),
            (f - 0.25, -y * 0.84, top),
        ],
        [(0, 1, 2, 3)],
        M["glass"],
    )
    for s in (-1, 1):
        b.raw(
            [
                (c0 + 0.7, s * (y * 0.965), 1.7),
                (f - 0.25, s * (y * 0.965), 1.7),
                (f - 0.42, s * (y * 0.965), top - 0.1),
                (c0 + 0.7, s * (y * 0.965), top - 0.1),
            ],
            [(0, 1, 2, 3)[::-s]],
            M["glass"],
        )
        b.box(
            (f - 0.02, f + 0.02), (s * y * 0.78 - 0.2, s * y * 0.78 + 0.2), (0.78, 0.98), M["head"]
        )
        b.box(
            (f - 0.3, f - 0.05),
            (s * (y + 0.16) - 0.1, s * (y + 0.16) + 0.1),
            (1.75, 2.35),
            M["black"],
            0.03,
        )
    b.box((f - 0.01, f + 0.02), (-y * 0.6, y * 0.6), (1.02, 1.5), M["black"])
    b.box((f - 0.02, f + 0.05), (-y * 0.95, y * 0.95), (0.42, 0.72), M["gray"], 0.03)
    b.box((f + 0.05, f + 0.06), (-0.26, 0.26), (0.5, 0.61), M["plate"])
    axles = [f - 0.85] + (
        [l0 + 1.3, l0 + 2.6, l0 + 3.9, f - 4.2]
        if length > 13
        else [l0 + 1.6, l0 + 2.9]
        if length > 9
        else [l0 + 1.3]
    )
    for a in axles:
        for s in (-1, 1):
            c = (a, s * (y - 0.17), 0.5)
            b.ring(c, (0, 1, 0), 0.36, 0.14, M["rubber"], 28, 8)
            b.tube((a, s * (y - 0.3), 0.5), (a, s * (y - 0.06), 0.5), 0.3, M["rubber"], 22)
            b.tube((a, s * (y - 0.12), 0.5), (a, s * (y - 0.03), 0.5), 0.24, M["rim"], 20)
            b.tube((a, s * (y - 0.1), 0.5), (a, s * (y + 0.0), 0.5), 0.1, M["gray"], 14)
            b.box(
                (a - 0.6, a - 0.57),
                (s * (y - 0.17) - 0.18, s * (y - 0.17) + 0.18),
                (0.18, 0.8),
                M["black"],
            )
    return b.done("truck")


def van(M, length=5.4, width=2.0):
    """A van for parcels or tools: one body, with windows only in front."""
    b = Build()
    f, y = length / 2, width / 2
    line = [(-f, 0.42), (-f, 1.7), (-f + 0.1, 2.12), (-f + 0.35, 2.2), (f - 1.75, 2.2),
            (f - 1.4, 2.1), (f - 0.72, 1.32), (f - 0.14, 1.08), (f, 0.86), (f, 0.42)]  # fmt: skip
    bm = bmesh.new()
    sides = [[bm.verts.new((x, s * y, z)) for x, z in line] for s in (-1, 1)]
    n = len(line)
    bm.faces.new(sides[0])
    bm.faces.new(sides[1][::-1])
    for k in range(n):
        bm.faces.new((sides[0][(k + 1) % n], sides[0][k], sides[1][k], sides[1][(k + 1) % n]))
    for v in bm.verts:  # narrower to the roof
        v.co.y *= 1 - 0.085 * max(0, v.co.z - 1.1)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bmesh.ops.bevel(bm, geom=bm.edges[:], offset=0.07, segments=3, affect="EDGES", profile=0.5)
    bm.verts.index_update()
    b.raw([v.co[:] for v in bm.verts], [[v.index for v in q.verts] for q in bm.faces], M["cab"],
          smooth=True)  # fmt: skip
    bm.free()
    at = lambda z: y * (1 - 0.085 * max(0, z - 1.1))
    up = lambda k: (f - 1.4 + 0.68 * k + 0.012, 2.1 - 0.78 * k + 0.012)
    (x0, z0), (x1, z1) = up(0.1), up(0.93)
    b.raw([(x1, -at(z1) + 0.12, z1), (x1, at(z1) - 0.12, z1), (x0, at(z0) - 0.14, z0),
           (x0, -at(z0) + 0.14, z0)], [(0, 1, 2, 3)], M["glass"])  # fmt: skip
    for s in (-1, 1):
        o = lambda z, d=0.008: s * (at(z) + d)
        q = [(f - 2.15, o(1.3), 1.3), (f - 0.92, o(1.3), 1.3), (f - 1.5, o(1.95), 1.95),
             (f - 2.15, o(1.95), 1.95)]  # fmt: skip
        b.raw(q, [(0, 1, 2, 3)[::-s]], M["glass"])
        for x in (f - 2.25, f - 1.02, -f + 1.4):  # doors
            b.box(
                (x - 0.006, x + 0.006),
                sorted((s * (y - 0.02), o(0.6, 0.004))),
                (0.55, 1.2),
                M["black"],
            )
        b.box((-f + 0.3, f - 0.3), sorted((s * (y - 0.03), o(0.6, 0.02))), (0.62, 0.74), M["black"])
        b.box(
            (f - 1.12, f - 0.92),
            sorted((s * (y + 0.02), s * (y + 0.24))),
            (1.25, 1.55),
            M["black"],
            0.03,
        )
        b.box(
            (-f - 0.015, -f + 0.05),
            sorted((s * (y - 0.26), s * (y - 0.08))),
            (0.95, 1.5),
            M["tail"],
        )
        b.box(
            (f - 0.2, f + 0.012),
            sorted((s * (y - 0.42), s * (y - 0.1))),
            (0.8, 0.98),
            M["glass"],
            0.02,
        )
        b.box((-f - 0.012, -f + 0.03), sorted((s * 0.1, s * 0.72)), (1.32, 1.9), M["glass"])
        for x in (f - 0.95, -f + 1.0):
            b.tube((x, s * (y - 0.32), 0.36), (x, o(0.4, 0.004), 0.36), 0.43, M["black"], 24)
            b.ring((x, s * (y - 0.1), 0.34), (0, 1, 0), 0.24, 0.1, M["rubber"], 28, 8)
            b.tube((x, s * (y - 0.2), 0.34), (x, s * (y - 0.03), 0.34), 0.21, M["rim"], 20)
    b.box((-f - 0.012, -f + 0.02), (-0.008, 0.008), (0.6, 2.05), M["black"])
    b.box((-f - 0.05, -f + 0.1), (-y + 0.06, y - 0.06), (0.4, 0.62), M["black"], 0.03)
    b.box((f - 0.1, f + 0.05), (-y + 0.06, y - 0.06), (0.36, 0.68), M["black"], 0.03)
    b.box((f - 0.02, f + 0.02), (-0.5, 0.5), (0.8, 0.92), M["black"])
    b.box((-f - 0.02, -f + 0.02), (0.25, 0.77), (0.78, 0.89), M["plate"])
    b.box((f + 0.04, f + 0.055), (-0.26, 0.26), (0.46, 0.57), M["plate"])
    return b.done("van")
