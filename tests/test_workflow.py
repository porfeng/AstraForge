# SPDX-License-Identifier: GPL-3.0-or-later
"""Unittest coverage for the headless path. All inputs are generated here."""
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
import io
import json
import unittest

import numpy as np
from numpy.testing import assert_allclose as near

from astraforge.__main__ import main
from astraforge.mesh import Mesh, read_json
from astraforge.body import heel_pose, parameters, remap
from astraforge.checks import compare, cut, health
from astraforge.constraints import solve
from astraforge.curve_fit import ordered
from astraforge.inspect import cameras, pick, raster
from astraforge.projection import project, displacements
from astraforge.shade_field import paths_sdf
from astraforge.review import review
from astraforge.sail import make_sail, recipe
from astraforge.workflow import demo, inspect_mesh, read_recipe, solve_recipe

ROOT = Path(__file__).resolve().parents[1]


def plate():
    return Mesh(
        [[-1, 0, -1], [1, 0, -1], [1, 0, 1], [-1, 0, 1]], [[0, 1, 2], [2, 3, 0]]
    )


class WorkingFiles(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)

    def test_mesh_identity_roundtrip(self):
        src = make_sail(9, 7)
        for ext in (".npz", ".obj"):
            f = self.path / ("proof" + ext)
            src.write(f)
            self.assertEqual(Mesh.read(f).digest, src.digest)
            with self.assertRaises(FileExistsError):
                src.write(f)
        self.assertNotEqual(src.digest, Mesh(src.v, src.t[::-1]).digest)

    def test_invalid_mesh_and_duplicate_keys(self):
        m = plate()
        for a, b in [
            (m.v, [[0, -1, 2]]),
            (m.v, [[1, 2, 1]]),
            (m.v, [[0, 1, 4]]),
            (m.v, m.t.astype(float)),
            (m.v + np.inf, m.t),
        ]:
            with self.assertRaises(ValueError):
                Mesh(a, b)
        f = self.path / "bad.npz"
        np.savez(f, v=m.v, t=m.t, extra=[0])
        with self.assertRaises(ValueError):
            Mesh.read(f)
        np.savez(f, v=np.array([None], dtype=object), t=m.t)
        with self.assertRaises(ValueError):
            Mesh.read(f)
        f = self.path / "bad.json"
        for data in ['{"i":0,"i":1}', '{"uv":[0,NaN]}']:
            f.write_text(data)
            with self.assertRaises(ValueError):
                read_json(f)

    def test_legacy_obj_indices_reject_quads(self):
        f = self.path / "mesh.obj"
        text = "v -1 0 0\nv 0 0 0\nv 0 1 0\nv 1 1 0\n"
        f.write_text(text + "f -4/1/2 -3/2/3 -2/3/4 # surface\n")
        near(Mesh.read(f).t, [[0, 1, 2]])
        for end in ["f 0 1 2", "f 1 2 3 4", "f -8 2 3"]:
            f.write_text(text + end)
            with self.assertRaises(ValueError):
                Mesh.read(f)

    def test_visible_side_and_pixel_centers(self):
        m = plate()
        two = Mesh(np.vstack([m.v, m.v - [0, 0.5, 0]]), np.vstack([m.t, m.t + 4]))
        out = self.path / "view"
        inspect_mesh(two, out, 80, ("front", "back"))
        h = pick(out / "front.npz", 39, 40)
        self.assertIn(h["i"], range(4, 8))
        self.assertIn(pick(out / "back.npz", 39, 40)["i"], range(4))
        world = np.array(h["barycentric"]) @ two.v[two.t[h["face"]]]
        near(project(cameras(two)["front"], world) * 80, [39.5, 40.5], atol=1e-5)
        for x, y in [(-1, 0), (80, 50), (0, 0)]:
            with self.assertRaises(ValueError):
                pick(out / "front.npz", x, y)
        with self.assertRaises(ValueError):
            raster(m, cameras(m)["side"], 80)
        self.assertEqual(len(list(out.glob("*.png"))), 8)

    def test_demo_keeps_failure_and_an_independent_measurement(self):
        out = self.path / "proof"
        demo(out, 96)
        before = read_json(out / "unshared.json")
        after = read_json(out / "fit/report.json")
        self.assertGreater(before["surface"]["by_index"]["split_copies"], 0)
        self.assertGreater(before["surface"]["by_index"]["flipped_candidates"], 0)
        self.assertLess(before["after_px"]["front"]["max_px"], 1e-6)
        self.assertEqual(after["surface"]["by_index"]["split_copies"], 0)
        self.assertEqual(after["warnings"], [])
        self.assertEqual(after["decision"], "REVIEW")
        self.assertTrue((out / "index.html").is_file())
        r = read_json(out / "curve.json")
        self.assertEqual(r["pins"] + r["after"]["between_count"], r["after"]["points"])
        self.assertLess(r["after"]["between_mean_px"], r["before"]["between_mean_px"])

    def test_editor_contains_no_path_or_fetch(self):
        m = plate()
        out = self.path / "pick"
        status = inspect_mesh(m, out, 64, ("front",))
        self.assertEqual(status["next_step"], "index.html")
        page = (out / "index.html").read_text(encoding="utf8")
        self.assertIn(m.digest, page)
        self.assertNotIn("fetch(", page)
        self.assertNotIn(str(self.path), page)
        self.assertNotIn("__INPUT__", page)
        self.assertTrue((out / "front.npz").is_file())

    def test_review_has_one_camera_and_depth_scale(self):
        from PIL import Image

        m = plate()
        b = Mesh(m.v + [0.15, 0.2, 0], m.t)
        out = self.path / "view"
        actual = review(m, b, out, 96, ("front",))
        self.assertTrue(actual["displacement"])
        j = read_json(out / "comparison.json")
        row = j["views"]["front"]
        near(row["shared_depth_range"], [-0.2, 0])
        near(j["by_index"]["displacement"]["max"], 0.25)
        with Image.open(out / "a-front-depth.png") as a, Image.open(
            out / "b-front-depth.png"
        ) as b:
            self.assertGreater(a.getpixel((48, 48))[0], b.getpixel((48, 48))[0])
        different = self.path / "mismatch"
        r = review(m, Mesh(m.v, m.t[::-1]), different, 64, ("front",))
        self.assertFalse(r["displacement"])
        self.assertFalse((different / "a-front-motion.png").exists())

    def test_cli_refuses_overwrite(self):
        m = plate()
        f = self.path / "a.obj"
        m.write(f)
        args = [
            "section",
            str(f),
            "--center",
            "0",
            "0",
            "0",
            "--normal",
            "0",
            "0",
            "1",
            "--out",
            str(self.path / "sec.json"),
        ]
        with redirect_stdout(io.StringIO()) as printed:
            main(args)
        self.assertEqual(json.loads(printed.getvalue())["segments"], 2)
        prev = Path(args[-1]).read_bytes()
        with self.assertRaises(SystemExit) as error, redirect_stderr(io.StringIO()):
            main(args)
        self.assertEqual(error.exception.code, 2)
        self.assertEqual(Path(args[-1]).read_bytes(), prev)


