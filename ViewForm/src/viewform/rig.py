# SPDX-License-Identifier: GPL-3.0-or-later
"""Native driver adapter. No global handlers or Python driver functions."""

from __future__ import annotations

import json
import math
from pathlib import Path

import bpy
from mathutils import Vector

from . import core

MARK = "_vf_schema"
SCHEMA = 1
HEAD = "_vf_anchor"
CAMERA = "_vf_camera"
PROFILE = "_vf_profile"
PARAMS = ("Strength", "Horizontal", "Vertical", *core.REGIONS)
YAW, PITCH = "Yaw", "Pitch"


def prop(key):
    return f'["{key}"]'


def is_rig(o):
    return o is not None and o.type == "EMPTY" and o.get(MARK) == SCHEMA


def rigs(scene):
    return [obj for obj in scene.objects if is_rig(obj)]


def _property(obj, key, val, low=0.0, high=1.0, desc=""):
    obj[key] = float(val)
    obj.id_properties_ui(key).update(
        default=float(val), min=float(low), max=float(high), description=desc
    )


def _drive(owner, path, expression, variables):
    """Expressions are deliberately restricted to Blender's simple expression evaluator."""
    if len(expression) > 250:
        raise ValueError("Driver too long")
    f = owner.driver_add(path)
    try:
        d = f.driver
        d.type = "SCRIPTED"
        for tag, (obj, data_path) in variables.items():
            var = d.variables.new()
            var.name = tag
            var.type = "SINGLE_PROP"
            t = var.targets[0]
            if isinstance(obj, bpy.types.Key):
                t.id_type = "KEY"
            t.id = obj
            t.data_path = data_path
        d.expression = expression
        if not d.is_simple_expression or d.expression != expression:
            raise ValueError("Not a supported native expression: " + expression)
        return f
    except Exception:
        owner.driver_remove(path)
        raise


def _sources(r, *pairs):
    return {var: (r, prop(k)) for var, k in pairs}


def _check_frame(head, camera, scene):
    if (
        not head
        or not camera
        or camera.type != "CAMERA"
        or camera.data.type not in ("ORTHO", "PERSP")
    ):
        raise ValueError("Choose a head transform and an orthographic or perspective camera")
    if (
        head == camera
        or is_rig(head)
        or not all(scene.objects.get(o.name) == o for o in (head, camera))
    ):
        raise ValueError("The anchor and camera must be distinct members of this scene")
    for o in (head, camera):
        mat = o.matrix_world.to_3x3()
        if mat.determinant() <= 1e-12 or abs(mat.normalized().determinant() - 1) > 1e-4:
            raise ValueError(
                "Use an orthogonal anchor and camera without reflection, shear or zero scale"
            )


def _wire(r, head, camera, profile):
    # Driver paths for matrices use column then row. A camera looks along local -Z.
    # Read the projection type live so changing a bound camera's lens mode works.
    for i, suffix in enumerate("xyz"):
        vname = "_vf_cam_" + suffix
        _property(r, vname, 0.0, -1e12, 1e12)
        _drive(
            r,
            prop(vname),
            "axis if kind==1 else (cam-origin if kind==0 else 0)",
            {
                "axis": (camera, f"matrix_world[2][{i}]"),
                "kind": (camera, "data.type"),
                "cam": (camera, f"matrix_world[3][{i}]"),
                "origin": (head, f"matrix_world[3][{i}]"),
            },
        )
    for i, suffix in enumerate("xyz"):
        vname = "_vf_local_" + suffix
        _property(r, vname, 0.0, -1e12, 1e12)
        v = _sources(r, *[(k, "_vf_cam_" + k) for k in "xyz"])
        v.update({k: (head, f"matrix_world[{i}][{j}]") for j, k in enumerate("abc")})
        _drive(r, prop(vname), "(x*a+y*b+z*c)/max(1e-12,sqrt(a*a+b*b+c*c))", v)
    for name in (YAW, PITCH):
        extent = 180 if name == YAW else 90
        _property(r, name, 0.0, -extent, extent)
        _property(r, "Set " + name, 0.0, -extent, extent, "Offline angle override")
        v = _sources(
            r, ("mode", "Manual"), ("angle", "Set " + name), *[(k, "_vf_local_" + k) for k in "xyz"]
        )
        calc = "atan2(x,-y)" if name == YAW else "atan2(z,sqrt(x*x+y*y))"
        _drive(
            r, prop(name), f"angle if mode>0.5 else ({calc}*180/pi if x*x+y*y+z*z>=1e-16 else 0)", v
        )
    for k, expr in core.expressions(profile).items():
        _property(r, k, 0.0)
        axis = "Horizontal" if k.endswith(("45", "70")) else "Vertical"
        _drive(
            r,
            prop(k),
            f"min(1,max(0,m))*min(1,max(0,t))*{expr}",
            _sources(r, ("x", YAW), ("y", PITCH), ("m", "Strength"), ("t", axis)),
        )


