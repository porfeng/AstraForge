# SPDX-License-Identifier: GPL-3.0-or-later
"""Export an undeformed mesh or attach a reviewed result on a new shape key.

Use only in a disposable background session with a trusted blend.
All numbers are object-local. The input blend is never saved over.
"""

import argparse
from pathlib import Path
import sys

import bpy
import numpy as np

if bpy.app.background:
    sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from astraforge.mesh import Mesh, read_json  # noqa: E402
from sculpt import co, commit  # noqa: E402


def source(obj):
    if not obj or obj.type != "MESH" or obj.mode != "OBJECT":
        raise ValueError("Choose an object-mode mesh")
    data = obj.data
    if data.library or obj.library or data.users != 1 or not data.is_editable:
        raise ValueError("Make the mesh local and single-user first")
    if data.shape_keys and not data.shape_keys.use_relative:
        raise ValueError("Relative keys only")
    data.calc_loop_triangles()
    t = np.empty(len(data.loop_triangles) * 3, np.int32)
    data.loop_triangles.foreach_get("vertices", t)
    v = co(data.shape_keys.reference_key.data if data.shape_keys else data.vertices)
    return Mesh(v, t.reshape(-1, 3))


def attach(obj, directory, allow_warnings=False):
    data = source(obj)
    before = data.digest
    report = read_json(directory / "report.json")
    after = Mesh.read(directory / "candidate.npz")
    if (
        report["surface"]["before"]["sha256"] != before
        or report["surface"]["after"]["sha256"] != after.digest
    ):
        raise ValueError("Mismatch between current Basis, report and candidate")
    if after.v.shape != data.v.shape or not np.array_equal(after.t, data.t):
        raise ValueError("Topology does not match")
    if report["warnings"] and not allow_warnings:
        raise ValueError("Review warnings before proceeding")
    layer = commit(obj, after.v - data.v, "Reviewed fit")
    if layer is None:
        raise ValueError("No measurable change")
    try:
        if (
            not np.allclose(co(layer.key.data), after.v, atol=2e-7, rtol=2e-6)
            or source(obj).digest != before
        ):
            raise ValueError("Unexpected shape-key writeback")
    except Exception:
        layer.cancel()
        raise
    return layer


def main(argv):
    bpy.context.preferences.filepaths.file_preview_type = "NONE"
    if not bpy.app.background or not bpy.data.filepath:
        raise RuntimeError("Open a trusted copy in background mode first")
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["export", "attach"])
    p.add_argument("--object", required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--fit", type=Path)
    p.add_argument("--accept-warnings", action="store_true")
    a = p.parse_args(argv)
    obj = bpy.context.scene.objects.get(a.object)
    target = a.out.absolute()
    if target.exists() or target.is_symlink():
        raise FileExistsError("Choose a new output")
    if a.action == "export":
        if target.suffix.lower() != ".npz" or a.fit:
            raise ValueError("Export to a .npz path")
        mesh = source(obj)
        mesh.write(target)
        print("SOURCE", mesh.digest, len(mesh.v), len(mesh.t))
    else:
        if target.suffix.lower() != ".blend" or not a.fit:
            raise ValueError("Specify --fit directory and new .blend file")
        layer = attach(obj, a.fit, a.accept_warnings)
        if target.exists():
            raise FileExistsError(str(target))
        result = bpy.ops.wm.save_as_mainfile(
            filepath=str(target), check_existing=True, copy=True, relative_remap=True
        )
        if result != {"FINISHED"}:
            raise RuntimeError("Failed to save the output copy")
        print("ATTACHED", layer.key.name)


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1 :])
