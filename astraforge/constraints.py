# SPDX-License-Identifier: GPL-3.0-or-later
"""SculptLab. Compact Wendland RBF and constrained local/global ARAP. NumPy only."""

import numpy as np


def kernel(a, b, r):
    d = (a[:, None, :] - b[None, :, :]) / r
    t = np.sqrt(np.einsum("ijk,ijk->ij", d, d))
    return np.maximum(0.0, 1.0 - t) ** 4 * (4 * t + 1)


class Warp:
    def __init__(self, points, offsets, radius):
        self.p = np.array(points, float, copy=True)
        self.r = float(radius)
        d = np.asarray(offsets, float)
        if (
            self.p.ndim != 2
            or self.p.shape[1] != 3
            or d.shape != self.p.shape
            or not 0 < len(d) <= 256
        ):
            raise ValueError("需要 1 到 256 个三维控制点")
        if (
            not np.isfinite(self.p).all()
            or not np.isfinite(d).all()
            or not np.isfinite(self.r)
            or self.r <= 0
        ):
            raise ValueError("坐标或半径无效")
        A = kernel(self.p, self.p, self.r)
        if np.linalg.cond(A) > 1e10:
            raise ValueError("控制点重合或过近，请合并控制点")
        self.w = np.linalg.solve(A, d)

    def __call__(self, v):
        v = np.asarray(v, float)
        if v.ndim != 2 or v.shape[1] != 3 or not np.isfinite(v).all():
            raise ValueError("Expected finite (n, 3) points")
        result = np.empty_like(v)
        for i in range(0, len(v), 2048):
            result[i : i + 2048] = kernel(v[i : i + 2048], self.p, self.r) @ self.w
        return result


def scatter(i, values, n):
    return np.stack([np.bincount(i, weights=c, minlength=n) for c in values.T], axis=1)


def pcg(op, b, x, diag):
    r = b - op(x)
    z = r / diag[:, None]
    p = z.copy()
    s = (r * z).sum()
    threshold = max(1e-26, 1.0e-16 * (b * b).sum())
    for k in range(240):
        if (r * r).sum() <= threshold:
            break
        a = op(p)
        denom = (p * a).sum()
        if denom <= 0:
            raise ValueError("求解器检测到奇异网格")
        alpha = s / denom
        x = x + p * alpha
        r = r - a * alpha
        z = r / diag[:, None]
        sn = (r * z).sum()
        p = z + p * (sn / s)
        s = sn
    return x, k + 1, float(np.linalg.norm(r) / max(np.linalg.norm(b), 1.0e-12))


def solve(v, e, ids, offsets, radius, mode="HYBRID", steps=5, guide=0.15):
    """World-space offsets. Zero offset pins are hard constraints; untouched islands are frozen."""
    v = np.asarray(v, float)
    e = np.asarray(e)
    if v.ndim != 2 or v.shape[1] != 3 or v.shape[0] == 0:
        raise ValueError("Invalid mesh points")
    if e.ndim != 2 or e.shape[1] != 2 or e.dtype.kind not in "iu":
        raise ValueError("Expected (m, 2) integer edges")
    if np.any(e[:, 0] == e[:, 1]):
        raise ValueError("Self edge")
    if np.asarray(ids).dtype.kind not in "iu" or type(steps) is not int:
        raise ValueError("Expected integer pin indices and steps")
    ids = np.asarray(ids, int)
    d = np.asarray(offsets, float)
    if (
        ids.ndim != 1
        or len(np.unique(ids)) != len(ids)
        or np.any(ids < 0)
        or np.any(ids >= len(v))
    ):
        raise ValueError("控制点编号重复或失效")
    if (
        mode not in ("RBF", "ARAP", "HYBRID")
        or not 1 <= steps <= 50
        or not 0 <= guide <= 10
    ):
        raise ValueError("无效求解参数")
    if not np.isfinite(v).all() or np.any(e < 0) or np.any(e >= len(v)):
        raise ValueError("网格数据异常")
    warp = Warp(v[ids], d, radius)
    dv = warp(v)
    active = np.zeros(len(v), bool)
    for center, change in zip(v[ids], d):
        if np.any(change):
            delta = v - center
            active |= np.einsum("ij,ij->i", delta, delta) < radius**2
    # Each moving pin floods only its reachable part of the support.
    graph = {}
    for a, b in e[active[e].all(1)].tolist():
        graph.setdefault(a, []).append(b)
        graph.setdefault(b, []).append(a)
    stack = ids[np.any(d != 0, axis=1)].tolist()
    active[:] = False
    while stack:
        i = stack.pop()
        if not active[i]:
            active[i] = True
            stack.extend(graph.get(i, ()))
    dv[~active] = 0
    dv[ids] = d
    free = active.copy()
    free[ids] = False
    stats = dict(mode=mode, pins=len(ids), free=int(free.sum()), iterations=0)
    if mode == "RBF" or not free.any():
        return dv, stats
    # Uniform positive edge weights. Include the fixed ring in the local rotation solve.
    pairs = e[free[e].any(1)]
    nodes, ii = np.unique(pairs.ravel(), return_inverse=True)
    a, b = ii.reshape(-1, 2).T
    i, j = np.r_[a, b], np.r_[b, a]
    n = len(nodes)
    f = free[nodes]
    count = np.bincount(i, minlength=n).astype(float)
    vec = v[nodes[i]] - v[nodes[j]]
    prior = dv[nodes].copy()
    u = prior.copy()
    lam = guide if mode == "HYBRID" else 0.0
    diag = count[f] + lam
    index = f.cumsum() - 1
    keep = f[i] & f[j]
    left, right = index[i[keep]], index[j[keep]]
    boundary = f[i] & ~f[j]
    bias = scatter(index[i[boundary]], u[j[boundary]], len(diag)) + lam * prior[f]

    def op(x):
        return diag[:, None] * x - scatter(left, x[right], len(diag))

    for k in range(steps):
        deformed = vec + u[i] - u[j]
        cov = scatter(
            i, (deformed[:, :, None] * vec[:, None, :]).reshape(-1, 9), n
        ).reshape(-1, 3, 3)
        U, _, Vh = np.linalg.svd(cov)
        U[np.linalg.det(U @ Vh) < 0, :, 2] *= -1
        rot = U @ Vh
        goal = np.einsum("ijk,ik->ij", 0.5 * (rot[i] + rot[j]), vec) - vec
        rhs = scatter(i, goal, n)[f] + bias
        u[f], iters, res = pcg(op, rhs, u[f], diag)
        stats.update(iterations=k + 1, pcg_steps=iters, relative_residual=res)
    if not np.isfinite(u).all():
        raise ValueError("形变数值异常")
    if res > 1e-4:
        raise ValueError("求解未收敛，请减小半径或使用混合模式")
    dv[nodes] = u
    return dv, stats
