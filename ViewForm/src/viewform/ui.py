# SPDX-License-Identifier: GPL-3.0-or-later
"""ViewForm sidebar. Manual viewport samples are explicit and reversible."""

import json

import bpy
from bpy.props import (
    BoolProperty,
    EnumProperty,
    FloatProperty,
    PointerProperty,
    StringProperty,
)
from bpy.types import Operator, Panel, PropertyGroup
from bpy_extras.io_utils import ExportHelper

from . import audit, core, fields, rig

LABELS = {
    "Strength": ("总强度", "Strength"),
    "Horizontal": ("水平转向", "Horizontal"),
    "Vertical": ("俯仰", "Vertical"),
    "Eyes": ("眼眶与眉睫", "Eyes"),
    "Mouth": ("口周", "Mouth"),
    "Nose": ("鼻部", "Nose"),
    "Jaw": ("颌面", "Jaw"),
    "Aim": ("视线", "Aim"),
    "Set Yaw": ("水平角 °", "Yaw °"),
    "Set Pitch": ("俯仰角 °", "Pitch °"),
}


def translate(context):
    return (lambda zh, en: en) if context.window_manager.viewform_english else (lambda zh, en: zh)


def pick(context, optional=False):
    s = context.scene
    r = s.viewform.controller
    if not rig.is_rig(r) or s.objects.get(r.name) != r:
        all_ = rig.rigs(s)
        r = all_[0] if len(all_) == 1 else None
    if r is None and not optional:
        raise ValueError(translate(context)("请先选择控制器", "Choose a controller"))
    return r


def _camera(_, obj):
    return obj.type == "CAMERA"


def _controller(_, obj):
    return rig.is_rig(obj)


def _anchor(_, obj):
    return obj.type != "CAMERA" and not rig.is_rig(obj)


def _sync(self, context):
    if rig.is_rig(self.controller):
        self.head = self.controller.get(rig.HEAD)
        self.camera = self.controller.get(rig.CAMERA)


class VF_Settings(PropertyGroup):
    controller: PointerProperty(type=bpy.types.Object, poll=_controller, update=_sync)
    head: PointerProperty(type=bpy.types.Object, poll=_anchor)
    camera: PointerProperty(type=bpy.types.Object, poll=_camera)
    band: EnumProperty(
        items=[("ALL", "6 × VF", "All six bands")] + [(b, b, b) for b in core.BANDS], default="ALL"
    )
    zone: EnumProperty(
        items=[("NONE", "—", "Ungrouped")] + [(b, b, b) for b in core.REGIONS], default="NONE"
    )


class SafeOperator:
    def execute(self, context):
        try:
            msg = self.run(context)
            if msg:
                self.report({"INFO"}, msg)
            return {"FINISHED"}
        except (ValueError, TypeError, RuntimeError, KeyError, OSError, ReferenceError) as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}


class VF_OT_setup(SafeOperator, Operator):
    bl_idname = "viewform.setup"
    bl_label = "ViewForm · Setup"
    bl_description = "Use a transform following the head, with local -Y forward and +Z up"
    bl_options = {"REGISTER", "UNDO"}
    rebind: BoolProperty(default=False)

    def run(self, c):
        s = c.scene
        o = s.viewform
        if self.rebind:
            r = pick(c)
            rig.rebind(s, r, o.head or r.get(rig.HEAD), o.camera or s.camera)
        else:
            r = rig.new_rig(s, o.head, o.camera or s.camera)
        o.controller = r
        return r.name


class VF_OT_keys(SafeOperator, Operator):
    bl_idname = "viewform.keys"
    bl_label = "ViewForm · Add blank keys"
    bl_description = "Add zero-value blank relative keys to selected meshes. Sculpt before binding"
    bl_options = {"REGISTER", "UNDO"}

    def invoke(self, c, event):
        return c.window_manager.invoke_confirm(self, event)

    def run(self, c):
        st = c.scene.viewform
        channels = core.BANDS if st.band == "ALL" else (st.band,)
        suffix = "" if st.zone == "NONE" else "." + st.zone
        n = fields.blanks(c.selected_objects, [core.PREFIX + b + suffix for b in channels])
        return str(n) + translate(c)(" 个空白形态键", " blank shape keys")


