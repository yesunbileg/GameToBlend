"""Narrow source proof regressions. No actual Source or Blender required."""
import struct
import unittest
from rig_source import influence_rows, path_id


class SourceValidation(unittest.TestCase):
    def test_weights_preserve_native_indices_and_values(self):
        raw = struct.pack('<4f4I', .375, .625, 0, 0, 1, 2, 0, 0)
        self.assertEqual(influence_rows(raw, 1, 3), [[[1, .375], [2, .625]]])

    def test_weights_are_explicit_normalized_finite_unique(self):
        invalid = [
            (.25,.25,0,0,0,1,0,0),
            (1.,0,0,0,3,0,0,0),
            (.375,.625,0,0,2,2,0,0),
            (float("nan"),1,0,0,0,0,0,0),
            (1.125,-.125,0,0,0,1,0,0),
            (0.,0,0,0,0,0,0,0),
        ]
        for row in invalid:
            with self.assertRaises(ValueError):
                influence_rows(struct.pack('<4f4I', *row), 1, 3)
        with self.assertRaises(ValueError):
            influence_rows(b'\0'*31, 1, 3)

    def test_signed_int64_not_numeric_strings_or_floats(self):
        self.assertEqual(path_id(-(1 << 63)), "-9223372036854775808")
        for invalid in (1<<63, -(1<<63)-1, True, 0.0, "1", 0):
            with self.assertRaises(ValueError):
                path_id(invalid)
