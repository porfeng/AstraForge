# SPDX-License-Identifier: GPL-3.0-or-later
"""Continuous signed distances to 2D polylines. Values stored in a linear packed Blender data texture."""

import numpy as np
from .curve_fit import spline


def paths_sdf(x, y, polys, band=35.0):
    # Coordinates are in illustration units. Negative = inside; only clip far from edges.
    x, y = np.broadcast_arrays(np.asarray(x, float), np.asarray(y, float))
    if (
        not np.isfinite(band)
        or band <= 0
        or not np.isfinite(x).all()
        or not np.isfinite(y).all()
    ):
        raise ValueError("Invalid sampling grid or band")
    result = np.full(x.shape, band, dtype=np.float32)
    for poly in polys:
        p = np.asarray(poly, float)
        if p.ndim != 2 or p.shape[1] != 2 or len(p) < 3 or not np.isfinite(p).all():
            raise ValueError("Invalid polygon")
        inside = np.zeros_like(x, bool)
        square = np.full_like(result, band * band)
        for a, b in zip(p, np.roll(p, -1, axis=0)):
            dx, dy = b - a
            if abs(dy) > 1.0e-8:
                inside ^= ((a[1] > y) != (b[1] > y)) & (x < a[0] + (y - a[1]) * dx / dy)
            hh = dx * dx + dy * dy
            if hh < 1e-12:
                continue
            # Only distance evaluations near the segment require accuracy.
            mask = (
                (x >= min(a[0], b[0]) - band)
                & (x <= max(a[0], b[0]) + band)
                & (y >= min(a[1], b[1]) - band)
                & (y <= max(a[1], b[1]) + band)
            )
            if not mask.any():
                continue
            u = x[mask] - a[0]
            v = y[mask] - a[1]
            t = np.clip((u * dx + v * dy) / hh, 0.0, 1.0)
            square[mask] = np.minimum(
                square[mask], (u - t * dx) ** 2 + (v - t * dy) ** 2
            )
        d = np.sqrt(square)
        d[inside] *= -1
        np.minimum(result, d, out=result)
    return result


def texture(name, rgb):
    import bpy

    h, w = rgb.shape[:2]
    im = bpy.data.images.new(
        name, width=w, height=h, alpha=True, float_buffer=True, is_data=True
    )
    im.colorspace_settings.name = "Non-Color"
    a = np.ones((h, w, 4), np.float32)
    a[:, :, :3] = rgb[::-1]
    im.pixels.foreach_set(a.ravel())
    im.update()
    im.pack()
    return im


def plane(n):
    f = (np.arange(n, dtype=np.float32) + 0.5) / n
    return np.meshgrid(f, f)


def drawn(points, n=512):
    u, v = plane(n)
    q = np.asarray(points, float)
    if len(q) < 3:
        raise ValueError("至少标三个点")
    p = spline(np.vstack((q, q[0])), 4) if len(q) < 25 else q
    d = paths_sdf(u, v, [p], band=0.08)
    if d.min() >= 0:
        raise ValueError("阴影区没有面积，请重新绘制")
    return texture(
        "ShadeLab | Drawn SDF", np.repeat((0.5 + d / 0.16)[:, :, None], 3, axis=2)
    )
