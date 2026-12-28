# SPDX-License-Identifier: GPL-3.0-or-later
"""Orthographic geometry proof, with the same pixel and vertex convention as fitting.

Use the first-hit map for debugging and choosing pins. It uses pixel centers,
no subpixel coverage, flat triangle IDs, and a smooth point-normal preview.
"""

import numpy as np
from .projection import project
from .cloud import metrics


def cameras(mesh, other=None):
    positions = mesh.v if other is None else np.vstack((mesh.v, other.v))
    center = (positions.max(0) + positions.min(0)) * 0.5
    radius = np.linalg.norm(positions - center, axis=1).max()
    if radius <= 1.0e-10:
        raise ValueError("Insufficient extent")
    out = {}
    for name, angle in (
        ("front", 0),
        ("quarter", 50),
        ("side", 90),
        ("back", 180),
        ("reverse", -50),
    ):
        a = np.deg2rad(angle)
        axes = np.array([[np.cos(a), np.sin(a), 0], [0, 0, -1.0]]) / (2.24 * radius)
        out[name] = np.vstack((np.c_[axes, 0.5 - axes @ center], [0, 0, 0, 1.0]))
    return out


def check_camera(p):
    p = np.asarray(p, float)
    if (
        p.shape != (3, 4)
        or not np.isfinite(p).all()
        or not np.allclose(p[2], [0.0, 0.0, 0.0, 1.0], rtol=0, atol=1e-12)
    ):
        raise ValueError("Inspection requires a normalized 3 × 4 orthographic camera")
    front = np.cross(p[1, :3], p[0, :3])
    d = np.linalg.norm(front)
    if d < 1.0e-24:
        raise ValueError("Degenerate projection")
    return front / d


def raster(mesh, p, size):
    if type(size) is not int or not 64 <= size <= 2048:
        raise ValueError("Size must be 64–2048")
    front = check_camera(p)
    xy = project(np.asarray(p), mesh.v) * size - 0.5
    z = mesh.v @ front
    best = np.full((size, size), -np.inf)
    hit = np.full(best.shape, -1, np.int32)
    nearest = hit.copy()
    weights = np.zeros((*hit.shape, 3), np.float32)
    # Binning by triangle bounding boxes keeps memory bounded for long narrow faces.
    for index, face in enumerate(mesh.t):
        a, b, c = xy[face]
        x0 = max(0, int(np.ceil(min(a[0], b[0], c[0]))))
        x1 = min(size, int(np.floor(max(a[0], b[0], c[0]))) + 1)
        y0 = max(0, int(np.ceil(min(a[1], b[1], c[1]))))
        y1 = min(size, int(np.floor(max(a[1], b[1], c[1]))) + 1)
        if x0 >= x1 or y0 >= y1:
            continue
        ax, ay = b - a
        bx, by = c - a
        det = ax * by - ay * bx
        if abs(det) < 1.0e-10:
            continue
        x = np.arange(x0, x1)[None, :] - a[0]
        y = np.arange(y0, y1)[:, None] - a[1]
        u = (x * by - y * bx) / det
        v = (y * ax - x * ay) / det
        w = 1.0 - u - v
        inside = (w >= -1.0e-8) & (u >= -1.0e-8) & (v >= -1.0e-8)
        if not inside.any():
            continue
        za, zb, zc = z[face]
        nd = w * za + u * zb + v * zc
        loc = np.s_[y0:y1, x0:x1]
        mask = inside & (nd > best[loc])
        if not mask.any():
            continue
        hit[loc][mask] = index
        best[loc][mask] = nd[mask]
        weights[loc][mask] = np.column_stack([w[mask], u[mask], v[mask]])
    keep = hit >= 0
    best[~keep] = 0.0
    if not keep.any():
        raise ValueError("View has no pixel coverage. Change angle or scale.")
    faces = mesh.t[hit[keep]]
    yy, xx = np.nonzero(keep)
    pixel = np.stack((xx, yy), axis=1)[:, None, :]
    closest = np.argmin(np.sum((xy[faces] - pixel) ** 2, axis=2), axis=1)
    nearest[keep] = faces[np.arange(len(faces)), closest]
    return {"face": hit, "vertex": nearest, "depth": best, "weights": weights}


