# SPDX-License-Identifier: GPL-3.0-or-later
"""A common 3D map for body points AND rest endpoints of a centered +Z T-pose.

Five calibration groups: stature/neck, shoulder spacing, waist relative
to the hip, shin share of the leg, and an independent foot pose.
"""

import math
import numpy as np

LEVELS = ("floor", "ankle", "knee", "hip", "waist", "shoulder", "neck", "chin", "crown")


def parameters(config):
    if not isinstance(config, dict) or set(config) != {"landmarks", "targets"}:
        raise ValueError("Expected landmarks and targets")
    landmarks, t = config["landmarks"], config["targets"]
    if not isinstance(landmarks, dict) or set(landmarks) != set(LEVELS) | {
        "shoulder_half_span"
    }:
        raise ValueError("Review the base measurements")
    if not isinstance(t, dict) or set(t) != {
        "head_units",
        "neck_offset",
        "shoulder_offset_each",
        "waist_scale",
        "knee_fraction",
        "heel_degrees",
    }:
        raise ValueError("Review the target measurements")
    if not all(
        type(x) in (int, float) and math.isfinite(x)
        for x in [*landmarks.values(), *t.values()]
    ):
        raise ValueError("Expected finite numeric measurements")
    scale = landmarks["crown"] - landmarks["floor"]
    if (
        not all(landmarks[a] < landmarks[b] for a, b in zip(LEVELS, LEVELS[1:]))
        or not 0.03 * scale < landmarks["shoulder_half_span"] < 0.3 * scale
    ):
        raise ValueError("Invalid height landmarks or shoulder spacing")
    if not (
        4.0 < t["head_units"] < 11.0
        and abs(t["neck_offset"]) < 0.03 * scale
        and abs(t["shoulder_offset_each"]) < 0.3 * landmarks["shoulder_half_span"]
        and 0.7 <= t["waist_scale"] <= 1.3
        and 0.34 < t["knee_fraction"] < 0.66
        and 0 <= t["heel_degrees"] <= 40
    ):
        raise ValueError("Targets outside calibration range")
    crown = (
        landmarks["floor"] + (landmarks["crown"] - landmarks["chin"]) * t["head_units"]
    )
    stretch = (
        crown
        - landmarks["floor"]
        - (landmarks["crown"] - landmarks["neck"])
        - t["neck_offset"]
    ) / (landmarks["neck"] - landmarks["floor"])
    if not 0.8 <= stretch <= 1.2:
        raise ValueError("Stature change too large for this base")
    new = {
        k: (landmarks[k] - landmarks["floor"]) * stretch + landmarks["floor"]
        for k in LEVELS
    }
    new["chin"] = crown - (landmarks["crown"] - landmarks["chin"])
    new["crown"] = crown
    new["knee"] = new["ankle"] + t["knee_fraction"] * (new["hip"] - new["ankle"])
    if new["chin"] <= new["neck"] + scale * 0.001:
        raise ValueError("Neck would collapse")
    return landmarks, t, new


def remap(points, config):
    land, target, new = parameters(config)
    p = np.asarray(points, float)
    if p.ndim != 2 or p.shape[1] != 3 or not np.isfinite(p).all():
        raise ValueError("Use an array of finite XYZ points")
    q = p.copy()
    x, _, z = p.T

    def ease(lo, hi, a):
        u = np.clip((a - lo) / (hi - lo), 0.0, 1.0)
        return u * u * (3.0 - 2.0 * u)

    span = land["shoulder_half_span"]
    arm = (
        ease(0.16 * span, span, np.abs(x))
        * ease(land["waist"], land["shoulder"] - 0.4 * span, z)
        * (1 - ease(land["shoulder"], land["chin"], z))
    )
    q[:, 0] += np.sign(x) * target["shoulder_offset_each"] * arm
    waist = ease(land["hip"], land["waist"], z) * (
        1 - ease(land["waist"], land["shoulder"], z)
    )
    q[:, 0] *= 1 + (target["waist_scale"] - 1) * waist
    # Interpolate displacement, not height, so points outside the stations
    # translate instead of flattening at the ends.
    q[:, 2] += np.interp(
        z, [land[k] for k in LEVELS], [new[k] - land[k] for k in LEVELS]
    )
    return q


def heel_pose(ankle, toe, degrees):
    """Rotation around the lateral X axis and the lift to keep the toe at its starting height."""
    ankle, toe = np.asarray(ankle, float), np.asarray(toe, float)
    if (
        ankle.shape != (3,)
        or toe.shape != (3,)
        or not np.isfinite([ankle, toe]).all()
        or not 0 <= degrees <= 40
        or toe[1] >= ankle[1]
    ):
        raise ValueError("Feet must point toward −Y")
    c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    rot = np.array([[1, 0, 0], [0, c, -s], [0, s, c]])
    lift = float(toe[2] - (ankle + rot @ (toe - ankle))[2])
    return rot, lift
