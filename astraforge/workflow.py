# SPDX-License-Identifier: GPL-3.0-or-later
"""An offline, auditable path from reviewed pins to an independent mesh candidate."""

import re
import numpy as np

from .mesh import Mesh, prepare, save_json
from .inspect import cameras, render
from .projection import fit, errors
from .checks import health, compare, zone_check, cut


def read_recipe(mesh, spec):
    if not isinstance(spec, dict):
        raise ValueError("Expected an object")
    required = {
        "version",
        "mesh_sha256",
        "views",
        "resolution",
        "marks",
        "radius",
        "limit",
    }
    allowed = required | {"gain", "mode", "steps", "guide", "share_coincident"}
    if type(spec.get("share_coincident", False)) is not bool:
        raise ValueError("Expected boolean share_coincident")
    if (
        set(spec) - allowed
        or required - set(spec)
        or type(spec["version"]) is not int
        or spec["version"] != 1
    ):
        raise ValueError("Missing, unknown or incompatible recipe fields")
    if spec["mesh_sha256"] != mesh.digest:
        raise ValueError("Recipe and input differ. Reinspect your geometry.")
    wh = spec["resolution"]
    if (
        not isinstance(wh, list)
        or len(wh) != 2
        or not all(type(k) is int and 1 <= k <= 16384 for k in wh)
    ):
        raise ValueError("Invalid resolution")
    if not isinstance(spec["views"], dict) or not 1 <= len(spec["views"]) <= 64:
        raise ValueError("Need 1–64 cameras")
    views = {}
    for name, data in spec["views"].items():
        if np.asarray(data).dtype.kind not in "fiu":
            raise ValueError("Expected numeric camera data")
        p = np.asarray(data, float)
        if (
            not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,39}", name)
            or p.shape != (3, 4)
            or not np.isfinite(p).all()
            or np.linalg.matrix_rank(p) < 3
        ):
            raise ValueError("Invalid camera name, shape or rank")
        views[name] = p
    marks = spec["marks"]
    if not isinstance(marks, list) or not 1 <= len(marks) <= 2048:
        raise ValueError("Need 1–2048 target projections")
    seen = set()
    for m in marks:
        if (
            not isinstance(m, dict)
            or not {"i", "cam", "uv"} <= m.keys()
            or m.keys() - {"i", "cam", "uv", "weight"}
        ):
            raise ValueError("A mark needs i, cam, uv and optionally weight")
        if (
            type(m["i"]) is not int
            or not 0 <= m["i"] < len(mesh.v)
            or not isinstance(m["cam"], str)
            or m["cam"] not in views
        ):
            raise ValueError("Invalid vertex or camera")
        uv = m["uv"]
        weight = m.get("weight", 1.0)
        if (
            not isinstance(uv, list)
            or len(uv) != 2
            or not all(type(x) in (int, float) and 0 <= x <= 1 for x in uv)
        ):
            raise ValueError("Expected two normalized numeric target coordinates")
        if isinstance(weight, list):
            if len(weight) != 2:
                raise ValueError("Use one weight or two axis weights")
        else:
            weight = [weight]
        if not all(
            type(w) in (int, float) and np.isfinite(w) and 0 <= w <= 1e12
            for w in weight
        ) or not any(weight):
            raise ValueError(
                "Use finite, non-negative weights with at least one active axis"
            )
        key = m["i"], m["cam"]
        if key in seen:
            raise ValueError("Repeated vertex in the same camera")
        seen.add(key)
    opts = {
        k: spec[k]
        for k in ["gain", "mode", "steps", "guide", "radius", "limit"]
        if k in spec
    }
    for k, v in opts.items():
        if k != "mode" and (type(v) not in (float, int) or not np.isfinite(v)):
            raise ValueError("Invalid solver number")
    return views, marks, wh, opts


def solve_recipe(mesh, spec):
    views, marks, wh, opts = read_recipe(mesh, spec)
    if spec.get("share_coincident", False):
        # Compact positions for the solve only. UV corners and original connectivity survive.
        verts, first, rev = np.unique(
            mesh.v, axis=0, return_index=True, return_inverse=True
        )
        rev = rev.reshape(-1)
        edges = np.sort(rev[mesh.edges], axis=1)
        edges = np.unique(edges[edges[:, 0] != edges[:, 1]], axis=0)
        grouped = [dict(m, i=int(rev[m["i"]])) for m in marks]
        if len({(m["i"], m["cam"]) for m in grouped}) != len(marks):
            raise ValueError("Use one target per coincident group and view")
        reduced, stats, ids, d = fit(verts, edges, grouped, views, **opts)
        dv = reduced[rev]
        ids = first[ids]
        stats["shared_copies"] = len(mesh.v) - len(verts)
    else:
        dv, stats, ids, d = fit(mesh.v, mesh.edges, marks, views, **opts)
    candidate = Mesh(mesh.v + dv, mesh.t)
    a = errors(mesh.v, marks, views, wh)
    b = errors(candidate.v, marks, views, wh)
    comp = compare(mesh, candidate)
    warnings = []
    if comp["by_index"]["split_copies"]:
        warnings.append(
            "Coincident positions separated. Inspect seams before accepting."
        )
    if comp["by_index"]["flipped_candidates"]:
        warnings.append("Normal reversal candidates")
    if comp["by_index"]["lost_faces"]:
        warnings.append("Faces lost area")
    if comp["after"]["zero_area"] or comp["after"]["nonmanifold_edges"]:
        warnings.append("Degenerate triangles or non-manifold edges")
    if stats.get("clipped") or stats.get("capped_pins"):
        warnings.append("Displacement ceiling reached")
    if any(b[k]["max_px"] > a[k]["max_px"] + 1e-5 for k in a):
        warnings.append("Worse maximum error in a measured view")
    report = dict(
        solver=stats,
        checks=zone_check(mesh, candidate, ids, d),
        surface=comp,
        before_px=a,
        after_px=b,
        warnings=warnings,
        decision="REVIEW",
    )
    return candidate, report


