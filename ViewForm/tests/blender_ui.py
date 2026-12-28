# SPDX-License-Identifier: GPL-3.0-or-later
"""Invoke the shipped operators, including JSON review and evaluated geometry checks."""

import json
import math
import sys
import tempfile
from pathlib import Path

import bpy
import numpy as np

top = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(top / "src"))
import viewform  # noqa: E402
from viewform import audit, fields, rig  # noqa: E402


def reject(cb):
    try:
        cb()
    except (ValueError, RuntimeError, FileExistsError):
        return
    raise AssertionError("Expected failure")


bpy.ops.wm.read_factory_settings(use_empty=True)
s = bpy.context.scene
viewform.register()
viewform.unregister()
viewform.register()


def add(name, d=None):
    o = bpy.data.objects.new(name, d)
    s.collection.objects.link(o)
    return o


def triangle(name):
    m = bpy.data.meshes.new(name)
    m.from_pydata([(-1, 0, 0), (1, 0, 0), (0, 0, 1)], [], [(0, 1, 2)])
    m.update()
    return add(name, m)


def selected(o):
    bpy.ops.object.select_all(action="DESELECT")
    bpy.context.view_layer.objects.active = o
    o.select_set(True)


vf = bpy.ops.viewform
head = add("Pivot")
cam = add("Camera", bpy.data.cameras.new("Camera"))
cam.data.type = "ORTHO"
cam.location = (0, -4, 0)
cam.rotation_euler = (math.pi / 2, 0, 0)
s.camera = cam
bpy.context.view_layer.update()
st = s.viewform
st.head = head
assert vf.setup() == {"FINISHED"}
r = st.controller
assert rig.is_rig(r)
o = triangle("Test")
z = triangle("Unmodified")
bpy.context.view_layer.update()
selected(o)
st.zone = "Eyes"
assert vf.keys("EXEC_DEFAULT") == {"FINISHED"}
assert len(o.data.shape_keys.key_blocks) == 7
assert all(k.value == 0 for k in list(o.data.shape_keys.key_blocks)[1:])
target = o.data.shape_keys.key_blocks["VF.R45.Eyes"]
target.data[2].co.x += 0.18
o.data.update()
reject(lambda: fields.blanks([z, o], ["VF.R45.Eyes"]))
assert not z.data.shape_keys
assert vf.bind() == {"FINISHED"}
assert len(rig.bound(r)) == 6
assert vf.preview(kind="R45") == {"FINISHED"}
assert abs(target.value - 1.0) < 1e-6
assert vf.profile(quarter=34.5, side=63.5) == {"FINISHED"}
assert 0.5 < target.value < 1.0
vf.preview(kind="R45")
assert abs(r["Yaw"] - 34.5) < 0.0001 and abs(target.value - 1.0) < 0.0001
assert vf.profile(quarter=45.0, side=70.0) == {"FINISHED"}
vf.preview(kind="R45")
dup = add("Duplicate", o.data)
reject(lambda: rig.unbind(r, [o]))
assert len(rig.bound(r)) == 6
bpy.data.objects.remove(dup, do_unlink=True)
r["Strength"] = 0.62
r["Eyes"] = 0.5
r.update_tag()
bpy.context.view_layer.update()
assert abs(target.value - 0.31) < 1e-5
vf.bypass()
assert target.value == 0.0
vf.bypass()
assert abs(target.value - 0.31) < 1e-5
with tempfile.TemporaryDirectory() as t:
    base = Path(t)
    geo = base / "geometry.json"
    original = rig.sample(r)
    assert vf.export("EXEC_DEFAULT", geometry=True, filepath=str(geo)) == {"FINISHED"}
    lines = json.loads(geo.read_text())["samples"]
    assert len(lines) == 11
    assert abs(lines[1]["delta_local_max"] - 0.09) < 0.00001, lines[1]
    assert all(rec["flip_candidates"] == 0 for rec in lines)
    assert rig.sample(r) == original
    reject(lambda: audit.write(r, o, geo))
    real = audit.compare

    def bad(*args):
        raise ValueError("Interrupted")

    audit.compare = bad
    reject(lambda: audit.sweep(r, o))
    audit.compare = real
    assert rig.sample(r) == original
    out = base / "weights.json"
    s.frame_start = 2
    s.frame_end = 4
    s.frame_set(3, subframe=0.2)
    assert vf.export("EXEC_DEFAULT", geometry=False, filepath=str(out)) == {"FINISHED"}
    assert len(json.loads(out.read_text())["frames"]) == 3
    assert abs(s.frame_current_final - 3.2) < 1e-5
