# SPDX-License-Identifier: GPL-3.0-or-later
"""Strict geometry interchange shared by the CLI and Blender bridge."""

from dataclasses import dataclass
from pathlib import Path
import hashlib
import io
import json
import zipfile

import numpy as np


@dataclass(frozen=True)
class Mesh:
    v: np.ndarray
    t: np.ndarray

    def __post_init__(self):
        v, t = np.asarray(self.v), np.asarray(self.t)
        if (
            v.dtype.kind not in "fiu"
            or v.ndim != 2
            or v.shape[1] != 3
            or not len(v)
            or not np.isfinite(v).all()
        ):
            raise ValueError("Vertices must be a finite, nonempty N × 3 numeric array")
        if t.ndim != 2 or t.shape[1] != 3 or not len(t) or t.dtype.kind not in "iu":
            raise ValueError(
                "Only nonempty triangle arrays with integer indices are supported"
            )
        if (
            (t < 0).any()
            or (t >= len(v)).any()
            or (np.diff(np.sort(t, axis=1), axis=1) == 0).any()
        ):
            raise ValueError("Invalid or repeated triangle index")
        v = np.ascontiguousarray(v, dtype="<f8")
        t = np.ascontiguousarray(t, dtype="<i4")
        if np.max(np.abs(v)) > 1.0e12:
            raise ValueError("Rescale the mesh first")
        object.__setattr__(self, "v", v)
        object.__setattr__(self, "t", t)

    @property
    def digest(self):
        """Include point order, geometry and connectivity, independent of NPZ timestamps."""
        sha = hashlib.sha256()
        for a in (self.v, self.t):
            sha.update(len(a).to_bytes(8, "little"))
            sha.update(memoryview(a))
        return sha.hexdigest()

    @property
    def edges(self):
        e = self.t[:, [[0, 1], [1, 2], [2, 0]]].reshape(-1, 2)
        return np.unique(np.sort(e, axis=1), axis=0)

    def write(self, path):
        path = Path(path)
        if path.suffix.lower() == ".obj":
            with path.open("x", encoding="utf-8", newline="\n") as out:
                for p in self.v:
                    out.write("v %.17g %.17g %.17g\n" % tuple(p))
                for f in self.t + 1:
                    out.write("f %d %d %d\n" % tuple(f))
        elif path.suffix.lower() == ".npz":
            with path.open("xb") as out:
                np.savez_compressed(out, v=self.v, t=self.t)
        else:
            raise ValueError("Use .npz or .obj")

    @classmethod
    def read(cls, path):
        path = Path(path)
        if path.suffix.lower() == ".obj":
            v = []
            t = []
            with path.open(encoding="utf-8-sig") as data:
                for i, line in enumerate(data, 1):
                    parts = line.partition("#")[0].split()
                    if not parts:
                        continue
                    if parts[0] == "v":
                        if len(parts) != 4:
                            raise ValueError(
                                f"Line {i}. Use three coordinates per vertex"
                            )
                        v.append(list(map(float, parts[1:])))
                    elif parts[0] == "f":
                        if len(parts) != 4:
                            raise ValueError(
                                f"Line {i}. Triangulate in the source application first"
                            )
                        ids = [int(s.partition("/")[0]) for s in parts[1:]]
                        if not all(-len(v) <= a <= len(v) and a != 0 for a in ids):
                            raise ValueError(
                                f"Line {i}. Face refers to missing vertices"
                            )
                        t.append([a - 1 if a > 0 else len(v) + a for a in ids])
            return cls(v, t)
        if path.suffix.lower() != ".npz":
            raise ValueError("Use a triangulated OBJ or an NPZ with v,t")
        with zipfile.ZipFile(path) as arc:
            if sorted(arc.namelist()) != ["t.npy", "v.npy"]:
                raise ValueError("Expected exactly v and t")
            if sum(f.file_size for f in arc.infolist()) > 512 * 1024**2:
                raise ValueError("Choose a smaller mesh region")
            return cls(
                *(
                    np.load(io.BytesIO(arc.read(k + ".npy")), allow_pickle=False)
                    for k in ("v", "t")
                )
            )


def save_json(path, obj):
    with Path(path).open("x", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2, allow_nan=False)
        f.write("\n")


def read_json(path):
    def unique(pairs):
        out = {}
        for key, value in pairs:
            if key in out:
                raise ValueError("Duplicate JSON key: " + key)
            out[key] = value
        return out

    def reject(value):
        raise ValueError("Non-finite JSON token " + str(value))

    return json.loads(
        Path(path).read_text(encoding="utf-8-sig"),
        object_pairs_hook=unique,
        parse_constant=reject,
    )


def prepare(path):
    """Refuse an existing directory. No overwrite, append or recursive cleanup."""
    path = Path(path)
    if path.is_symlink() or path.exists():
        raise FileExistsError(f"Use a new output directory: {path}")
    path.mkdir(parents=True, exist_ok=False)
    return path
