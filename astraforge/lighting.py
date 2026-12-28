# SPDX-License-Identifier: GPL-3.0-or-later
"""Geometry-only light sweep using LightLab's local contrast diagnostics."""
import numpy as np
from scipy.ndimage import binary_erosion, gaussian_filter
from PIL import Image
from .inspect import cameras, check_camera, raster
from .cloud import metrics
from .mesh import prepare, save_json
from importlib.resources import files
import json


def region(mask, ids, normal, depth, width):
    # Adjacent face-normal turn, ignoring changes in object ID or large depth steps.
    turn = np.zeros_like(depth)
    good = mask.copy()
    for axis in [0, 1]:
        for step in [-1, 1]:

            def shift(v):
                return np.roll(v, step, axis)

            same = (shift(ids) == ids) & (np.abs(depth - shift(depth)) < width * 0.018)
            angle = np.arccos(np.clip(abs((normal * shift(normal)).sum(2)), 0, 1))
            turn = np.maximum(turn, np.where(same, angle, 0))
            good &= same
    inside = binary_erosion(mask, iterations=2) & good
    if inside.sum() < 40:
        raise ValueError(
            "Fewer than 40 usable pixels. Enlarge the box or increase image size."
        )
    weight = 1 + np.clip(gaussian_filter(turn, 1.1) * 3, 0, 1.2)
    region = weight[inside]

    return inside, region


def strength(vals, grad, region):
    spread = np.percentile(vals, 92) - np.percentile(vals, 8)
    clip = np.mean((vals < 0.11) | (vals > 0.96))
    lit = np.mean(vals > 0.38)
    score = (
        (0.65 * spread + 4.5 * np.average(np.minimum(grad, 0.18), weights=region))
        * (1 - clip)
        * (0.6 + 0.4 * min(1, lit / 0.24))
    )
    return float(score), float(spread), float(clip), float(lit)


def choose(values):
    selected = []

    def direction(row):
        a, b = np.deg2rad([row["azimuth"], row["elevation"]])
        return np.array([np.sin(a) * np.cos(b), -np.cos(a) * np.cos(b), np.sin(b)])

    for row in values:
        if all(
            np.dot(direction(row), direction(prev)) < np.cos(np.deg2rad(48))
            for prev in selected
        ):
            selected.append(row)
        if len(selected) == 3:
            break

    return selected


def _unit(v):
    return v / np.maximum(1e-15, np.linalg.norm(v, axis=-1, keepdims=True))


def sweep(mesh, out, size=420, view="quarter", flat=False, box=None):
    """Rotate only the light. No materials, tone mapping or cast shadows."""
    if type(size) is not int or not 64 <= size <= 2048:
        raise ValueError("Size must be 64–2048")
    p = cameras(mesh)[view]
    if box is not None:
        x, y, w, h = box
        if not (
            0 <= x < 1 and 0 <= y < 1 and w > 0 and h > 0 and x + w <= 1 and y + h <= 1
        ):
            raise ValueError("Expected normalized x y width height inside the image")
    maps = raster(mesh, p, size)
    hit = maps["face"]
    mask = hit >= 0
    ids = np.where(mask, 0, -1)
    area, n = metrics(mesh.v[mesh.t])
    normal = np.zeros((*hit.shape, 3))
    if flat:
        normal[mask] = n[hit[mask]]
    else:
        nv = np.zeros_like(mesh.v)
        for j in range(3):
            np.add.at(nv, mesh.t[:, j], area[:, None] * n)
        normal[mask] = _unit(
            np.einsum("ni,nij->nj", maps["weights"][mask], _unit(nv)[mesh.t[hit[mask]]])
        )
    right = _unit(p[0, :3])
    up = -_unit(p[1, :3])
    front = check_camera(p)
    # Both sides of a thin open sheet can be inspected.
    nv = normal[mask]
    nv[(nv @ front) < 0] *= -1
    width = 1 / float(np.linalg.norm(p[0, :3]))
    focus = mask.copy()
    if box is not None:
        focus[:] = False
        focus[
            int(y * size) : int((y + h) * size), int(x * size) : int((x + w) * size)
        ] = True
        focus &= mask
    inside, weights = region(focus, ids, normal, maps["depth"], width)
    target = prepare(out)
    rows = []
    image = np.zeros((*hit.shape, 4), np.uint8)
    image[mask, 3] = 255
    lum = np.zeros(hit.shape)
    for elevation in (-25, 15, 55):
        for azimuth in range(-180, 180, 30):
            a, b = np.deg2rad([azimuth, elevation])
            direction = (
                np.cos(b) * (np.sin(a) * right + np.cos(a) * front) + np.sin(b) * up
            )
            value = 0.1 + 0.88 * np.clip(nv @ direction, 0, 1)
            image[mask, :3] = np.rint(255 * value[:, None]).astype(np.uint8)
            lum[mask] = image[mask, 0] / 255
            grad = np.hypot(*np.gradient(gaussian_filter(lum, 0.95)))
            score, spread, clip, lit = strength(lum[inside], grad[inside], weights)
            index = len(rows)
            name = f"light-{index:02}.png"
            with (target / name).open("xb") as f:
                Image.fromarray(image).save(f, format="PNG")
            rows.append(
                dict(
                    index=index,
                    file=name,
                    azimuth=azimuth,
                    elevation=elevation,
                    toward_light=direction.tolist(),
                    score=score,
                    spread=spread,
                    clipped=clip,
                    lit_fraction=lit,
                )
            )
    selected = choose(sorted(rows, key=lambda row: -row["score"]))
    summary = dict(
        schema=1,
        source_sha256=mesh.digest,
        view=view,
        projection=p.tolist(),
        size=size,
        flat=bool(flat),
        box=None if box is None else list(map(float, box)),
        pixels=int(inside.sum()),
        selected=[r["index"] for r in selected],
        lights=rows,
    )
    save_json(target / "lights.json", summary)
    template = (
        files("astraforge")
        .joinpath("templates")
        .joinpath("light.html")
        .read_text(encoding="utf8")
    )
    with (target / "index.html").open("x", encoding="utf8", newline="\n") as f:
        f.write(
            template.replace(
                "__AF_LIGHT__",
                json.dumps(summary, allow_nan=False).replace("<", r"\u003c"),
            )
        )
    return dict(
        selected=summary["selected"],
        pixels=summary["pixels"],
        lights=len(rows),
        flat=bool(flat),
        view=view,
        next_step="index.html",
    )
