# SPDX-License-Identifier: GPL-3.0-or-later
"""Astra Forge Curve Lab. Run as an importable bpy module or load as a Blender add-on."""

import json
import math
import bpy
from mathutils import Vector, Matrix
from mathutils.geometry import interpolate_bezier
from bisect import bisect_right

bl_info = {
    "name": "Astra Forge Curve Lab",
    "author": "porfeng × GPT 6.3 Astra",
    "version": (0, 4, 1),
    "blender": (5, 0, 0),
    "location": "3D View > N > Forge",
    "category": "Object",
}
EPS = 1e-8


def guide(name, points, collection, parent=None):
    """Rows: X,Y,Z, optional width radius, optional tilt in radians, in parent coordinates."""
    if len(points) < 2:
        raise ValueError("A guide needs two or more points")
    curve = bpy.data.curves.new(name, "CURVE")
    curve.dimensions = "3D"
    curve.resolution_u = 16
    spline = curve.splines.new("BEZIER")
    spline.bezier_points.add(len(points) - 1)
    for p, row in zip(spline.bezier_points, points):
        p.co = row[:3]
        p.radius = row[3] if len(row) > 3 else 1.0
        p.tilt = row[4] if len(row) > 4 else 0.0
        p.handle_left_type = p.handle_right_type = "AUTO"
    o = bpy.data.objects.new(name, curve)
    collection.objects.link(o)
    o.parent = parent
    o.hide_render = True
    o.show_in_front = True
    o.color = (0.11, 0.97, 0.87, 1)
    o["af_guide"] = True
    return o


def project_rows(rows, surface, space, indices, offset=0.0, max_distance=1.0e5):
    """Place control points on a surface. Offset and distance use the guide's coordinates."""
    to_surface = surface.matrix_world.inverted() @ space
    back = to_surface.inverted()
    normal_matrix = to_surface.to_3x3().transposed()
    result = list(rows)
    for i in indices:
        p = Vector(rows[i][:3])
        ok, co, n, _ = surface.closest_point_on_mesh(to_surface @ p)
        if not ok or ((back @ co) - p).length > max_distance:
            raise ValueError(f"No nearby surface for point {i}")
        hit = back @ co + (normal_matrix @ n).normalized() * offset
        result[i] = [*hit, *rows[i][3:]]
    return result


def sample(o, count, local):
    if o.type != "CURVE" or len(o.data.splines) != 1:
        raise ValueError("Use a single open Bezier spline per guide")
    s = o.data.splines[0]
    if s.type != "BEZIER" or s.use_cyclic_u:
        raise ValueError("Open Bezier guides only")
    pts = list(s.bezier_points)
    if len(pts) < 2 or not 3 <= count <= 2048:
        raise ValueError("Invalid path or subdivision count")
    a = []
    length = []
    widths = []
    rolls = []
    m = local @ o.matrix_world
    for i, (b, c) in enumerate(zip(pts, pts[1:])):
        line = interpolate_bezier(
            m @ b.co, m @ b.handle_right, m @ c.handle_left, m @ c.co, 33
        )
        for j, p in enumerate(line):
            if j == 0 and i:
                continue
            dist = (p - a[-1]).length if a else 0.0
            if a and dist < EPS:
                continue
            length.append((length[-1] if a else 0.0) + dist)
            a.append(p)
            t = j / 32
            widths.append(b.radius + (c.radius - b.radius) * t)
            rolls.append(b.tilt + (c.tilt - b.tilt) * t)
    if len(a) < 2:
        raise ValueError("Guide has zero length")
    out = []
    for i in range(count):
        d = length[-1] * i / (count - 1)
        j = max(0, min(len(a) - 2, bisect_right(length, d) - 1))
        f = (d - length[j]) / (length[j + 1] - length[j])
        out.append(
            (
                a[j].lerp(a[j + 1], f),
                widths[j] * (1 - f) + widths[j + 1] * f,
                rolls[j] * (1 - f) + rolls[j + 1] * f,
            )
        )
    return out


