# SPDX-License-Identifier: GPL-3.0-or-later
"""TouchLab component fields, first hits and noncoplanar surface cuts.

Run under Blender. Distances to open targets are unsigned. In overlapping
closed components the most negative signed distance is a per-part estimate.
Self-intersecting or badly conditioned geometry can mislead parity tests.
"""
from collections import defaultdict
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from mathutils.geometry import intersect_ray_tri


def unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-25)


def dot(a, b):
    return np.sum(a * b, axis=-1)


def tree(t):
    return BVHTree.FromPolygons(
        t.reshape(-1, 3).tolist(),
        np.arange(t.shape[0] * 3).reshape(-1, 3).tolist(),
        all_triangles=True,
    )


def refine(t, point):
    """Use double precision for the foot on each BVH-selected triangle.

    Float32 nearest points can tilt tangent estimates at small clearances.
    Test the plane projection, then clamp to all three finite edges outside.
    The BVH itself still chooses the triangle in single precision.
    """
    a, b, c = t.transpose(1, 0, 2)
    axis = unit(np.cross(b - a, c - a))
    foot = point - dot(point - a, axis)[:, None] * axis
    inside = np.ones(len(t), bool)
    best = np.full(len(t), np.inf)
    nearest = np.empty_like(point)
    for x, y in ((a, b), (b, c), (c, a)):
        edge = y - x
        inside &= dot(np.cross(edge, foot - x), axis) >= 0
        fraction = np.clip(
            dot(point - x, edge) / np.maximum(1e-30, dot(edge, edge)), 0.0, 1.0
        )
        q = x + fraction[:, None] * edge
        length = dot(point - q, point - q)
        take = length < best
        nearest[take] = q[take]
        best[take] = length[take]
    return np.where(inside[:, None], foot, nearest)


def groups(f):
    parent = {int(i): int(i) for i in np.unique(f)}

    def root(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for a, b, c in f.tolist():
        x = root(a)
        parent[root(b)] = x
        parent[root(c)] = x
    g = defaultdict(list)
    for i, x in enumerate(f[:, 0].tolist()):
        g[root(x)].append(i)
    return [np.array(k) for k in sorted(g.values(), key=len, reverse=True)]


DIRS = [
    Vector(v).normalized()
    for v in [(1, 0.437, 0.281), (-0.374, 1, 0.533), (0.273, -0.614, 1)]
]


class Part:
    def __init__(self, xyz, f, ids, obj, number):
        self.t = xyz[f].astype(float)
        self.ids = ids
        self.obj = int(obj)
        self.number = number
        self.lo = self.t.min((0, 1))
        self.hi = self.t.max((0, 1))
        self.size = float(np.linalg.norm(self.hi - self.lo))
        self.eps = max(2e-7 * self.size, 2e-7 * float(np.max(abs(self.t))), 1e-9)
        self.bvh = tree(self.t)
        edges = np.concatenate([f[:, [i, (i + 1) % 3]] for i in range(3)])
        _, counts = np.unique(np.sort(edges, axis=1), axis=0, return_counts=True)
        self.boundary = int(np.sum(counts == 1))
        self.bad = int(np.sum(counts > 2))
        a, b, c = (self.t - self.lo).transpose(1, 0, 2)
        volume = float(dot(a, np.cross(b, c)).sum() / 6)
        self.flip = 1 if volume >= 0 else -1
        self.closed = bool(
            not self.bad
            and not self.boundary
            and len(np.unique(edges, axis=0)) == len(edges)
            and abs(volume) > 1e-15 * self.size**3
        )

    def info(self):
        return dict(
            object=self.obj,
            part=self.number,
            faces=len(self.t),
            closed=self.closed,
            boundary_edges=self.boundary,
            nonmanifold_edges=self.bad,
        )

    def parity(self, pt):
        yes = 0
        for d in DIRS:
            pos = Vector(pt)
            count = 0
            for _ in range(128):
                hit, _, _, _ = self.bvh.ray_cast(pos, d, self.size * 2)
                if hit is None:
                    break
                pos = hit + d * (self.eps * 4)
                count += 1
            else:
                return None
            yes += count % 2
        if yes in (0, 3):
            return yes == 3
        # Retry ambiguous grazing rays with the closed surface's solid angle sum.
        a, b, c = (self.t - pt).transpose(1, 0, 2)
        la, lb, lc = [np.linalg.norm(x, axis=1) for x in (a, b, c)]
        denom = la * lb * lc + dot(a, b) * lc + dot(b, c) * la + dot(c, a) * lb
        winding = abs(np.arctan2(dot(a, np.cross(b, c)), denom).sum() / (2 * np.pi))
        return bool(winding > 0.5) if abs(winding - round(winding)) < 1e-4 else None

    def sample(self, p, cap):
        n = len(p)
        d = np.full(n, np.inf)
        q = np.full((n, 3), np.nan)
        normal = np.zeros((n, 3))
        tri = np.full(n, -1, int)
        known = np.zeros(n, bool)
        low = np.maximum(self.lo - p, p - self.hi)
        use = np.flatnonzero(
            np.all(low <= np.maximum(cap, 0)[:, None] + self.eps, axis=1)
        )
        local = np.full(n, -1, int)
        for i in use:
            hit, no, j, dist = self.bvh.find_nearest(p[i])
            if hit is None:
                continue
            local[i] = j
            normal[i] = np.array(no) * self.flip
            tri[i] = self.ids[j]
        hits = np.flatnonzero(local >= 0)
        if len(hits):
            q[hits] = refine(self.t[local[hits]], p[hits])
            d[hits] = np.linalg.norm(p[hits] - q[hits], axis=1)
        for i in hits:
            dist = d[i]
            sign = 1
            ok = self.closed
            if dist <= self.eps:
                dist = 0.0
            elif self.closed and low[i].max() <= 0:
                inside = self.parity(p[i])
                ok = inside is not None
                if inside:
                    sign = -1
            d[i] = sign * dist
            known[i] = ok
        nz = (d != 0) & np.isfinite(d)
        normal[nz] = unit(p[nz] - q[nz]) * np.sign(d[nz, None])
        return d, q, normal, tri, known

    def thickness(self, ids):
        # Inward chord from the triangle centroid, measured against this connected shell only.
        result = np.full(len(ids), np.nan)
        if not self.closed:
            return result
        t = self.t[ids]
        inward = -self.flip * unit(np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]))
        eps = 4 * self.eps
        for j, (pos, d) in enumerate(zip(t.mean(1), inward)):
            if dot(d, d) < 0.99:
                continue
            hit, n, k, dist = self.bvh.ray_cast(pos + d * eps, d, self.size * 1.1)
            if (
                hit is not None
                and k != ids[j]
                and dot(np.array(n) * self.flip, d) > 1e-4
            ):
                result[j] = dist + eps
        return result

    def sweep(self, p, move, current):
        length = np.linalg.norm(move)
        if length <= self.eps:
            return
        d = move / length
        mask = np.all(
            (np.minimum(p, p + move) <= self.hi + self.eps)
            & (np.maximum(p, p + move) >= self.lo - self.eps),
            axis=1,
        )
        for i in np.flatnonzero(mask):
            hit, _, _, dist = self.bvh.ray_cast(p[i], d, length)
            if hit is not None:
                current[i] = min(current[i], dist / length)