class Constraints(unittest.TestCase):
    def test_two_rays_and_no_invented_depth(self):
        m = plate()
        views = cameras(m)
        d = np.array([0.06, 0.09, -0.01])
        marks = [
            dict(i=1, cam=k, uv=project(views[k], m.v[1] + d))
            for k in ["front", "quarter"]
        ]
        _, both = displacements(m.v, marks, views, 1.0)
        _, front = displacements(m.v, marks[:1], views, 1.0)
        near(both[0], d, atol=1e-10)
        near(front[0], [0.06, 0, -0.01], atol=1e-10)
        _, partial = displacements(m.v, [dict(marks[0], weight=[0, 1])], views, 1)
        near(partial[0], [0, 0, -0.01], atol=1e-10)

    def test_all_modes_freeze_unpinned_island_and_anchor(self):
        m = plate()
        mesh = Mesh(np.vstack([m.v, m.v + [0, 0.01, 0]]), np.vstack([m.t, m.t + 4]))
        for mode in ("RBF", "ARAP", "HYBRID"):
            d, stats = solve(
                mesh.v, mesh.edges, [0, 2], [[0.1, 0, 0.01], [0, 0, 0]], 4, mode
            )
            near(d[0], [0.1, 0, 0.01])
            near(d[2], 0)
            near(d[4:], 0)
            self.assertGreater(np.linalg.norm(d[1]), 1e-6)
            self.assertEqual(stats["free"], 2)

    def test_recipe_refuses_foreign_inputs(self):
        m = make_sail(12, 10)
        cfg = recipe(m, cameras(m), 128)
        bad = [
            dict(cfg, mesh_sha256="stale"),
            dict(cfg, script="external"),
            dict(cfg, marks=cfg["marks"] * 2),
            dict(cfg, share_coincident="False"),
            dict(cfg, views={"front": np.zeros((3, 4)).tolist()}),
        ]
        for changes in (
            dict(i=True),
            dict(i=len(m.v)),
            dict(uv=[0, 1.5]),
            dict(uv=["0.5", 0.5]),
            dict(weight=[0, 0]),
            dict(weight=[1]),
            dict(weight=True),
        ):
            bad.append(dict(cfg, marks=[dict(cfg["marks"][0], **changes)]))
        for c in bad:
            with self.assertRaises(ValueError):
                read_recipe(m, c)

    def test_clamped_target_is_a_review_warning(self):
        m = make_sail()
        spec = recipe(m, cameras(m), 256)
        after, report = solve_recipe(m, dict(spec, limit=0.001))
        self.assertLessEqual(np.max(np.linalg.norm(after.v - m.v, axis=1)), 0.00100001)
        self.assertIn("Displacement ceiling reached", report["warnings"])
        self.assertEqual(report["solver"]["capped_pins"], 1)
        self.assertGreater(report["after_px"]["front"]["mean_px"], 0)