class VF_OT_bind(SafeOperator, Operator):
    bl_idname = "viewform.bind"
    bl_label = "ViewForm · Bind / unbind selection"
    bl_description = "Only eligible VF.* shape keys on the selected meshes are affected"
    bl_options = {"REGISTER", "UNDO"}
    remove: BoolProperty(default=False)

    def run(self, c):
        r = pick(c)
        objects = [o for o in c.selected_objects if o.type == "MESH"]
        if not objects:
            raise ValueError(translate(c)("请选择网格", "Select mesh objects"))
        if self.remove:
            n = rig.unbind(r, objects)
            return str(n) + translate(c)(
                " 个驱动已解除，保留形态键", " drivers removed, shape keys retained"
            )
        n = rig.bind(r, objects)
        return str(n) + translate(c)(" 个新驱动", " new drivers")


class VF_OT_bypass(SafeOperator, Operator):
    bl_idname = "viewform.bypass"
    bl_label = "ViewForm · A / B"
    bl_description = "Switch between zero and the last nonzero strength"
    bl_options = {"REGISTER", "UNDO"}

    def run(self, c):
        r = pick(c)
        rig.guard_idle(r, ["Strength"])
        if r["Strength"] > 0.0:
            r["_vf_last_strength"] = float(r["Strength"])
            r["Strength"] = 0.0
        else:
            r["Strength"] = float(r.get("_vf_last_strength", 1.0))
        r.update_tag()
        c.view_layer.update()


class VF_OT_preview(SafeOperator, Operator):
    bl_idname = "viewform.preview"
    bl_label = "ViewForm · Preview"
    bl_description = (
        "Select native camera response, freeze an angle, or sample the active 3D view once"
    )
    bl_options = {"REGISTER", "UNDO"}
    kind: StringProperty(default="CAMERA")

    def run(self, c):
        r = pick(c)
        if self.kind == "CAMERA":
            rig.manual(r)
            return
        if self.kind == "VIEW":
            area = c.space_data
            if not area or area.type != "VIEW_3D" or not r.get(rig.HEAD):
                raise ValueError(
                    translate(c)("需要 3D 视图与头部锚点", "Choose a 3D view and a head anchor")
                )
            rv = area.region_3d
            if area.region_quadviews:
                raise ValueError(translate(c)("请先退出四视图", "Exit Quad View before sampling"))
            inv = rv.view_matrix.inverted()
            perspective = rv.is_perspective
            angles = rig.view_angles(
                r[rig.HEAD], inv.translation if perspective else inv.col[2].xyz, perspective
            )
        else:
            p = core.Profile(**json.loads(r[rig.PROFILE]))
            slots = dict(
                CURRENT=(r["Yaw"], r["Pitch"]),
                Front=(0, 0),
                R45=(p.quarter, 0.0),
                L45=(-p.quarter, 0.0),
                R70=(p.side, 0.0),
                L70=(-p.side, 0.0),
                Up=(0.0, p.up),
                Down=(0.0, -p.down),
            )
            if self.kind not in slots:
                raise ValueError("Invalid preset")
            angles = slots[self.kind]
        rig.manual(r, *angles)


class VF_OT_profile(SafeOperator, Operator):
    bl_idname = "viewform.profile"
    bl_label = "ViewForm · Angle profile"
    bl_description = "Retune the peaks without renaming or replacing the corrective keys"
    bl_options = {"REGISTER", "UNDO"}
    onset: FloatProperty(default=6.0, min=0.0, max=165.0)
    quarter: FloatProperty(default=45.0, min=0.0, max=165.0)
    side: FloatProperty(default=70.0, min=0.0, max=165.0)
    release: FloatProperty(default=90.0, min=0.0, max=165.0)
    pitch_onset: FloatProperty(default=4.0, min=0.0, max=90.0)
    up: FloatProperty(default=33.0, min=0.0, max=90.0)
    down: FloatProperty(default=24.0, min=0.0, max=90.0)
    pole: FloatProperty(default=82.0, min=0.0, max=90.0)

    def invoke(self, c, event):
        r = pick(c)
        for k, v in json.loads(r[rig.PROFILE]).items():
            setattr(self, k, v)
        return c.window_manager.invoke_props_dialog(self, width=360)

    def draw(self, c):
        t = translate(c)
        ui = self.layout
        ui.label(text=t("水平角度 · 从小到大填写", "Yaw · strictly increasing"))
        for k, a, b in [
            ("onset", "正面保护角", "Front dead zone"),
            ("quarter", "第一峰值 (R45 / L45)", "First peak (R45 / L45)"),
            ("side", "第二峰值 (R70 / L70)", "Second peak (R70 / L70)"),
            ("release", "回到零", "Release"),
        ]:
            ui.prop(self, k, text=t(a, b))
        ui.label(text=t("俯仰角度 · 均填正值", "Pitch · enter magnitudes"))
        for k, a, b in [
            ("pitch_onset", "平视保护角", "Level dead zone"),
            ("up", "俯视峰值", "Elevated peak"),
            ("down", "仰视峰值", "Low peak"),
            ("pole", "极点保护角", "Pole cutoff"),
        ]:
            ui.prop(self, k, text=t(a, b))

    def run(self, c):
        values = {k: round(getattr(self, k), 3) for k in core.DEFAULT.as_dict()}
        rig.set_profile(pick(c), core.Profile(**values))


