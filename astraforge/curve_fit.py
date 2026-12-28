# SPDX-License-Identifier: GPL-3.0-or-later
"""Open curve fitting and shared object-space deformation, SculptLab."""

import numpy as np
from .projection import project, displacements
from .constraints import Warp


def ordered(edges):
    adj = {}
    for i, j in edges:
        if i == j:
            raise ValueError("不能使用零长度边")
        adj.setdefault(i, set()).add(j)
        adj.setdefault(j, set()).add(i)
    tips = sorted(k for k, v in adj.items() if len(v) == 1)
    if len(tips) != 2 or any(len(v) > 2 for v in adj.values()):
        raise ValueError("请选择一条连续开放边链，不能闭合或分叉")
    chain = [tips[0]]
    while True:
        opts = adj[chain[-1]].difference(chain[-2:-1])
        if not opts:
            break
        chain.append(next(iter(opts)))
    if len(chain) != len(adj):
        raise ValueError("选中了多段，请每次只选一条")
    return chain


def lengths(p):
    s = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
    if len(s) < 2 or s[-1] < 1.0e-10:
        raise ValueError("曲线投影过短")
    return s / s[-1]


def spline(points, n=16):
    p = np.asarray(points, float)
    if (
        type(n) is not int
        or n < 1
        or p.ndim != 2
        or len(p) < 2
        or p.shape[1] != 2
        or not np.isfinite(p).all()
    ):
        raise ValueError("无效曲线")
    p = p[np.r_[True, np.linalg.norm(np.diff(p, axis=0), axis=1) > 1.0e-7]]
    t = lengths(p)
    # Chord-length Hermite interpolation, then resample by the length of the smooth curve.
    tangent = np.gradient(p, t, axis=0)
    step = np.diff(t)[:, None, None]
    u = np.linspace(0, 1, n, endpoint=False)[None, :, None]
    smooth = (1 + 2 * u) * (1 - u) ** 2 * p[:-1, None] + u * u * (3 - 2 * u) * p[
        1:, None
    ]
    smooth += step * (
        u * (1 - u) ** 2 * tangent[:-1, None] - u * u * (1 - u) * tangent[1:, None]
    )
    return np.vstack((smooth.reshape(-1, 2), p[-1]))


def targets(source, drawn, size):
    scale = np.array(size, dtype=float)
    if scale.shape != (2,) or not np.isfinite(scale).all() or np.any(scale <= 0):
        raise ValueError("Invalid resolution")
    t = lengths(source * scale)
    q = spline(np.asarray(drawn) * scale)
    end = source[[0, -1]] * scale
    if np.linalg.norm(q[[0, -1]] - end) > np.linalg.norm(q[[-1, 0]] - end):
        q = q[::-1]
    s = lengths(q)
    return np.clip(np.column_stack([np.interp(t, s, col) for col in q.T]) / scale, 0, 1)


def plan(vertices, curves, views, size, samples):
    result = []
    if type(samples) is not int or samples < 2:
        raise ValueError("Need two or more curve samples")
    if not curves:
        raise ValueError("没有可用曲线")
    for path in curves:
        name, cam = path["mesh"], path["cam"]
        ids = np.asarray(path["ids"])
        if ids.ndim != 1 or ids.dtype.kind not in "iu":
            raise ValueError("Invalid path indices")
        if name not in vertices or cam not in views:
            raise ValueError("网格或相机已失效")
        if (
            len(ids) < 2
            or min(ids) < 0
            or max(ids) >= len(vertices[name])
            or len(set(ids)) != len(ids)
        ):
            raise ValueError("边链索引已失效")
        uv = project(views[cam], vertices[name][ids])
        goal = targets(uv, path["target"], size)
        t = lengths(uv * np.array(size))
        samples_at = np.unique(
            [
                int(np.argmin(abs(t - f)))
                for f in np.linspace(0, 1, min(len(ids), samples))
            ]
        )
        result.append(dict(mesh=name, cam=cam, ids=ids, goal=goal, selected=samples_at))
    return result


def evaluate(vertices, paths, views, size):
    dense = []
    held = []
    for p in paths:
        uv = project(views[p["cam"]], vertices[p["mesh"]][p["ids"]])
        err = np.linalg.norm((uv - p["goal"]) * size, axis=1)
        dense.extend(err)
        held.extend(np.delete(err, p["selected"]))
    return dict(
        points=len(dense),
        mean_px=float(np.mean(dense)),
        max_px=float(max(dense)),
        between_count=len(held),
        between_mean_px=float(np.mean(held)) if held else None,
    )


def deform(vertices, paths, views, radius, limit, gain):
    mapping = {}
    landmarks = []
    points = []
    for path in paths:
        for j in path["selected"]:
            key = path["mesh"], int(path["ids"][j])
            if key not in mapping:
                mapping[key] = len(points)
                points.append(vertices[key[0]][key[1]])
            landmarks.append(dict(i=mapping[key], cam=path["cam"], uv=path["goal"][j]))
    points = np.asarray(points)
    ids, d = displacements(points, landmarks, views, limit, gain)
    # Merge coincident samples shared by separate meshes. Average their requests.
    pts = []
    ds = []
    counts = []
    for x, u in zip(points[ids], d):
        dist = np.linalg.norm(np.asarray(pts) - x, axis=1) if pts else None
        if dist is not None and min(dist) < radius * 0.012:
            i = int(dist.argmin())
            ds[i] = (ds[i] * counts[i] + u) / (counts[i] + 1)
            counts[i] += 1
        else:
            pts.append(x)
            ds.append(u.copy())
            counts.append(1)
    if len(pts) > 256:
        raise ValueError("控制点超过 256，请降低每条曲线的采样数")
    warp = Warp(pts, ds, radius)
    result = {}
    for name, v in vertices.items():
        dv = warp(v)
        # Bound all affected points, including between controls.
        dv *= np.minimum(
            1.0, limit / np.maximum(np.linalg.norm(dv, axis=1, keepdims=True), 1e-14)
        )
        result[name] = dv
    return result, len(pts), warp