def set_profile(r, profile):
    """Retune the six native bands as a group. Preserve rig identity and key drivers."""
    if (
        not isinstance(profile, core.Profile)
        or not is_rig(r)
        or not r.is_editable
        or r.library
        or r.override_library
    ):
        raise ValueError("Use a valid profile and editable rig")
    previous = r[PROFILE]
    old = core.expressions(core.Profile(**json.loads(previous)))
    new = core.expressions(profile)
    changes = []
    for k in core.BANDS:
        axis = "Horizontal" if k.endswith(("45", "70")) else "Vertical"
        fc = _find_driver(r, prop(k))
        vars_ = _sources(r, ("x", YAW), ("y", PITCH), ("m", "Strength"), ("t", axis))
        factor = "min(1,max(0,m))*min(1,max(0,t))*"
        expr = factor + new[k]
        if len(expr) > 250 or not _is_ours(fc, r, (factor + old[k], vars_)):
            raise ValueError("Driver modified or expression too long: " + k)
        changes.append((fc, fc.driver.expression, expr))
    try:
        for fc, _, expr in changes:
            fc.driver.expression = expr
            if not fc.driver.is_simple_expression or fc.driver.expression != expr:
                raise ValueError("Not a native expression")
        r[PROFILE] = json.dumps(profile.as_dict())
        r.update_tag()
        bpy.context.view_layer.update()
        if any(not fc.driver.is_valid or not fc.is_valid for fc, _, _ in changes):
            raise ValueError("Band evaluation failed")
    except Exception:
        r[PROFILE] = previous
        for fc, expr, _ in changes:
            fc.driver.expression = expr
        r.update_tag()
        bpy.context.view_layer.update()
        raise


def new_rig(scene, head, camera=None, profile=core.DEFAULT, name="ViewForm"):
    """Use an Empty that moves with the head. The face mesh may have an unrelated origin."""
    camera = camera or scene.camera
    if not isinstance(profile, core.Profile):
        raise ValueError("Invalid profile")
    _check_frame(head, camera, scene)
    if rigs(scene) and any(r.get(HEAD) == head for r in rigs(scene)):
        raise ValueError("Anchor already bound. Reuse its controller.")
    r = bpy.data.objects.new(name, None)
    try:
        scene.collection.objects.link(r)
        r.empty_display_type = "PLAIN_AXES"
        r.empty_display_size = 0.018
        r.hide_render = True
        r.show_name = False
        r[MARK] = SCHEMA
        r[HEAD] = head
        r[CAMERA] = camera
        r[PROFILE] = json.dumps(profile.as_dict())
        for k in PARAMS:
            _property(r, k, 1.0, desc="0 = no contribution, 1 = authored corrective")
        _property(r, "Manual", 0.0, desc="0 = bound camera, 1 = manual angle preview")
        _wire(r, head, camera, profile)
        r.update_tag()
        bpy.context.view_layer.update()
        return r
    except Exception:
        bpy.data.objects.remove(r, do_unlink=True)
        raise


def rebind(scene, r, head, camera):
    """Explicit camera cuts and alternate anchors. Does not touch the target shape keys."""
    if (
        not is_rig(r)
        or scene.objects.get(r.name) != r
        or not r.animation_data
        or not r.is_editable
        or r.library
        or r.override_library
    ):
        raise ValueError("Select an editable ViewForm controller")
    _check_frame(head, camera, scene)
    if any(other != r and other.get(HEAD) == head for other in rigs(scene)):
        raise ValueError("Anchor already in use")
    targets = []
    for f in r.animation_data.drivers:
        cam = f.data_path.startswith('["_vf_cam_')
        local = f.data_path.startswith('["_vf_local_')
        for v in f.driver.variables:
            if cam and v.name in ("axis", "kind", "cam", "origin"):
                targets.append((v.targets[0], head if v.name == "origin" else camera))
            elif local and v.name in ("a", "b", "c"):
                targets.append((v.targets[0], head))
    if len(targets) != 21:
        raise ValueError("Incomplete sensor drivers")
    for target, owner in targets:
        target.id = owner
    r[HEAD] = head
    r[CAMERA] = camera
    r.update_tag()
    bpy.context.view_layer.update()


