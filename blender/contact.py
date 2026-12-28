# SPDX-License-Identifier: GPL-3.0-or-later
"""Probe clearance against an evaluated mesh at explicit animation frames.

Use trusted inputs in a new Blender background session. Neither the source
geometry nor the pose is saved. The generated report contains geometry data.
"""
import argparse
from pathlib import Path
import sys
import json
import numpy as np
import bpy

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from astraforge.mesh import Mesh, save_json, prepare  # noqa: E402
from touch import Part, groups, field, cuts, plan  # noqa: E402


def tube(rows, count, closed):
    v = []
    t = []
    for j, (z, r, offset, ripple) in enumerate(rows):
        for i in range(count):
            a = 2 * np.pi * i / count
            rad = r + ripple * np.cos(6 * a + 0.6 * z)
            v.append((offset + rad * np.cos(a), rad * np.sin(a), z))
            if j:
                lo = (j - 1) * count
                m = lo + i
                n = lo + (i + 1) % count
                t.extend([(m, n, n + count), (m, n + count, m + count)])
    if closed:
        lo = len(v) - count
        for i in range(1, count - 1):
            t.extend([(0, i + 1, i), (lo, lo + i, lo + i + 1)])
    return Mesh(v, t)


def cuff(frame):
    """Closed arm tube and an open, slightly flared sleeve in world units."""
    arm = tube([(-0.11, 0.037, 0.0, 0.0), (0.11, 0.043, 0.0, 0.0)], 64, True)
    rows = []
    for h in np.linspace(0, 1, 17):
        z = -0.078 + 0.156 * h
        drift = np.interp(frame, [1, 12, 24], [0, 0.0065, 0.014])
        rows.append(
            (
                z,
                0.04 + z * (0.006 / 0.22) + 0.008 + 0.002 * (1 - h) ** 2,
                drift * (1 - h**1.6),
                0.0014 * (1 - h),
            )
        )
    return tube(rows, 48, False), arm


def evaluated(name, graph):
    obj = bpy.context.view_layer.objects.get(name)
    if obj is None or obj.type != "MESH" or obj.mode != "OBJECT":
        raise ValueError("Expected a mesh in Object mode in the current view layer")
    obj = obj.evaluated_get(graph)
    data = obj.to_mesh()
    if data is None:
        raise ValueError("The mesh could not be evaluated")
    try:
        data.calc_loop_triangles()
        v = np.empty(len(data.vertices) * 3, dtype=np.float32)
        t = np.empty(len(data.loop_triangles) * 3, dtype=np.int32)
        data.vertices.foreach_get("co", v)
        data.loop_triangles.foreach_get("vertices", t)
        m = np.asarray(obj.matrix_world, dtype=float)
        return Mesh(v.reshape(-1, 3) @ m[:3, :3].T + m[:3, 3], t.reshape(-1, 3))
    finally:
        obj.to_mesh_clear()


def parts(mesh, origin):
    v = mesh.v - origin
    t = v[mesh.t]
    areas = np.linalg.norm(np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]), axis=1)
    if np.any(areas <= 1e-24):
        raise ValueError("Remove zero-area faces before contact analysis")
    return [Part(v, mesh.t[g], g, 1, i) for i, g in enumerate(groups(mesh.t))]


def subset(n, budget):
    if n <= budget:
        return np.arange(n)
    return np.sort(np.random.default_rng(361).choice(n, budget, replace=False))


