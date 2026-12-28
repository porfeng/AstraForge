# SPDX-License-Identifier: GPL-3.0-or-later
"""A registered pair of proof renders. Input units and axes are preserved."""

from importlib.resources import files
import json
import numpy as np

from .checks import compare
from .inspect import cameras, check_camera, render
from .mesh import prepare, save_json


def review(before, after, dest, size=420, angles=("front", "quarter", "reverse")):
    views = cameras(before, after)
    if not angles or len(set(angles)) != len(angles) or not set(angles) <= set(views):
        raise ValueError("Specify distinct view names")
    if type(size) is not int or not 64 <= size <= 2048:
        raise ValueError("Choose a resolution between 64 and 2048")
    result = compare(before, after)
    # Only aligned identical vertex/triangle layouts permit index-based measurements.
    motion = None
    if "by_index" in result:
        motion = np.linalg.norm(after.v - before.v, axis=1)
    out = prepare(dest)
    result["resolution"] = [size, size]
    result["views"] = {}
    for k in angles:
        p = views[k]
        axis = check_camera(p)
        a, b = before.v @ axis, after.v @ axis
        depth = [float(min(a.min(), b.min())), float(max(a.max(), b.max()))]
        row = dict(projection=p.tolist(), shared_depth_range=depth)
        for key, mesh in (("a", before), ("b", after)):
            row[key] = render(
                mesh,
                p,
                size,
                out,
                key + "-" + k,
                depth_range=depth,
                displacement=motion,
            )
        result["views"][k] = row
    save_json(out / "comparison.json", result)
    doc = (
        files("astraforge")
        .joinpath("templates")
        .joinpath("review.html")
        .read_text(encoding="utf-8")
    )
    literal = json.dumps(result, allow_nan=False, separators=(",", ":")).replace(
        "<", "\\u003c"
    )
    with (out / "index.html").open("x", encoding="utf-8", newline="\n") as html:
        html.write(doc.replace("__STUDY__", literal))
    return dict(report="index.html", angles=angles, displacement=motion is not None)
