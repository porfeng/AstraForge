# SPDX-License-Identifier: GPL-3.0-or-later
"""Invoked by check_blender.py inside isolated Blender sessions."""
import sys
from pathlib import Path
import bpy
import numpy as np
from mathutils import Matrix
from numpy.testing import assert_allclose as close

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path[:0] = [str(ROOT / "blender"), str(ROOT)]
import sculpt  # noqa: E402
import curve_lab as curves  # noqa: E402
import mesh_bridge  # noqa: E402
from astraforge.mesh import Mesh, read_json  # noqa: E402
from astraforge.shade_field import drawn  # noqa: E402
from astraforge.body import remap  # noqa: E402


def new_mesh(name, v, t):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(v, [], t)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def must_fail(operation):
    try:
        operation()
    except ValueError:
        return
    raise AssertionError("Invalid edit was accepted")


def curves_and_shading(target):
    curves.register()
    collection = bpy.context.scene.collection
    src = curves.guide(
        "Spine",
        [(-0.1, 0, 0, 0.045), (0.1, 0.08, 0.35, 0.06), (0, 0, 0.95, 0.01)],
        collection,
    )
    other = curves.guide(
        "Second", [(0.25, 0, 1), (0.32, 0.02, 0.61), (0.2, 0, 0.03)], collection
    )
    tube = curves.build(src, {"profile": "tube", "steps": 18}, collection)
    lock = curves.build(src, {"profile": "lock", "steps": 18, "depth": 0.4}, collection)
    ribbon = curves.build(
        src,
        {"profile": "ribbon", "steps": 20, "other": other.name, "depth": 0.12},
        collection,
    )
    other.name = "Renamed"
    assert len(curves.outputs(bpy.context.scene)) == 3
    assert all(o.data.uv_layers.active for o in (tube, lock, ribbon))
    assert len(tube.data.vertices) == 18 * 16
    before = sculpt.co(tube.data.vertices)
    src.data.splines[0].bezier_points[1].co.x += 0.025
    bpy.context.view_layer.update()
    assert curves.refresh([tube, lock, ribbon]) == 3
    assert np.linalg.norm(sculpt.co(tube.data.vertices) - before) > 1e-3
    # A changed face order on the second item must prevent the first write.
    src.data.splines[0].bezier_points[1].co.x += 0.025
    before = sculpt.co(tube.data.vertices)
    lock.data.polygons[0].flip()
    lock.data.update()
    must_fail(lambda: curves.refresh([tube, lock]))
    close(before, sculpt.co(tube.data.vertices))
    lock.data.polygons[0].flip()
    lock.data.update()
    assert curves.refresh([tube, lock]) == 2
    hit = curves.project_rows(
        [[0, -0.04, 0, 1, 0.2]],
        target,
        Matrix.Identity(4),
        [0],
        offset=0.01,
        max_distance=0.1,
    )
    close(hit[0], [0, -0.01, 0, 1, 0.2], atol=1e-5)
    must_fail(
        lambda: curves.project_rows(
            [[0, 100, 0]], target, Matrix.Identity(4), [0], max_distance=0.2
        )
    )
    image = drawn([[0.13, 0.1], [0.8, 0.12], [0.8, 0.81], [0.2, 0.83]], 32)
    assert (
        image.packed_file is not None and image.colorspace_settings.name == "Non-Color"
    )
    pixels = np.array(image.pixels[:]).reshape(32, 32, 4)
    assert pixels[16, 16, 0] < 0.05 and pixels[31, 31, 0] > 0.5
    curves.unregister()
    print("PASS sweeps, batch guard, surface projection, packed SDF")


def rig_scene():
    arm = bpy.data.objects.new("Simple", bpy.data.armatures.new("Simple"))
    bpy.context.scene.collection.objects.link(arm)
    bpy.context.view_layer.objects.active = arm
    arm.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    first = arm.data.edit_bones.new("Lower")
    first.head = (0, 0, 0.91)
    first.tail = (0, 0, 1.10)
    second = arm.data.edit_bones.new("Upper")
    second.head = first.tail
    second.tail = (0, 0, 1.42)
    second.parent = first
    second.use_connect = True
    bpy.ops.object.mode_set(mode="OBJECT")
    skin = new_mesh(
        "Skin",
        [
            (-0.1, 0, 0.91),
            (0.1, 0, 0.91),
            (0.12, 0, 1.1),
            (-0.12, 0, 1.10),
            (0.18, 0, 1.42),
            (-0.18, 0, 1.42),
        ],
        [(0, 1, 2, 3), (3, 2, 4, 5)],
    )
    skin.vertex_groups.new(name="Lower").add([0, 1, 2, 3], 1, "REPLACE")
    skin.vertex_groups.new(name="Upper").add([4, 5], 1, "REPLACE")
    skin.modifiers.new("Rig", "ARMATURE").object = arm
    bpy.context.view_layer.update()