def render(mesh, p, size, out, prefix, *, depth_range=None, displacement=None):
    from PIL import Image

    maps = raster(mesh, p, size)
    hit = maps["face"]
    mask = hit >= 0
    with (out / (prefix + ".npz")).open("xb") as f:
        np.savez_compressed(f, **maps)
    face = mesh.t[hit[mask]]
    bary = maps["weights"][mask]
    area, n = metrics(mesh.v[mesh.t])
    nv = np.zeros_like(mesh.v)
    for i in range(3):
        np.add.at(nv, mesh.t[:, i], area[:, None] * n)

    def unit(x):
        return x / np.maximum(1.0e-16, np.linalg.norm(x, axis=-1, keepdims=True))

    normals = unit(np.einsum("ni,nij->nj", bary, unit(nv)[face]))
    z = maps["depth"][mask]
    near, far = (z.min(), z.max()) if depth_range is None else depth_range
    dep = np.clip((z - near) / max(far - near, 1.0e-14), 0, 1)
    f = np.clip(unit(normals) @ unit(np.array([-0.52, -0.66, 0.54])), 0, 1)
    facing = np.abs(normals @ check_camera(p))
    ramp = np.array([[80, 72, 105], [156, 150, 181], [210, 205, 219], [251, 244, 224]])
    val = np.clip(f * 0.6 + facing * 0.27 + dep * 0.13, 0, 1)
    light = ramp[np.digitize(val, [0.22, 0.47, 0.73])].astype(float)
    ink = np.clip(1 - 15 * bary.min(axis=1), 0, 1)[:, None]

    def save(suffix, rgb):
        col = np.zeros((size, size, 4), np.uint8)
        col[mask, :3] = np.clip(rgb + 0.5, 0, 255).astype(np.uint8)
        col[mask, 3] = 255
        with (out / (prefix + "-" + suffix + ".png")).open("xb") as f:
            Image.fromarray(col).save(f, format="PNG")

    if displacement is not None:
        distance = np.asarray(displacement, float)
        if (
            distance.shape != (len(mesh.v),)
            or not np.isfinite(distance).all()
            or (distance < 0).any()
        ):
            raise ValueError("Expected a distance for each vertex")
        u = np.einsum("ni,ni->n", bary, distance[face]) / max(1.0e-15, distance.max())
        stops = np.array([0, 0.05, 0.3, 0.6, 1.0])
        colors = np.array(
            [
                [40, 52, 71],
                [39, 119, 149],
                [88, 232, 193],
                [255, 228, 142],
                [255, 79, 71],
            ]
        )
        save("motion", np.column_stack([np.interp(u, stops, c) for c in colors.T]))
    save("normal", (normals + 1) * 127.5)
    save("depth", np.repeat((25 + dep[:, None] * 230), 3, axis=1))
    save("clay", light * (0.96 + 0.04 * val[:, None]))
    save("wire", light * (1 - ink * 0.78) + ink * np.array([27, 17, 40]))
    return {"pixels": int(mask.sum()), "depth_range": [float(z.min()), float(z.max())]}


def pick(path, x, y):
    with np.load(path, allow_pickle=False) as a:
        v = a["vertex"]
        if not (0 <= x < v.shape[1] and 0 <= y < v.shape[0]):
            raise ValueError("Pixel outside render")
        if v[y, x] < 0:
            raise ValueError("Background pixel")
        return dict(
            x=x,
            y=y,
            i=int(v[y, x]),
            face=int(a["face"][y, x]),
            depth=float(a["depth"][y, x]),
            barycentric=a["weights"][y, x].tolist(),
        )
