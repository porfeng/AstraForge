# SPDX-License-Identifier: GPL-3.0-or-later
"""Isolated install test. The caller must set up disposable Blender user folders."""

import sys
from pathlib import Path

import addon_utils
import bpy

args = sys.argv[sys.argv.index("--") + 1 :]
archive = Path(args[0]).resolve(strict=True)
demo = Path(args[1]).resolve(strict=True)
sandbox = Path(args[2]).resolve(strict=True)
for name in ("SCRIPTS", "CONFIG", "EXTENSIONS"):
    p = Path(bpy.utils.user_resource(name)).resolve()
    print(name, p, flush=True)
    if p == sandbox or not p.is_relative_to(sandbox):
        raise RuntimeError("Requires disposable user paths")
if bpy.data.filepath or not bpy.app.background:
    raise RuntimeError("Use a disposable background process")
assert "viewform" not in sys.modules
bpy.context.preferences.use_preferences_save = False
result = bpy.ops.preferences.addon_install(filepath=str(archive), overwrite=False)
print("INSTALL", result)
assert result == {"FINISHED"}
addon_utils.modules_refresh()
m = addon_utils.enable("viewform", default_set=False, persistent=True)
assert m and Path(m.__file__).resolve().is_relative_to(sandbox)
bpy.ops.wm.open_mainfile(filepath=str(demo), load_ui=False, use_scripts=False)
s = bpy.context.scene
r = m.rig.rigs(s)[0]
assert not bpy.app.autoexec_fail
print("N PANEL", hasattr(bpy.types, "VF_PT_panel"))
assert hasattr(bpy.types, "VF_PT_panel")
assert bpy.ops.viewform.bypass() == {"FINISHED"} and r["Strength"] == 0.0
assert bpy.ops.viewform.bypass() == {"FINISHED"} and r["Strength"] == 1.0
area = next(a for a in bpy.context.screen.areas if a.type == "VIEW_3D")
with bpy.context.temp_override(area=area):
    assert bpy.ops.viewform.preview(kind="VIEW") == {"FINISHED"}
    assert r["Manual"] == 1.0
    assert bpy.ops.viewform.preview(kind="CAMERA") == {"FINISHED"}
    assert r["Manual"] == 0.0
m.rig.manual(r, 45, 0)
assert abs(r["R45"] - 1.0) < 1.0e-5
m.rig.manual(r)
addon_utils.disable("viewform", default_set=False)
assert not hasattr(bpy.types, "VF_PT_panel")
for f in [1, 35, 38, 60, 95]:
    s.frame_set(f)
    assert all(fc.driver.is_valid for fc in r.animation_data.drivers)
print("PASS install from ZIP, sidebar operator in 3D view, disable, native playback")
