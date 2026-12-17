"""The Unity clock, not rounded Blender strip bounds, defines each seam."""
from fractions import Fraction
from struct import pack, unpack
import unittest

from adapters.blender.rig_loop_clock import build_clock, sample_frames


def f32(value):
    return unpack("<f", pack("<f", value))[0]


class RigLoopClock(unittest.TestCase):
    def test_worm_rounding_stays_on_the_source_side_of_every_seam(self):
        stop = 0.8666667342185974
        clock = build_clock(stop, 30, 4)
        self.assertEqual(clock.period, Fraction.from_float(stop) * 30)
        self.assertEqual(clock.seams[0], (27.000001907348633, 27.000003814697266))
        self.assertGreater(clock.local_frame(clock.seams[0][0]), 26)
        self.assertLess(clock.local_frame(clock.seams[0][1]), 1.001)
        for cycle, (before, after) in enumerate(clock.seams, 1):
            self.assertLess(Fraction(before), 1 + cycle * clock.period)
            self.assertGreaterEqual(Fraction(after), 1 + cycle * clock.period)
        frames = sample_frames(clock)
        self.assertEqual(frames, sorted(set(frames)))
        self.assertEqual(len(clock.seams), 4)
        self.assertTrue(all(x in frames for pair in clock.seams for x in pair))
        self.assertTrue(all(f32(x) == x for x, _ in clock.keys))

    def test_exact_seam_restarts_and_prior_discrete_frame_stays_terminal(self):
        clock = build_clock(0.5, 60.0, 2)
        self.assertEqual(clock.local_frame(31.0), 1.0)
        self.assertEqual(clock.local_frame(61.0), 1.0)
        self.assertGreater(clock.local_frame(clock.seams[0][0]), 30.99)
        self.assertEqual([pair[1] for pair in clock.seams], [31.0, 61.0])

    def test_rejects_clock_and_horizon_outside_reviewed_budget(self):
        for values in ((.5, 29.97, 4), (.5, True, 4), (.5, 30, 33),
                       (float("inf"), 30, 4), (0, 30, 4), (50, 60, 4)):
            with self.subTest(values=values), self.assertRaises(ValueError):
                build_clock(*values)
