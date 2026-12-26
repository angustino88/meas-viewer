# --- a street in a town: lanes for parking, curbs, pavements, side streets, houses, trees, lamps
# The own road is there already. The measures are the usual ones: 2.0 to 2.3 m for parked cars, 2.5 m
# or more to walk, a tree after some places, and curbs with a radius of 5 m at crossings.
from shapely import STRtree, constrained_delaunay_triangles, make_valid
from shapely.geometry import Polygon
from shapely.ops import unary_union

city = base == "city"
WALK = 3.6
lanes_r = [x[2] for x in W["lanes"] if x[3] <= right + 0.1]
lanes_l = [x[3] for x in W["lanes"] if x[2] >= left - 0.1]
inner = min([*lanes_r, right]) - WALK
outer = max([*lanes_l, left]) + WALK
if base == "vehicle":  # grass, and then a path
    outer = left + 6.8
if W["bays"]:
    inner, outer = -10.4, 12.4
WAYX, WAYY = xs[::25], ys[::25]


def areas(p):
    """Only the areas of a shape, without lines and points."""
    if p.is_empty:
        return []
    if p.geom_type == "Polygon":
        return [p] if p.area > 1e-4 else []
    return [x for q in getattr(p, "geoms", []) for x in areas(q)]


def cells(a, b, r, l, step=4.0):
    a, b = max(a, a0), min(b, a1)
    if b <= a:
        return []
    at = np.linspace(a, b, int((b - a) / step) + 2)
    p, q = np.stack(place(at, r)[:2], -1), np.stack(place(at, l)[:2], -1)
    found = []
    for i in range(len(at) - 1):
        c = Polygon([p[i], p[i + 1], q[i + 1], q[i]])
        c = c if c.is_valid else c.convex_hull
        found.append((at[i], at[i + 1], c))
    return found


def band(a, b, r, l, step=2.0):
    return unary_union([c.buffer(0.012, join_style=2) for *_, c in cells(a, b, r, l, step)])


def block(x, y, h, a, b, r, l):
    """A piece of a straight street through (x, y): from a to b along it, from r to l across."""
    c, s = math.cos(h), math.sin(h)
    return Polygon(
        [(x + u * c - w * s, y + u * s + w * c) for u, w in ((a, r), (b, r), (b, l), (a, l))]
    )


def on_road(x, y):
    """Where on the own road a place is: along it, and to the left."""
    k = int(np.argmin(np.hypot(xs - x, ys - y)))
    h = turn[k]
    return float(way[k]), float(-(x - xs[k]) * math.sin(h) + (y - ys[k]) * math.cos(h))


# Side streets: all rows of cars that cross at the same place are one street
CROSS, RAILS = [], []
for tr, x, y, h in W["streets"]:
    if tr:
        RAILS.append((x, y, h))
        continue
    c, s = math.cos(h), math.sin(h)
    for one in CROSS:
        d = (x - one["x"]) * c + (y - one["y"]) * s, -(x - one["x"]) * s + (y - one["y"]) * c
        if abs(math.sin(h - one["h"])) < 0.1 and abs(d[0]) < 30 and abs(d[1]) < 14:
            one["rows"].append(d[1])
            break
    else:
        CROSS.append(dict(x=x, y=y, h=h, rows=[0.0]))
parts = []  # x, y, heading, from, to, half of the width
for one in CROSS:
    lo, hi = min(one["rows"]), max(one["rows"])
    m = (lo + hi) / 2
    x, y = one["x"] - m * math.sin(one["h"]), one["y"] + m * math.cos(one["h"])
    parts.append((x, y, one["h"], -170.0, 170.0, max((hi - lo) / 2 + 1.75, 3.0)))
own = band(a0, a1, right, left)
near_it = own.buffer(4)
from shapely.geometry import Point

for th in W["things"]:  # a car that waits where the own road turns away: there it goes on
    if th["kind"] in (1, 2) and not th["crosses"] and th["size"] != (18.5, 2.9):
        i = int(np.argmax(th["active"]))
        x, y, h = th["x"][i], th["y"][i], th["h"][i]
        if not near_it.contains(Point(x, y)):
            x, y = x - 1.65 * math.sin(h), y + 1.65 * math.cos(h)
            parts.append((x, y, h, -170.0, 14.0, 3.3))
