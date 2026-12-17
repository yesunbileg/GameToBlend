"""Larger packet counts must still prove every original triangle centroid."""
import unittest

from adapters.blender import material_sampling as swatch
from game_direct_api.library_gate import diagnostic_samples


class StaticSwatchChunks(unittest.TestCase):
    def test_existing_single_grid_and_one_extra_face(self):
        self.assertEqual(diagnostic_samples(16_384), 1_024)
        self.assertEqual(diagnostic_samples(16_385), 964)
        self.assertEqual(list(swatch.swatch_ranges(16_384)), [(0, 16_384)])
        self.assertEqual(list(swatch.swatch_ranges(16_385)), [(0, 16_384), (16_384, 16_385)])

    def test_total_budget_and_no_missing_centroids(self):
        bound = swatch.MAX_SWATCH_TRIANGLES
        ranges = list(swatch.swatch_ranges(bound))
        self.assertEqual(sum(last - first for first, last in ranges), bound)
        self.assertEqual(ranges[-1][1], bound)
        for a, b in zip(ranges, ranges[1:]):
            self.assertEqual(a[1], b[0])
        for wrong in (True, 0, -1, bound + 1):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                diagnostic_samples(wrong)

    def test_aggregation_preserves_last_face_checks(self):
        def report(count, error, chromatic, peak, amin, amax):
            return {
                "uv_centroids": count, "chromatic": chromatic,
                "max_linear_rgb_error": error, "backface_culled": True,
                "sampling": "bilinear_repeat_then_srgb_decode", "tint": [1., 1., 1.],
                "scope": "No lighting or runtime claim.",
                "max_delta_if_decoded_before_filtering": error * 2,
                "emission": {"max_linear_rgb_error": error, "control_peak": peak,
                             "nonzero_centroids": chromatic},
                "ao": {"minimum": amin, "maximum": amax, "power": .5, "samples_per_pixel": 16,
                       "uv1_centroids": count, "uv_sha256": "a" * 64},
            }

        a = report(16_384, 1.e-7, 80, 2., .2, .8)
        b = report(1, 5.e-6, 1, 1.5, .1, .9)
        result = swatch.merge_swatch_reports([(16_384, a), (1, b)])
        self.assertEqual(result["uv_centroids"], 16_385)
        self.assertEqual(result["chromatic"], 81)
        self.assertEqual(result["max_linear_rgb_error"], 5.e-6)
        self.assertEqual(result["max_delta_if_decoded_before_filtering"], 1.e-5)
        self.assertEqual(result["emission"], {"max_linear_rgb_error": 5.e-6, "control_peak": 1.5,
                                             "nonzero_centroids": 81})
        self.assertEqual((result["ao"]["uv1_centroids"], result["ao"]["minimum"], result["ao"]["maximum"]),
                         (16_385, .1, .9))

        raster = dict(raster_error=1.e-6, fixed_error=4.e-6, max_ulp=3,
                      ideal_error=4.e-5, fixed_count=2)
        mixed = dict(b, raster_uv_witness=raster,
                     emission=dict(b["emission"], raster_uv_witness=raster))
        combined = swatch.merge_swatch_reports([(16_384, a), (1, mixed)])
        self.assertEqual(combined["raster_uv_witness"], raster)
        self.assertEqual(combined["emission"]["raster_uv_witness"], raster)
        early = dict(a, max_linear_rgb_error=4.e-6, raster_uv_witness=dict(raster, fixed_count=8))
        self.assertEqual(swatch.merge_swatch_reports([(16_384, early), (1, mixed)])
                         ["raster_uv_witness"]["fixed_count"], 10)
        for invalid_witness in (dict(raster, max_ulp=4), dict(raster, fixed_count=3),
                                dict(raster, fixed_error=9.e-6), dict(raster, ideal_error=1.e-7)):
            with self.subTest(invalid_witness=invalid_witness), self.assertRaises(ValueError):
                swatch.merge_swatch_reports([(16_384, a), (1, dict(mixed, raster_uv_witness=invalid_witness))])
        for invalid in (dict(b, uv_centroids=0), dict(b, max_linear_rgb_error=1.e-5),
                        dict(b, backface_culled=False), dict(b, ao=dict(b["ao"], uv1_centroids=0))):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                swatch.merge_swatch_reports([(16_384, a), (1, invalid)])
