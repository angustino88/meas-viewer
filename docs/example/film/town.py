# --- houses, lamps and signs
def house(floors, w, d, wall, seed, shop=False):
    r = np.random.default_rng(seed)
    b = Build()
    FH = 3.1
    H = floors * FH + 0.5
    fr = M["white"]
    n = max(2, int(w // 2.9))
    step = w / n
    g = mat("window", (0.02, 0.026, 0.03), 0.06, spec=0.9)
    plinth = mat("plinth", (0.2, 0.19, 0.18), 0.85)
    roof = mat("roof", (0.13, 0.055, 0.04), 0.8)
    cur = mat("curtain", (0.45, 0.43, 0.4), 0.9)

    def front(p, q, holes, top, off):  # a wall with holes. p, q: its ends on the ground
        p, q = Vector(p), Vector(q)
        u = (q - p).normalized()
        nrm = Vector((u.y, -u.x, 0))
        L = (q - p).length
        P = lambda a, z, o=0: p + u * a + nrm * o + Vector((0, 0, z))
        xs_ = sorted({0, L, *[h[0] for h in holes], *[h[1] for h in holes]})
        zs = sorted({0, top, *[h[2] for h in holes], *[h[3] for h in holes]})
        for i in range(len(xs_) - 1):
            for j in range(len(zs) - 1):
                a, c = (xs_[i] + xs_[i + 1]) / 2, (zs[j] + zs[j + 1]) / 2
                if any(h[0] < a < h[1] and h[2] < c < h[3] for h in holes):
                    continue
                b.raw(
                    [
                        P(xs_[i], zs[j]),
                        P(xs_[i + 1], zs[j]),
                        P(xs_[i + 1], zs[j + 1]),
                        P(xs_[i], zs[j + 1]),
                    ],
                    [(0, 1, 2, 3)],
                    plinth if zs[j + 1] <= 0.61 else wall,
                    [
                        (xs_[i] + off, zs[j]),
                        (xs_[i + 1] + off, zs[j]),
                        (xs_[i + 1] + off, zs[j + 1]),
                        (xs_[i] + off, zs[j + 1]),
                    ],
                )
        for h in holes:
            a, c, e, f = h[:4]
            o = -0.16
            for A_, B_ in (((a, e), (c, e)), ((c, e), (c, f)), ((c, f), (a, f)), ((a, f), (a, e))):
                b.raw([P(*A_), P(*A_, o), P(*B_, o), P(*B_)], [(0, 1, 2, 3)], wall)
            b.raw([P(a, e, o), P(c, e, o), P(c, f, o), P(a, f, o)], [(0, 1, 2, 3)], g)
            if r.random() < 0.45:
                k = a + (c - a) * r.uniform(0.2, 0.45)
                b.raw(
                    [
                        P(a, e, o + 0.004),
                        P(k, e, o + 0.004),
                        P(k, f, o + 0.004),
                        P(a, f, o + 0.004),
                    ],
                    [(0, 1, 2, 3)],
                    cur,
                )
            for s, t, x, y in (
                (a, a + 0.07, e, f),
                (c - 0.07, c, e, f),
                (a, c, e, e + 0.07),
                (a, c, f - 0.07, f),
                ((a + c) / 2 - 0.035, (a + c) / 2 + 0.035, e, f),
            ):
                b.raw(
                    [P(s, x, o + 0.03), P(t, x, o + 0.03), P(t, y, o + 0.03), P(s, y, o + 0.03)],
                    [(0, 1, 2, 3)],
                    fr,
                )
            if e > 0.5:
                b.raw(
                    [
                        P(a - 0.08, e, 0.1),
                        P(c + 0.08, e, 0.1),
                        P(c + 0.08, e, -0.05),
                        P(a - 0.08, e, -0.05),
                        P(a - 0.08, e - 0.06, 0.1),
                        P(c + 0.08, e - 0.06, 0.1),
                    ],
                    [(0, 1, 2, 3), (4, 5, 1, 0)],
                    fr,
                )

    hs = []
    door = r.integers(n)
    for k in range(n):
        m = step * (k + 0.5)
        for f in range(floors):
            if f == 0 and k == door:
                hs.append((m - 0.55, m + 0.55, 0.12, 2.4))
                continue
            if f == 0 and shop:
                hs.append((m - step * 0.42, m + step * 0.42, 0.62, 2.75))
                continue
            hs.append((m - 0.62, m + 0.62, f * FH + 1.05, f * FH + 2.55))
    front((-w / 2, 0, 0), (w / 2, 0, 0), hs, H, seed * 3.0)
    side = [
        (d * q - 0.5, d * q + 0.5, f * FH + 1.05, f * FH + 2.5)
        for q in (0.3, 0.7)
        for f in range(floors)
    ]
    front((w / 2, 0, 0), (w / 2, d, 0), side, H, 1)
    front((-w / 2, d, 0), (-w / 2, 0, 0), side, H, 2)
    b.raw([(w / 2, d, 0), (-w / 2, d, 0), (-w / 2, d, H), (w / 2, d, H)], [(0, 1, 2, 3)], wall)
    e = 0.45
    hr = d * 0.36
    b.raw(
        [
            (-w / 2 - 0.1, -e, H - 0.12),
            (w / 2 + 0.1, -e, H - 0.12),
            (w / 2 + 0.1, d / 2, H + hr),
            (-w / 2 - 0.1, d / 2, H + hr),
            (w / 2 + 0.1, d + e, H - 0.12),
            (-w / 2 - 0.1, d + e, H - 0.12),
        ],
        [(0, 1, 2, 3), (3, 2, 4, 5)],
        roof,
    )
    b.raw(
        [
            (-w / 2 - 0.1, -e, H - 0.12),
            (-w / 2 - 0.1, 0, H - 0.14),
            (w / 2 + 0.1, 0, H - 0.14),
            (w / 2 + 0.1, -e, H - 0.12),
        ],
        [(0, 1, 2, 3)],
        fr,
    )
    for s in (-1, 1):
        b.raw(
            [(s * w / 2, 0, H), (s * w / 2, d, H), (s * w / 2, d / 2, H + hr)],
            [(0, 1, 2)[::-s]],
            wall,
        )
    b.tube((-w / 2, -e, H - 0.14), (w / 2, -e, H - 0.14), 0.07, M["gray"], 8)
    b.box((w * 0.2, w * 0.2 + 0.6), (d * 0.55, d * 0.55 + 0.5), (H + hr * 0.5, H + hr + 0.8), wall)
    return b.done("house")


if base in ("city", "vehicle", "parking"):
    walls = [
        tex("w%d" % i, a, 2.4, tint=t, big=0.06, bump=0.5)
        for i, (a, t) in enumerate(
            (
                ("yellow_plaster", (0.95, 1.02, 1.5)),
                ("red_brick", (0.85, 0.8, 0.8)),
                ("grey_plaster", (1.1, 1.08, 1.04)),
                ("white_plaster_02", (0.95, 0.93, 0.88)),
                ("brick_wall_006", (0.9, 0.85, 0.8)),
            )
        )
    ]
    sizes = (
        [(4, 15), (3, 13), (4, 18), (3, 16), (5, 14), (4, 12)]
        if base == "city"
        else [(2, 11), (2, 13), (2, 10), (3, 14)]
    )
    H = [
        (w, house(f, w, 11, walls[(i * 2 + 1) % 5], i, base == "city" and i % 2 == 0))
        for i, (f, w) in enumerate(sizes)
    ]
    put = {i: [] for i in range(len(H))}
    for sg in (-1, 1):
        e = (
            (inner - (0.6 if base == "city" else 9))
            if sg < 0
            else outer + (0.6 if base == "city" else 9)
        )
        at = a0 + 5.0
        while at < a1:
            i = int(rng.integers(len(H)))
            w = H[i][0]
            x, y, h = place(at + w / 2, e)
            c = np.array(
                [place(at + q * w, e + sg * z)[:2] for q in (0, 0.5, 1) for z in (0, 6, 11)]
            )
            gap = 0 if base == "city" and rng.random() < 0.8 else rng.uniform(3, 9)
            lim = (-inner if sg < 0 else outer) - 0.5
            ok = far(c[:, 0], c[:, 1]).min() > lim - (left + right) / 2 * sg * 0 - 1.2
            for tr, sx, sy, hh in W["streets"]:
                ok &= (
                    np.abs(-(c[:, 0] - sx) * math.sin(hh) + (c[:, 1] - sy) * math.cos(hh)).min()
                    > 13
                    or np.abs((c[:, 0] - sx) * math.cos(hh) + (c[:, 1] - sy) * math.sin(hh)).min()
                    > 90
                )
            for a, b in W["no_lines"]:
                if base == "city":
                    ok &= not (at + w > a - 6 and at < b + 4)
            hb = np.interp(at + w, way, turn) - np.interp(at, way, turn)
            ok &= abs(hb) < 0.25
            if W["bays"] and sg < 0:
                ok &= True
            if ok:
                put[i].append((x, y, h + (np.pi if sg < 0 else 0) + 0))
                at += w + gap
            else:
                at += 3
    for i, (w, o) in enumerate(H):
        if put[i]:
            P = np.array(put[i])
            scatter(
                f"houses{i}",
                o,
                np.column_stack([P[:, :2], np.zeros(len(P))]),
                P[:, 2],
                np.ones(len(P)),
            )
    lamp = models("street_lamp_01", ["street_lamp_01"])
    if lamp:
        for sg in (-1, 1):
            x, y, h = place(
                np.arange(a0 + 4 + 7 * (sg > 0), a1, 28.0), (right - 1.0 if sg < 0 else left + 0.8)
            )
            k = around(x, y)
            # none where a car could hide it or people cross
            scatter(
                f"lamps{sg}",
                lamp[0],
                np.stack([x, y, 0 * x + 0.1], -1)[k],
                h[k] + np.pi / 2,
                np.full(k.sum(), 1.25),
            )


def text(s, h, m, wide=1):
    thin = m is SM["led"]
    h *= 0.72 if thin and len(s) > 2 else 1
    c = D.curves.new("t", "FONT")
    c.body = s
    c.size = h * 1.42
    c.align_x = "CENTER"
    c.align_y = "CENTER"
    c.materials.append(m)
    c.offset = 0 if thin else 0.006 * h / 0.2 if h < 0.3 else 0.008
    o = D.objects.new("t", c)
    o.scale = (0.82 * wide, 1, 1)
    return o


SM = dict(
    w=mat("signwhite", (0.78, 0.78, 0.77), 0.45),
    r=mat("signred", (0.6, 0.012, 0.02), 0.45),
    k=mat("signblack2", (0.015, 0.015, 0.015), 0.5),
    b=mat("signblue", (0.01, 0.09, 0.4), 0.45),
    y=mat("signyellow", (0.85, 0.5, 0.01), 0.45),
    g=mat("signgrey", (0.3, 0.3, 0.3), 0.5),
    led=mat("led", (1, 0.95, 0.85), 0.5, emit=1.6),
    ledr=mat("ledr", (1, 0.03, 0.02), 0.5, emit=2),
)


def sign(at, sg):
    x, y, h, side, kind, value, up, more, lane = sg
    kind = int(kind)
    big = 2.0 if up > 5 else W["signs_are"]
    r = 0.3 * big
    b = Build()
    o_ = 0.0

    # drawn in y (to the left) and z, looks to -x
    def shape(p, m, d):
        b.raw([(-d, a, up + c) for a, c in p], [tuple(range(len(p)))[::-1]], m)

    cir = lambda q, n=40, a0_=0: [
        (q * math.cos(2 * math.pi * (k + a0_) / n), q * math.sin(2 * math.pi * (k + a0_) / n))
        for k in range(n)
    ]
    rec = lambda a, c: [(-a, -c), (a, -c), (a, c), (-a, c)]
    txt = []
    if up > 5:
        b.box((0, 0.35), (-r * 1.3, r * 1.3), (up - r * 1.3, up + r * 1.3), SM["k"])
        if side == 0:
            for z in (up + r * 1.3, up + r * 1.3 + 0.7):
                b.tube((0.2, -6.2, z), (0.2, 11, z), 0.07, M["steel"], 8)
            for q in np.arange(-6, 11, 1.0):
                b.tube(
                    (0.2, q, up + r * 1.3), (0.2, q + 0.5, up + r * 1.3 + 0.7), 0.03, M["steel"], 6
                )
            for q in (-6.2, 11):
                b.tube((0.2, q, -0.1), (0.2, q, up + r * 1.3 + 0.7), 0.13, M["steel"], 12)
    else:
        b.tube((0.04, 0, -0.1), (0.04, 0, up + r * 0.9), 0.032, M["steel"], 10)
    if kind in (1, 2, 4, 5, 10) and up < 5:
        b.tube((0.0, 0, up), (0.012, 0, up), 0.0001, M["gray"], 3)
        b.raw([(0.006, a, up + c) for a, c in cir(r)], [tuple(range(40))], M["gray"])
    if kind == 1:
        if up > 5:
            shape(cir(r), SM["ledr"], 0.004)
            shape(cir(r * 0.86), SM["k"], 0.006)
            txt = [(str(int(value)), r * 0.8, SM["led"], 0, 0, 0.86)]
        else:
            shape(cir(r), SM["w"], 0.003)
            shape(cir(r * 0.97), SM["r"], 0.005)
            shape(cir(r * 0.76), SM["w"], 0.007)
            txt = [(str(int(value)), r * 0.78, SM["k"], 0, 0, 0.74 if value > 99 else 0.9)]
    elif kind in (2, 10):
        shape(cir(r), SM["k"], 0.003)
        shape(cir(r * 0.95), SM["w"], 0.005)
        if kind == 2:
            txt = [(str(int(value)), r * 0.78, SM["g"], 0, 0, 0.9)]
        for q in (-0.24, -0.12, 0, 0.12, 0.24):
            u = r * 0.67
            w = r * 0.025
            shape(
                [
                    (-u + q * r - w, u + q * r + w),
                    (u + q * r - w, -u + q * r + w),
                    (u + q * r + w, -u + q * r - w),
                    (-u + q * r + w, u + q * r - w),
                ][::1],
                SM["k"],
                0.013,
            )
    elif kind in (3, 9):
        f = 1 if kind == 3 else -1

        def tri(k):
            p = [
                (-r * k * 1.5, -r * k * 0.87 * f),
                (r * k * 1.5, -r * k * 0.87 * f),
                (0, r * k * 1.73 * f),
            ]
            return p if f > 0 else p[::-1]

        shape(tri(1.0), SM["w"], 0.003)
        shape(tri(0.95), SM["r"], 0.005)
        shape(tri(0.66), SM["w"], 0.007)
        if kind == 3:
            if int(more) == 5:
                shape(
                    [
                        (-0.35 * r, -0.2 * r),
                        (0.3 * r, -0.2 * r),
                        (0.42 * r, 0.35 * r),
                        (0.2 * r, 0.25 * r),
                        (-0.3 * r, 0.12 * r),
                    ],
                    SM["k"],
                    0.009,
                )
            else:
                shape(
                    [
                        (-r * 0.08, -0.15 * r),
                        (r * 0.08, -0.15 * r),
                        (r * 0.12, 0.62 * r),
                        (-r * 0.12, 0.62 * r),
                    ],
                    SM["k"],
                    0.009,
                )
                shape([(a, c - 0.33 * r) for a, c in cir(r * 0.1, 16)], SM["k"], 0.009)
    elif kind == 4:
        shape(cir(r), SM["w"], 0.003)
        shape(cir(r * 0.97), SM["r"], 0.005)
        shape(cir(r * 0.76), SM["w"], 0.007)
        for q, m in ((0.33, SM["r"]), (-0.33, SM["k"])):
            shape(
                [
                    (a * r * 0.27 + q * r, c * r * 0.3 - 0.06 * r)
                    for a, c in (
                        (-1, -0.5),
                        (1, -0.5),
                        (1, 0.25),
                        (0.65, 0.25),
                        (0.45, 0.85),
                        (-0.45, 0.85),
                        (-0.65, 0.25),
                        (-1, 0.25),
                    )
                ],
                m,
                0.009,
            )
    elif kind == 5:
        shape(cir(r), SM["w"], 0.003)
        shape(cir(r * 0.97), SM["r"], 0.005)
        shape(rec(r * 0.74, r * 0.15), SM["w"], 0.007)
    elif kind == 6:
        for q, m, e in (
            (1.35, SM["w"], 0.003),
            (1.28, SM["k"], 0.005),
            (1.24, SM["w"], 0.006),
            (0.9, SM["y"], 0.008),
        ):
            shape([(0, -r * q), (r * q, 0), (0, r * q), (-r * q, 0)], m, e)
    elif kind == 7:
        shape(rec(r, r), SM["w"], 0.003)
        shape(rec(r * 0.96, r * 0.96), SM["b"], 0.005)
        shape([(-0.82 * r, -0.7 * r), (0.82 * r, -0.7 * r), (0, 0.8 * r)], SM["w"], 0.007)
        shape([(a, c + 0.3 * r) for a, c in cir(r * 0.1, 14)], SM["k"], 0.009)
        shape(
            [
                (-0.1 * r, -0.15 * r),
                (0.12 * r, -0.15 * r),
                (0.1 * r, 0.2 * r),
                (-0.08 * r, 0.2 * r),
            ],
            SM["k"],
            0.009,
        )
        shape(
            [
                (-0.3 * r, -0.55 * r),
                (-0.2 * r, -0.55 * r),
                (0.06 * r, -0.12 * r),
                (-0.06 * r, -0.12 * r),
            ],
            SM["k"],
            0.009,
        )
        shape(
            [
                (0.2 * r, -0.55 * r),
                (0.3 * r, -0.55 * r),
                (0.12 * r, -0.12 * r),
                (-0.02 * r, -0.12 * r),
            ],
            SM["k"],
            0.009,
        )
    elif kind == 8:
        shape(cir(r * 1.5, 8, 0.5), SM["w"], 0.003)
        shape(cir(r * 1.42, 8, 0.5), SM["r"], 0.005)
        txt = [("STOP", r * 0.85, SM["w"], 0, 0, 0.85)]
    if more:
        z = -r * (1.62 if kind != 3 else 1.45)
        names = {1: "100 m", 2: "", 3: "bei Nässe", 4: "", 5: ""}
        shape([(a, c + z) for a, c in rec(r * 1.0, r * 0.42)], SM["k"], 0.003)
        shape([(a, c + z) for a, c in rec(r * 0.96, r * 0.38)], SM["w"], 0.005)
        if names[int(more)]:
            txt.append((names[int(more)], r * 0.33, SM["k"], 0, z, 0.95))
        elif int(more) == 4:
            shape(
                [
                    (a * r + 0.0, c * r + z)
                    for a, c in (
                        (-0.6, -0.15),
                        (0.6, -0.15),
                        (0.6, 0.0),
                        (0.4, 0.12),
                        (0.32, 0.12),
                        (0.32, 0.25),
                        (-0.6, 0.25),
                    )
                ],
                SM["k"],
                0.007,
            )
        else:
            for q in (-0.25, 0.25):
                shape([(q * r + a, c + z + 0.18 * r) for a, c in cir(r * 0.07, 12)], SM["k"], 0.007)
                shape(
                    [
                        (q * r - 0.07 * r, z - 0.28 * r),
                        (q * r + 0.07 * r, z - 0.28 * r),
                        (q * r + 0.08 * r, z + 0.1 * r),
                        (q * r - 0.08 * r, z + 0.1 * r),
                    ],
                    SM["k"],
                    0.007,
                )
    if rng.random() < 2:
        o = b.done("sign", True)
        o.matrix_world = Matrix.Translation((x, y, 0)) @ Matrix.Rotation(h, 4, "Z")
        for s, q, m, a, c, wd in txt:
            t = link(text(s, q, m, wd))
            t.matrix_world = (
                o.matrix_world
                @ Matrix.Translation((-0.012, a, up + c))
                @ Matrix.Rotation(-math.pi / 2, 4, "Z")
                @ Matrix.Rotation(math.pi / 2, 4, "X")
                @ Matrix.Diagonal((0.82 * wd, 1, 1, 1))
            )


for s in W["signs"]:
    sign(None, s)
