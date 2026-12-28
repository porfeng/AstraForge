# SPDX-License-Identifier: GPL-3.0-or-later
"""Run from a regular Python interpreter with the project dependencies."""
import hashlib
import numpy as np
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from astraforge.inspect import cameras  # noqa: E402
from astraforge.projection import project  # noqa: E402
from astraforge.mesh import Mesh, read_json, save_json  # noqa: E402


def test(executable):
    with tempfile.TemporaryDirectory(prefix="af-blender-") as tmp:
        d = Path(tmp)
        env = os.environ.copy()
        env.update(
            BLENDER_USER_RESOURCES=str(d / "profile"),
            TMPDIR=tmp,
            TMP=tmp,
            HOME=tmp,
            USERPROFILE=tmp,
            TEMP=tmp,
            PYTHONDONTWRITEBYTECODE="1",
            OPENBLAS_NUM_THREADS="2",
        )

        def blend(script, *args, src=None, expect=None):
            cmd = [
                executable,
                "--background",
                "--factory-startup",
                "--disable-autoexec",
                "--offline-mode",
                "-t",
                "3",
                "--python-exit-code",
                "8",
            ]
            if src:
                cmd.append(str(d / src))
            cmd += ["-P", str(root / script), "--", *map(str, args)]
            run = subprocess.run(
                cmd,
                cwd=root,
                env=env,
                stderr=subprocess.STDOUT,
                stdout=subprocess.PIPE,
                encoding="utf-8",
                errors="replace",
                timeout=150,
            )
            if expect is not None and run.returncode == 8 and expect in run.stdout:
                print("PASS rejection", expect)
                return
            if (
                run.returncode != 0
                or expect is not None
                or "PASS" not in run.stdout
                and "SOURCE " not in run.stdout
                and "ATTACHED " not in run.stdout
            ):
                raise RuntimeError(run.stdout[-3000:])
            for line in run.stdout.splitlines():
                if line.startswith(("PASS", "SOURCE", "ATTACHED")):
                    print(line)

        def cli(*args):
            subprocess.run(
                [sys.executable, "-B", "-m", "astraforge", *map(str, args)],
                env=env,
                cwd=root,
                stdout=subprocess.DEVNULL,
                check=True,
                timeout=130,
            )

        collision = "blender/contact.py"
        scene = d / "translated.blend"
        blend("tests/check_touch.py", scene)
        digest_contact = hashlib.sha256(scene.read_bytes()).digest()
        args = [
            "--probe",
            "Sheet",
            "--target",
            "Solid",
            "--frames",
            1,
            12,
            24,
            "--clearance",
            0.2,
            "--move",
            -2,
            0,
            0,
            "--out",
            d / "clearance",
        ]
        blend(collision, *args, src=scene)
        checks = read_json(d / "clearance/contact.json")["frames"]
        assert [r["vertices"] for r in checks] == [9] * 3
        assert [r["centers"] for r in checks] == [8] * 3
        assert [r["negative"] for r in checks] == [0, 0, 17]
        assert [r["within_gap"] for r in checks] == [0, 17, 0]
        assert np.allclose([r["minimum"] for r in checks], [1.5, 0.125, -0.5])
        assert np.isclose(checks[0]["first_fraction"], 0.75)
        with np.load(d / "clearance/sample-002.npz", allow_pickle=False) as pack:
            assert np.allclose(pack["point"][:, 0], 5.5)
            assert np.allclose(pack["distance"], -0.5)
            assert np.allclose(pack["target_chord"], 2.0)
            assert np.max(np.abs(pack["tangent"])) < 1e-12
        blend(collision, *args, src=scene, expect="Use a new output")
        assert hashlib.sha256(scene.read_bytes()).digest() == digest_contact
        blend(collision, "--example", "--out", d / "cuff")
        one, two, three = read_json(d / "cuff/contact.json")["frames"]
        assert one["negative"] == one["within_gap"] == one["segments"] == 0
        assert two["negative"] == 0 and two["within_gap"] > 0
        assert three["negative"] > 0 and three["segments"] > 0
        print(
            "PASS evaluated subdivision, parent animation, directed gap, chord, sleeve crossing and source integrity"
        )
        driver = "tests/blender_tools.py"
        tool = "blender/mesh_bridge.py"
        body = "blender/bodylab.py"
        blend(driver, "build", d)
        fixture = "fixture.blend"
        digest = hashlib.sha256((d / fixture).read_bytes()).digest()
        blend(tool, "export", "--object", "Panel", "--out", d / "base.npz", src=fixture)
        cli(
            "inspect",
            d / "base.npz",
            "--out",
            d / "inspect",
            "--views",
            "front",
            "quarter",
            "--size",
            128,
        )
        m = Mesh.read(d / "base.npz")
        views = cameras(m)
        spec = read_json(d / "inspect/recipe.json")
        marks = [
            dict(cam=k, i=4, uv=project(views[k], m.v[4] + [0.03, 0.06, 0.02]).tolist())
            for k in ("front", "quarter")
        ]
        spec.update(limit=0.12, radius=0.44, marks=marks)
        save_json(d / "checked.json", spec)
        cli("fit", d / "base.npz", d / "checked.json", "--out", d / "fit")
        report = read_json(d / "fit/report.json")
        assert not report["warnings"]
        for sub in ["flagged", "stale"]:
            (d / sub).mkdir()
            shutil.copyfile(d / "fit/candidate.npz", d / sub / "candidate.npz")
            r = read_json(d / "fit/report.json")
            if sub == "flagged":
                r["warnings"] = ["Review test"]
            else:
                r["surface"]["before"]["sha256"] = "outdated"
            save_json(d / sub / "report.json", r)
        blend(
            tool,
            "attach",
            "--object",
            "Panel",
            "--fit",
            d / "fit",
            "--out",
            d / "copy.blend",
            src=fixture,
        )
        blend(driver, "verify", d, src="copy.blend")
        blend(
            tool,
            "attach",
            "--object",
            "Panel",
            "--fit",
            d / "fit",
            "--out",
            d / fixture,
            src=fixture,
            expect="Choose a new output",
        )
        config = root / "examples/body.json"
        blend(body, "gauge", "--config", config, "--out", d / "exercises.blend")
        blend(
            body,
            "fit",
            "--armature",
            "Simple",
            "--meshes",
            "Skin",
            "--config",
            config,
            "--out",
            d / "rig.blend",
            src=fixture,
        )
        blend(driver, "verify_body", d, src="rig.blend")
        assert hashlib.sha256((d / fixture).read_bytes()).digest() == digest
        print("PASS input blend unchanged")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("python tests/check_blender.py <blender-executable>")
    test(shutil.which(sys.argv[1]) or str(Path(sys.argv[1]).resolve()))
