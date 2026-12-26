# --- signs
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
