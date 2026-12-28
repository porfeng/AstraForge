# SPDX-License-Identifier: GPL-3.0-or-later
"""View-dependent corrective weights. Pure Python. Units: degrees, local +X right, -Y front, +Z up."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import asdict, dataclass

BANDS = ("R45", "L45", "R70", "L70", "Up", "Down")
REGIONS = ("Eyes", "Mouth", "Jaw", "Nose", "Aim")
PREFIX = "VF."


@dataclass(frozen=True)
class Profile:
    """Angle knots. R45 etc. are stable channel IDs even with retuned peaks."""

    onset: float = 6.0
    quarter: float = 45.0
    side: float = 70.0
    release: float = 90.0
    pitch_onset: float = 4.0
    up: float = 33.0
    down: float = 24.0
    pole: float = 82.0

    def __post_init__(self):
        for f in asdict(self).values():
            if type(f) not in (int, float) or not math.isfinite(f):
                raise ValueError("Knots must be finite numbers")
        if not 0 <= self.onset < self.quarter < self.side < self.release <= 165:
            raise ValueError("Require 0 ≤ onset < quarter < side < release ≤ 165")
        if (
            not 0
            <= self.pitch_onset
            < min(self.up, self.down)
            <= max(self.up, self.down)
            < self.pole
            <= 90
        ):
            raise ValueError("Require 0 ≤ pitch_onset < both pitch peaks < pole ≤ 90")

    def as_dict(self):
        return asdict(self)


DEFAULT = Profile()


def parse_key(name: str):
    """Unknown keys outside the namespace are ignored. Reject typos inside it."""
    if not name.startswith(PREFIX):
        return None
    root, sep, expr = name[len(PREFIX) :].partition("@")
    if sep and (not expr.strip() or "@" in expr or expr.startswith(PREFIX)):
        raise ValueError(f"Invalid expression suffix {name!r}")
    tokens = root.split(".")
    if len(tokens) in (1, 2) and tokens[0] in BANDS:
        if len(tokens) == 1:
            return tokens[0], None
        if tokens[1] in REGIONS:
            return tuple(tokens)
    raise ValueError(f"Unknown corrective key {name!r}")


def expression_link(name: str):
    """An optional @Smile suffix designates a cross-term on the same mesh."""
    if parse_key(name) is None:
        return None
    return name.partition("@")[2] or None


def angles(direction: Sequence[float]):
    """Direction points from the head toward the camera, expressed in the head frame."""
    x, y, z = direction
    if not all(math.isfinite(a) for a in (x, y, z)):
        raise ValueError("Non-finite camera direction")
    if math.hypot(x, y, z) < 1.0e-8:
        return 0.0, 0.0
    r = math.hypot(x, y)
    return math.degrees(math.atan2(x, -y)) if r else 0.0, math.degrees(math.atan2(z, r))


def weights(yaw: float, pitch: float, profile: Profile = DEFAULT):
    """All transitions are C1. A missing channel contributes zero, never a guessed shape."""
    if not math.isfinite(yaw) or not math.isfinite(pitch) or abs(pitch) > 90:
        raise ValueError("Invalid camera angles")
    yaw = (yaw + 180.0) % 360.0 - 180.0
    p = profile

    def ease(lo, hi, x):
        u = min(1.0, max(0.0, (x - lo) / (hi - lo)))
        return u * u * (3.0 - 2.0 * u)

    a = abs(yaw)
    b = abs(pitch)
    turn = ease(p.quarter, p.side, a)
    h = 1.0 - ease(max(p.up, p.down), p.pole, b)
    v = 1.0 - ease(p.quarter, p.release, a)
    peak = p.up if pitch >= 0 else p.down
    out = dict.fromkeys(BANDS, 0.0)
    side = "R" if yaw >= 0 else "L"
    out[side + "45"] = h * ease(p.onset, p.quarter, a) * (1.0 - turn)
    out[side + "70"] = h * turn * (1.0 - ease(p.side, p.release, a))
    out["Up" if pitch >= 0 else "Down"] = (
        v * ease(p.pitch_onset, peak, b) * (1.0 - ease(peak, p.pole, b))
    )
    return out


def expressions(p: Profile = DEFAULT):
    """Native Blender simple expressions. Inputs x, y are yaw, pitch in degrees."""

    def s(a, b, t):
        return f"smoothstep({a},{b},{t})"

    def bell(a, b, c, t):
        return f"{s(a, b, t)}*(1-{s(b, c, t)})"

    h = f"(1-{s(max(p.up, p.down), p.pole, 'abs(y)')})"
    v = f"(1-{s(p.quarter, p.release, 'abs(x)')})"
    result = {}
    for side, t in (("R", "x"), ("L", "-x")):
        result[side + "45"] = h + "*" + bell(p.onset, p.quarter, p.side, t)
        result[side + "70"] = h + "*" + bell(p.quarter, p.side, p.release, t)
    result["Up"] = v + "*" + bell(p.pitch_onset, p.up, p.pole, "y")
    result["Down"] = v + "*" + bell(p.pitch_onset, p.down, p.pole, "-y")
    return result
