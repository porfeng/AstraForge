# SPDX-License-Identifier: GPL-3.0-or-later
"""Numerical fixtures for the Blender contact probe."""
from pathlib import Path
import sys
import numpy as np

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
from touch import Part, field, plan, cuts, groups, refine  # noqa: E402


def box(offset=(0, 0, 0), idx=0, open_top=False, reverse=False):
    xyz = (
        np.array(
            [
                [-1, -1, -1],
                [1, -1, -1],
                [1, 1, -1],
                [-1, 1, -1],
                [-1, -1, 1],
                [1, -1, 1],
                [1, 1, 1],
                [-1, 1, 1],
            ],
            float,
        )
        + offset
    )
    f = np.array(
        [
            [0, 2, 1],
            [0, 3, 2],
            [0, 1, 5],
            [0, 5, 4],
            [1, 2, 6],
            [1, 6, 5],
            [2, 3, 7],
            [2, 7, 6],
            [3, 0, 4],
            [3, 4, 7],
            [4, 5, 6],
            [4, 6, 7],
        ]
    )
    if open_top:
        f = f[:-2]
    if reverse:
        f = f[:, ::-1]
    return Part(xyz, f, np.arange(len(f)), idx, 0)


def check():
    t = np.tile(np.array([[[0.0, 0, 0], [1, 0, 0], [0, 1, 0]]]), (4, 1, 1))
    samples = np.array([[0.25, 0.25, 1], [-1, 0, 1], [1, 1, 1], [0.3, -0.1, 0.001]])
    expected_feet = [[0.25, 0.25, 0], [0, 0, 0], [0.5, 0.5, 0], [0.3, 0, 0]]
    assert np.allclose(refine(t, samples), expected_feet, atol=1e-12)
    assert np.allclose(refine(t[:, ::-1], samples), expected_feet, atol=1e-12)
    a = box()
    b = box((1.25, 0.2, 0.1), 1)
    c = box((4, 0, 0), 2)
    p = np.array([[0, 0, 0], [1.25, 0, 0], [0.8, 0, 0.1], [1, 1, 0], [2, 2, 2]], float)
    expected = [-1, 0.25, -0.2, 0, np.sqrt(3)]
    val = field([a], p)
    err = np.abs(val["distance"] - expected).max()
    assert err < 1e-5 and val["signed"].all(), val
    assert np.allclose(field([box(reverse=True)], p)["distance"], expected, atol=1e-5)
    opened = box(open_top=True)
    assert not opened.closed
    open_result = field([opened], p)
    assert not open_result["signed"].any() and np.min(open_result["distance"]) >= 0
    assert np.isnan(opened.thickness(np.arange(10))).all()
    chord = a.thickness(np.arange(12))
    assert np.allclose(chord, 2, atol=1e-5)
    assert len(cuts(a, b)) > 0 and not cuts(a, c)
    overlap = field([a, b], np.array([[0.65, 0.0, 0.3]]))
    assert abs(overlap["distance"][0] + 0.4) < 1e-5
    travel = np.array([np.inf, np.inf])
    a.sweep(np.array([[-2.0, 0, 0], [-2.0, 1.5, 0]]), np.array([4.0, 0, 0]), travel)
    assert abs(travel[0] - 0.25) < 1e-6 and np.isinf(travel[1])
    tangent, push = plan(val, np.array([-1.0, 0.4, 0.1]), 0.1)
    assert np.allclose(tangent[1], [0, 0.4, 0.1], atol=1e-5) and np.allclose(
        push[2], [0.3, 0, 0], atol=1e-5
    )
    assert np.max(np.abs((tangent * val["normal"]).sum(1))) < 1e-6
    assert len(groups(np.array([[0, 1, 2], [3, 4, 5], [2, 6, 7]]))) == 2

    p1 = Part(a.t[0], np.array([[0, 1, 2]]), np.array([0]), 3, 1)
    p2 = Part(a.t[0] * [0.7, 0.7, 1], np.array([[0, 1, 2]]), np.array([0]), 4, 2)
    assert not cuts(p1, p2)
    print(
        "PASS closed, reversed, open, overlapping, coplanar, chord, cuts, sweep, tangent, groups"
    )


def make_scene(path):
    """Pair in a translated, animated hierarchy. The modifier adds five vertices."""
    import bpy

    cube = bpy.context.scene.objects.get("Cube")
    assert (
        cube is not None
        and not path.exists()
        and bpy.app.background
        and not bpy.data.filepath
    )
    cube.name = "Solid"
    cube.location = (5.0, 2.0, -1.0)
    data = bpy.data.meshes.new("Patch")
    data.from_pydata(
        [
            (0, y, z)
            for y, z in [(-0.25, -0.25), (0.25, -0.25), (0.25, 0.25), (-0.25, 0.25)]
        ],
        [],
        [(0, 1, 2, 3)],
    )
    sheet = bpy.data.objects.new("Sheet", data)
    control = bpy.data.objects.new("Offset", None)
    for obj in (sheet, control):
        bpy.context.scene.collection.objects.link(obj)
    sheet.parent = control
    sheet.location = (0.5, 0, 0)
    sub = sheet.modifiers.new("Detail", "SUBSURF")
    sub.subdivision_type = "SIMPLE"
    sub.levels = 1
    for frame, delta in [(1, 2.0), (12, 0.625), (24, 0.0)]:
        control.location = (5 + delta, 2, -1)
        control.keyframe_insert(data_path="location", frame=frame)
    bpy.context.scene.frame_set(1)
    status = bpy.ops.wm.save_as_mainfile(filepath=str(path), copy=True)
    assert "FINISHED" in status
    print("PASS animated contact fixture")


if __name__ == "__main__":
    check()
    if "--" in sys.argv:
        make_scene(Path(sys.argv[sys.argv.index("--") + 1]))