def section(profile):
    if isinstance(profile, list):
        xy = [tuple(map(float, p)) for p in profile]
    elif profile == "tube":
        xy = [(math.cos(i * math.pi / 8), math.sin(i * math.pi / 8)) for i in range(16)]
    elif profile == "lock":
        xy = [
            (1, 0),
            (0.96, 0.32),
            (0.77, 0.61),
            (0.43, 0.86),
            (0.21, 0.94),
            (0.115, 1),
            (0.06, 0.94),
            (-0.29, 0.88),
            (-0.69, 0.65),
            (-0.93, 0.31),
            (-1, 0),
            (-0.96, -0.30),
            (-0.78, -0.64),
            (-0.46, -0.85),
            (-0.26, -0.91),
            (-0.15, -1),
            (-0.04, -0.96),
            (0.35, -0.86),
            (0.76, -0.62),
            (0.94, -0.28),
        ]
    elif profile == "ribbon":
        xy = [
            (1, 0),
            (0.91, 0.8),
            (0, 1),
            (-0.91, 0.8),
            (-1, 0),
            (-0.91, -0.8),
            (0, -1),
            (0.91, -0.8),
        ]
    else:
        raise ValueError("Unknown profile")
    if not 3 <= len(xy) <= 256 or any(
        len(v) != 2 or not all(map(math.isfinite, v)) for v in xy
    ):
        raise ValueError("Provide 3-256 finite 2D points without repeating the first")
    area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(xy, xy[1:] + xy[:1]))
    if area <= 0:
        raise ValueError("Profile needs counterclockwise winding")
    return xy


def geometry(source, spec):
    n = int(spec.get("steps", 64))
    local = source.matrix_world.inverted()
    a = sample(source, n, local)
    b = None
    if spec.get("other"):
        other = bpy.data.objects.get(spec["other"])
        if not other:
            raise ValueError("Missing second guide")
        b = sample(other, n, local)
        if (a[0][0] - b[0][0]).length + (a[-1][0] - b[-1][0]).length > (
            a[0][0] - b[-1][0]
        ).length + (a[-1][0] - b[0][0]).length:
            b.reverse()
    path = [(p[0] + q[0]) * 0.5 for p, q in zip(a, b)] if b else [p[0] for p in a]
    xy = section(spec.get("profile", "tube"))
    k = len(xy)
    depth = float(spec.get("depth", 1))
    if depth <= 0:
        raise ValueError("Depth must be positive")
    coords = []
    faces = []
    uvs = []
    mids = []
    last = None
    u = Vector(spec.get("axis", (1, 0, 0)))
    colors = spec.get("bands", [0] * k)
    if len(colors) != k:
        raise ValueError("One material index per profile edge")
    for j, p in enumerate(path):
        tangent = path[min(n - 1, j + 1)] - path[max(0, j - 1)]
        if tangent.length < EPS:
            raise ValueError("Zero tangent")
        tangent.normalize()
        if b:
            raw = (b[j][0] - a[j][0]) * 0.5
            w = raw.length
            if w < EPS:
                raise ValueError("The guide rails intersect")
            u = raw.normalized()
        else:
            if last is not None:
                u = last.rotation_difference(tangent) @ u
            u -= tangent * u.dot(tangent)
            if u.length < EPS:
                u = tangent.orthogonal()
            u.normalize()
            w = max(1e-5, a[j][1] * spec.get("radius", 1.0))
        v = tangent.cross(u)
        if v.length < EPS:
            raise ValueError("Guide tangent runs parallel to the cross section")
        v.normalize()
        last = tangent
        # With two rails, their actual positions take priority over single-curve tilt.
        angle = 0.0 if b else a[j][2]
        c, s = math.cos(angle), math.sin(angle)
        x = (u * c + v * s) * w
        y = (-u * s + v * c) * w * depth
        coords.extend(tuple(p + x * h + y * f) for h, f in xy)
        if not j:
            continue
        for i in range(k):
            q = (j - 1) * k + i
            r = (j - 1) * k + (i + 1) % k
            faces.append((q, r, r + k, q + k))
            mids.append(colors[i])
            u0, u1 = i / k, (i + 1) / k
            v0, v1 = (j - 1) / (n - 1), j / (n - 1)
            uvs.extend(((u0, v0), (u1, v0), (u1, v1), (u0, v1)))
    for row in (list(reversed(range(k))), list(range(k))):
        offset = 0 if row[0] else (n - 1) * k
        faces.append(tuple(offset + i for i in row))
        mids.append(0)
        uvs.extend((0.5 + 0.45 * xy[i][0], 0.5 + 0.45 * xy[i][1]) for i in row)
    return coords, faces, mids, uvs


