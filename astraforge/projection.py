# SPDX-License-Identifier: GPL-3.0-or-later
"""Pixel-edge coordinates, normalized to [0,1] within each actual camera frame."""

import numpy as np
from .constraints import solve


def camera_matrix(camera, scene):
    data = camera.data
    if data.type not in ("ORTHO", "PERSP"):
        raise ValueError("只支持正交或透视相机")
    corners = np.array(data.view_frame(scene=scene))
    left, bottom, depth = corners.min(0)
    right, top, _ = corners.max(0)
    if data.type == "ORTHO":
        w = np.array([0.0, 0.0, 0.0, 1.0])
    else:
        w = np.array([0.0, 0.0, 1.0 / depth, 0.0])
    x = (np.array([1.0, 0.0, 0.0, 0.0]) - left * w) / (right - left)
    y = (top * w - np.array([0.0, 1.0, 0.0, 0.0])) / (top - bottom)
    return np.vstack((x, y, w)) @ np.array(camera.matrix_world.normalized().inverted())


def project(P, v):
    P = np.asarray(P, float)
    v = np.asarray(v, float)
    if (
        P.shape != (3, 4)
        or not np.isfinite(P).all()
        or v.ndim < 1
        or v.shape[-1] != 3
        or not np.isfinite(v).all()
    ):
        raise ValueError("Invalid camera or point")
    a = v @ P[:, :3].T + P[:, 3]
    if (a[..., 2] < 1.0e-8).any():
        raise ValueError("控制点位于相机背后")
    return a[..., :2] / a[..., 2, None]


def displacements(points, marks, views, limit, gain=1.0, *, diagnostics=None):
    # Weighted ray equations, referred to the depth of the original point.
    # Use a small singular value cutoff to avoid extrapolation from near-parallel views.
    groups = {}
    if not np.isfinite(limit) or limit <= 0 or not 0 < gain <= 1:
        raise ValueError("无效位移限制")
    for m in marks:
        i = m["i"]
        if (
            isinstance(i, bool)
            or not isinstance(i, (int, np.integer))
            or i < 0
            or i >= len(points)
        ):
            raise ValueError("顶点编号失效")
        if m["cam"] not in views:
            raise ValueError("Unknown camera")
        P = np.asarray(views[m["cam"]], float)
        if (
            P.shape != (3, 4)
            or not np.isfinite(P).all()
            or not np.isfinite(points[i]).all()
        ):
            raise ValueError("Invalid projection")
        uv = np.asarray(m["uv"], float)
        if uv.shape != (2,) or not np.all((uv >= 0) & (uv <= 1)):
            raise ValueError("目标超出画框")
        x = points[i]
        h = P[:, :3] @ x + P[:, 3]
        if h[2] <= 1.0e-8:
            raise ValueError("顶点在相机后方")
        A = P[:2, :3] - uv[:, None] * P[2, :3]
        b = uv * h[2] - h[:2]
        axes = np.linalg.norm(A, axis=1)
        weights = np.broadcast_to(np.asarray(m.get("weight", 1.0), float), (2,))
        if (axes < 1e-12).any() or (weights < 0).any() or not np.any(weights > 0):
            raise ValueError("Unusable mark axes or weights")
        wt = np.sqrt(weights) / axes
        if not np.isfinite(wt).all():
            raise ValueError("目标权重无效")
        groups.setdefault(i, []).append((A * wt[:, None], b * wt))
    if not groups:
        raise ValueError("请先添加目标点")
    ids = []
    delta = []
    capped = 0
    for i, rows in groups.items():
        A, b = zip(*rows)
        u = np.linalg.lstsq(np.vstack(A), np.concatenate(b), rcond=0.025)[0]
        length = float(np.linalg.norm(u))
        if length > limit + 1e-10:
            capped += 1
        u *= min(1.0, limit / max(1.0e-14, length)) * gain
        ids.append(i)
        delta.append(u)
    if diagnostics is not None:
        diagnostics["capped_pins"] = capped
    return np.array(ids), np.array(delta)


def fit(
    points,
    edges,
    marks,
    views,
    radius,
    limit,
    gain=1.0,
    mode="HYBRID",
    steps=5,
    guide=0.24,
):
    diagnostics = {}
    ids, d = displacements(points, marks, views, limit, gain, diagnostics=diagnostics)
    dv, stats = solve(points, edges, ids, d, radius, mode, steps, guide)
    stats.update(diagnostics)
    lengths = np.linalg.norm(dv, axis=1, keepdims=True)
    stats["clipped"] = int((lengths > limit + 1e-10).sum())
    dv *= np.minimum(1.0, limit / np.maximum(lengths, 1e-14))
    return dv, stats, ids, d


def errors(v, marks, views, resolution):
    e = {}
    for m in marks:
        p = m["cam"]
        d = (project(views[p], v[m["i"]]) - m["uv"]) * np.array(resolution)
        wt = np.broadcast_to(m.get("weight", 1.0), (2,))
        e.setdefault(p, []).append(float(np.linalg.norm(d[wt > 0])))
    return {
        p: dict(count=len(a), mean_px=float(np.mean(a)), max_px=float(max(a)))
        for p, a in e.items()
    }
