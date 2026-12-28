# SPDX-License-Identifier: GPL-3.0-or-later
"""Build an original calibration mask in an EMPTY background session. No assets required."""

import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from viewform import core, fields, rig


def gauss(x, c, w):
    return np.exp(-(((x - c) / w) ** 2))


def field(obj, p):
    # This example is only for the procedural mask below, not a universal face fit.
    x, y, z = p.T
    gate = np.clip((-y - 0.05) / 0.45, 0.0, 1.0)
    w = gate * gauss(z, 0.17, 0.44)
    empty = np.zeros_like(x)
    result = {}
    for name, side in [("L", -1.0), ("R", 1.0)]:
        a = side * x
        more = 1.0 - 0.72 * np.clip(0.45 + a * 0.8, 0.0, 1.0)
        for view, amount in [("45", 1.0), ("70", 0.22)]:
            result["VF." + name + view + ".Eyes"] = (
                np.c_[side * (-y) * 0.22 * more, side * x * 0.16 * more, empty]
                * ((amount * w)[:, None])
            )
            result["VF." + name + view + ".Mouth"] = (
                np.c_[0.11 * side + empty, 0.08 * side * x, empty]
                * ((amount * gate * gauss(z, -0.38, 0.22))[:, None])
            )
    for k, sign in [("Up", 1.0), ("Down", -1.0)]:
        result["VF." + k + ".Jaw"] = np.c_[empty, z, -y] * ((0.14 * sign * gate)[:, None])
    return result


def mask(scene):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=144, ring_count=92, radius=1.0)
    o = bpy.context.object
    o.name = "Calibration mask"
    mesh = o.data
    v = fields.coordinates(mesh.vertices)
    x, y, z = v.T
    x *= 0.93 + 0.12 * z
    y *= 0.87
    y -= 0.14 * gauss(x, 0, 0.17) * gauss(z, -0.09, 0.19) * (y < 0)
    z *= 1.23
    mesh.vertices.foreach_set("co", np.ascontiguousarray(v, dtype="f").ravel())
    for title, col in [
        ("Ivory", (0.82, 0.73, 0.59)),
        ("Ink", (0.022, 0.032, 0.058)),
        ("Teal", (0.035, 0.36, 0.34)),
        ("Copper", (0.77, 0.19, 0.07)),
        ("White", (1.0, 0.98, 0.81)),
    ]:
        m = bpy.data.materials.new(title)
        m.diffuse_color = (*col, 1.0)
        mesh.materials.append(m)
    mesh.update()
    for face in mesh.polygons:
        a, b, c = face.center
        face.use_smooth = True
        u = abs(a)
        if b < -0.05:
            f = ((u - 0.37) / 0.238) ** 2 + ((c - 0.17) / 0.139) ** 2
            if f < 1.1:
                face.material_index = 1
            if f < 0.67:
                face.material_index = 2
            if (u - 0.37) ** 2 + (c - 0.17) ** 2 < 0.005:
                face.material_index = 1
            if (u - 0.405) ** 2 + (c - 0.213) ** 2 < 0.0017:
                face.material_index = 4
            if 0.18 < u < 0.61 and abs(c - 0.435 + 0.47 * (u - 0.42) ** 2) < 0.023:
                face.material_index = 1
            if u < 0.29 and abs(c + 0.426 - 0.64 * a * a) < 0.026:
                face.material_index = 1
            if 0.56 < u < 0.77 and abs(c + 0.116 - (u - 0.56) * 0.22) < 0.022:
                face.material_index = 3
            if u < 0.10 and abs(c + 0.102) < 0.032:
                face.material_index = 3
        if c > 0.77 or b > 0.14:
            face.material_index = 1
        if 0.75 < c < 0.805 or 0.10 < b < 0.146:
            face.material_index = 2
    o.shape_key_add(name="Basis", from_mix=False)
    blink = o.shape_key_add(name="Blink", from_mix=False)
    blink.value = 0.0
    closed = v.copy()
    closed[:, 2] -= (
        (z - 0.17) * 0.88 * gauss(z, 0.17, 0.27) * gauss(np.abs(x), 0.37, 0.42) * (y < -0.28)
    )
    blink.data.foreach_set("co", np.ascontiguousarray(closed, dtype="f").ravel())
    plan = fields.plan(o, field, ["Blink"])
    fields.create({o: plan})
    return o


def build(path):
    if path.suffix.lower() != ".blend" or path.exists():
        raise ValueError("Choose a new .blend filename")
    if not bpy.app.background or bpy.data.filepath:
        raise RuntimeError("Use Blender -b --factory-startup. Never run in a working scene.")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.preferences.filepaths.file_preview_type = "NONE"
    s = bpy.context.scene
    o = mask(s)
    head = bpy.data.objects.new("Head frame", None)
    s.collection.objects.link(head)
    o.parent = head
    cam = bpy.data.objects.new("Camera", bpy.data.cameras.new("Ortho"))
    s.collection.objects.link(cam)
    s.camera = cam
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = 2.96
    s.frame_start = 1
    s.frame_end = 120
    s.render.resolution_x = 800
    s.render.resolution_y = 800
    s.render.resolution_percentage = 100
    s.render.fps = 24
    for i in range(1, 122):
        t = math.tau * (i - 1) / 120.0
        a, e = math.radians(63.0 * math.cos(t + 0.775)), math.radians(21.0 * math.sin(2 * t))
        cam.location = (
            Vector((math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e))) * 4.0
        )
        cam.rotation_euler = (-cam.location).to_track_quat("-Z", "Y").to_euler()
        cam.keyframe_insert(data_path="location", frame=i)
        cam.keyframe_insert(data_path="rotation_euler", frame=i)
    blink = o.data.shape_keys.key_blocks["Blink"]
    for i, b in ((1, 0.0), (35, 0.0), (38, 1.0), (39, 1.0), (43, 0.0), (121, 0.0)):
        blink.value = b
        blink.keyframe_insert("value", frame=i)
    s.frame_set(1)
    r = rig.new_rig(s, head, cam)
    assert rig.bind(r, [o]) >= len(core.BANDS)
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                sp = area.spaces.active
                sp.region_3d.view_perspective = "CAMERA"
                sp.shading.type = "SOLID"
                sp.shading.color_type = "MATERIAL"
                sp.overlay.show_overlays = False
                # The optional sidebar opens with the N key.
    s.render.engine = "BLENDER_WORKBENCH"
    s.display.shading.color_type = "MATERIAL"
    s.render.filepath = "//demo-frames/calibration_"
    bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True)
    print("PASS demo", len(rig.bound(r)), "keys")


if __name__ == "__main__":
    build(Path(sys.argv[sys.argv.index("--") + 1]).resolve())
