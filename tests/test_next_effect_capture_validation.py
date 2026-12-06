"""Synthetic timing contracts; not Unity runtime observations."""
import copy
import unittest

from scripts.compare_effect_reference import IncompleteCapture, compare


def capture_with_tiny_step(time=1e-12):
    reference = {
        "engine": "unity",
        "effect": "trail",
        "fixture_id": "synthetic_timing",
        "emitter_motion_id": "linear_motion",
        "seed": 17,
        "coordinate_system": "world_xyz_m",
        "step_seconds": 1e-12,
        "sample_ticks": [0, 1],
        "samples": [
            {"tick": 0, "time_seconds": 0, "items": []},
            {"tick": 1, "time_seconds": time, "items": [
                {"position": [0, 0, 0], "width": 0.15},
                {"position": [1, 0, 0], "width": 0.15},
            ]},
        ],
    }
    candidate = copy.deepcopy(reference)
    candidate["engine"] = "blender"
    return reference, candidate


class CaptureTimingTests(unittest.TestCase):
    def test_rejects_falsely_matching_geometry_at_different_ticks(self):
        reference, candidate = capture_with_tiny_step()
        # One tick early: both rows now claim they were observed at t=0.
        # The old absolute 1ns tolerance accepted this 1ps discrepancy.
        candidate["samples"][1]["time_seconds"] = 0
        with self.assertRaisesRegex(IncompleteCapture, "time_seconds"):
            compare(reference, candidate)

    def test_rejects_adjacent_tick_even_if_times_still_increase(self):
        reference, candidate = capture_with_tiny_step()
        candidate["samples"][1]["time_seconds"] = 2e-12
        with self.assertRaisesRegex(IncompleteCapture, "time_seconds"):
            compare(reference, candidate)

    def test_accepts_tiny_step_and_small_numeric_noise(self):
        reference, candidate = capture_with_tiny_step()
        candidate["samples"][1]["time_seconds"] += 1e-16
        self.assertEqual(compare(reference, candidate), [])
