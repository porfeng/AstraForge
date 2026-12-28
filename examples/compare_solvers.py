# SPDX-License-Identifier: GPL-3.0-or-later
"""Six controlled runs on one synthetic fan. No file input or Blender required."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from astraforge.inspect import cameras  # noqa: E402
from astraforge.sail import make_sail, recipe  # noqa: E402
from astraforge.workflow import solve_recipe  # noqa: E402


def compare_modes():
    mesh = make_sail()
    base = recipe(mesh, cameras(mesh), 420)
    for shared in (False, True):
        for mode in ("HYBRID", "RBF", "ARAP"):
            spec = dict(base, share_coincident=shared, mode=mode)
            _, report = solve_recipe(mesh, spec)
            metrics = report["surface"]["by_index"]
            yield (
                mode,
                shared,
                max(a["max_px"] for a in report["after_px"].values()),
                metrics["split_copies"],
                metrics["flipped_candidates"],
            )


if __name__ == "__main__":
    print("mode    shared   peak_error_px    splits   normal_turns")
    for mode, shared, error, splits, turns in compare_modes():
        print(f"{mode:7} {str(shared):7} {error:13.6f} {splits:9} {turns:14}")