def analyze(probe, target, clearance, budget, move):
    origin = target.v.mean(0)
    shells = parts(target, origin)
    # First half of the available budget goes to vertices, then face centers.
    used = np.unique(probe.t)
    nv = min(len(used), max(budget // 2, budget - len(probe.t)))
    vi = used[subset(len(used), nv)]
    ti = subset(len(probe.t), budget - len(vi))
    p = np.vstack([probe.v[vi], probe.v[probe.t[ti]].mean(1)]) - origin
    values = field(shells, p)
    travel = np.full(len(p), np.inf)
    if np.any(move):
        for part in shells:
            part.sweep(p, move, travel)
    segs = []
    probe_parts = parts(probe, origin)
    for src in probe_parts:
        for part in shells:
            segs.extend(cuts(src, part))
    segments = (
        np.array([(a, b) for a, b, _, _ in segs], float).reshape(-1, 2, 3) + origin
    )
    pairs = np.array([(i, j) for _, _, i, j in segs], np.int32).reshape(-1, 2)
    d = values["distance"]
    signed = values["signed"]
    inside = signed & (d < 0)
    close = (d >= 0) & (d <= clearance)
    # A chord is a local thickness cue, never a diameter or a fabric offset.
    chord = np.full(len(p), np.nan)
    for shell in shells:
        rows = np.flatnonzero(values["part"] == shell.number)
        if len(rows) and shell.closed:
            ids, inv = np.unique(values["target_triangle"][rows], return_inverse=True)
            chord[rows] = shell.thickness(np.searchsorted(shell.ids, ids))[inv]
    tangent, _ = plan(values, move, clearance)
    values["closest"] += origin
    arrays = dict(
        target_chord=chord,
        tangent=tangent,
        point=p + origin,
        kind=np.r_[np.zeros(len(vi), np.uint8), np.ones(len(ti), np.uint8)],
        index=np.r_[vi, ti],
        travel_fraction=np.where(np.isfinite(travel), np.clip(travel, 0, 1), -1),
        cuts=segments,
        cut_triangles=pairs,
        **values,
    )
    first = np.flatnonzero(np.isfinite(travel))
    stats = dict(
        probe_sha256=probe.digest,
        target_sha256=target.digest,
        target_parts=[s.info() for s in shells],
        vertices=len(vi),
        centers=len(ti),
        samples=len(p),
        negative=int(inside.sum()),
        within_gap=int(close.sum()),
        unsigned=int((~signed).sum()),
        minimum=float(d.min()),
        segments=len(segments),
        sweep_hits=len(first),
        first_fraction=(
            float(np.clip(travel[first].min(), 0, 1)) if len(first) else None
        ),
    )
    return arrays, stats


def preview(arrays, target, gap):
    d = arrays["distance"]
    kinds = np.select([d < 0, d <= gap, ~arrays["signed"]], [3, 2, 1], 0)
    # Keep the highest priority hits visible even when a large field is thinned.
    rows = []
    for kind in range(4):
        ok = np.flatnonzero(kinds == kind)
        ids = ok[subset(len(ok), 750 if kind < 2 else 1250)]
        rows.append(arrays["point"][ids].tolist())
    segs = arrays["cuts"]
    all_tris = target.v[target.t[subset(len(target.t), 1400)]]
    return dict(
        points=rows,
        cuts=segs[subset(len(segs), 600)].tolist(),
        surface=all_tris.tolist(),
    )


def main(argv):
    if not bpy.app.background:
        raise RuntimeError("Run in a background session with a trusted scene")
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--example",
        action="store_true",
        help="Synthetic open cuff around a closed forearm",
    )
    cli.add_argument("--probe", help="Exact object name, e.g. sleeve")
    cli.add_argument("--target", help="Exact object name, e.g. forearm")
    cli.add_argument("--frames", nargs="+", type=int)
    cli.add_argument(
        "--clearance",
        type=float,
        default=0.003,
        help="Nonnegative world-space gap in scene units",
    )
    cli.add_argument(
        "--budget",
        type=int,
        default=12000,
        help="At most this many vertex and face-center queries per frame",
    )
    cli.add_argument(
        "--move",
        nargs=3,
        type=float,
        default=[0, 0, 0],
        help="Optional probe translation in world units for a first-hit test",
    )
    cli.add_argument("--out", required=True, help="New local output directory")
    args = cli.parse_args(argv)
    if args.example and (args.probe or args.target):
        cli.error("Use either the example or a named object pair")
    if not args.example and (
        not args.probe or not args.target or args.probe == args.target
    ):
        cli.error("Choose two distinct mesh objects")
    if (
        not 2 <= args.budget <= 500000
        or not np.isfinite(args.clearance)
        or args.clearance < 0
        or not np.isfinite(args.move).all()
    ):
        cli.error("Expected budget 2–500000, finite motion and finite nonnegative gap")
    sc = bpy.context.scene
    frames = args.frames or ([1, 12, 24] if args.example else [sc.frame_current])
    if (
        len(frames) > 120
        or len(set(frames)) != len(frames)
        or max(map(abs, frames)) > 1048574
    ):
        cli.error("Request 1–120 unique valid frame numbers")
    out = prepare(args.out)
    rows = []
    plots = []
    for i, frame in enumerate(frames):
        if args.example:
            probe, target = cuff(frame)
        else:
            sc.frame_set(frame)
            graph = bpy.context.evaluated_depsgraph_get()
            probe = evaluated(args.probe, graph)
            target = evaluated(args.target, graph)
        arrays, stats = analyze(
            probe, target, args.clearance, args.budget, np.asarray(args.move)
        )
        name = f"sample-{i:03}.npz"
        with (out / name).open("xb") as file:
            np.savez_compressed(file, **arrays)
        stats.update(frame=frame, file=name)
        rows.append(stats)
        plots.append(preview(arrays, target, args.clearance))
        print(
            "CONTACT",
            frame,
            stats["samples"],
            stats["negative"],
            stats["within_gap"],
            stats["segments"],
        )
    result = dict(
        schema=1,
        space="WORLD",
        example=args.example,
        probe=args.probe or "Cuff",
        target=args.target or "Arm",
        clearance=args.clearance,
        move=args.move,
        frames=rows,
    )
    save_json(out / "contact.json", result)
    html = Path(__file__).with_suffix(".html").read_text(encoding="utf8")
    embedded = json.dumps(
        dict(report=result, plots=plots), separators=(",", ":"), allow_nan=False
    ).replace("<", r"\u003c")
    with (out / "index.html").open("x", encoding="utf8", newline="\n") as page:
        page.write(html.replace("__AF_CONTACT__", embedded))
    print("PASS", len(rows), "sampled frames. Keep this local report private.")


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1 :])