class VF_OT_export(SafeOperator, Operator, ExportHelper):
    bl_idname = "viewform.export"
    bl_label = "ViewForm · Export JSON"
    bl_description = "Write a new JSON file. Existing files are protected"
    filename_ext = ".json"
    filter_glob: StringProperty(default="*.json", options={"HIDDEN"})
    geometry: BoolProperty(default=False, options={"HIDDEN"})

    def invoke(self, c, event):
        self.filepath = bpy.path.abspath(
            "//ViewForm_" + ("geometry" if self.geometry else "track") + ".json"
        )
        c.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def run(self, c):
        r = pick(c)
        s = c.scene
        t = translate(c)
        if self.geometry:
            report = audit.write(r, c.active_object, bpy.path.abspath(self.filepath))
            rows = report["samples"]
            bad = sum(int(x["flip_candidates"] > 0 or x["added_pairs"] > 0) for x in rows)
            if bad:
                self.report({"WARNING"}, str(bad) + t(" 个角度需要复核", " views need review"))
            else:
                return t("未发现新增交叉或翻面候选", "No new intersections or flip candidates")
        else:
            n = rig.export_track(s, r, bpy.path.abspath(self.filepath), s.frame_start, s.frame_end)
            return str(n) + t(" 帧已写入", " frames exported")


def label_slider(ui, r, k, t):
    ui.prop(r, rig.prop(k), text=t(*LABELS[k]), slider=True)


def setup_fields(ui, c, r):
    o = c.scene.viewform
    t = translate(c)
    ui.label(text=t("锚点局部 −Y 朝前，+Z 朝上", "Anchor: −Y front, +Z up"))
    ui.prop(o, "head", text=t("头部锚点", "Head"))
    ui.prop(o, "camera", text=t("相机", "Camera"))
    if not o.camera:
        ui.label(text=t("留空使用场景相机", "Empty uses scene camera"))
    row = ui.row(align=True)
    row.operator("viewform.setup", text=t("新建控制器", "New rig")).rebind = False
    if r:
        row.operator("viewform.setup", text=t("更新绑定", "Rebind")).rebind = True


class Sidebar:
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "ViewForm"


