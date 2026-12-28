# SPDX-License-Identifier: GPL-3.0-or-later
"""Build and verify a jointed gauge, or refit a simple rest rig on a copy.

The source should be a centered, editable T-pose, with no constraints or
animation. The generated gauge tests pivots and weights, not human anatomy.
"""

from pathlib import Path
import sys
import argparse
import math

import bpy
import numpy as np
from mathutils import Matrix, Vector

if bpy.app.background:
    sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from astraforge.body import remap, parameters, heel_pose  # noqa: E402
from astraforge.mesh import read_json  # noqa: E402


def activate(a):
    bpy.ops.object.select_all(action="DESELECT")
    bpy.context.view_layer.objects.active = a
    a.select_set(True)


def _coordinates(data):
    v = np.empty(3 * len(data), np.float32)
    data.foreach_get("co", v)
    return v.reshape(-1, 3)


def refit(arm, objects, cfg):
    """Local basis coordinates and rest joints use one coordinate system."""

    def plain(o):
        return (
            o
            and o.mode == "OBJECT"
            and not o.library
            and not o.data.library
            and o.data.users == 1
            and o.data.is_editable
            and not o.animation_data
            and not o.data.animation_data
            and not o.constraints
        )

    if not arm or arm.type != "ARMATURE" or not plain(arm) or not objects:
        raise ValueError("Use a single-user local rest rig")
    if any(
        p.constraints or not np.allclose(p.matrix_basis, np.eye(4), atol=1e-6)
        for p in arm.pose.bones
    ):
        raise ValueError("Clear poses and constraints on a copy first")
    if any(b.inherit_scale != "FULL" or b.bbone_segments > 1 for b in arm.data.bones):
        raise ValueError("Use simple deform bones")
    if not np.allclose(np.asarray(arm.matrix_world), np.eye(4), atol=1e-6):
        raise ValueError("Expected identity world transforms")
    bound = {
        o
        for o in bpy.context.scene.objects
        if o.type == "MESH"
        and any(m.type == "ARMATURE" and m.object == arm for m in o.modifiers)
    }
    if bound != set(objects) or len(set(objects)) != len(objects):
        raise ValueError("Supply every mesh bound to this rig exactly once")
    if any(
        o.parent == arm and (o not in bound or o.parent_type != "OBJECT")
        for o in bpy.context.scene.objects
    ):
        raise ValueError("Detach accessories or bone-parented objects in a copy first")
    plans = []
    for obj in objects:
        if (
            not plain(obj)
            or obj.type != "MESH"
            or obj.data.shape_keys
            or not np.allclose(obj.matrix_world, arm.matrix_world, atol=1e-6)
            or len(obj.modifiers) != 1
        ):
            raise ValueError(
                "Only simple single-user skinned meshes in rig space are supported"
            )
        plans.append(remap(_coordinates(obj.data.vertices), cfg))
    activate(arm)
    bpy.ops.object.mode_set(mode="EDIT")
    try:
        bones = list(arm.data.edit_bones)
        ends = remap(
            np.array([[b.head, b.tail] for b in bones]).reshape(-1, 3), cfg
        ).reshape(-1, 2, 3)
        if np.any(np.linalg.norm(ends[:, 1] - ends[:, 0], axis=1) < 1e-5):
            raise ValueError("A bone would collapse")
        axes = [b.z_axis.copy() for b in bones]
        connects = [b.use_connect for b in bones]
        for b in bones:
            b.use_connect = False
        for b, (h, t), axis in zip(bones, ends, axes):
            b.head = h
            b.tail = t
            b.align_roll(axis)
        for b, c in zip(bones, connects):
            b.use_connect = c
        if not np.allclose(
            np.array([[b.head, b.tail] for b in bones]), ends, atol=2e-6
        ):
            raise ValueError("Joint mapping differs after connection")
    finally:
        bpy.ops.object.mode_set(mode="OBJECT")
    for obj, v in zip(objects, plans):
        obj.data.vertices.foreach_set("co", np.ascontiguousarray(v, dtype="f").ravel())
        obj.data.update()
        if not np.allclose(_coordinates(obj.data.vertices), v, atol=2e-6):
            raise ValueError("Unexpected mesh coordinates")
    bpy.context.view_layer.update()
    return len(ends)


