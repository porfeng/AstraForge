# SPDX-License-Identifier: GPL-3.0-or-later
"""A synthetic five-bay fan test fixture for projection, seam and surface checks.

Every radial rib has a defined ridge. Adjacent panels share the same analytic
border curve. By default they retain separate UV samples on either side.
"""

import math
import numpy as np
from .mesh import Mesh


def make_sail(rows=42, cols=28, bays=5, weld=False):
    if (
        any(type(i) is not int or not 2 <= i <= 256 for i in (rows, cols, bays))
        or (rows + 1) * (cols + 1) * bays > 2_000_000
    ):
        raise ValueError("Use 2–256 divisions and fewer than two million samples")
    u = np.linspace(0.025, 1, rows + 1)[:, None, None]
    v = (0.5 - 0.5 * np.cos(np.linspace(0, np.pi, cols + 1)))[None, :, None]

    def rib(i):
        angle = np.deg2rad(16 + 140 * i / bays)
        length = 0.88 + 0.12 * np.sin(math.pi * i / bays)
        return np.concatenate(
            [
                length * u * np.cos(angle) + 0.09 * u**2,
                -0.15 * np.sin(u * 2.7) * np.sin(angle) + u * u * 0.05 * np.cos(angle),
                length * u * np.sin(angle),
            ],
            axis=2,
        )

    patches = []
    for i in range(bays):
        a, b = rib(i), rib(i + 1)
        chord = np.linalg.norm(b[-1, 0] - a[-1, 0])
        rim = (a[-1, 0] + b[-1, 0]) / 2
        inward = -rim / np.linalg.norm(rim)
        arc = (1 - v) * a + v * b
        # Equal endpoints, cubic scallop at the free edge, smooth radial falloff.
        arc += u**2.35 * 3 * v * (1 - v) * chord * 0.23 * inward
        arc += (
            np.sin(np.pi * v)
            * np.sin(2.6 * u)
            * chord
            * 0.095
            * np.array([0.0, -1.0, 0.14])
        )
        arc[:, 0] = a[:, 0]
        arc[:, -1] = b[:, 0]
        patches.append(arc)

    def indices(n, m):
        ids = np.arange(n * m).reshape(n, m)
        a = ids[:-1, :-1].reshape(-1)
        return np.stack([a, a + m, a + m + 1, a, a + m + 1, a + 1], axis=1).reshape(
            -1, 3
        )

    if weld:
        data = np.concatenate([patches[0]] + [p[:, 1:] for p in patches[1:]], axis=1)
        return Mesh(data.reshape(-1, 3), indices(*data.shape[:2]))
    t = indices(rows + 1, cols + 1)
    return Mesh(
        np.concatenate(patches).reshape(-1, 3),
        np.concatenate([t + i * (rows + 1) * (cols + 1) for i in range(bays)]),
    )


def recipe(mesh, views, size):
    from .projection import project

    # Target a border on purpose. Both UV islands must follow this pin.
    target = np.array([0.22, -0.09, 0.54])
    i = int(np.argmin(np.linalg.norm(mesh.v - target, axis=1)))
    shift = np.array([0.032, -0.046, 0.043])
    j = int(
        np.argmin(
            np.linalg.norm(mesh.v - (mesh.v[i] + np.array([0.015, 0, -0.15])), axis=1)
        )
    )
    marks = []
    for k, delta in [(i, shift), (j, np.zeros(3))]:
        for name in ("front", "quarter"):
            marks.append(
                dict(i=k, cam=name, uv=project(views[name], mesh.v[k] + delta).tolist())
            )
    return dict(
        version=1,
        mesh_sha256=mesh.digest,
        resolution=[size, size],
        views={name: p.tolist() for name, p in views.items()},
        marks=marks,
        radius=0.28,
        limit=0.09,
        gain=1.0,
        mode="RBF",
        share_coincident=True,
        steps=5,
        guide=0.24,
    )