def build(dst):
    if bpy.data.filepath:
        raise RuntimeError("Expected a new background session")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.preferences.filepaths.file_preview_type = "NONE"
    panel = new_mesh(
        "Panel",
        [(-1, 0, -1), (1, 0, -1), (1, 0, 1), (-1, 0, 1), (0, 0, 0)],
        [(0, 1, 4), (1, 2, 4), (2, 3, 4), (3, 0, 4)],
    )
    bpy.context.view_layer.update()
    m = mesh_bridge.source(panel)
    dv = sculpt.field(m.v, "GRAB", m.v[4], 0.45, delta=[0, 0.025, 0], seed=4, e=m.edges)
    edit = sculpt.commit(panel, dv, "Preview")
    assert mesh_bridge.source(panel).digest == m.digest
    close(sculpt.co(edit.key.data) - m.v, dv, atol=1e-6)
    edit.cancel()
    assert (
        panel.data.shape_keys is None and mesh_bridge.source(panel).digest == m.digest
    )
    must_fail(lambda: sculpt.commit(panel, np.ones((1, 3)), "Bad shape"))
    assert panel.data.shape_keys is None
    curves_and_shading(panel)
    rig_scene()
    # Keep an unrelated pre-existing expression active. Attach must use Basis.
    panel.shape_key_add(name="Basis", from_mix=False)
    old = panel.shape_key_add(name="Arc", from_mix=False)
    old.data[0].co.y = 0.01
    old.value = 0.4
    if dst.exists():
        raise FileExistsError(dst)
    assert bpy.ops.wm.save_as_mainfile(
        filepath=str(dst), copy=True, check_existing=True
    ) == {"FINISHED"}
    print("PASS created fixture")


def verify(folder):
    panel = bpy.data.objects["Panel"]
    original = Mesh.read(folder / "base.npz")
    result = Mesh.read(folder / "fit/candidate.npz")
    assert mesh_bridge.source(panel).digest == original.digest
    keys = panel.data.shape_keys.key_blocks
    assert len(keys) == 3 and keys[1].name == "Arc" and "Reviewed fit" in keys[2].name
    close(keys[1].value, 0.4)
    close(keys[1].data[0].co.y, 0.01)
    close(sculpt.co(keys[2].data), result.v, atol=1e-6)
    assert (
        np.linalg.norm(result.v - original.v) > 0.01 and keys[2].relative_key == keys[0]
    )
    must_fail(lambda: mesh_bridge.attach(panel, folder / "flagged"))
    trial = mesh_bridge.attach(panel, folder / "flagged", True)
    trial.cancel()
    assert len(keys) == 3
    must_fail(lambda: mesh_bridge.attach(panel, folder / "stale", True))
    assert len(keys) == 3
    print("PASS roundtrip, warnings and stale shape rejection")


def verify_body():
    cfg = read_json(ROOT / "examples/body.json")
    obj = bpy.data.objects["Skin"]
    arm = bpy.data.objects["Simple"]
    close(
        sculpt.co(obj.data.vertices)[[0, 2, 4]],
        remap([[-0.1, 0, 0.91], [0.12, 0, 1.10], [0.18, 0, 1.42]], cfg),
        atol=1e-6,
    )
    close(arm.data.bones["Upper"].head_local, arm.data.bones["Lower"].tail_local)
    close(arm.data.bones["Upper"].tail_local, remap([[0, 0, 1.42]], cfg)[0], atol=1e-6)
    assert len(obj.vertex_groups) == 2
    close(obj.vertex_groups["Upper"].weight(4), 1)
    print("PASS connected rest rig, point and weight readback")


if __name__ == "__main__":
    if not bpy.app.background:
        raise RuntimeError("Tests require background mode")
    command, root = sys.argv[sys.argv.index("--") + 1 :]
    root = Path(root)
    if command == "build":
        build(root / "fixture.blend")
    elif command == "verify":
        verify(root)
    elif command == "verify_body":
        verify_body()
    else:
        raise ValueError(command)