carriage = unary_union([own, *[block(x, y, h, a, b, -w, w) for x, y, h, a, b, w in parts]])
carriage = carriage.buffer(5, quad_segs=8).buffer(-5, quad_segs=8)
trees = [th for th in W["things"] if th["kind"] == 0 and th["size"] == (0.3, 0.3)]
pits = []
for th in trees:
    at, side = on_road(th["x"][0], th["y"][0])
    pits.append(
        band(at - 1.15, at + 1.15, inner, right - 0.02)
        if side < 0
        else band(at - 1.15, at + 1.15, left + 0.02, outer)
    )
pits = unary_union(pits) if pits else Polygon()
parked = unary_union([band(a, b, r, l) for a, b, r, l in W["lanes"]]).difference(pits)
lot = band(*W["bays"], -10.2, 12.2) if W["bays"] else Polygon()
hard = unary_union([carriage, parked, lot])
corridor = band(a0, a1, inner, outer)
town_ways = unary_union(
    [corridor, *[block(x, y, h, a, b, -w - 3.4, w + 3.4) for x, y, h, a, b, w in parts]]
)
soft = Polygon()  # where grass is beside the road
if kl == 3:
    soft = band(a0, a1, left, left + 2.2).difference(
        unary_union([block(x, y, h, a, b, -w - 3, w + 3) for x, y, h, a, b, w in parts])
    )
if W["place"]:
    a, b, w = W["place"]
    soft = unary_union([soft, band(a, b, left, left + w)])
beds = unary_union([block(x, y, h, -90, 90, -2.4, 2.4) for x, y, h in RAILS]) or Polygon()
walks = town_ways.difference(unary_union([hard, soft, beds]))
walks = unary_union([p for p in areas(walks) if p.area > 1.5])
kerbs = hard.buffer(0.15, quad_segs=6).difference(hard).intersection(walks.buffer(0.01))
walks = walks.difference(kerbs)
CELLS = cells(a0, a1, inner - 8, outer + 8)
CELL_TREE = STRtree([c for *_, c in CELLS])


def flat(n, shape, z, m):
    """An area with its surface laid along the road, or along the street that is there."""
    V, F, UV = [], [], []

    def put(p, frame):
        x, y, h, o = frame
        c, s = math.cos(h), math.sin(h)
        for t_ in constrained_delaunay_triangles(p).geoms:
            q = np.array(t_.exterior.coords)[:3]
            u, w = q[1] - q[0], q[2] - q[0]
            if u[0] * w[1] - u[1] * w[0] < 0:
                q = q[::-1]
            d = q - (x, y)
            F.append((len(V), len(V) + 1, len(V) + 2))
            V.extend([(*w_, z) for w_ in q])
            UV.extend(np.stack([d @ (-s, c), d @ (c, s) + o], -1))

    rest = areas(shape)
    if not rest:
        return
    tree = STRtree(rest)
    taken = []
    for n_, (a, b, c) in enumerate(CELLS):
        k = tree.query(c, predicate="intersects")
        if not len(k):
            continue
        # In a curve the inner ends lie over each other, and a road can come to a place twice. Two
        # areas in the same place would be black, because each one is in the shadow of the other.
        for j in CELL_TREE.query(CELLS[n_][2]):
            if j < n_:
                c = c.difference(CELLS[j][2])
        taken.append(c)
        x, y, h = place((a + b) / 2, 0.0)
        for i in k:
            for p in areas(make_valid(rest[i].intersection(c))):
                put(p, (x, y, h, (a + b) / 2))
    left_ = shape.difference(unary_union(taken).buffer(0.001)) if taken else shape
    for p in areas(left_):
        near = min(parts, key=lambda s_: block(*s_[:5], -4, 4).distance(p), default=(0, 0, 0))
        put(p, (*near[:3], 0.0))
    return mesh(n, V, F, [m], uv=UV)


def walls(n, shape, z0, z1, m):
    V, F = [], []
    for p in areas(shape):
        for r in (p.exterior, *p.interiors):
            q = np.array(r.coords)
            for u, w in zip(q, q[1:]):
                k = len(V)
                V.extend([(*u, z0), (*w, z0), (*w, z1), (*u, z1)])
                F.append((k, k + 1, k + 2, k + 3))
    if F:
        mesh(n, V, F, [m])


