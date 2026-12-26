# --- the sky, the camera, and the pictures
w = D.worlds.new("w")
sc.world = w
w.use_nodes = True
t = w.node_tree
bg = t.nodes["Background"]
e = t.nodes.new("ShaderNodeTexEnvironment")
e.image = image(
    f"{A}/{opt.get('sky', 'citrus_orchard_road_puresky' if W['sun'] else 'kloofendal_48d_partly_cloudy_puresky')}.hdr"
)
mp = t.nodes.new("ShaderNodeMapping")
co = t.nodes.new("ShaderNodeTexCoord")
t.links.new(co.outputs["Generated"], mp.inputs[0])
t.links.new(mp.outputs[0], e.inputs[0])
t.links.new(e.outputs[0], bg.inputs[0])
mp.inputs["Rotation"].default_value[2] = math.radians(float(opt.get("sun", 60)))
if W["sun"]:
    mp.inputs["Rotation"].default_value[2] = (
        math.pi
        - 2 * math.pi * (0.5797 - 0.5)
        - float(np.interp(W["sun"], W["t"], W["h"]))
        + math.radians(5)
    )
    bg.inputs["Strength"].default_value = float(opt.get("light", 1.0))
if W["sun"]:  # the low sun itself: long shadows, and the light on the trees
    la = D.lights.new("sun", "SUN")
    la.energy = float(opt.get("low", 3.2))
    la.angle = 0.03
    la.color = (1, 0.72, 0.45)
    lo = link(D.objects.new("sun", la))
    az = float(np.interp(W["sun"], W["t"], W["h"])) + math.radians(5)
    el = math.radians(9)
    lo.rotation_euler = (
        Vector((math.cos(az) * math.cos(el), math.sin(az) * math.cos(el), math.sin(el)))
        .to_track_quat("Z", "Y")
        .to_euler()
    )
# air: what is far away takes the colour of the sky. In fog that is close.
HZ = (0.60, 0.68, 0.78)
fog = W["fog"]
thick = (
    np.interp(W["t"], [fog[0] - 2.5, fog[0] + 1.5, fog[1] - 2, fog[1] + 2], [0, 1, 1, 0])
    if fog
    else np.zeros(T)
)


def air(t, out, sky=False):
    n, l = t.nodes, t.links
    o = next(x for x in n if x.type == out)
    src = o.inputs[0].links
    if not src:
        return
    src = src[0].from_socket
    em = n.new("ShaderNodeEmission" if not sky else "ShaderNodeBackground")
    em.inputs[0].default_value = (*HZ, 1)
    em.inputs[1].default_value = 0.75
    mx = n.new("ShaderNodeMixShader")
    lp = n.new("ShaderNodeLightPath")
    if fog:
        a = n.new("ShaderNodeAttribute")
        a.attribute_type = "VIEW_LAYER"
        a.attribute_name = "haze"
        dens = a.outputs["Fac"]
    else:
        a = n.new("ShaderNodeValue")
        a.outputs[0].default_value = 1 / 4200
        dens = a.outputs[0]
    m = lambda op, x, y=None: _m(n, l, op, x, y)
    if sky:
        g = n.new("ShaderNodeNewGeometry")
        sp = n.new("ShaderNodeSeparateXYZ")
        tc = n.new("ShaderNodeTexCoord")
        l.new(tc.outputs["Generated"], sp.inputs[0])
        up = m("MAXIMUM", sp.outputs[2], 0.004)
        d = m("DIVIDE", 45.0 if fog else 60.0, up)
    else:
        cd = n.new("ShaderNodeCameraData")
        d = cd.outputs["View Distance"]
    f = m("SUBTRACT", 1.0, m("EXPONENT", m("MULTIPLY", m("MULTIPLY", d, dens), -1.0)))
    f = m("MULTIPLY", f, lp.outputs["Is Camera Ray"])
    l.new(f, mx.inputs[0])
    l.new(src, mx.inputs[1])
    l.new(em.outputs[0], mx.inputs[2])
    l.new(mx.outputs[0], o.inputs[0])


def _m(n, l, op, x, y):
    q = n.new("ShaderNodeMath")
    q.operation = op
    for k, v in enumerate((x, y)):
        if v is None:
            continue
        if isinstance(v, float):
            q.inputs[k].default_value = v
        else:
            l.new(v, q.inputs[k])
    return q.outputs[0]


for m_ in D.materials:
    if m_.node_tree and m_.users:
        air(m_.node_tree, "OUTPUT_MATERIAL")
air(t, "OUTPUT_WORLD", True)
if fog:
    sc["haze"] = 1 / 4200
    fcurves(
        sc,
        [
            (
                ('["haze"]', None),
                np.exp((1 - thick) * math.log(1 / 4200) + thick * math.log(1 / 38)),
                "LINEAR",
            )
        ],
    )