vf.preview(kind="CAMERA")
assert abs(target.value) < 0.0001
assert vf.bind(remove=True) == {"FINISHED"}
assert not rig.bound(r)
assert "VF.R45.Eyes" in o.data.shape_keys.key_blocks and target.value == 0.0
other = add("Cam B", bpy.data.cameras.new("Cam B"))
other.location = (2, -2, 0)
bpy.context.view_layer.update()
st.camera = other
assert vf.setup(rebind=True) == {"FINISHED"}
assert r[rig.CAMERA] == other and abs(r["Yaw"] - 45) < 0.0001
assert vf.bind() == {"FINISHED"}
# A changed driver cannot be treated as unused or removed accidentally.
keys = o.data.shape_keys
fc = keys.animation_data.drivers.find(target.path_from_id("value"))
prev = fc.driver.expression
fc.driver.expression = "vf_band*0.55"
reject(lambda: rig.bind(r, [o]))
assert rig.unbind(r, [o]) == 5
assert keys.animation_data.drivers.find(target.path_from_id("value")) == fc
fc.driver.expression = prev
assert rig.unbind(r, [o]) == 1
# A shared mesh, a bad field or a bad expression fails before any write.
duplicate = add("Other instance", z.data)
reject(lambda: fields.blanks([z], ["VF.L45"]))
bpy.data.objects.remove(duplicate, do_unlink=True)
reject(lambda: fields.plan(z, lambda o, v: {"VF.L45": v * np.nan}))
reject(lambda: fields.plan(z, lambda o, v: {"VF.Left": v}))
reject(lambda: fields.create({z: {"VF.L45": np.zeros((1, 3))}}))
assert not z.data.shape_keys
# Generate a correction cross-term for a relative expression, test mixed values.
z.shape_key_add(name="Basis", from_mix=False)
smile = z.shape_key_add(name="Smile", from_mix=False)
smile.value = 0.0
smile.data[2].co.z += 0.3


def field(obj, v):
    d = np.zeros_like(v)
    d[:, 0] = 0.25 * v[:, 2]
    return {"VF.R45.Mouth": d}


plan = fields.plan(z, field, ["Smile"])
assert set(plan) == {"VF.R45.Mouth", "VF.R45.Mouth@Smile"}
assert fields.create({z: plan}) == 2
assert rig.bind(r, [z]) == 2
assert rig.bind(r, [z]) == 0
r["Strength"] = 1.0
r["Mouth"] = 1.0
r.update_tag()
rig.manual(r, 45, 0)
for m in [0.0, 0.43, 1.0, 0.91, 0.0]:
    smile.value = m
    bpy.context.view_layer.update()
    data = z.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
    assert abs(data.vertices[2].co.x - 0.25 * (1.0 + m * 0.3)) < 1.0e-5, (m, data.vertices[2].co[:])
assert rig.unbind(r, [z]) == 2
v = np.array([[-1, -1, 0], [1, -1, 0], [0, 1, 0], [-0.3, 0, 1], [0.3, 0, 1], [0, 0.4, 1.5]])
after = v.copy()
after[3:, 2] -= 1.25
hits = audit.compare(v, after, np.array([[0, 1, 2], [3, 4, 5]]))
assert hits["added_pairs"] == 1 and not hits["flip_candidates"]
r.keyframe_insert(data_path=rig.prop("Strength"), frame=1)
reject(lambda: rig.guard_idle(r, ["Strength"]))
viewform.unregister()
print(
    "PASS sidebar operators, A/B, two cameras, cross-term, rollback, foreign driver, evaluated-geometry and track exports"
)
