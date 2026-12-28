# SPDX-License-Identifier: GPL-3.0-or-later
"""Read-only geometry comparison with temporary controller overrides. No scene handlers."""

import json
import math
from pathlib import Path

import bpy
import numpy as np
from mathutils.bvhtree import BVHTree

from . import core, fields, rig


def _triangles(m):
    m.calc_loop_triangles()
    t = np.empty((len(m.loop_triangles), 3), np.int32)
    m.loop_triangles.foreach_get("vertices", t.ravel())
    return t


def _mesh(o):
    e = o.evaluated_get(bpy.context.evaluated_depsgraph_get())
    if e.type != "MESH" or not len(e.data.polygons):
        raise ValueError("Select a mesh with faces")
    m = e.data
    v = fields.coordinates(m.vertices)
    loops = np.empty(len(m.loops), np.int32)
    starts = np.empty(len(m.polygons), np.int32)
    m.loops.foreach_get("vertex_index", loops)
    m.polygons.foreach_get("loop_start", starts)
    if not np.isfinite(v).all():
        raise ValueError("Non-finite geometry")
    return v, _triangles(m), (len(v), loops.tobytes(), starts.tobytes())


def crossings(points, triangles):
    """Pairs of disjoint-index triangles intersecting within a single mesh."""
    if not len(triangles):
        return set()
    tree = BVHTree.FromPolygons(
        points.tolist(), triangles.tolist(), all_triangles=True, epsilon=0.0
    )
    h = np.array([(i, j) for i, j in tree.overlap(tree) if i < j], np.int32).reshape(-1, 2)
    adj = (triangles[h[:, 0], :, None] == triangles[h[:, 1], None, :]).any(axis=(1, 2))
    return set(map(tuple, h[~adj].tolist()))


def _normals(v, t):
    a, b, c = v[t].transpose(1, 0, 2)
    return np.cross(b - a, c - a)


def compare(base, after, triangles, old=None):
    if base.shape != after.shape or not np.isfinite(after).all():
        raise ValueError("Geometry changed topology or contains non-finite values")
    if old is None:
        old = crossings(base, triangles)
    new = crossings(after, triangles)
    n0, n1 = _normals(base, triangles), _normals(after, triangles)
    a = np.linalg.norm(n0, axis=1)
    b = np.linalg.norm(n1, axis=1)
    live = a > max(float(a.max(initial=0.0)) * 1.0e-12, 1.0e-30)
    ratio = b[live] / a[live]
    flipped = np.flatnonzero(live & ((n0 * n1).sum(1) <= 0))
    return dict(
        vertices=len(base),
        triangles=len(triangles),
        delta_local_max=float(np.linalg.norm(after - base, axis=1).max(initial=0.0)),
        intersections_before=len(old),
        intersections_after=len(new),
        added_pairs=len(new - old),
        added_examples=sorted(new - old)[:12],
        flip_candidates=len(flipped),
        flip_examples=flipped[:12].tolist(),
        base_degenerate=int((~live).sum()),
        smallest_area_ratio=float(ratio.min()) if len(ratio) else None,
        largest_area_ratio=float(ratio.max()) if len(ratio) else None,
    )


def directions(p):
    return [
        (0.0, 0.0),
        (p.quarter, 0.0),
        (-p.quarter, 0.0),
        (p.side, 0.0),
        (-p.side, 0.0),
        (0.0, p.up),
        (0.0, -p.down),
    ] + [(a, b) for a in (-p.quarter, p.quarter) for b in (p.up, -p.down)]


def sweep(r, object_, angles=None):
    """Check an evaluated mesh at the current expression. Use a skin-only mesh where possible."""
    if not rig.is_rig(r) or not object_ or object_.type != "MESH" or object_.mode != "OBJECT":
        raise ValueError("Select the controller and one mesh in Object Mode")
    if not r.is_editable or r.library:
        raise ValueError("Controller must be editable")
    if bpy.context.view_layer.objects.get(object_.name) != object_:
        raise ValueError("Mesh is not in this view layer")
    keys = object_.data.shape_keys
    if not keys or not any(k == keys for k, fc in rig.bound(r)):
        raise ValueError("Choose a mesh with corrective keys bound to this controller")
    controls = ("Strength", "Manual", "Set Yaw", "Set Pitch")
    rig.guard_idle(r, controls)
    saved = {name: float(r[name]) for name in controls}
    samples = (
        list(angles)
        if angles is not None
        else directions(core.Profile(**json.loads(r[rig.PROFILE])))
    )
    if not samples:
        raise ValueError("No angles to test")
    if not all(math.isfinite(x) and math.isfinite(y) and abs(y) <= 90.0 for x, y in samples):
        raise ValueError("Invalid angle")
    try:
        r["Strength"] = 0.0
        rig.manual(r, 0, 0)
        before, t, sig = _mesh(object_)
        old = crossings(before, t)
        rows = []
        r["Strength"] = 1.0
        for x, y in samples:
            rig.manual(r, x, y)
            v, _, s = _mesh(object_)
            if s != sig:
                raise ValueError("Mesh topology changed during evaluation")
            row = compare(before, v, t, old)
            rows.append(dict(yaw=x, pitch=y, **row))
        return dict(
            schema=1,
            mesh=object_.name,
            frame=bpy.context.scene.frame_current,
            tested_strength=1.0,
            axis_and_region_scales={k: float(r[k]) for k in rig.PARAMS if k != "Strength"},
            space="evaluated mesh local, fixed baseline triangulation",
            samples=rows,
        )
    finally:
        for k, v in saved.items():
            r[k] = v
        r.update_tag()
        bpy.context.view_layer.update()


def write(r, object_, filename):
    p = Path(filename)
    if p.exists():
        raise FileExistsError(str(p))
    result = sweep(r, object_)
    text = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False)
    with p.open("x", encoding="utf8") as f:
        f.write(text)
    return result