def guard_idle(r, names):
    if not is_rig(r) or not r.is_editable or r.library or r.override_library:
        raise ValueError("Choose an editable local controller")
    for name in names:
        if (
            name not in r
            or _action_uses(r.animation_data, prop(name))
            or _find_driver(r, prop(name))
        ):
            raise ValueError("Missing or animated channel: " + name)


def manual(r, yaw=None, pitch=None):
    guard_idle(r, ("Manual", "Set Yaw", "Set Pitch"))
    if yaw is None and pitch is None:
        r["Manual"] = 0.0
    else:
        if (
            yaw is None
            or pitch is None
            or not math.isfinite(yaw)
            or not math.isfinite(pitch)
            or abs(pitch) > 90
        ):
            raise ValueError("Need finite yaw and pitch with |pitch| ≤ 90")
        r["Set Yaw"] = float((yaw + 180.0) % 360.0 - 180.0)
        r["Set Pitch"] = float(pitch)
        r["Manual"] = 1.0
    r.update_tag()
    bpy.context.view_layer.update()


def view_angles(anchor, point_or_direction, perspective):
    """Also works with a viewport origin for perspective and inverse view +Z for ortho."""
    v = Vector(point_or_direction)
    m = anchor.matrix_world
    if perspective:
        v -= m.translation
    return core.angles(m.to_3x3().normalized().transposed() @ v)


def _find_driver(keys, path):
    ad = keys.animation_data
    return ad and ad.drivers.find(path)


def _blueprint(r, keys, band, area, expression):
    variables = _sources(r, ("vf_band", band))
    expr = "vf_band"
    if area:
        variables["vf_zone"] = (r, prop(area))
        expr += "*min(1,max(0,vf_zone))"
    if expression:
        block = keys.key_blocks.get(expression)
        if (
            not block
            or block == keys.reference_key
            or block.relative_key != keys.reference_key
            or block.mute
            or block.vertex_group
        ):
            raise ValueError(
                "Use an unmuted, unmasked relative expression on this mesh: " + expression
            )
        variables["vf_pose"] = (keys, block.path_from_id("value"))
        expr += "*min(1,max(0,vf_pose))"
    return expr, variables


def _is_ours(fc, r, expected=None):
    if not fc or fc.driver.type != "SCRIPTED":
        return False
    d = fc.driver
    actual = {
        v.name: (v.targets[0].id, v.targets[0].data_path)
        for v in d.variables
        if v.type == "SINGLE_PROP"
    }
    if expected is not None:
        expr, vars = expected
        return d.expression == expr and actual == vars and len(d.variables) == len(vars)
    if len(d.variables) != len(actual) or not set(actual) <= {"vf_band", "vf_zone", "vf_pose"}:
        return False
    if actual.get("vf_band") not in [(r, prop(k)) for k in core.BANDS]:
        return False
    expr = "vf_band"
    if "vf_zone" in actual:
        if actual["vf_zone"] not in [(r, prop(k)) for k in core.REGIONS]:
            return False
        expr += "*min(1,max(0,vf_zone))"
    if "vf_pose" in actual:
        if actual["vf_pose"][0] != fc.id_data:
            return False
        expr += "*min(1,max(0,vf_pose))"
    return d.expression == expr


def _action_uses(ad, path):
    if not ad:
        return False

    def check(action, slot):
        if not action:
            return False
        if getattr(action, "layers", None) is not None:
            for layer in action.layers:
                for strip in layer.strips:
                    for bag in getattr(strip, "channelbags", ()):
                        if slot and bag.slot != slot:
                            continue
                        if any(fc.data_path == path for fc in bag.fcurves):
                            return True
        return any(fc.data_path == path for fc in getattr(action, "fcurves", ()))

    if check(ad.action, getattr(ad, "action_slot", None)):
        return True
    return any(
        check(getattr(strip, "action", None), getattr(strip, "action_slot", None))
        for tr in ad.nla_tracks
        for strip in tr.strips
    )


def check_mesh(o):
    if (
        o.type != "MESH"
        or o.mode != "OBJECT"
        or not o.is_editable
        or not o.data.is_editable
        or o.data.users != 1
        or o.library
        or o.override_library
    ):
        raise ValueError(o.name + " · select an editable, single-user mesh in Object Mode")
    if o.show_only_shape_key:
        raise ValueError(o.name + " · disable Shape Key Lock")
    keys = o.data.shape_keys
    if keys and (not keys.use_relative or not keys.is_editable):
        raise ValueError(o.name + " · use relative shape keys")


