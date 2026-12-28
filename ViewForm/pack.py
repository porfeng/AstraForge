# SPDX-License-Identifier: GPL-3.0-or-later
"""Build a strictly allowlisted install ZIP and source candidate locally."""

import ast
import hashlib
import io
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
RELEASE = "ViewForm-0.1.1"
MODULES = "__init__ core rig ui fields audit".split()
TESTS = "blender_install blender_rig blender_ui isolated_install test_core".split()
SOURCE = [f"src/viewform/{s}.py" for s in MODULES]
TREE = (
    SOURCE
    + [f"tests/{s}.py" for s in TESTS]
    + ["LICENSE", "pack.py", "README.md", "docs/Guide.md", "examples/make_demo.py"]
)


def read(name):
    p = HERE / name
    if p.resolve() != p or not p.is_file():
        raise ValueError(name)
    data = p.read_bytes()
    s = data.decode("utf-8-sig").replace("\r\n", "\n")
    if name.endswith(".py"):
        ast.parse(s, filename=name)
    return s.encode("utf-8")


def make(prefix, entries):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as z:
        for local, arc in sorted(entries):
            info = zipfile.ZipInfo(prefix + arc, date_time=(2026, 1, 1, 0, 0, 0))
            info.external_attr = 0o100644 << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, read(local))
    stream.seek(0)
    with zipfile.ZipFile(stream) as z:
        assert z.testzip() is None
    return stream.getvalue()


def main():
    out = HERE / "dist"
    out.mkdir(exist_ok=True)
    if out.resolve() != out:
        raise ValueError("Use a local dist directory")
    jobs = {
        RELEASE + ".zip": make("", [(k, k[len("src/") :]) for k in SOURCE] + [("LICENSE", "viewform/LICENSE")]),
        RELEASE + "-source.zip": make(RELEASE + "/", [(k, k) for k in TREE]),
    }
    for name, data in jobs.items():
        p = out / name
        if p.resolve() != p or (p.exists() and p.read_bytes() != data):
            raise FileExistsError(
                str(p) + " already exists with different content. Use a clean output directory."
            )
    for name, data in jobs.items():
        p = out / name
        if not p.exists():
            with p.open("xb") as f:
                f.write(data)
        print(hashlib.sha256(data).hexdigest(), name)


if __name__ == "__main__":
    main()
