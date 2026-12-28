# SPDX-License-Identifier: GPL-3.0-or-later
"""CloudLab sampling, correspondence and mesh health."""

import numpy as np
from .cloud import metrics, sample, section


def summary(a):
    v = np.asarray(a, dtype=float)
    if v.size == 0 or not np.isfinite(v).all():
        raise ValueError("Expected finite measurements")
    return {
        "n": int(v.size),
        "mean": float(v.mean()),
        "p95": float(np.percentile(v, 95)),
        "max": float(v.max()),
        "rms": float(np.sqrt(np.mean(v * v))),
    }


def health(mesh):
    area, _ = metrics(mesh.v[mesh.t])
    e = np.sort(mesh.t[:, [[0, 1], [1, 2], [2, 0]]].reshape(-1, 2), axis=1)
    _, inc = np.unique(e, axis=0, return_counts=True)
    return dict(
        vertices=len(mesh.v),
        triangles=len(mesh.t),
        surface_area=float(area.sum()),
        bounds=[mesh.v.min(0).tolist(), mesh.v.max(0).tolist()],
        sha256=mesh.digest,
        zero_area=int((area == 0).sum()),
        boundary_edges=int((inc == 1).sum()),
        nonmanifold_edges=int((inc > 2).sum()),
        unused_vertices=int(len(mesh.v) - len(np.unique(mesh.t))),
    )


def compare(before, after, count=12000, seed=77):
    """Approximate two-sided distances. Never register or rescale a user's data silently."""
    from scipy.spatial import cKDTree

    if not isinstance(count, int) or not 100 <= count <= 1_000_000:
        raise ValueError("Use 100–1,000,000 samples")
    a = before.v[before.t]
    b = after.v[after.t]
    aa, an = metrics(a)
    ba, bn = metrics(b)
    out = dict(before=health(before), after=health(after), seed=seed)
    for name, ta, area_a, tb, area_b in [
        ("forward", a, aa, b, ba),
        ("reverse", b, ba, a, aa),
    ]:
        source, _ = sample(ta, area_a, count, seed)
        dest, _ = sample(tb, area_b, count, seed + 1)
        d = cKDTree(dest).query(source)[0]
        out[name] = summary(d)
    out["mean_two_way"] = (out["forward"]["mean"] + out["reverse"]["mean"]) / 2
    if before.v.shape == after.v.shape and np.array_equal(before.t, after.t):
        valid = (aa > 0) & (ba > 0)
        flips = (np.einsum("ij,ij->i", an, bn) < 0) & valid
        _, first, rev = np.unique(
            before.v, axis=0, return_index=True, return_inverse=True
        )
        delta = after.v - before.v
        split = np.linalg.norm(delta - delta[first][rev.reshape(-1)], axis=1)
        out["by_index"] = dict(
            coincident_copies=len(before.v) - len(first),
            split_copies=int((split > 1e-9).sum()),
            max_split=float(split.max()),
            displacement=summary(np.linalg.norm(after.v - before.v, axis=1)),
            flipped_candidates=int(flips.sum()),
            lost_faces=int(((aa > 0) & (ba == 0)).sum()),
            first_flipped_indices=np.flatnonzero(flips)[:30].tolist(),
        )
    return out


def cut(mesh, center, normal):
    result = section(mesh.v[mesh.t], center, normal)
    return {k: v.tolist() for k, v in result.items()}


def zone_check(before, after, ids, expected):
    delta = after.v - before.v
    return dict(
        control_residual=summary(np.linalg.norm(delta[ids] - expected, axis=1)),
        changed_vertices=int(np.sum(np.linalg.norm(delta, axis=1) > 1.0e-9)),
    )