def gauge(cfg):
    if bpy.data.filepath:
        raise RuntimeError("Start a new background process for the gauge")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.preferences.filepaths.file_preview_type = "NONE"
    sc = bpy.context.scene
    sc.unit_settings.system = "METRIC"
    arm = bpy.data.objects.new("Gauge", bpy.data.armatures.new("Gauge"))
    sc.collection.objects.link(arm)
    arm.show_in_front = True
    arm.data.display_type = "STICK"
    activate(arm)
    land, tar, new = parameters(cfg)
    defs = []

    def z(k):
        return land[k]

    def add(name, a, b, parent=None, width=0.04):
        defs.append((name, a, b, parent, width))

    s = land["shoulder_half_span"]
    add("Pelvis", (0, 0, z("hip")), (0, 0, z("waist")), None, 0.117)
    add("Torso", (0, 0, z("waist")), (0, 0, z("shoulder")), "Pelvis", 0.142)
    add("Neck", (0, 0, z("shoulder")), (0, 0, z("chin")), "Torso", 0.041)
    add("GaugeTop", (0, 0, z("chin")), (0, 0, z("crown")), "Neck", 0.074)
    for side, sign in [("L", 1), ("R", -1)]:

        def p(k, m=1.0):
            return (sign * s * m, 0, z(k))

        add("Shoulder." + side, (0, 0, z("shoulder")), p("shoulder"), "Torso", 0.026)
        add(
            "Upper." + side,
            p("shoulder"),
            p("shoulder", 2.46),
            "Shoulder." + side,
            0.044,
        )
        add(
            "Elbow." + side,
            p("shoulder", 2.46),
            p("shoulder", 3.9),
            "Upper." + side,
            0.035,
        )
        add("Thigh." + side, p("hip", 0.5), p("knee", 0.5), "Pelvis", 0.069)
        add("Knee." + side, p("knee", 0.5), p("ankle", 0.5), "Thigh." + side, 0.052)
        add(
            "Foot." + side,
            p("ankle", 0.5),
            (sign * s * 0.5, -0.18, z("floor") + 0.026),
            "Knee." + side,
            0.026,
        )
    bpy.ops.object.mode_set(mode="EDIT")
    for name, a, b, parent, w in defs:
        eb = arm.data.edit_bones.new(name)
        eb.head = a
        eb.tail = b
        if parent:
            eb.parent = arm.data.edit_bones[parent]
            eb.use_connect = (eb.head - eb.parent.tail).length < 1.0e-7
    bpy.ops.object.mode_set(mode="OBJECT")
    vs = []
    fs = []
    groups = {}
    cols = []
    for index, (name, a, b, parent, w) in enumerate(defs):
        a, b = Vector(a), Vector(b)
        axis = (b - a).normalized()
        u = axis.orthogonal().normalized()
        v = axis.cross(u).normalized()
        start = len(vs)
        sides = 14
        for j, (along, f) in enumerate(
            ((0.0, 0.42), (0.125, 0.88), (0.5, 1.0), (0.875, 0.91), (1.0, 0.42))
        ):
            base = len(vs)
            for i in range(sides):
                theta = math.tau * i / sides
                vs.append(
                    a.lerp(b, along)
                    + w * f * (u * math.cos(theta) + v * math.sin(theta))
                )
                if j:
                    k = (i + 1) % sides
                    fs.append((base - sides + i, base - sides + k, base + k, base + i))
                    cols.append(1 if j in (1, 4) else index % 2 * 2)
        groups[name] = list(range(start, len(vs)))
    mesh = bpy.data.meshes.new("Pivots")
    mesh.from_pydata(vs, [], fs)
    mesh.update()
    obj = bpy.data.objects.new("Pivots", mesh)
    sc.collection.objects.link(obj)
    for name, rgb in [
        ("Ink", (0.06, 0.08, 0.13)),
        ("Rim", (0.95, 0.32, 0.12)),
        ("Glaze", (0.38, 0.7, 0.72)),
    ]:
        m = bpy.data.materials.new(name)
        m.diffuse_color = (*rgb, 1.0)
        mesh.materials.append(m)
    for poly, c in zip(mesh.polygons, cols):
        poly.material_index = c
    for name, ids in groups.items():
        obj.vertex_groups.new(name=name).add(ids, 1.0, "REPLACE")
    obj.modifiers.new("Skin", "ARMATURE").object = arm
    bpy.context.view_layer.update()
    count = refit(arm, [obj], cfg)
    assert count == len(defs)
    for name, a, b, parent, w in defs:
        bone = arm.data.bones[name]
        if not np.allclose(
            [bone.head_local, bone.tail_local], remap([a, b], cfg), atol=2e-6
        ):
            raise AssertionError("Rest joint drift")
    sc.display.shading.color_type = "MATERIAL"
    sc.frame_start = 1
    sc.frame_end = 100
    sc.render.fps = 25
    return arm, obj, groups