cam = D.cameras.new("c")
co_ = link(D.objects.new("c", cam))
sc.camera = co_
cam.sensor_width = 36
cam.lens = 36 * 420 / 640
cam.clip_start = 0.2
cam.clip_end = 5000
cam.shift_y = -30 / 640
c0, cz = W["cam"]
soft = np.convolve(np.pad(W["accel"], 2, mode="edge"), np.ones(5) / 5, "valid")
rr = np.random.default_rng(5)
nz = lambda s: (
    np.convolve(rr.normal(0, 1, T + 4), np.ones(5) / 5, "valid")
    * s
    * np.clip(np.abs(W["speed"]) / 12, 0, 1)
)
pitch = np.radians(np.clip(soft, -8, 4) * 0.13 + nz(0.09))
roll = np.radians(nz(0.12))
bob = nz(0.006)
co_.rotation_mode = "XYZ"
fcurves(
    co_,
    [
        (("location", 0), W["x"] + c0 * np.cos(W["h"]), "LINEAR"),
        (("location", 1), W["y"] + c0 * np.sin(W["h"]), "LINEAR"),
        (("location", 2), cz + bob, "LINEAR"),
        (("rotation_euler", 0), math.pi / 2 + pitch, "LINEAR"),
        (("rotation_euler", 1), roll, "LINEAR"),
        (("rotation_euler", 2), W["h"] - math.pi / 2, "LINEAR"),
    ],
)
rn = sc.render
rn.engine = "CYCLES"
cy_ = sc.cycles
cy_.device = "CPU"
cy_.samples = int(opt.get("spp", 24))
cy_.use_adaptive_sampling = True
cy_.adaptive_threshold = float(opt.get("at", 0.05))
cy_.adaptive_min_samples = int(opt.get("mins", 0))
cy_.use_denoising = True
cy_.denoiser = "OPENIMAGEDENOISE"
cy_.max_bounces = int(opt.get("b", 3))
cy_.diffuse_bounces = int(opt.get("db", 2))
cy_.glossy_bounces = 2
cy_.transmission_bounces = 1
cy_.transparent_max_bounces = int(opt.get("tb", 6))
cy_.caustics_reflective = cy_.caustics_refractive = False
cy_.sample_clamp_indirect = 4
cy_.denoising_quality = opt.get("dq", "FAST")
cy_.denoising_prefilter = opt.get("dp", "FAST")
cy_.use_light_tree = False
for m in D.materials:
    m.cycles.emission_sampling = "NONE"
rn.use_persistent_data = True
rn.use_motion_blur = opt.get("mb", "1") == "1"
rn.motion_blur_shutter = 0.22
rn.threads_mode = "AUTO"
rx, ry = map(int, opt.get("res", "854x480").split("x"))
rn.resolution_x, rn.resolution_y = rx, ry
rn.resolution_percentage = 100
rn.image_settings.file_format = "PNG"
sc.view_settings.view_transform = "AgX"
sc.view_settings.look = "AgX - Medium High Contrast"
# between high houses it is darker, and a camera opens for that
sc.view_settings.exposure = float(opt.get("exp", 0.55 if base == "city" else 0.0))
print("built", len(D.objects), "objects", round(time.process_time()), "s cpu", flush=True)
os.makedirs(R + "/out", exist_ok=True)
if fog and W["sun"]:
    fcurves(la, [(("energy", None), la.energy * (1 - 0.96 * thick), "LINEAR")])


def state(i):
    """All that is in picture i. When nothing moves, the picture is the same."""
    import hashlib

    m = hashlib.sha1()

    def eat(v):
        if isinstance(v, np.ndarray) and v.shape[:1] == (T,):
            m.update(
                np.round(v[i].astype(float) if v.dtype.kind != "U" else 0, 3).tobytes()
                if v.dtype.kind != "U"
                else str(v[i]).encode()
            )
        elif isinstance(v, dict):
            [eat(x) for k, x in v.items() if k not in ("t", "along")]
        elif isinstance(v, (list, tuple)):
            [eat(x) for x in v]

    eat({k: v for k, v in W.items() if k not in ("t", "along", "fog", "sun")})
    return m.digest()


if what.startswith(
    "part="
):  # part=1/2: every second block of ten pictures; what is there already stays
    import shutil

    p_, n_ = map(int, what[5:].split("/"))
    to = f"{R}/frames/{name}"
    os.makedirs(to, exist_ok=True)
    sc.render.image_settings.file_format = "JPEG"
    sc.render.image_settings.quality = 96
    last = None
    z = time.time()
    done = 0
    end = int(opt.get("n", 10**9))
    fro = int(opt.get("from", 0))
    for i in range(fro, T):
        if i // 40 % n_ != p_ - 1:
            last = None
            continue
        f = f"{to}/{i:04d}.jpg"
        st = state(i)
        same = (
            last and last[0] == st and i > 1 and state(i - 1) == st and state(max(i - 2, 0)) == st
        )
        last_f = last[1] if last else None
        last = (st, f)
        if os.path.exists(f):
            continue
        if same and os.path.exists(last_f):
            shutil.copy(last_f, f)
            continue
        sc.frame_set(i + 1)
        rn.filepath = f"{to}/_{i:04d}.jpg"
        bpy.ops.render.render(write_still=True)
        os.replace(rn.filepath, f)
        done += 1
        if done % 5 == 0:
            print("DONE", i, round((time.time() - z) / done, 2), "s each", flush=True)
        if done >= end:
            break
if what.startswith("t="):
    for q in what[2:].split(","):
        sc.frame_set(int(round((float(q) - W["t"][0]) * 10)) + 1)
        rn.filepath = f"{R}/out/{name}_{q}.png"
        z = time.time()
        bpy.ops.render.render(write_still=True)
        print("PICTURE", q, round(time.time() - z, 1), "s", flush=True)