SETTS = tex("setts", "brick_pavement_02", 1.5, tint=(0.62, 0.64, 0.68), big=0.15, sat=0.25)
SOIL = tex("soil", "gravel_stones", 1.2, uv=False, tint=(0.24, 0.17, 0.11), rough=0.95)
PATCH = tex("patch", "clean_asphalt", 2.1, tint=(0.62, 0.62, 0.62), big=0.1, sat=0.2)
flat(
    "sidestreets", unary_union([carriage, lot]).difference(own.buffer(-0.02)), -0.006, G["asphalt"]
)
flat("parking", parked.difference(carriage), 0.002, SETTS)
flat("walks", walks, 0.11, G["pave"])
flat("kerbs", kerbs, 0.122, G["kerb"])
walls("kerbface", unary_union([walks, kerbs]).buffer(0.001), -0.06, 0.121, G["kerb"])
if city:  # between the houses there are yards, and no meadows
    YARD = tex(
        "yard", "concrete_pavement", 2.5, uv=False, tint=(0.55, 0.55, 0.53), big=0.2, rough=0.9
    )
    v = [(cx + s * 900, cy + q * 900, -0.03) for s, q in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    mesh("yards", v, [(0, 1, 2, 3)], [YARD])
for x, y, h, a, b, w in parts:  # the middle line of the side streets
    c, s = math.cos(h), math.sin(h)
    for u in np.arange(a, b, 6.0):
        dash = block(x, y, h, u, u + 3, -0.06, 0.06)
        if not dash.buffer(6).intersects(own):
            q = list(dash.exterior.coords)[:4]
            mesh("dash", [(*p_, 0.004) for p_ in q], [(0, 1, 2, 3)], [LINE])
for a, b, r, l in W["lanes"]:  # a flat row of stones between the lane for parking and the road
    e = right if r < 0 else left
    ribbon("row", np.linspace(a, b, int((b - a) / 3) + 2), e - 0.1, e + 0.1, 0.004, G["kerb"])

# what lies in the road: covers, drains, and places where it was repaired
grate = Build()
grate.raw(
    [(-0.25, -0.17, 0), (0.25, -0.17, 0), (0.25, 0.17, 0), (-0.25, 0.17, 0)],
    [(0, 1, 2, 3)],
    M["steel"],
)
for k in range(6):
    u = -0.2 + 0.08 * k
    grate.raw([(u - 0.022, -0.13, 0.003), (u + 0.022, -0.13, 0.003), (u + 0.022, 0.13, 0.003),
               (u - 0.022, 0.13, 0.003)], [(0, 1, 2, 3)], M["black"])  # fmt: skip
grate = grate.done("grate")
P, H_ = [], []
for sg, e in ((-1, right + 0.24), (1, left - 0.24)):
    for u in np.arange(a0 + 9 + 6 * (sg > 0), a1, 24.0):
        x, y, h = place(u, e)
        if not any(a - 3 < u < b + 3 for a, b in W["no_lines"]) and (kl == 1 or sg < 0):
            P.append((x, y, 0.004))
            H_.append(h)
scatter("grates", grate, np.array(P), np.array(H_), np.ones(len(P)))
cover = models("water_manhole_cover", ["water_manhole_cover"])
at = np.cumsum(rng.uniform(22, 60, 40)) + a0
at = at[at < a1]
x, y, h = place(at, rng.choice([0.25, 0.4, 3.2], len(at)))
if cover:
    top = max(v.co.z for v in cover[0].data.vertices)
    scatter("covers", cover[0], np.stack([x, y, 0 * x + 0.006 - top], -1), h, np.ones(len(x)))
for u in np.cumsum(rng.uniform(25, 75, 30)) + a0:
    if u < a1 - 12 and not any(a - 10 < u < b for a, b in W["no_lines"]):
        e, w = rng.uniform(right + 0.5, left - 2.6), rng.uniform(0.7, 2.0)
        ribbon("patch", np.linspace(u, u + rng.uniform(1.5, 8), 5), e, e + w, 0.0022, PATCH)


# --- houses
def house(floors, w, d, wall, seed, shop=False, low=None, tall=False, balcony=False):
    r = np.random.default_rng(seed)
    b = Build()
    FH = 3.2
    H = floors * FH + 0.6
    fr = M["white"]
    n = max(2, int(w // 2.75))
    step = w / n
    g = mat("window", (0.03, 0.038, 0.045), 0.05, spec=0.9)
    plinth = mat("plinth", (0.22, 0.21, 0.2), 0.85)
    roof = (
        mat("roof", (0.17, 0.07, 0.045), 0.8),
        mat("roof2", (0.07, 0.07, 0.075), 0.7),
    )[seed % 3 == 1]
    cur = mat("curtain", (0.5, 0.48, 0.45), 0.9)
    stone = mat("stone", (0.5, 0.48, 0.44), 0.85)
    low = low or wall

    def front(
        p, q, holes, top, off, frame=False
    ):  # a wall with holes. p, q: its ends on the ground
        p, q = Vector(p), Vector(q)
        u = (q - p).normalized()
        nrm = Vector((u.y, -u.x, 0))
        L = (q - p).length
        P = lambda a, z, o=0: p + u * a + nrm * o + Vector((0, 0, z))

        def slab(a, c, e, f, o0, o1, m):  # a box on the wall
            k = [P(x, z, o) for o in (o0, o1) for x, z in ((a, e), (c, e), (c, f), (a, f))]
            b.raw(k, [(4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)], m)

        xs_ = sorted({0, L, *[h[0] for h in holes], *[h[1] for h in holes]})
        zs = sorted({0, 0.6, FH, top, *[h[2] for h in holes], *[h[3] for h in holes]})
        for i in range(len(xs_) - 1):
            for j in range(len(zs) - 1):
                a, c = (xs_[i] + xs_[i + 1]) / 2, (zs[j] + zs[j + 1]) / 2
                if any(h[0] < a < h[1] and h[2] < c < h[3] for h in holes):
                    continue
                q4 = [
                    (xs_[i], zs[j]),
                    (xs_[i + 1], zs[j]),
                    (xs_[i + 1], zs[j + 1]),
                    (xs_[i], zs[j + 1]),
                ]
                b.raw(
                    [P(*x) for x in q4],
                    [(0, 1, 2, 3)],
                    plinth if c < 0.6 else low if c < FH else wall,
                    [(x[0] + off, x[1]) for x in q4],
                )
        for h in holes:
            a, c, e, f = h[:4]
            o = -0.2
            for A_, B_ in (((a, e), (c, e)), ((c, e), (c, f)), ((c, f), (a, f)), ((a, f), (a, e))):
                b.raw([P(*A_), P(*A_, o), P(*B_, o), P(*B_)], [(0, 1, 2, 3)], fr if frame else wall)
            b.raw([P(a, e, o), P(c, e, o), P(c, f, o), P(a, f, o)], [(0, 1, 2, 3)], g)
            if r.random() < 0.55:
                k = r.uniform(0.15, 0.4) * (c - a)
                for s, t in ((a, a + k), (c - k, c)) if r.random() < 0.6 else ((a, a + k),):
                    q4 = [
                        P(s, e, o + 0.004),
                        P(t, e, o + 0.004),
                        P(t, f, o + 0.004),
                        P(s, f, o + 0.004),
                    ]
                    b.raw(q4, [(0, 1, 2, 3)], cur)
            bars = [(a, a + 0.07, e, f), (c - 0.07, c, e, f), (a, c, e, e + 0.07), (a, c, f - 0.07, f),
                    ((a + c) / 2 - 0.035, (a + c) / 2 + 0.035, e, f)]  # fmt: skip
            if f - e > 1.6 and e > FH:
                bars.append((a, c, f - 0.55, f - 0.49))
            for s, t, x, y in bars:
                q4 = [P(s, x, o + 0.03), P(t, x, o + 0.03), P(t, y, o + 0.03), P(s, y, o + 0.03)]
                b.raw(q4, [(0, 1, 2, 3)], fr)
            if e > 0.5:
                slab(a - 0.08, c + 0.08, e - 0.07, e, -0.05, 0.1, stone)
            if frame and e > FH:  # a frame of stone around the window
                for s, t, x, y in ((a - 0.14, a, e, f + 0.16), (c, c + 0.14, e, f + 0.16),
                                   (a - 0.14, c + 0.14, f, f + 0.16)):  # fmt: skip
                    slab(s, t, x, y, 0, 0.04, stone)
        return P, slab

    hs, shops = [], []
    door = int(r.integers(n))
    up, down = (0.85, 2.65) if tall else (1.05, 2.5)
    half = 0.56 if tall else 0.64
    for k in range(n):
        m = step * (k + 0.5)
        for f in range(floors):
            if f == 0 and k == door:
                hs.append((m - 0.6, m + 0.6, 0.12, 2.5))
                continue
            if f == 0 and shop:
                hs.append((m - step * 0.43, m + step * 0.43, 0.5, 2.6))
                shops.append(m)
                continue
            hs.append((m - half, m + half, f * FH + up, f * FH + down))
    P, slab = front((-w / 2, 0, 0), (w / 2, 0, 0), hs, H, seed * 3.0, tall)
    slab(0, w, FH - 0.02, FH + 0.14, 0, 0.09, stone)  # above the ground floor
    slab(0, w, H - 0.34, H - 0.02, 0, 0.16, stone if tall else fr)  # below the roof
    for s in (0.12, w - 0.12):
        b.tube(P(s, 0.1, 0.09), P(s, H, 0.09), 0.05, M["gray"], 8)
    if shop:  # a sign, and above some windows an awning
        sign_ = mat(f"shop{seed % 6}", [(0.03, 0.09, 0.06), (0.25, 0.02, 0.025), (0.02, 0.05, 0.13),
                    (0.32, 0.29, 0.22), (0.03, 0.03, 0.035), (0.3, 0.14, 0.02)][seed % 6], 0.45)  # fmt: skip
        lo, hi = min(shops) - step * 0.43, max(shops) + step * 0.43
        slab(lo, hi, 2.68, 3.1, 0, 0.12, sign_)
        x = lo + 0.5
        while x < lo + min(3.2, hi - lo - 0.6):  # letters, too far away to read
            t = r.uniform(0.12, 0.26)
            slab(x, x + t, 2.8, 2.98 + 0.05 * r.random(), 0.12, 0.14, M["white"])
            x += t + 0.07
        if seed % 2:
            for m in shops:
                s, t = m - step * 0.45, m + step * 0.45
                q4 = [P(s, 2.72, 0.12), P(t, 2.72, 0.12), P(t, 2.25, 1.25), P(s, 2.25, 1.25)]
                b.raw(q4, [(0, 1, 2, 3), (3, 2, 1, 0)], sign_)
                b.raw([P(s, 2.25, 1.25), P(t, 2.25, 1.25), P(t, 2.08, 1.25), P(s, 2.08, 1.25)],
                      [(0, 1, 2, 3), (3, 2, 1, 0)], sign_)  # fmt: skip
    if balcony:
        for k in range(1 if n % 2 else 0, n, 2):
            m = step * (k + 0.5)
            for f in range(1, floors):
                z = f * FH + 0.02
                slab(m - 1.25, m + 1.25, z, z + 0.16, 0, 1.15, stone)
                for s, t, o0, o1 in ((m - 1.25, m + 1.25, 1.09, 1.13), (m - 1.25, m - 1.21, 0, 1.13),
                                     (m + 1.21, m + 1.25, 0, 1.13)):  # fmt: skip
                    slab(s, t, z + 1.02, z + 1.08, o0, o1, M["gray"])
                for s in np.arange(m - 1.2, m + 1.25, 0.16):
                    slab(s, s + 0.025, z + 0.16, z + 1.02, 1.1, 1.12, M["gray"])
    side = [
        (d * q - 0.5, d * q + 0.5, f * FH + 1.05, f * FH + 2.5)
        for q in (0.3, 0.7)
        for f in range(floors)
    ]
    front((w / 2, 0, 0), (w / 2, d, 0), side, H, 1)
    front((-w / 2, d, 0), (-w / 2, 0, 0), side, H, 2)
    back = [h for h in hs if h[2] > FH]
    front((w / 2, d, 0), (-w / 2, d, 0), back, H, 4)
    e = 0.45
    hr = d * 0.36
    b.raw(
        [
            (-w / 2 - 0.1, -e, H - 0.02),
            (w / 2 + 0.1, -e, H - 0.02),
            (w / 2 + 0.1, d / 2, H + hr),
            (-w / 2 - 0.1, d / 2, H + hr),
            (w / 2 + 0.1, d + e, H - 0.02),
            (-w / 2 - 0.1, d + e, H - 0.02),
        ],
        [(0, 1, 2, 3), (3, 2, 4, 5)],
        roof,
    )
    b.raw([(-w / 2, -e, H - 0.03), (-w / 2, 0, H - 0.03), (w / 2, 0, H - 0.03), (w / 2, -e, H - 0.03)],
          [(0, 1, 2, 3)], fr)  # fmt: skip
    for s in (-1, 1):
        b.raw([(s * w / 2, 0, H), (s * w / 2, d, H), (s * w / 2, d / 2, H + hr)],
              [(0, 1, 2)[::-s]], wall)  # fmt: skip
    b.tube((-w / 2, -e, H - 0.04), (w / 2, -e, H - 0.04), 0.075, M["gray"], 8)
    for k in range(n // 2):  # windows in the roof
        m = -w / 2 + step * (2 * k + 1)
        y0, z0 = d * 0.12, H + hr * 0.24
        b.box((m - 0.75, m + 0.75), (y0, y0 + 2.6), (z0 - 0.3, z0 + 1.45), wall)
        b.box((m - 0.9, m + 0.9), (y0 - 0.18, y0 + 2.8), (z0 + 1.45, z0 + 1.57), roof)
        b.raw([(m - 0.5, y0 - 0.01, z0 + 0.1), (m + 0.5, y0 - 0.01, z0 + 0.1),
               (m + 0.5, y0 - 0.01, z0 + 1.25), (m - 0.5, y0 - 0.01, z0 + 1.25)], [(0, 1, 2, 3)], g)  # fmt: skip
        b.box((m - 0.03, m + 0.03), (y0 - 0.03, y0), (z0 + 0.1, z0 + 1.25), fr)
    q = w * r.uniform(-0.3, 0.3)
    b.box((q, q + 0.7), (d * 0.55, d * 0.55 + 0.5), (H + hr * 0.5, H + hr + 0.9), wall)
    return b.done("house")


plaster = lambda k, t: tex(f"plaster{k}", "white_plaster_02", 2.6, tint=t, big=0.05, bump=0.4)
walls_ = [
    plaster(0, (1.25, 1.2, 1.08)),
    plaster(1, (1.22, 1.02, 0.72)),
    tex("brick", "red_brick", 2.4, tint=(1.15, 1.02, 0.98), big=0.06, bump=0.5),
    plaster(2, (1.05, 1.12, 1.16)),
    plaster(3, (1.2, 0.93, 0.8)),
    tex("brick2", "brick_wall_006", 2.4, tint=(1.15, 1.08, 1.0), big=0.06, bump=0.5),
    plaster(4, (0.98, 1.08, 0.88)),
]
ground = plaster(5, (0.82, 0.8, 0.77))
kinds_ = (
    # floors, width, wall, shop, tall windows, balconies
    [(4, 15, 0, 1, 1, 0), (4, 12, 2, 1, 1, 0), (5, 17, 1, 1, 0, 1), (4, 14, 4, 0, 1, 0),
     (3, 11, 3, 1, 0, 0), (5, 13, 5, 1, 1, 0), (4, 18, 6, 0, 0, 1), (4, 10, 0, 1, 1, 0),
     (3, 9, 1, 0, 1, 0)]
    if city
    else [(2, 11, 0, 0, 0, 0), (2, 13, 2, 0, 0, 0), (2, 10, 1, 0, 0, 0), (3, 14, 3, 0, 0, 1),
          (2, 12, 4, 0, 0, 0), (3, 12, 5, 0, 0, 1)]
)  # fmt: skip
HOUSES = [
    (w, house(f, w, 11, walls_[k], i, bool(s), ground if s else None, bool(t_), bool(bal)))
    for i, (f, w, k, s, t_, bal) in enumerate(kinds_)
]
put = {i: [] for i in range(len(HOUSES))}
front_ = 0.05 if city else 5.0  # a garden in front
there = []
closed = town_ways.buffer(-0.3 if city else 3.0)


def stands(x, y, h, w):
    """The ground of a house, or None when there is no place for it."""
    f = block(x, y, h, -w / 2 + 0.1, w / 2 - 0.1, 0.0, 10.9)
    if f.intersects(closed) or any(
        abs(f.centroid.x - o.centroid.x) + abs(f.centroid.y - o.centroid.y) < 45 and f.intersects(o)
        for o in there
    ):
        return None
    return f


def row(point, start, end):
    """Houses side by side. `point` says where a place beside the street is."""
    at, last = start, -1
    while at < end:
        order = [int(i) for i in rng.permutation(len(HOUSES)) if i != last]
        for i in order:
            w = HOUSES[i][0]
            x, y, h = point(at + w / 2)
            f = stands(x, y, h, w)
            if f is not None:
                there.append(f)
                put[i].append((x, y, h))
                last = i
                gap = (0 if rng.random() < 0.85 else 3.5) if city else rng.uniform(4, 11)
                at += w + gap
                break
        else:
            at += 1.0


for sg in (-1, 1):

    def beside_(u, sg=sg):
        x, y, h = place(u, inner - front_ if sg < 0 else outer + front_)
        return float(x), float(y), float(h) + (math.pi if sg < 0 else 0)

    row(beside_, a0 + 2, a1)
    for x0, y0, h0, a, b, w in parts:

        def across(u, sg=sg, x0=x0, y0=y0, h0=h0, w=w):
            o = sg * (w + 3.4 + front_)
            return (
                x0 + u * math.cos(h0) - o * math.sin(h0),
                y0 + u * math.sin(h0) + o * math.cos(h0),
                h0 + (math.pi if sg < 0 else 0),
            )

        row(across, a, b)
# behind them, more houses: a town does not end after one row
many, far_ = (900, 330) if city else (260, 260)
k = rng.integers(0, len(RX), many * 3)
X_, Y_ = RX[k] + rng.uniform(-far_, far_, len(k)), RY[k] + rng.uniform(-far_, far_, len(k))
ok = far(X_, Y_) > (30 if city else 45)
spots = np.empty((0, 2))
for x, y in zip(X_[ok], Y_[ok]):
    if len(spots) and np.hypot(*(spots - (x, y)).T).min() < (17 if city else 26):
        continue
    i = int(rng.integers(len(HOUSES)))
    h = float(np.interp(on_road(x, y)[0], way, turn)) + math.pi / 2 * int(rng.integers(4))
    f = stands(x, y, h, HOUSES[i][0])
    if f is not None and not f.buffer(4).intersects(town_ways):
        spots = np.vstack([spots, (x, y)])
        there.append(f)
        put[i].append((x, y, h))
        if len(spots) > many:
            break
print("houses", sum(map(len, put.values())), flush=True)
for i, (w, o) in enumerate(HOUSES):
    if put[i]:
        P = np.array(put[i])
        scatter(f"houses{i}", o, np.column_stack([P[:, :2], 0 * P[:, 0]]), P[:, 2], np.ones(len(P)))

# --- trees
from linden import linden

twigs = models("island_tree_01", ["island_tree_01_leaves_c_LOD1", "island_tree_01_leaves_b_LOD1"])
for o in twigs:
    for m in o.data.materials:
        m.use_transparent_shadow = False
bark = mat("bark", (0.13, 0.11, 0.09), 0.95)
LINDEN = [
    linden(
        [o.data for o in twigs],
        bark,
        k,
        high=8.2 - 0.5 * k,
        wide=2.3 - 0.15 * k,
        size=4.0,
        count=420,
    )  # fmt: skip
    for k in range(3)
]
P = [[], [], []]
for k, th in enumerate(trees):
    x, y = float(th["x"][0]), float(th["y"][0])
    P[k % 3].append((x, y, 0.1, rng.uniform(0, 6.28), rng.uniform(0.82, 1.08)))
    b = Build()
    b.box((-0.72, 0.72), (-0.72, 0.72), (0.0, 0.125), SOIL)
    for s in (-1, 1):
        b.box((-0.8, 0.8), (s * 0.76 - 0.04, s * 0.76 + 0.04), (0.0, 0.15), G["kerb"])
        b.box((s * 0.76 - 0.04, s * 0.76 + 0.04), (-0.8, 0.8), (0.0, 0.15), G["kerb"])
    o = b.done("pit", True)
    o.matrix_world = Matrix.Translation((x, y, 0)) @ Matrix.Rotation(th["h"][0], 4, "Z")
# in the gardens and behind the houses
blocked = STRtree(there)
n_ = 700
k = rng.integers(0, len(RX), n_)
X_, Y_ = RX[k] + rng.uniform(-170, 170, n_), RY[k] + rng.uniform(-170, 170, n_)
for x, y in zip(X_, Y_):
    p = Point(x, y).buffer(2.6)
    if not len(blocked.query(p, predicate="intersects")) and not p.intersects(town_ways):
        P[int(rng.integers(3))].append((x, y, -0.05, rng.uniform(0, 6.28), rng.uniform(0.8, 1.5)))
for k in range(3):
    if P[k]:
        q = np.array(P[k])
        scatter(f"lindens{k}", LINDEN[k], q[:, :3], q[:, 3], q[:, 4])
if not city:  # hedges along the gardens
    HEDGE = tex("hedge", "leafy_grass", 0.9, tint=(0.3, 0.42, 0.2), big=0.3, bump=1.0)
    for e, sg in ((inner - 0.35, -1), (outer + 0.35, 1)):
        u = a0 + 3
        while u < a1 - 14:
            v = u + rng.uniform(7, 19)
            if rng.random() < 0.7:
                for a, b, c in cells(u, v, e - 0.3, e + 0.3, 1.0):
                    if c.intersects(town_ways) or (
                        W["place"] and W["place"][0] - 3 < a < W["place"][1] + 3 and sg > 0
                    ):
                        continue
                    q = list(c.exterior.coords)[:4]
                    z = 1.15
                    b_ = [(*p_, -0.05) for p_ in q] + [(*p_, z) for p_ in q]
                    mesh("hedge", b_, [(4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)],
                         [HEDGE], uv=[(p_[2] + p_[1], p_[0]) for p_ in b_])  # fmt: skip
            u = v + rng.uniform(1.5, 4)


# --- what stands on the pavement, exactly where the radar of the car sees it
def lamp_post():
    b = Build()
    m = mat("mast", (0.2, 0.21, 0.22), 0.45, 0.6)
    b.tube((0, 0, 0), (0, 0, 1.1), 0.085, m, 14)
    b.tube((0, 0, 1.1), (0, 0, 6.6), 0.062, m, 14, 0.042)
    b.tube((0, 0, 6.55), (0, 1.1, 6.85), 0.03, m, 10)
    b.box((-0.13, 0.13), (0.95, 1.65), (6.82, 6.92), m, 0.03)
    b.box((-0.1, 0.1), (1.05, 1.6), (6.805, 6.82), M["white"])
    return b.done("lamp_post").data


def bin_():
    b = Build()
    m = mat("bin", (0.05, 0.11, 0.07), 0.5)
    b.tube((0, 0, 0), (0, 0, 1.05), 0.03, M["steel"], 10)
    b.tube((0, 0.2, 0.42), (0, 0.2, 0.95), 0.17, m, 20, 0.2)
    b.tube((0, 0.2, 0.95), (0, 0.2, 1.02), 0.21, M["black"], 20, 0.12)
    return b.done("bin").data


def cable_box():
    b = Build()
    m = mat("cables", (0.36, 0.38, 0.36), 0.6)
    b.box((-0.46, 0.46), (-0.2, 0.2), (0.0, 0.1), M["gray"])
    b.box((-0.45, 0.45), (-0.19, 0.19), (0.1, 1.15), m, 0.015)
    b.box((-0.47, 0.47), (-0.215, 0.215), (1.13, 1.18), m, 0.01)
    b.box((-0.005, 0.005), (-0.197, 0.197), (0.14, 1.1), M["black"])
    return b.done("cables").data


STREET = {(0.2, 0.2): lamp_post, (0.2, 0.21): lamp_post, (0.5, 0.5): bin_, (0.92, 0.43): cable_box}
MADE = {}


def furniture(th):
    """A lamp, a bin or a box. A lamp looks to the road."""
    size = th["size"]
    if size not in MADE:
        MADE[size] = STREET[size]()
    x, y = float(th["x"][0]), float(th["y"][0])
    at, side = on_road(x, y)
    o = link(D.objects.new("furniture", MADE[size]))
    o.matrix_world = Matrix.Translation((x, y, 0.1)) @ Matrix.Rotation(
        float(np.interp(at, way, turn)) + (math.pi if side > 0 else 0), 4, "Z"
    )