class VF_PT_panel(Sidebar, Panel):
    bl_idname = "VF_PT_panel"
    bl_label = "ViewForm  /  0.1"

    def draw_header(self, c):
        self.layout.prop(c.window_manager, "viewform_english", text="EN", toggle=True)

    def draw(self, c):
        t = translate(c)
        ui = self.layout
        r = pick(c, True)
        ui.prop(c.scene.viewform, "controller", text=t("控制器", "Rig"))
        if not r:
            if len(rig.rigs(c.scene)) > 1:
                ui.label(text=t("上方选择现有控制器", "Pick an existing rig above"))
            setup_fields(ui, c, None)
            return
        if not c.scene.viewform.controller:
            ui.label(text=t("自动选用  ", "Using  ") + r.name)
        if not all(k in r for k in (*rig.PARAMS, *core.BANDS, "Manual", rig.YAW, rig.PITCH)):
            ui.label(
                text=t("控制器不完整，请恢复备份", "Incomplete rig. Restore a backup"), icon="ERROR"
            )
            return
        head, cam = r.get(rig.HEAD), r.get(rig.CAMERA)
        if not head or not cam:
            ui.label(
                text=t("缺少锚点或相机，请更新绑定", "Missing input. Rebind below"), icon="ERROR"
            )
        elif cam.type != "CAMERA" or cam.data.type not in ("ORTHO", "PERSP"):
            ui.label(text=t("请绑定正交或透视相机", "Unsupported projection"), icon="ERROR")
        elif c.scene.camera != cam:
            ui.label(text=t("场景相机与绑定相机不同", "Scene camera differs"), icon="ERROR")
        if cam:
            ui.label(text=cam.name, icon="CAMERA_DATA")
        row = ui.row(align=True)
        on = r["Strength"] > 0.0
        row.operator(
            "viewform.bypass",
            text=t("关掉看原版", "Show original") if on else t("恢复修形", "Restore"),
            icon="HIDE_OFF" if on else "HIDE_ON",
            depress=on,
        )
        label_slider(ui, r, "Strength", t)
        box = ui.box()
        manual = r["Manual"] > 0.5
        row = box.row(align=True)
        row.operator(
            "viewform.preview", text=t("绑定相机", "Camera"), depress=not manual
        ).kind = "CAMERA"
        row.operator(
            "viewform.preview", text=t("固定角度", "Manual"), depress=manual
        ).kind = "CURRENT"
        row = box.row()
        row.alert = manual
        row.label(
            text=("%.1f°   /   %.1f°" % (r["Yaw"], r["Pitch"]))
            + ("   " + t("固定", "Frozen") if manual else "")
        )
        if manual:
            label_slider(box, r, "Set Yaw", t)
            label_slider(box, r, "Set Pitch", t)
            box.label(text=t("固定角度同样影响渲染", "Manual also affects renders"))
        box.operator(
            "viewform.preview", text=t("采样当前视图一次", "Sample viewport once")
        ).kind = "VIEW"
        for line in [("L70", "L45", "Front", "R45", "R70"), ("Up", "Down")]:
            row = box.row(align=True)
            for k in line:
                row.operator("viewform.preview", text="0°" if k == "Front" else k).kind = k
        for k in ("Horizontal", "Vertical"):
            label_slider(ui, r, k, t)
        ui.operator("viewform.profile", text=t("角度阈值与峰值…", "Angle profile…"))
        box = ui.box()
        box.label(text=t("分区 · 仅影响对应后缀", "Regions · matching suffix only"))
        for k in core.REGIONS:
            label_slider(box, r, k, t)
        box = ui.box()
        for a, b in [("L45", "R45"), ("L70", "R70"), ("Up", "Down")]:
            row = box.row(align=True)
            for k in [a, b]:
                row.label(text=f"{k}  {r[k]:.3f}")


class VF_PT_setup(Sidebar, Panel):
    bl_idname = "VF_PT_setup"
    bl_parent_id = "VF_PT_panel"
    bl_label = "Bind  /  形态键"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, c):
        ui = self.layout
        r = pick(c, True)
        t = translate(c)
        if r:
            setup_fields(ui, c, r)
            ui.separator()
        st = c.scene.viewform
        row = ui.row(align=True)
        row.prop(st, "band", text="")
        row.prop(st, "zone", text="")
        ui.operator("viewform.keys", text=t("在所选网格添加空白键", "Add blank keys to selection"))
        ui.label(text=t("雕刻完把值归零，再绑定", "Sculpt, reset to 0, then bind"))
        if r:
            row = ui.row(align=True)
            row.operator("viewform.bind", text=t("绑定所选", "Bind selected")).remove = False
            row.operator("viewform.bind", text=t("只解绑所选", "Unbind selected")).remove = True


class VF_PT_data(Sidebar, Panel):
    bl_idname = "VF_PT_data"
    bl_parent_id = "VF_PT_panel"
    bl_label = "Review  /  验证"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, c):
        ui = self.layout
        t = translate(c)
        ui.enabled = bool(pick(c, True))
        ui.operator(
            "viewform.export", text=t("导出时间轴权重 JSON", "Export timeline JSON")
        ).geometry = False
        ui.separator()
        ui.label(text=t("活动网格 · 11 个视角", "Active mesh · 11 views"))
        ui.label(text=t("当前表情，含可见修改器", "Current pose + visible modifiers"))
        ui.operator(
            "viewform.export", text=t("导出几何检查 JSON", "Export geometry JSON")
        ).geometry = True


CLASSES = (
    VF_Settings,
    VF_OT_setup,
    VF_OT_keys,
    VF_OT_bind,
    VF_OT_bypass,
    VF_OT_preview,
    VF_OT_profile,
    VF_OT_export,
    VF_PT_panel,
    VF_PT_setup,
    VF_PT_data,
)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Scene.viewform = PointerProperty(type=VF_Settings)
    bpy.types.WindowManager.viewform_english = BoolProperty(default=False)


def unregister():
    del bpy.types.WindowManager.viewform_english
    del bpy.types.Scene.viewform
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
