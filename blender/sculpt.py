# SPDX-License-Identifier: GPL-3.0-or-later
"""SculptLab 0.8.2. Fields are evaluated in one caller-defined, metric frame."""

import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

BRUSHES = ("GRAB", "PUSH", "PULL", "INFLATE", "DEFLATE", "SMOOTH")
PREFIX = "SL · "


def co(data):
    a = np.empty(3 * len(data), np.float32)
    data.foreach_get("co", a)
    return a.reshape(-1, 3).astype(float)


def coords(o, skip=None):
    # Evaluated shape-key mix up to the pre-modifier mesh.
    v = co(o.data.vertices)
    keys = o.data.shape_keys
    if keys:
        if not keys.use_relative:
            raise ValueError("需要相对形态键")
        v = co(keys.reference_key.data)
        for k in list(keys.key_blocks)[1:]:
            if k == skip or k.mute or k.value == 0:
                continue
            delta = co(k.data) - co(k.relative_key.data)
            if k.vertex_group and k.vertex_group in o.vertex_groups:
                idx = o.vertex_groups[k.vertex_group].index
                weights = np.array(
                    [
                        next((g.weight for g in vert.groups if g.group == idx), 0.0)
                        for vert in o.data.vertices
                    ]
                )
                delta *= weights[:, None]
            v += k.value * delta
    return v


def transform(m, v):
    a = np.asarray(m, dtype=float)
    return v @ a[:3, :3].T + a[:3, 3]


def unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1.0e-15)


def triangles(o):
    t = np.empty(len(o.data.loop_triangles) * 3, np.int32)
    o.data.loop_triangles.foreach_get("vertices", t)
    return t.reshape(-1, 3)


def edges(o):
    e = np.empty(len(o.data.edges) * 2, np.int32)
    o.data.edges.foreach_get("vertices", e)
    return e.reshape(-1, 2)


def normals(v, t):
    a, b, c = v[t].transpose(1, 0, 2)
    face = np.cross(b - a, c - a)
    n = np.zeros_like(v)
    for indices in t.T:
        np.add.at(n, indices, face)
    return unit(n)


def neighbors(v, e):
    dst = np.r_[e[:, 0], e[:, 1]]
    src = np.r_[e[:, 1], e[:, 0]]
    counts = np.bincount(dst, minlength=len(v))
    sums = np.column_stack(
        [np.bincount(dst, weights=x[src], minlength=len(v)) for x in v.T]
    )
    return np.where(counts[:, None] > 0, sums / np.maximum(1, counts[:, None]), v)


def component(e, seed, active):
    graph = {}
    valid = e[active[e].all(1)]
    for x, y in valid.tolist():
        graph.setdefault(x, []).append(y)
        graph.setdefault(y, []).append(x)
    stack = [int(seed)]
    seen = np.zeros(len(active), bool)
    while stack:
        u = stack.pop()
        if not seen[u]:
            seen[u] = True
            stack.extend(graph.get(u, ()))
    return seen


def field(
    v,
    kind,
    center,
    radius,
    *,
    delta=None,
    amount=0.0,
    normal=None,
    t=None,
    e=None,
    mask=None,
    seed=None,
    passes=1,
):
    v = np.asarray(v, float)
    r = np.asarray(radius, dtype=float)
    if kind not in BRUSHES or not np.all(np.isfinite(r) & (r > 0)):
        raise ValueError("无效的笔刷或半径")
    d = np.linalg.norm((v - center) / r, axis=1)
    w = np.clip(1 - d, 0, 1)
    w = w * w * (3 - 2 * w)
    if mask is not None:
        w *= np.clip(mask, 0, 1)
    if seed is not None:
        w *= component(e, seed, w > 0)
    if kind == "GRAB":
        dv = np.asarray(delta, float)
    elif kind in ("PUSH", "PULL"):
        direction = np.array(normal, float)
        if np.linalg.norm(direction) < 1.0e-10:
            raise ValueError("法向量过短")
        dv = unit(direction) * amount * (1 if kind == "PULL" else -1)
    elif kind in ("INFLATE", "DEFLATE"):
        dv = normals(v, t) * amount * (1 if kind == "INFLATE" else -1)
    else:
        a = v.copy()
        for _ in range(passes):
            a += (neighbors(a, e) - a) * w[:, None] * np.clip(amount, 0, 1)
        return a - v
    out = w[:, None] * dv
    if not np.isfinite(out).all():
        raise ValueError("无效坐标")
    return out


