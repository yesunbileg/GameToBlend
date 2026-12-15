"""Synthetic controls for the optional source vs. Cycles character diagnostic."""

import math
import unittest

from examples.rig_source.color_reference import check_samples, inputs


class ColorControls(unittest.TestCase):
    def test_brace_tint_does_not_change_emission(self):
        mat = {
            "kind": "core",
            "colors": {
                "_StandaloneColor": [0.5, 0.125, 0.75, 1.0],
                "_EmisColor": [1.0, 1.0, 1.0, 1.0],
            },
            "floats": {"_EmissiveIntensity": 2.0},
        }
        rgb, emitted = inputs(mat, [1.0, 0.5, 0.25], glow=[0.5, 0.25, 0.125])
        self.assertEqual(rgb, (0.5, 0.0625, 0.1875))
        self.assertEqual(emitted, (1.0, 0.5, 0.25))

    def test_human_uses_local_palette_then_wrap(self):
        mat = {
            "kind": "awake",
            "colors": {"_TintColorHack": [1.0, 0.25, 0.5, 0.25]},
            "floats": {"_LambertWrapHack": 0.5},
        }
        rgb, emitted = inputs(mat, [0.4, 0.8, 0.7], palette=[0.75, 1.0, 0.0, 1.0])
        self.assertEqual(rgb, (0.65, 0.6, 0.5))
        self.assertIsNone(emitted)

    def test_worm_uses_alpha_not_color_for_mask_and_glow_before_wrap(self):
        mat = {
            "kind": "worm",
            "colors": {
                "_TintColorHack": [1.0, 1.0, 1.0, 1.0],
                "_BloodColor": [1.0, 0.5, 0.25, 0.5],
                "_EmisColor": [0.5, 1.0, 0.0, 1.0],
            },
            "floats": {"_LambertWrapHack": 2.0, "_EmissiveIntensity": 2.0},
        }
        rgb, emitted = inputs(mat, [1.0, 0.0, 0.0], glow=[0.5, 2.0, 1.0], mask=[0.0, 1.0, 0.0, 0.5])
        self.assertEqual(rgb, (1.5, 3.0, 0.1))
        self.assertEqual(emitted, (0.5, 4.0, 0.0))

    def test_unverified_values_not_accepted(self):
        for value in (
            [1.0, 1.0, 1.0, 1.0],
            [0.5, 0.5, 0.5, 0.0],
            [0.5, math.nan, 0.5, 1.0],
        ):
            with self.subTest(value=value), self.assertRaises(ValueError):
                check_samples([value], [[0.5, 0.5, 0.5]])
        with self.assertRaises(ValueError):
            check_samples([], [])