def build(src, spec, collection, materials=()):
    bpy.context.view_layer.update()
    co, faces, colors, uvs = geometry(src, spec)
    if max(colors) >= max(1, len(materials)) or min(colors) < 0:
        raise ValueError("Missing profile material")
    m = bpy.data.meshes.new("Sweep " + src.name)
    m.from_pydata(co, [], faces)
    for mat in materials:
        m.materials.append(mat)
    for f, idx in zip(m.polygons, colors):
        f.material_index = idx
        f.use_smooth = f.index < len(faces) - 2
    tex = m.uv_layers.new(name="Length")
    tex.uv.foreach_set("vector", [v for pair in uvs for v in pair])
    m.update()
    mesh = bpy.data.objects.new("AF / " + src.name, m)
    collection.objects.link(mesh)
    mesh.parent = src
    mesh.matrix_parent_inverse = Matrix.Identity(4)
    mesh["af_recipe"] = json.dumps(spec)
    if spec.get("other"):
        mesh["af_other"] = bpy.data.objects[spec["other"]]
    return mesh


def data_for(o):
    spec = json.loads(o["af_recipe"])
    if o.get("af_other"):
        spec["other"] = o["af_other"].name
    if (
        not o.parent
        or o.mode != "OBJECT"
        or o.library
        or o.data.library
        or not o.data.is_editable
    ):
        raise ValueError("Expected a local object-mode sweep with a guide")
    if o.data.shape_keys or o.data.users != 1:
        raise ValueError("Only single-user outputs without shape keys can be rebuilt")
    co, faces, _, _ = geometry(o.parent, spec)
    if len(co) != len(o.data.vertices) or len(faces) != len(o.data.polygons):
        raise ValueError("Topology changed. Create a new output instead.")
    if any(
        tuple(f.vertices) != tuple(expected)
        for f, expected in zip(o.data.polygons, faces)
    ):
        raise ValueError("Face order or connectivity changed. Make a new sweep.")
    return co


def refresh(objects):
    batch = [(o, data_for(o)) for o in objects]
    for o, co in batch:
        o.data.vertices.foreach_set("co", [v for p in co for v in p])
        o.data.update()
    bpy.context.view_layer.update()
    return len(batch)


def outputs(scene):
    return [o for o in scene.objects if o.type == "MESH" and "af_recipe" in o]


class AF_OT_rebuild(bpy.types.Operator):
    bl_idname = "forge.rebuild"
    bl_label = "刷新引导线网格"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, ctx):
        try:
            picked = list(ctx.selected_objects)
            objs = outputs(ctx.scene)
            group = [
                m
                for m in objs
                if m in picked or m.parent in picked or m.get("af_other") in picked
            ]
            if picked and not group:
                raise ValueError("Select a generated sweep or its guide")
            count = refresh(group or objs)
            self.report({"INFO"}, f"Rebuilt {count} mesh(es)")
            return {"FINISHED"}
        except Exception as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}


