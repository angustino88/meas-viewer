"""One mesh for a car from the CC0 demo file. Front is +x, the middle of its ground is 0."""

import bpy, sys
from mathutils import Matrix, Vector

bpy.ops.wm.open_mainfile(filepath="dl/bmw/bmw27/bmw27_cpu.blend", use_scripts=False)
C = bpy.context
sc = C.scene


def ev(o, lv):
    for m in o.modifiers:
        if m.type == "SUBSURF":
            m.levels = m.render_levels = lv
        if m.type == "NODES":
            m.show_viewport = False
    C.view_layer.update()
    return bpy.data.meshes.new_from_object(o.evaluated_get(C.evaluated_depsgraph_get()))


# their place comes from empties that show the wheel group
skip = (
    "1M",
    "Floor",
    "Light",
    "carRig",
    "RoundelBack",
    "RoundelFront",
    "TireRoundel",
    "Cube",
    "LowerIntake",
    "brakeAssembly",
    "MStreak",
    "lightsAngelEyes",
)
for o in bpy.data.objects:
    print(
        o.name,
        o.instance_type,
        o.instance_collection and o.instance_collection.name,
        [round(x, 2) for x in o.matrix_world.to_euler()],
        [round(x, 2) for x in o.matrix_world.to_scale()],
    ) if o.name.startswith("Tire") else None
parts = []
wheels = []
for o in list(bpy.data.objects):
    if o.type != "MESH" or any(o.name.startswith(s) for s in skip):
        continue
    if o.name in ("TireBolts", "TireRim", "TireRubber"):
        wheels.append((o, ev(o, 0 if o.name == "TireRubber" else 1)))
        continue
    parts.append(
        (
            ev(o, 2 if o.name in ("carShell", "Window", "taillight", "lightsGlass") else 1),
            o.matrix_world.copy(),
        )
    )
col = [c for c in bpy.data.collections if "TireRim" in c.objects]
off = col[0].instance_offset if col else Vector()
print("wheel collection", [c.name for c in col], off)
for k in "1234":
    e = bpy.data.objects["Tire" + k]
    for o, m in wheels:
        parts.append(
            (
                m,
                e.matrix_world
                @ Matrix.Translation(-e.instance_collection.instance_offset)
                @ o.matrix_world,
            )
        )
new = bpy.data.scenes.new("lib")
C.window.scene = new if C.window else None
obs = []
for m, mw in parts:
    o = bpy.data.objects.new("p", m.copy())
    o.data.transform(mw)
    obs.append(o)
    new.collection.objects.link(o)
import bmesh

bm = bmesh.new()
mats = []
for o in obs:
    idx = []
    for s in o.data.materials:
        if s not in mats:
            mats.append(s)
        idx.append(mats.index(s))
    n = len(bm.faces)
    bm.from_mesh(o.data)
    bm.faces.ensure_lookup_table()
    for f in bm.faces[n:]:
        f.material_index = idx[f.material_index] if idx else 0
        f.smooth = True
me = bpy.data.meshes.new("car")
bm.to_mesh(me)
for m in mats:
    me.materials.append(m)
xs = [v.co for v in me.vertices]
lo = [min(v[i] for v in xs) for i in range(3)]
hi = [max(v[i] for v in xs) for i in range(3)]
print("size", lo, hi, len(me.polygons), [m.name for m in mats])
s = 4.4 / (hi[0] - lo[0])
me.transform(
    Matrix.Scale(s, 4)
    @ Matrix.Rotation(3.14159265, 4, "Z")
    @ Matrix.Translation((-(hi[0] + lo[0]) / 2, -(hi[1] + lo[1]) / 2, -lo[2]))
)
me.update()
c = bpy.data.objects.new("car", me)
bpy.data.libraries.write("car_raw.blend", {c}, fake_user=True)
print("height", (hi[2] - lo[2]) * s, "width", (hi[1] - lo[1]) * s)
