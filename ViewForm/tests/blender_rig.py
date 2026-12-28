# SPDX-License-Identifier: GPL-3.0-or-later
"""Run with blender -b --factory-startup --disable-autoexec --python-exit-code 4 --python tests/blender_rig.py -- [output dir]."""

import json
import math
import sys
import tempfile
from pathlib import Path

import bpy
from mathutils import Euler, Vector

top = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(top / "src"))
from viewform import core, rig  # noqa: E402

bpy.ops.wm.read_factory_settings(use_empty=True)
s = bpy.context.scene


def empty(name, dat=None):
    o = bpy.data.objects.new(name, dat)
    s.collection.objects.link(o)
    return o


def face(name="Plane"):
    m = bpy.data.meshes.new(name)
    m.from_pydata([(-1, 0, 0), (1, 0, 0), (0, 0, 1)], [], [(0, 1, 2)])
    m.update()
    o = empty(name, m)
    o.shape_key_add(name="Basis")
    for i, n in enumerate(("Smile",) + core.BANDS):
        key = o.shape_key_add(name=n if i == 0 else "VF." + n, from_mix=False)
        key.value = 0.0
        key.data[2].co.x += i * 0.05
    return o


def aim(az, el, camera, head, d=3, offset=(0, 0, 0), roll=0.0):
    a, e = map(math.radians, (az, el))
    u = Vector((math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e)))
    bpy.context.view_layer.update()
    v = head.matrix_world.to_3x3().normalized() @ u
    camera.location = head.matrix_world.translation + v * d + Vector(offset)
    q = (-v).to_track_quat("-Z", "Y")
    camera.rotation_euler = (q @ Euler((0, 0, roll)).to_quaternion()).to_euler()
    bpy.context.view_layer.update()


def reject(op):
    try:
        op()
    except ValueError:
        return
    raise AssertionError("Expected preflight rejection")


def verify(r, o, x, y):
    # Blender 5.3.1 rounded two sub-1e-4 values to zero near the edge of the lobe.
    observed = rig.sample(r)
    expected = core.weights(x, y)
    blocks = o.data.shape_keys.key_blocks
    assert max(abs(observed[a] - b) for a, b in expected.items()) < 0.00011, (
        observed,
        x,
        y,
        expected,
    )
    for b, val in expected.items():
        assert abs(blocks["VF." + b].value - val) < 0.00011, (b, blocks["VF." + b].value, val, x, y)
    for owner in (r, o.data.shape_keys):
        for f in owner.animation_data.drivers:
            assert f.driver.is_valid and f.driver.is_simple_expression and f.is_valid, f.data_path


cam = empty("Camera", bpy.data.cameras.new("lens"))
cam.data.type = "ORTHO"
s.camera = cam
head = empty("Anchor")
o = face()
aim(45, 0, cam, head)
r = rig.new_rig(s, head)
print("signal", rig.sample(r))
print(
    "key defaults",
    [(k.name, k.value, k.mute, k.slider_min, k.slider_max) for k in o.data.shape_keys.key_blocks],
)
assert rig.bind(r, [o]) == 6
assert rig.bind(r, [o]) == 0
verify(r, o, 45, 0)
passes = 0
for typ in ("ORTHO", "PERSP"):
    cam.data.type = typ
    for tilt in (0, 0.4):
        head.rotation_euler = (tilt, 0.2, 1.1)
        head.scale = (0.5, 1.3, 2.6)
        head.location = (3.2, 4.1, 0.4)
        for x in (
            -179,
            -129,
            -90,
            -82,
            -70,
            -53,
            -45,
            -29,
            -7,
            0,
            10,
            19,
            33,
            45,
            55,
            69,
            77,
            89,
            90,
            110,
            175,
        ):
            for y in (-76, -33, -9, 0, 13, 33, 57, 82):
                aim(
                    x,
                    y,
                    cam,
                    head,
                    offset=(5.3, 6.2, 7) if typ == "ORTHO" else (0, 0, 0),
                    roll=0.17,
                )
                verify(r, o, x, y)
                passes += 1
print("angles OK", passes)
cam.data.type = "ORTHO"
aim(35, -15, cam, head)
verify(r, o, 35, -15)
head.rotation_euler = (0, 0, 0)
bpy.context.view_layer.update()
verify(r, o, *rig.view_angles(head, cam.matrix_world.col[2].xyz, False))
other = empty("Second camera", bpy.data.cameras.new("persp"))
aim(-60, 21, other, head, d=5)
rig.rebind(s, r, head, other)
verify(r, o, -60, 21)
rig.manual(r, 90, 0)
verify(r, o, 90, 0)
rig.manual(r, -45, 11)
verify(r, o, -45, 11)
rig.manual(r)
verify(r, o, -60, 21)
r["Strength"] = 0.0
r.update_tag()
bpy.context.view_layer.update()
assert not any(o.data.shape_keys.key_blocks["VF." + name].value for name in core.BANDS)
r["Strength"] = 1.0
r.update_tag()
bpy.context.view_layer.update()
q = face("Busy")
p = face("Free")
b = q.data.shape_keys.key_blocks["VF.L45"]
b.value = 0.15
reject(lambda: rig.bind(r, [p, q]))
b.value = 0
b.keyframe_insert("value", frame=1)
reject(lambda: rig.bind(r, [p, q]))
assert not p.data.shape_keys.animation_data
o2 = face("Driven")
o2.data.shape_keys.key_blocks["VF.R45"].driver_add("value")
reject(lambda: rig.bind(r, [o2]))
reject(lambda: rig.new_rig(s, head))
assert rig.unbind(r, [o]) == 6
assert not rig.bound(r)
assert rig.bind(r, [o]) == 6
s.frame_set(5, subframe=0.5)
with tempfile.TemporaryDirectory() as t:
    f = Path(t) / "weights.json"
    assert rig.export_track(s, r, f, 1, 9) == 9
    assert len(json.loads(f.read_text())["frames"]) == 9
    assert s.frame_current == 5 and s.frame_subframe == 0.5
    try:
        rig.export_track(s, r, f, 1, 5)
    except FileExistsError:
        pass
    else:
        raise AssertionError("Overwrite")
    f = Path(t) / "test.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(f))
    bpy.ops.wm.open_mainfile(filepath=str(f), load_ui=False, use_scripts=False)
    s = bpy.context.scene
    r = rig.rigs(s)[0]
    o = s.objects["Plane"]
    head = s.objects["Anchor"]
    verify(r, o, -60, 21)
    aim(40, -9, r[rig.CAMERA], head)
    verify(r, o, 40, -9)
    assert not bpy.app.autoexec_fail
print("PASS ViewForm native", passes, "combinations, no autoexec, save/open, no overwrites")
