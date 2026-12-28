# ViewForm 0.1.1

**porfeng × GPT 6.3 Astra** · [GPL-3.0-or-later](LICENSE)

Camera-driven corrective shape keys for Blender. This package installs as a legacy add-on. The camera is measured in the head frame. An artist supplies the corrective shapes. Blender evaluates the saved drivers during playback and rendering, even when the add-on has been disabled.

**Status**  Source release. Tested with Blender **5.3.1 on Windows**. Other versions and platforms remain unverified. Licensed under [GPL-3.0-or-later](LICENSE). This source tree contains no character assets.

**中文使用说明**  见 [制作与验证手册](docs/Guide.md)。从磁盘安装 `ViewForm-0.1.1.zip`，打开 3D 视图，按 `N` 进入 ViewForm。面板默认中文，标题栏的 EN 可切换英语。若已有绑定，直接播放即可。新角色需要自己的形态键，空白键本身没有形变。演示用的是独立校准面具。

## Try it without a production asset

1. Run `python pack.py` from this directory. Install `dist/ViewForm-0.1.1.zip` using Blender’s Install from Disk command. Enable ViewForm. Use the smaller installation ZIP, with `viewform/__init__.py` at its root.
2. Generate the example in a **new background process** with the command below. An existing output file is refused. Open the resulting blend. Use the camera view, press Space, and try the A/B button in the ViewForm sidebar. Use a real render to assess colors in your own projects.
3. A manual angle changes the corrective weights without moving the camera. Return to **Camera** before rendering or exporting. Free viewport sampling is a one-time operation. Real-time mode follows the bound camera, including its parents.

~~~sh
blender -b --factory-startup --disable-autoexec --python-exit-code 4 --python examples/make_demo.py -- calibration.blend
~~~

## Bind another asset

Work on a copy. Use an Empty that follows the head with local −Y facing out of the face, +X to the right in frontal screen space, +Z up. Place the pivot near the eyes for perspective. Leave the camera field empty to use the scene camera on creation. A later camera switch requires explicit rebind. Shear, reflections and panorama projection are unsupported.

Create a controller. Select editable, local, single-user meshes. In **Bind**, add a blank key for a desired band, or use an existing relative corrective named `VF.R45.Eyes`. Sculpt at value 1 against the neutral shape and reset to 0. Bind selected. The operator refuses existing action curves and unrelated drivers. Use **Unbind selected** to keep the shapes and remove their owned value drivers. Rebinding the same unmodified targets is safe.

| Name | Role |
| --- | --- |
| `VF.R45`, `VF.L45` | Horizontal first peak, camera on local +X or −X respectively |
| `VF.R70`, `VF.L70` | Second peak, fading back to zero at profile by default |
| `VF.Up`, `VF.Down` | Elevated / low camera |
| `.Eyes`, `.Mouth`, `.Nose`, `.Jaw`, `.Aim` | Optional region suffix, matched by name, no automatic geometry segmentation |
| `@Blink.L` | Optional expression cross term for a relative key on the same mesh |

Names are channel IDs. Peak angles can be retuned without renaming shapes. Horizontal and vertical weights add. Review their combined extremes. Keys outside the namespace are left alone. Keep linked expressions unmuted, unrestricted by vertex groups, relative to Basis, and in the range 0–1. Keep expression names stable while bound. Avoid changing their driver dependencies to create cycles. Remove bindings before sharing mesh data, changing topology or deleting a controller.

## Source map

- `src/viewform/core.py` contains angle conventions, the smooth weight function and native formulas. It has no Blender or NumPy dependency.
- `rig.py` creates controllers, binds native drivers, updates camera references and profiles, and exports frame samples. `fields.py` creates offsets including pose cross terms. Blender includes the NumPy dependency for this path.
- `audit.py` checks the current expression on an evaluated mesh at eleven angles in its local space. It uses a common triangulation for the comparison. It reports non-neighbor intersections and normal reversals as review candidates. It does not test contacts between different meshes. Use a simple skin surface when possible.
- `ui.py` implements the bilingual sidebar. No persistent frame handlers or Python driver namespace are needed.
- `examples/make_demo.py` builds a synthetic calibration object with a Blink key and camera path. Its field is specific to that object.
- `tests` exercises the numerical kernel, Blender dependency graph, operator paths and isolated ZIP installation.

## Verify a clean checkout

Use an empty working folder for the two generated files, or change their names. Pass a full path in place of `blender` if it is not on PATH. The installer test redirects user folders to a disposable location and refuses to proceed if Blender does not honor the redirection.

~~~sh
python tests/test_core.py
blender -b --factory-startup --disable-autoexec --python-exit-code 4 --python tests/blender_rig.py
blender -b --factory-startup --disable-autoexec --python-exit-code 4 --python tests/blender_ui.py
python pack.py
blender -b --factory-startup --disable-autoexec --python-exit-code 4 --python examples/make_demo.py -- calibration.blend
python tests/isolated_install.py blender dist/ViewForm-0.1.1.zip calibration.blend
~~~

The JSON track records the frame, yaw, pitch, strength, axis and region gains and six band weights. Band weights already include global strength and the axis gain. Regional and expression factors must be applied separately. Blender drivers are not portable glTF animations. For fixed shots, bake the actual morph values in the target pipeline. For interactive viewing, port the core and validate it against the same reference samples.

## Maintenance

Keep private presets, character art, Blender files, local paths and diagnostic logs outside the source release. Add synthetic regression fixtures for any new bug. Keep `pack.py` as an explicit allowlist. Review third-party terms and rerun clean installation tests for each release. No upload step is provided.
