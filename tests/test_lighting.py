# SPDX-License-Identifier: GPL-3.0-or-later
"""Use one projection and check that a light change does not move the image."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import numpy as np
from PIL import Image
from astraforge.mesh import read_json
from astraforge.sail import make_sail
from astraforge.lighting import sweep


class LightInspector(unittest.TestCase):
    def test_camera_and_angle_separation(self):
        mesh = make_sail(10, 8)
        with TemporaryDirectory() as base:
            folder = Path(base) / "light"
            info = sweep(mesh, folder, 128, box=(0.2, 0.25, 0.55, 0.5))
            data = read_json(folder / "lights.json")
            self.assertEqual(data["source_sha256"], mesh.digest)
            self.assertEqual(info["lights"], 36)
            self.assertEqual(len(info["selected"]), 3)
            angles = np.asarray([r["toward_light"] for r in data["lights"]])
            np.testing.assert_allclose(np.linalg.norm(angles, axis=1), 1.0)
            picks = angles[info["selected"]]
            self.assertLess(np.max(picks @ picks.T - np.eye(3)), np.cos(np.deg2rad(48)))
            masks = []
            for row in data["lights"]:
                with Image.open(folder / row["file"]) as im:
                    masks.append(np.asarray(im)[:, :, 3])
            for layer in masks[1:]:
                np.testing.assert_array_equal(layer, masks[0])
            self.assertGreater(np.ptp([r["score"] for r in data["lights"]]), 0.03)
            self.assertNotIn(
                "__AF_LIGHT__", (folder / "index.html").read_text(encoding="utf8")
            )
            with self.assertRaises(FileExistsError):
                sweep(mesh, folder, 128)

    def test_flat_and_smoothed(self):
        mesh = make_sail(8, 7)
        with TemporaryDirectory() as base:
            result = []
            for flat in [False, True]:
                d = Path(base) / str(flat)
                sweep(mesh, d, 100, "reverse", flat)
                with Image.open(d / "light-17.png") as im:
                    result.append(np.array(im))
            np.testing.assert_array_equal(result[0][:, :, 3], result[1][:, :, 3])
            self.assertGreater(np.count_nonzero(result[0] != result[1]), 100)

    def test_empty_or_invalid_region_creates_no_output(self):
        with TemporaryDirectory() as base:
            out = Path(base) / "empty"
            for box in (
                (0, 0, 0.005, 0.005),
                (-0.1, 0.2, 0.3, 0.5),
                (0.0, 0.0, 1.2, 1.0),
                (0.0, 0.0, float("nan"), 0.1),
            ):
                with self.assertRaises(ValueError):
                    sweep(make_sail(7, 6), out, 96, box=box)
                self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
