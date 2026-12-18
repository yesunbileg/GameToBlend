"""Precision witness checks for static material CPU swatches."""
import unittest

from adapters.blender.swatch_precision import raster_coordinates, verify_raster_witness


class SwatchPrecision(unittest.TestCase):
    def test_accepts_one_ulp_and_preserves_known_sign(self):
        coordinates, ulp = raster_coordinates([(-.75, .5)], [(.7499999403953552, .5)])
        self.assertEqual(ulp, 1)
        self.assertEqual(coordinates, [(-.7499999403953552, .5)])

    def test_rejects_larger_drift_and_nonfinite_probe(self):
        for uv in ((.749, .5), (float("nan"), .5), (-.75, .5)):
            with self.subTest(uv=uv), self.assertRaises(ValueError):
                raster_coordinates([(-.75, .5)], [uv])

    def test_rejects_missing_one_of_the_two_strict_witnesses(self):
        row = dict(max_linear_rgb_error=9e-6,
                   raster_uv_witness=dict(raster_error=9e-6, fixed_error=8e-6,
                                          ideal_error=2e-5, max_ulp=1, fixed_count=1))
        verify_raster_witness(row, 16, True)
        for change in (dict(raster_error=1e-5), dict(fixed_error=1e-5),
                       dict(ideal_error=9e-6), dict(max_ulp=4), dict(fixed_count=18)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                verify_raster_witness(row | {"raster_uv_witness": row["raster_uv_witness"] | change}, 16, True)
        with self.assertRaises(ValueError):
            verify_raster_witness(row, 16, False)

    def test_applies_exact_coordinate_budget_per_tile(self):
        row = dict(max_linear_rgb_error=8e-6,
                   raster_uv_witness=dict(raster_error=8e-6, fixed_error=7e-6,
                                          ideal_error=2e-5, max_ulp=2, fixed_count=130))
        with self.assertRaises(ValueError):
            verify_raster_witness(row, 16_384, True)
        verify_raster_witness(row, 16_385, True)
        with self.assertRaises(ValueError):
            verify_raster_witness(row | {"raster_uv_witness": row["raster_uv_witness"]
                                         | {"fixed_count": 131}}, 16_385, True)