def ray(v, t, origin, direction):
    bvh = BVHTree.FromPolygons(v.tolist(), t.tolist(), all_triangles=True)
    q, no, i, _ = bvh.ray_cast(Vector(origin), Vector(direction).normalized())
    if i is None:
        return None
    seed = t[i, np.argmin(np.linalg.norm(v[t[i]] - np.asarray(q), axis=1))]
    return np.array(q), np.array(no), int(seed)


def plane_drag(point, view_normal, origin, direction):
    n = unit(np.asarray(view_normal, float))
    d = np.asarray(direction, float)
    denom = n @ d
    if abs(denom) < 1e-9:
        raise ValueError("视线与拖动平面平行")
    v = np.asarray(point, float) - np.asarray(origin, float)
    return d * ((n @ v) / denom) - v


def camera_ray(cam, scene, pixel):
    # Top-left pixel coordinates, in the actual render resolution.
    r = scene.render
    w, h = np.array([r.resolution_x, r.resolution_y]) * r.resolution_percentage / 100
    x, y = pixel
    if not (0 <= x < w and 0 <= y < h) or cam.data.type not in {"PERSP", "ORTHO"}:
        raise ValueError("相机或像素坐标无效")
    corners = np.array(cam.data.view_frame(scene=scene))
    a, b = corners.min(0), corners.max(0)
    q = a + (b - a) * np.array([(x + 0.5) / w, 1 - (y + 0.5) / h, 0])
    mx = np.array(cam.matrix_world.normalized())
    if cam.data.type == "ORTHO":
        q[2] = 0
        return transform(mx, q), -mx[:3, 2]
    return mx[:3, 3], unit(mx[:3, :3] @ q)


def drag_pixels(o, scene, cam, start, end, radius, connected=True):
    v = transform(o.matrix_world, coords(o))
    t = triangles(o)
    hit = ray(v, t, *camera_ray(cam, scene, start))
    if hit is None:
        raise ValueError("起点没有命中指定网格")
    q, no, seed = hit
    delta = plane_drag(
        q, np.array(cam.matrix_world.col[2][:3]), *camera_ray(cam, scene, end)
    )
    dv = field(
        v, "GRAB", q, radius, delta=delta, e=edges(o), seed=seed if connected else None
    )
    return dv @ np.array(o.matrix_world.inverted().to_3x3()).T, q, delta


class Layer:
    def __init__(self, o, name="Brush"):
        if (
            o.type != "MESH"
            or o.mode != "OBJECT"
            or o.data.users > 1
            or not o.data.is_editable
        ):
            raise ValueError("需要物体模式下独立且可编辑的网格")
        keys = o.data.shape_keys
        if keys and not keys.use_relative:
            raise ValueError("仅支持相对形态键")
        self.o = o
        self.old_index = o.active_shape_key_index
        self.created = not keys
        if not keys:
            o.shape_key_add(name="Basis", from_mix=False)
        basis = o.data.shape_keys.reference_key
        self.base = co(basis.data)
        self.key = o.shape_key_add(name=PREFIX + name, from_mix=False)
        self.key.relative_key = basis
        self.key.value = 1.0

    def set(self, dv):
        if not np.isfinite(dv).all() or dv.shape != self.base.shape:
            raise ValueError("形变数据错误")
        self.key.data.foreach_set(
            "co", np.ascontiguousarray(self.base + dv, dtype=np.float32).ravel()
        )
        self.o.data.update()

    def cancel(self):
        self.o.shape_key_remove(self.key)
        if (
            self.created
            and self.o.data.shape_keys
            and len(self.o.data.shape_keys.key_blocks) == 1
        ):
            self.o.shape_key_clear()
        self.o.active_shape_key_index = self.old_index


def commit(o, dv, name):
    if not np.any(np.abs(dv) > 1.0e-9):
        return None
    layer = Layer(o, name)
    try:
        layer.set(dv)
    except Exception:
        layer.cancel()
        raise
    return layer


def stats(v, dv, t):
    def area(a):
        i, j, k = a[t].transpose(1, 0, 2)
        return np.cross(j - i, k - i)

    a, b = area(v), area(v + dv)
    valid = np.linalg.norm(a, axis=1) > 1e-11
    dist = np.linalg.norm(dv, axis=1)
    return dict(
        moved=int((dist > 1e-6).sum()),
        max_delta=float(dist.max()),
        flips=int(((a * b).sum(1)[valid] <= 0).sum()),
    )