def exercise(arm, obj, groups, cfg):
    """Key the gauge only. Imported bodies are left at rest."""
    sc = bpy.context.scene
    rest = {b.name: np.array(b.matrix_local) for b in arm.data.bones}
    src = _coordinates(obj.data.vertices)

    def rotate(name, angle, axis):
        bone = arm.pose.bones[name]
        mat = bone.matrix.copy()
        c = Matrix.Translation(mat.translation)
        bone.matrix = (
            c @ Matrix.Rotation(math.radians(angle), 4, axis) @ c.inverted() @ mat
        )
        bpy.context.view_layer.update()

    for frame, kind in [
        (1, "rest"),
        (20, "lower"),
        (40, "raise & bend"),
        (60, "stride"),
        (80, "squat"),
        (100, "heel offset"),
    ]:
        sc.frame_set(frame)
        for b in arm.pose.bones:
            b.matrix_basis = Matrix.Identity(4)
        bpy.context.view_layer.update()
        deg = cfg["targets"]["heel_degrees"]
        for side, d in [("L", 1), ("R", -1)]:
            if frame == 20:
                rotate("Upper." + side, 76 * d, "Y")
            if frame == 40:
                rotate("Upper." + side, -37 * d, "Y")
                rotate("Elbow." + side, -53 * d, "Z")
            if frame in (60, 80):
                rotate("Thigh." + side, -16 * d if frame == 60 else -22, "X")
                rotate("Knee." + side, 11 if frame == 60 else 44, "X")
                if frame == 80:
                    rotate("Foot." + side, -22, "X")
            if frame == 100:
                foot = arm.pose.bones["Foot." + side]
                _, lift = heel_pose(foot.head, foot.tail, deg)
                rotate(foot.name, deg, "X")
        root = arm.pose.bones["Pelvis"]
        if frame in (80, 100):
            toe = arm.pose.bones["Foot.L"]
            rise = arm.data.bones[toe.name].tail_local.z - toe.tail.z
            if frame == 100:
                assert abs(lift - rise) < 1.0e-6
            root.matrix = Matrix.Translation((0, 0, rise)) @ root.matrix
            bpy.context.view_layer.update()
            assert abs(toe.tail.z - arm.data.bones[toe.name].tail_local.z) < 2.0e-6
        for b in arm.pose.bones:
            b.keyframe_insert("rotation_quaternion", frame=frame)
            b.keyframe_insert("location", frame=frame)
        sc.timeline_markers.new(kind, frame=frame)
        sc.frame_set(frame)
        deps = bpy.context.evaluated_depsgraph_get()
        v = _coordinates(obj.evaluated_get(deps).data.vertices)
        worst = 0.0
        for name, ids in groups.items():
            b = arm.pose.bones[name]
            mapping = np.array(b.matrix) @ np.linalg.inv(rest[name])
            target = src[ids] @ mapping[:3, :3].T + mapping[:3, 3]
            worst = max(worst, float(np.abs(v[ids] - target).max()))
            assert np.allclose(
                rest[name], arm.data.bones[name].matrix_local, atol=1.0e-7
            )
        assert worst < 1.0e-5, (kind, worst)
        if frame != 1:
            assert np.max(np.abs(v - src)) > 1.0e-3 or (frame == 100 and deg == 0)
        print("PASS", frame, kind, round(worst, 9))
    sc.frame_set(1)


def main():
    bpy.context.preferences.filepaths.file_preview_type = "NONE"
    if not bpy.app.background:
        raise RuntimeError("Use a fresh background process")
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=["gauge", "fit"])
    cli.add_argument("--config", required=True, type=Path)
    cli.add_argument("--out", required=True, type=Path)
    cli.add_argument("--armature")
    cli.add_argument("--meshes", nargs="+")
    a = cli.parse_args(sys.argv[sys.argv.index("--") + 1 :])
    if a.out.exists() or a.out.is_symlink() or a.out.suffix.lower() != ".blend":
        raise ValueError("Use a new .blend path")
    cfg = read_json(a.config)
    parameters(cfg)
    if a.action == "gauge":
        arm, obj, groups = gauge(cfg)
        exercise(arm, obj, groups, cfg)
    else:
        if not bpy.data.filepath or not a.armature or not a.meshes:
            raise ValueError("Supply input blend, armature and all mesh names")
        scene = bpy.context.scene
        n = refit(scene.objects[a.armature], [scene.objects[x] for x in a.meshes], cfg)
        print("PASS rest fit", n, "bones. Heel angle reserved for a separate pose.")
    if a.out.exists():
        raise FileExistsError(a.out)
    saved = bpy.ops.wm.save_as_mainfile(
        filepath=str(a.out.absolute()),
        check_existing=True,
        copy=True,
        relative_remap=True,
    ) == {"FINISHED"}
    if not saved:
        raise RuntimeError("Output copy was not saved")


if __name__ == "__main__":
    main()
