"""A street tree: a straight stem, and a round crown out of small twigs with leaves."""

import math

import bpy
import numpy as np
from mathutils import Matrix, Vector


def linden(twigs, bark, seed, high=8.0, wide=2.3, clear=2.6, count=620, size=3.0):
    """`twigs`: meshes with leaves. The crown starts `clear` m above the ground."""
    import bmesh

    r = np.random.default_rng(seed)
    bm = bmesh.new()

    def limb(p, q, a, b, n=9):
        p, q = Vector(p), Vector(q)
        d = (q - p).normalized()
        s = d.orthogonal().normalized()
        t = d.cross(s)
        rings = []
        for c, w in ((p, a), (q, b)):
            rings.append(
                [
                    bm.verts.new(
                        c + (s * math.cos(k / n * 6.2832) + t * math.sin(k / n * 6.2832)) * w
                    )
                    for k in range(n)
                ]
            )
        for k in range(n):
            f = bm.faces.new(
                (rings[0][k], rings[0][(k + 1) % n], rings[1][(k + 1) % n], rings[1][k])
            )
            f.smooth = True

    mid = (clear + high) / 2
    half = (high - clear) / 2
    lean = [
        Vector((0, 0, -0.1)),
        Vector((0.03, 0.02, clear * 0.6)),
        Vector((-0.02, 0.05, clear + 0.5)),
        Vector((0.08, 0, mid + half * 0.5)),
    ]
    for a, b, u, v in zip(lean, lean[1:], (0.15, 0.125, 0.11), (0.125, 0.11, 0.04)):
        limb(a, b, u, v, 12)
    # the outline of the crown is not a ball: some parts stand out
    lumps = [(Vector(r.normal(size=3)).normalized(), r.uniform(-0.16, 0.2)) for _ in range(16)]

    def edge(d):
        return 1 + sum(h * math.exp(-((d - c).length ** 2) / 0.22) for c, h in lumps)

    ends = []
    for k in range(count):
        d = Vector(r.normal(size=3)).normalized()
        f = edge(d) * r.uniform(0.35, 1) ** 0.4
        # below, the crown is flatter
        z = d.z * half * (0.8 if d.z < 0 else 1.0)
        ends.append((Vector((d.x * wide * f, d.y * wide * f, mid + z * f)), d))
    for k in range(26):
        p, _ = ends[k]
        s = Vector((0, 0, r.uniform(clear, mid + half * 0.2)))
        m = s.lerp(p, 0.5) + Vector((0, 0, 0.25))
        limb(s, m, 0.05, 0.03, 6)
        limb(m, p, 0.03, 0.012, 6)
    me = bpy.data.meshes.new("linden")
    n0 = len(bm.faces)
    names = [bark]
    for m in twigs:
        for x in m.materials:
            if x not in names:
                names.append(x)
    for p, d in ends:
        m = twigs[int(r.integers(len(twigs)))].copy()
        up = (d + Vector((0, 0, 0.5)) + Vector(r.normal(size=3)) * 0.35).normalized()
        m.transform(
            Matrix.Translation(p)
            @ up.to_track_quat("Z", "Y").to_matrix().to_4x4()
            @ Matrix.Rotation(r.uniform(0, 6.28), 4, "Z")
            @ Matrix.Scale(size * r.uniform(0.75, 1.25), 4)
        )
        k0 = len(bm.faces)
        bm.from_mesh(m)
        bm.faces.ensure_lookup_table()
        to = [names.index(x) for x in m.materials]
        for f in bm.faces[k0:]:
            f.material_index = to[f.material_index]
        bpy.data.meshes.remove(m)
    bm.to_mesh(me)
    bm.free()
    for m in names:
        me.materials.append(m)
    return bpy.data.objects.new("linden", me)
