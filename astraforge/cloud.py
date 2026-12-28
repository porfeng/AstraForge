# SPDX-License-Identifier: GPL-3.0-or-later
"""Surface sampling and exact triangle sections in mesh units."""

import numpy as np


def metrics(t):
    vec = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    mag = np.linalg.norm(vec, axis=1)
    return 0.5 * mag, vec / np.maximum(1e-30, mag[:, None])


def sample(t, areas, count, seed):
    areas = np.asarray(areas, float)
    if (
        not isinstance(count, int)
        or count < 0
        or not len(areas)
        or areas.shape != (len(t),)
        or np.any(areas < 0)
        or not np.isfinite(areas).all()
        or not areas.sum() > 0
    ):
        raise ValueError("Bad sample request")
    if not count:
        return np.empty((0, 3), "f"), np.empty(0, "i")
    rng = np.random.default_rng(seed)
    cum = np.cumsum(areas, dtype=float)
    # Stratified by cumulative triangle area. Uniform barycentric sampling in each triangle.
    ids = np.searchsorted(
        cum, (np.arange(count) + rng.random(count)) * cum[-1] / count, side="right"
    )
    u, v = rng.random((2, count))
    s = np.sqrt(u)
    w = np.column_stack([1 - s, s * (1 - v), s * v])
    return np.einsum("ij,ijk->ik", w, t[ids]).astype("f"), ids


def section(t, center, normal):
    """Triangle/plane segments. A vertex on the plane belongs to its negative side."""
    normal = np.asarray(normal, float)
    center = np.asarray(center, float)
    if (
        normal.shape != (3,)
        or center.shape != (3,)
        or not np.isfinite([normal, center]).all()
        or np.linalg.norm(normal) < 1e-12
    ):
        raise ValueError("Invalid plane")
    normal = normal / np.linalg.norm(normal)
    idx = np.arange(len(t))
    d = np.einsum("ijk,k->ij", t - np.asarray(center), normal)
    hit = (d.min(1) <= 0) & (d.max(1) > 0)
    t, d, idx = t[hit], d[hit], idx[hit]
    rows, cols = np.where((d > 0) != np.roll(d > 0, -1, axis=1))
    b = (cols + 1) % 3
    alpha = d[rows, cols] / (d[rows, cols] - d[rows, b])
    segments = (t[rows, cols] + alpha[:, None] * (t[rows, b] - t[rows, cols])).reshape(
        -1, 2, 3
    )
    good = np.linalg.norm(segments[:, 1] - segments[:, 0], axis=1) > 0
    return dict(
        segments=segments[good],
        triangle_id=idx[good],
        center=np.array(center),
        normal=normal,
    )
