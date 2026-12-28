# SPDX-License-Identifier: GPL-3.0-or-later
"""Authoring helpers for Blender, independent of any particular face or topology."""

import numpy as np

from . import core, rig


def coordinates(seq):
    a = np.empty((len(seq), 3), dtype=np.float32)
    seq.foreach_get("co", a.ravel())
    return a.astype(np.float64)


def basis(o):
    keys = o.data.shape_keys
    return coordinates(keys.reference_key.data if keys else o.data.vertices)


def _checked(data, n):
    a = np.asarray(data, dtype=np.float64)
    if a.shape != (n, 3) or not np.isfinite(a).all() or np.max(np.abs(a), initial=0.0) > 1.0e12:
        raise ValueError("Expected a finite N×3 mesh-local array")
    return a


def _response(o, x, field):
    result = {}
    for name, delta in field(o, x.copy()).items():
        if not core.parse_key(name) or core.expression_link(name):
            raise ValueError("The offset field must return plain VF.* channels")
        result[name] = _checked(delta, len(x)).copy()
    return result


def plan(o, field, expressions=(), reference=None, tolerance=1.0e-7):
    """Sample a local displacement field at the neutral and individual posed surfaces.

    field(object, Nx3 local coordinates) -> {VF channel name: Nx3 local offset}.
    reference can include permanent proportions. Expression offsets are applied on top.
    The cross term D(P + E) - D(P) is exact at either endpoint of a single expression.
    Combined expressions and nonlinear regions still require geometric tests.
    """
    rig.check_mesh(o)
    if not np.isfinite(tolerance) or tolerance < 0.0:
        raise ValueError("Tolerance must be finite and non-negative")
    b = basis(o)
    x = b if reference is None else _checked(reference, len(b))
    if not len(x):
        raise ValueError("An empty mesh has no surface")
    base = _response(o, x, field)
    streams = base.copy()
    for n in dict.fromkeys(expressions):
        if not n or "@" in n or n.startswith(core.PREFIX):
            raise ValueError("Invalid expression name: " + n)
        keys = o.data.shape_keys
        k = keys and keys.key_blocks.get(n)
        if (
            not k
            or k == keys.reference_key
            or k.relative_key != keys.reference_key
            or k.vertex_group
            or k.mute
        ):
            raise ValueError("Invalid expression: " + n)
        response = _response(o, x + coordinates(k.data) - b, field)
        if set(response) != set(base):
            raise ValueError("The field changed its channels across poses")
        for label in base:
            streams[label + "@" + n] = response[label] - base[label]
    return {name: a for name, a in streams.items() if np.linalg.norm(a, axis=1).max() > tolerance}


def create(plans):
    """Add offsets relative to Basis, never overwrite. Roll back newly created keys on failure."""
    staged = []
    for o, streams in plans.items():
        if not streams:
            continue
        rig.check_mesh(o)
        b = basis(o)
        keys = o.data.shape_keys
        if not len(b):
            raise ValueError("Empty mesh: " + o.name)
        items = []
        for name, d in streams.items():
            if not core.parse_key(name) or len(name.encode("utf8")) > 63 or "\0" in name:
                raise ValueError("Invalid or long shape key name: " + name)
            if keys and name in keys.key_blocks:
                raise ValueError(o.name + " already has " + name)
            expr = core.expression_link(name)
            if expr and (
                not keys
                or not keys.key_blocks.get(expr)
                or keys.key_blocks[expr] == keys.reference_key
            ):
                raise ValueError("Missing expression: " + expr)
            co = _checked(b + _checked(d, len(b)), len(b))
            items.append((name, np.ascontiguousarray(co, dtype=np.float32).ravel()))
        staged.append((o, items, o.active_shape_key_index))
    created = []
    n = 0
    try:
        for o, items, _ in staged:
            if not o.data.shape_keys:
                created.append((o, o.shape_key_add(name="Basis", from_mix=False)))
            for name, data in items:
                k = o.shape_key_add(name=name, from_mix=False)
                created.append((o, k))
                if k.name != name:
                    raise ValueError("Shape key renamed: " + name)
                k.relative_key = o.data.shape_keys.reference_key
                k.value = 0.0
                k.data.foreach_set("co", data)
                n += 1
            o.data.update()
        return n
    except Exception:
        for o, k in reversed(created):
            o.shape_key_remove(k)
        raise
    finally:
        for o, _, index in staged:
            if o.data.shape_keys:
                o.active_shape_key_index = index


def blanks(objects, names):
    """Make explicitly requested blank keys for manual sculpting."""
    objects = list(dict.fromkeys(o for o in objects if o.type == "MESH"))
    names = list(dict.fromkeys(names))
    if not objects or not names:
        raise ValueError("Select one or more mesh objects and a channel")
    return create({o: dict.fromkeys(names, np.zeros((len(o.data.vertices), 3))) for o in objects})