class Measurements(unittest.TestCase):
    def test_sampling_floor_and_topology_change(self):
        m = plate()
        d = compare(m, m, 1200)
        self.assertGreater(d["mean_two_way"], 0)
        self.assertEqual(d["by_index"]["displacement"]["max"], 0)
        t = Mesh(m.v, m.t[::-1])
        self.assertNotIn("by_index", compare(m, t, 100))
        near(health(m)["surface_area"], 4)
        self.assertEqual(health(m)["boundary_edges"], 4)

    def test_cross_section(self):
        m = plate()
        args = ([0, 0, 0], [0, 0, 2])
        a = np.array(cut(m, *args)["segments"])
        near(a[:, :, 2], 0)
        near(np.linalg.norm(a[:, 1] - a[:, 0], axis=1).sum(), 2)
        self.assertEqual(cut(m, [0, 0, 0], [0, 1, 0])["segments"], [])
        with self.assertRaises(ValueError):
            cut(m, [0, 0, 0], [0, 0, 0])

    def test_distance_band_and_open_chain(self):
        square = [[0, 0], [1, 0], [1, 1], [0, 1]]
        d = paths_sdf([0, 0.5, 1.1, 2], 0.35, [square], band=0.2)
        near(d, [0, -0.2, 0.1, 0.2], atol=1e-5)
        self.assertEqual(ordered([(8, 7), (3, 7), (6, 8)]), [3, 7, 8, 6])
        for e in [[(1, 2), (2, 3), (3, 1)], [(0, 1), (0, 2), (0, 3)], [(0, 1), (2, 3)]]:
            with self.assertRaises(ValueError):
                ordered(e)


class Body(unittest.TestCase):
    def test_landmarks_head_and_shoulders(self):
        cfg = read_json(ROOT / "examples/body.json")
        src, t, dst = parameters(cfg)
        self.assertAlmostEqual(
            (dst["crown"] - dst["floor"]) / (dst["crown"] - dst["chin"]),
            t["head_units"],
        )
        self.assertAlmostEqual(
            dst["chin"] - dst["neck"], src["chin"] - src["neck"] + t["neck_offset"]
        )
        p = np.array(
            [
                [0.18, 0, 1.42],
                [-0.18, 0, 1.42],
                [0.12, 0, 1.10],
                [0.12, 0, 1.74],
                [0.12, 0, 1.84],
            ]
        )
        q = remap(p, cfg)
        near(q[:, 0], [0.192, -0.192, 0.1128, 0.12, 0.12])
        near(q[-1, 2] - q[-2, 2], 0.1)
        self.assertAlmostEqual(
            (dst["knee"] - dst["ankle"]) / (dst["hip"] - dst["ankle"]),
            t["knee_fraction"],
        )
        with self.assertRaises(ValueError):
            parameters(dict(cfg, targets=dict(t, knee_fraction=1)))

    def test_heel_is_not_a_rest_edit(self):
        ankle = np.array([0.0, 0.0, 0.1])
        toe = np.array([0.0, -0.2, 0.0])
        rot, lift = heel_pose(ankle, toe, 17)
        near((ankle + rot @ (toe - ankle))[2] + lift, toe[2], atol=1e-10)
        self.assertGreater(lift, 0)
        near(rot.T @ rot, np.eye(3), atol=1e-10)
        near(ankle, [0, 0, 0.1])
        with self.assertRaises(ValueError):
            heel_pose(ankle, [0, 0.1, 0], 15)


if __name__ == "__main__":
    unittest.main()
