# SPDX-License-Identifier: GPL-3.0-or-later
"""python tests/isolated_install.py path/to/blender path/to/installation.zip path/to/demo.blend"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path


def main(blender, archive, demo):
    script = Path(__file__).with_name("blender_install.py").resolve()
    with tempfile.TemporaryDirectory(prefix="vf-test-") as folder:
        env = os.environ.copy()
        env.pop("BLENDER_USER_RESOURCES", None)
        for group in ("SCRIPTS", "CONFIG", "DATAFILES", "EXTENSIONS"):
            p = Path(folder) / group.lower()
            p.mkdir()
            env["BLENDER_USER_" + group] = str(p)
        cmd = [
            blender,
            "-b",
            "--factory-startup",
            "--offline-mode",
            "--disable-autoexec",
            "--python-exit-code",
            "4",
            "--python",
            str(script),
            "--",
            str(Path(archive).resolve(strict=True)),
            str(Path(demo).resolve(strict=True)),
            folder,
        ]
        subprocess.run(cmd, env=env, check=True)


if __name__ == "__main__":
    main(*sys.argv[1:])
