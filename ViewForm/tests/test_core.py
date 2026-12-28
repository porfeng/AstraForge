# SPDX-License-Identifier: GPL-3.0-or-later
"""Camera math regression tests. Requires only the Python standard library."""

import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from viewform import core


class TestWeights(unittest.TestCase):
    def test_direction(self):
        for xyz, yaw, pitch in [
            ((1, -1, 0), 45, 0),
            ((0, -1, 1), 0, 45),
            ((0, 0, 0), 0, 0),
            ((0, 0, -1), 0, -90),
        ]:
            self.assertEqual(core.angles(xyz), (yaw, pitch))
        self.assertEqual(core.weights(315, 0), core.weights(-45, 0))
        with self.assertRaises(ValueError):
            core.angles((0, math.inf, 1))

    def test_peaks(self):
        for k, x, y in [
            ("R45", 45, 0),
            ("R70", 70, 0),
            ("L45", -45, 0),
            ("L70", -70, 0),
            ("Up", 0, 33),
            ("Down", 0, -24),
        ]:
            a = core.weights(x, y)
            self.assertEqual(a[k], 1.0)
            self.assertEqual(sum(a.values()), 1.0)
        for x, y in [
            (-180, 16),
            (180, 87),
            (-90, 0),
            (90, 6),
            (0, 0),
            (6, 4),
            (0, -4),
            (45, 90),
            (-45, -82),
        ]:
            self.assertEqual(sum(core.weights(x, y).values()), 0.0)
        self.assertEqual(core.weights(45, 33)["Up"], 1.0)
        self.assertEqual(core.weights(45, 33)["R45"], 1.0)

    def test_restricted_profile(self):
        cases = [
            {"quarter": 3},
            {"up": 82},
            {"pole": 94},
            {"onset": -1},
            {"pitch_onset": True},
            {"down": math.nan},
            {"side": float("inf")},
        ]
        for params in cases:
            with self.assertRaises(ValueError):
                core.Profile(**params)
        for x, y in [(math.nan, 1), (90, 99), (math.inf, 0)]:
            with self.assertRaises(ValueError):
                core.weights(x, y)

    def test_sweep(self):
        for p in [core.DEFAULT, core.Profile(2, 35, 63, 100, 6, 29, 35, 89)]:
            for x in range(181):
                for y in range(-90, 91, 3):
                    right = core.weights(x, y, p)
                    left = core.weights(-x, y, p)
                    self.assertEqual(right["R45"], left["L45"])
                    self.assertEqual(right["R70"], left["L70"])
                    self.assertEqual(right["Up"], left["Up"])
                    self.assertEqual(right["Down"], left["Down"])
                    self.assertTrue(all(0 <= v <= 1 for v in right.values()))
                    self.assertLessEqual(sum(right[k] for k in core.BANDS[:4]), 1.0000001)
                    self.assertLessEqual(right["Up"] + right["Down"], 1.0)
                    self.assertFalse(right["Up"] * right["Down"])
                    self.assertFalse(right["L45"] + right["L70"])
                    if x >= p.release or abs(y) >= p.pole:
                        self.assertFalse(any(right.values()))

    def test_first_derivative(self):
        d = 1.0e-4
        for k in core.BANDS:
            for a in [-180, -90, -70, -45, -6, 0, 6, 45, 70, 90, 180]:
                for y in [0, 13, 36]:
                    def f(x):
                        return core.weights(x, y)[k]
                    self.assertLess(abs(f(a + d) + f(a - d) - 2 * f(a)) / d, 0.0001)
            for a in [-82, -33, -24, -4, 0, 4, 33, 82]:
                for x in [-65, 0, 45]:
                    def f(y):
                        return core.weights(x, y)[k]
                    self.assertLess(abs(f(a + d) + f(a - d) - 2 * f(a)) / d, 0.0001)

    def test_namespace(self):
        self.assertIsNone(core.parse_key("Blink.L"))
        self.assertIsNone(core.expression_link("Smile@L"))
        self.assertEqual(core.parse_key("VF.R45"), ("R45", None))
        self.assertEqual(core.parse_key("VF.R45.Jaw"), ("R45", "Jaw"))
        self.assertEqual(core.parse_key("VF.Down.Eyes@Blink.L"), ("Down", "Eyes"))
        self.assertEqual(core.expression_link("VF.Down.Eyes@Blink.L"), "Blink.L")
        for bad in [
            "VF.",
            "VF.R35",
            "VF.R45.Moth",
            "VF.L70.Nose.extra",
            "VF.Down@",
            "VF.Up@VF.Up",
            "VF.Up@Smile@Wide",
        ]:
            with self.assertRaises(ValueError):
                core.parse_key(bad)


if __name__ == "__main__":
    unittest.main(verbosity=2)