def inspect_mesh(mesh, dest, size=448, angles=("front", "quarter", "reverse")):
    if len(set(angles)) != len(angles) or not set(angles) <= set(cameras(mesh)):
        raise ValueError("Unknown or repeated inspection angle")
    out = prepare(dest)
    views = cameras(mesh)
    stats = health(mesh)
    renders = {}
    for k in angles:
        renders[k] = render(mesh, views[k], size, out, k)
    from .editor import marking_page

    template = dict(
        version=1,
        mesh_sha256=mesh.digest,
        resolution=[size, size],
        views={k: views[k].tolist() for k in angles},
        marks=[],
        radius=None,
        limit=None,
    )
    save_json(out / "recipe.json", template)
    has_editor = marking_page(out, mesh, template)
    next_step = (
        "index.html" if has_editor else "Large mesh. Use pick with the NPZ maps."
    )
    save_json(
        out / "inspect.json", dict(mesh=stats, renders=renders, next_step=next_step)
    )
    return dict(stats, next_step=next_step)


def apply(mesh, spec, dest):
    candidate, report = solve_recipe(mesh, spec)
    out = prepare(dest)
    candidate.write(out / "candidate.npz")
    candidate.write(out / "candidate.obj")
    save_json(out / "report.json", report)
    save_json(out / "recipe.json", spec)
    return report


def demo(dest, size=420):
    from .sail import make_sail, recipe
    from .shade_field import plane, paths_sdf
    from .curve_fit import plan, evaluate, deform
    from PIL import Image

    mesh = make_sail()
    views = cameras(mesh)
    spec = recipe(mesh, views, size)
    out = prepare(dest)
    mesh.write(out / "sail.npz")
    mesh.write(out / "sail.obj")
    trial, baseline = solve_recipe(
        mesh, dict(spec, share_coincident=False, mode="HYBRID")
    )
    save_json(out / "unshared.json", baseline)
    report = apply(mesh, spec, out / "fit")
    candidate = Mesh.read(out / "fit" / "candidate.npz")
    k = spec["marks"][0]["i"]
    p = mesh.v[k]
    for label, m in [("a", mesh), ("b", candidate)]:
        for cam in ("front", "quarter", "reverse"):
            render(m, views[cam], size, out, label + "-" + cam)
        save_json(out / (label + "-section.json"), cut(m, p, [0, 0, 1]))
    # Held-out shape check on an independent curve, not part of the pin fit.
    path = np.arange(42 * 29, 43 * 29)
    from .projection import project

    pts = project(views["front"], mesh.v[path])
    draw = pts.copy()
    draw[:, 1] += 0.014 * np.sin(np.linspace(0, np.pi, len(path)))
    verts = {"sample": mesh.v}
    wh = [size, size]
    chain = plan(
        verts, [dict(mesh="sample", cam="front", ids=path, target=draw)], views, wh, 6
    )
    deltas, n, _ = deform(verts, chain, views, 0.2, 0.05, 1.0)
    trial = Mesh(mesh.v + deltas["sample"], mesh.t)
    trial.write(out / "curve.npz")
    save_json(
        out / "curve.json",
        dict(
            pins=n,
            before=evaluate(verts, chain, views, wh),
            after=evaluate({"sample": trial.v}, chain, views, wh),
        ),
    )
    x, y = plane(size)
    sdf = paths_sdf(
        x,
        y,
        [
            np.array(
                [
                    [0.14, 0.54],
                    [0.38, 0.2],
                    [0.82, 0.45],
                    [0.92, 0.74],
                    [0.49, 0.62],
                    [0.33, 0.8],
                ]
            )
        ],
        0.1,
    )
    with (out / "shade.png").open("xb") as f:
        Image.fromarray(np.rint((0.5 + sdf / 0.2) * 255).astype("uint8")).save(
            f, format="PNG"
        )
    from .report import proof

    proof(out, report, k, views, mesh, candidate, baseline)
    return {
        "sample_vertices": len(mesh.v),
        "sample_faces": len(mesh.t),
        "report": "index.html",
        "review": report["warnings"],
    }