class AF_OT_show(bpy.types.Operator):
    bl_idname = "forge.guides"
    bl_label = "显示或隐藏引导线"

    def execute(self, ctx):
        g = [o for o in ctx.view_layer.objects if o.get("af_guide")]
        hide = any(not o.hide_get() for o in g)
        for o in g:
            o.hide_set(hide)
        return {"FINISHED"}


class AF_OT_make(bpy.types.Operator):
    bl_idname = "forge.sweep"
    bl_label = "生成曲线网格"
    bl_options = {"REGISTER", "UNDO"}
    profile: bpy.props.EnumProperty(
        items=[("tube", "圆管", ""), ("ribbon", "扁带", ""), ("lock", "发束", "")]
    )
    radius: bpy.props.FloatProperty(default=0.05, min=0.0001)

    def execute(self, ctx):
        curves = [o for o in ctx.selected_objects if o.type == "CURVE"]
        if not 1 <= len(curves) <= 2:
            self.report({"ERROR"}, "Select one or two open Bezier curves")
            return {"CANCELLED"}
        curves.sort(key=lambda o: o != ctx.active_object)
        spec = dict(
            profile=self.profile,
            radius=self.radius,
            depth={"tube": 1.0, "ribbon": 0.1, "lock": 0.42}[self.profile],
        )
        if len(curves) == 2:
            spec["other"] = curves[1].name
        try:
            build(curves[0], spec, ctx.collection, list(curves[0].data.materials))
        except Exception as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        for o in curves:
            o["af_guide"] = True
        return {"FINISHED"}


class AF_OT_snap(bpy.types.Operator):
    bl_idname = "forge.snap_curve"
    bl_label = "贴合活动网格表面"
    bl_options = {"REGISTER", "UNDO"}
    offset: bpy.props.FloatProperty(default=0.002)
    roots: bpy.props.IntProperty(default=0, min=0, name="前几个控制点（0 为全部）")

    def execute(self, ctx):
        surface = ctx.active_object
        sources = [o for o in ctx.selected_objects if o.type == "CURVE"]
        if not sources or not surface or surface.type != "MESH":
            self.report({"ERROR"}, "Select curves first, then the target mesh last")
            return {"CANCELLED"}
        updates = []
        try:
            for g in sources:
                if g.data.users > 1 or g.data.library:
                    raise ValueError("Use a local single-user curve")
                for s in g.data.splines:
                    if s.type != "BEZIER":
                        raise ValueError("Bezier splines only")
                    rows = [list(p.co) for p in s.bezier_points]
                    n = min(len(rows), self.roots or len(rows))
                    new = project_rows(
                        rows, surface, g.matrix_world, range(n), self.offset
                    )
                    for i in range(n):
                        updates.append(
                            (s.bezier_points[i], Vector(new[i]) - Vector(rows[i]))
                        )
        except Exception as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        for p, d in updates:
            a, b = p.handle_left.copy(), p.handle_right.copy()
            p.co += d
            p.handle_left = a + d
            p.handle_right = b + d
        ctx.view_layer.update()
        return {"FINISHED"}


class AF_PT_curves(bpy.types.Panel):
    bl_idname = "AF_PT_curves"
    bl_label = "Astra Forge · Curve Lab"
    bl_category = "Forge"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"

    def draw(self, ctx):
        box = self.layout
        box.enabled = ctx.mode == "OBJECT"
        box.operator("forge.guides")
        box.operator("forge.rebuild")
        box.operator("forge.snap_curve")
        box.label(text="选一条或两条开放贝塞尔曲线")
        for key, title in [("tube", "圆管"), ("ribbon", "扁带"), ("lock", "发束")]:
            box.operator("forge.sweep", text=title).profile = key


classes = (AF_OT_make, AF_OT_rebuild, AF_OT_show, AF_OT_snap, AF_PT_curves)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)


if __name__ == "__main__":
    register()