def field(parts, p):
    # min of component fields yields the union sign. In overlap zones magnitude is a per-part estimate.
    p = np.asarray(p, dtype=float)
    d = np.full(len(p), np.inf)
    answer = dict(
        distance=d,
        closest=np.zeros_like(p),
        normal=np.zeros_like(p),
        target_triangle=np.full(len(p), -1, int),
        signed=np.zeros(len(p), bool),
        target_id=np.full(len(p), -1, int),
        part=np.full(len(p), -1, int),
    )
    for s in parts:
        values = s.sample(p, d)
        take = values[0] < d
        for key, val in zip(
            ["distance", "closest", "normal", "target_triangle", "signed"], values
        ):
            answer[key][take] = val[take]
        answer["target_id"][take] = s.obj
        answer["part"][take] = s.number
    if not np.isfinite(d).all():
        raise ValueError("Unresolved distance on target")
    return answer


def cuts(a, b):
    # Non-coplanar surface intersection segments, independent of probe density.
    if np.any(a.hi < b.lo) or np.any(a.lo > b.hi):
        return []
    result = []
    eps = max(a.eps, b.eps) * 2
    for i, j in a.bvh.overlap(b.bvh):
        x, y = [Vector(v) for v in a.t[i]], [Vector(v) for v in b.t[j]]
        # A coincident patch has no unique intersection segment.
        if (x[1] - x[0]).cross(x[2] - x[0]).normalized().cross(
            (y[1] - y[0]).cross(y[2] - y[0]).normalized()
        ).length < 1e-7:
            continue
        pts = []
        for f, g in [(x, y), (y, x)]:
            for k in range(3):
                edge = f[k - 1] - f[k]
                if edge.length <= eps:
                    continue
                hit = intersect_ray_tri(*g, edge, f[k], True)
                if (
                    hit is not None
                    and (hit - f[k]).dot(edge) >= -eps * edge.length
                    and (hit - f[k]).length <= edge.length + eps
                ):
                    pts.append(hit)
        if len(pts) >= 2:
            u, v = max(
                ((u, v) for u in pts for v in pts),
                key=lambda pair: (pair[0] - pair[1]).length,
            )
            if (u - v).length > eps:
                result.append((list(u), list(v), a.ids[i], b.ids[j]))
    return result


def plan(f, move, clearance):
    n = f["normal"]
    move = np.broadcast_to(move, n.shape)
    along = dot(move, n)[:, None]
    tangent = move - along * n
    push = np.maximum(0, clearance - f["distance"])[:, None] * n
    return tangent, push