def targets(r, objects):
    """Preflight the entire request. Only observably idle, explicitly named keys are eligible."""
    if not is_rig(r):
        raise ValueError("No controller")
    plans = []
    existing = 0
    for o in dict.fromkeys(objects):
        if o.type != "MESH" or not o.data.shape_keys:
            continue
        keys = o.data.shape_keys
        for block in keys.key_blocks:
            spec = core.parse_key(block.name)
            if spec is None:
                continue
            check_mesh(o)
            if block == keys.reference_key or block.relative_key != keys.reference_key:
                raise ValueError(o.name + " · corrective must be relative to Basis")
            path = block.path_from_id("value")
            fc = _find_driver(keys, path)
            plan = _blueprint(r, keys, *spec, core.expression_link(block.name))
            if _is_ours(fc, r, plan):
                if _action_uses(keys.animation_data, path):
                    raise ValueError("Conflicting action for " + block.name)
                existing += 1
                continue
            if fc or _action_uses(keys.animation_data, path):
                raise ValueError(f"{o.name} / {block.name} · driver or animation already present")
            if block.mute or block.value != 0.0 or block.slider_min > 0.0 or block.slider_max < 1.0:
                raise ValueError(f"{o.name} / {block.name} · unmute, reset value to 0, allow [0,1]")
            plans.append((keys, path, *plan))
    return plans, existing


def bind(r, objects):
    """Fail as a group. Rebinding existing owned drivers is a no-op."""
    plans, existing = targets(r, objects)
    if not plans and not existing:
        raise ValueError("No VF.* corrective keys in selected objects")
    added = []
    try:
        for keys, path, expr, variables in plans:
            _drive(keys, path, expr, variables)
            added.append((keys, path))
        bpy.context.view_layer.update()
        return len(added)
    except Exception:
        for keys, path in reversed(added):
            keys.driver_remove(path)
            keys.path_resolve(path.rsplit(".", 1)[0]).value = 0.0
        raise


def bound(r):
    """Include renamed corrective keys. Do not claim drivers owned by other rigs."""
    pairs = []
    for keys in bpy.data.shape_keys:
        if keys.library or not keys.animation_data:
            continue
        for fc in keys.animation_data.drivers:
            if _is_ours(fc, r) and fc.data_path.endswith(".value"):
                pairs.append((keys, fc))
    return pairs


def unbind(r, objects=None):
    """Restore rest values and keep the authored shapes and the controller."""
    if not is_rig(r):
        raise ValueError("No ViewForm controller")
    mesh_objects = bpy.data.objects if objects is None else objects
    mapping = {o.data.shape_keys: o for o in mesh_objects if o.type == "MESH" and o.data.shape_keys}
    allowed = None if objects is None else set(mapping)
    plan = []
    checked = set()
    for keys, f in bound(r):
        if allowed is not None and keys not in allowed:
            continue
        if keys not in checked:
            if keys not in mapping:
                raise ValueError("Shape key owner unavailable")
            check_mesh(mapping[keys])
            checked.add(keys)
        path = f.data_path
        block = keys.path_resolve(path.rsplit(".", 1)[0])
        if not keys.is_editable or _action_uses(keys.animation_data, path):
            raise ValueError("Cannot edit a linked key or key with an action: " + keys.name)
        plan.append((keys, path, block))
    for keys, path, block in plan:
        keys.driver_remove(path)
        block.value = 0.0
    bpy.context.view_layer.update()
    return len(plan)


def sample(r):
    return {
        k: float(r[k])
        for k in (YAW, PITCH, "Strength", "Horizontal", "Vertical", *core.REGIONS, *core.BANDS)
    }


def export_track(scene, r, filename, start, end):
    """Capture the current action's weight track for review or engine adapters. Never overwrite."""
    if end < start:
        raise ValueError("End frame precedes start")
    if not is_rig(r) or scene.objects.get(r.name) != r:
        raise ValueError("No controller in this scene")
    if Path(filename).exists():
        raise FileExistsError(str(filename))
    frame, subframe = scene.frame_current, scene.frame_subframe
    try:
        rows = []
        for frame_i in range(start, end + 1):
            scene.frame_set(frame_i)
            rows.append(dict(frame=frame_i, **sample(r)))
        doc = dict(
            schema=SCHEMA,
            profile=json.loads(r[PROFILE]),
            units="degrees",
            fps=scene.render.fps / scene.render.fps_base,
            frames=rows,
        )
        payload = json.dumps(doc, ensure_ascii=False, allow_nan=False, indent=2)
        with Path(filename).open("x", encoding="utf8") as f:
            f.write(payload)
    finally:
        scene.frame_set(frame, subframe=subframe)
    return len(rows)
