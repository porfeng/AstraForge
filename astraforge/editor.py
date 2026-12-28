# SPDX-License-Identifier: GPL-3.0-or-later
"""Generate a local pin editor next to an inspection, including its private hit maps."""

from base64 import b64encode
from importlib.resources import files
import json
import numpy as np


def _data(values, dtype):
    return b64encode(np.ascontiguousarray(values, dtype=dtype)).decode("ascii")


def marking_page(out, mesh, recipe):
    """No XHR on file URLs. Use only CLI-generated geometry and view names."""
    w, h = recipe["resolution"]
    views = list(recipe["views"])
    # Limit the inline copy. Individual NPZ hit maps still work above this budget.
    if w * h * len(views) + 3 * len(mesh.v) > 10_000_000:
        return False
    maps = {}
    for view in views:
        with np.load(out / (view + ".npz"), allow_pickle=False) as bundle:
            maps[view] = _data(bundle["vertex"], "<i4")
    diag = np.linalg.norm(np.ptp(mesh.v, axis=0))
    payload = dict(
        recipe=recipe, vertices=_data(mesh.v, "<f8"), maps=maps, extent=float(diag)
    )
    doc = (
        files("astraforge")
        .joinpath("templates")
        .joinpath("mark.html")
        .read_text(encoding="utf-8")
    )
    literal = json.dumps(payload, separators=(",", ":"), allow_nan=False).replace(
        "<", "\\u003c"
    )
    with (out / "index.html").open("x", encoding="utf-8", newline="\n") as page:
        page.write(doc.replace("__INPUT__", literal))
    return True
