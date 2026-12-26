"""Other bodies from the same car: a hatchback, an estate car, and a taller one."""

import bpy, numpy as np


def get(me):
    v = np.empty(len(me.vertices) * 3, np.float32)
    me.vertices.foreach_get("co", v)
    return v.reshape(-1, 3)


def kinds(me, M):
    base = get(me)
    names = [m.name for m in me.materials]
    mi = np.empty(len(me.polygons), np.int32)
    me.polygons.foreach_get("material_index", mi)
    idx = np.empty(len(me.loops), np.int32)
    me.loops.foreach_get("vertex_index", idx)
    st = np.empty(len(me.polygons), np.int32)
    me.polygons.foreach_get("loop_start", st)
    first = idx[st]
    belt = 0.86
    X = np.linspace(-2.2, 2.2, 89)
    roof = np.array(
        [
            base[(np.abs(base[:, 0] - x) < 0.05) & (np.abs(base[:, 1]) < 0.5), 2].max(initial=0.7)
            for x in X
        ]
    )

    def make(n, target, lift=0.0, tail=None, plastic=False):
        v = base.copy()
        r = np.interp(v[:, 0], X, roof)
        t = np.interp(v[:, 0], *np.array(target).T)
        up = v[:, 2] > belt
        k = np.clip((t - belt) / np.maximum(r - belt, 0.06), 1, None)
        w = np.where(v[:, 0] < 0.1, 1, 0)
        k = 1 + (k - 1) * w
        v[up, 2] = belt + (v[up, 2] - belt) * k[up]
        v[up, 2] = np.minimum(v[up, 2], np.maximum(t[up], base[up, 2]))
        if lift:
            body = v[:, 2] > 0.34
            v[:, 2] = np.where(
                v[:, 2] > 0.7,
                v[:, 2] * (1 + lift * 0.35) + lift * 0.12,
                v[:, 2] * (1 + lift * 0.35 * np.clip((v[:, 2] - 0.3) / 0.4, 0, 1))
                + lift * 0.12 * np.clip((v[:, 2] - 0.3) / 0.4, 0, 1),
            )
        m = me.copy()
        m.name = n
        m.vertices.foreach_set("co", v.ravel())
        q = mi.copy()
        m.update()
        if tail:
            nr = np.empty(len(m.polygons) * 3, np.float32)
            m.polygons.foreach_get("normal", nr)
            nr = nr.reshape(-1, 3)
            c = np.empty(len(m.polygons) * 3, np.float32)
            m.polygons.foreach_get("center", c)
            c = c.reshape(-1, 3)
            s = 1 + lift * 0.35
            a, b, wd = tail
            g = (
                (c[:, 0] < -1.2)
                & (nr[:, 0] < -0.35)
                & (c[:, 2] > a * s)
                & (c[:, 2] < b * s)
                & (np.abs(c[:, 1]) < wd - (c[:, 2] - a) * 0.35)
            )
            q[g & (q == names.index(M["paint"].name))] = names.index(M["glass"].name)
            g = (
                (c[:, 0] < 0.1)
                & (nr[:, 2] > 0.75)
                & (c[:, 2] > 1.28 * s)
                & (q == names.index(M["glass"].name))
            )
            q[g] = names.index(M["paint"].name)
        m.polygons.foreach_set("material_index", q)
        return m

    return [
        me,
        make(
            "hatch",
            [
                (-2.2, 0.86),
                (-2.05, 1.0),
                (-1.8, 1.12),
                (-1.45, 1.33),
                (-1.0, 1.42),
                (0, 1.44),
                (2.2, 1.44),
            ],
            tail=(1.02, 1.3, 0.66),
        ),
        make(
            "suv",
            [
                (-2.2, 0.86),
                (-2.07, 1.0),
                (-1.85, 1.14),
                (-1.52, 1.35),
                (-1.05, 1.43),
                (0, 1.44),
                (2.2, 1.44),
            ],
            lift=0.4,
            tail=(1.02, 1.31, 0.67),
        ),
        make(
            "estate",
            [
                (-2.2, 0.9),
                (-2.1, 1.06),
                (-1.95, 1.24),
                (-1.72, 1.4),
                (-1.2, 1.44),
                (0, 1.45),
                (2.2, 1.45),
            ],
            tail=(1.02, 1.32, 0.67),
        ),
    ]
