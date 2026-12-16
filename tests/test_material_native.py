"""No tolerance or precision escapes for the separate native UV witness."""
from copy import deepcopy
import unittest

from adapters.blender import material_ready, material_sampling


class NativeUV(unittest.TestCase):
    def test_native_centroid_recovers_binary32_before_averaging(self):
        points = [(.81, .25), (.96, .75), (.96, .5)]
        actual = material_sampling.native_centers(points, [(0, 1, 2), (0, 0, 0)])
        self.assertEqual(actual, [(.9099999864896139, .5),
                                  (.8100000023841858, .25)])
        self.assertNotEqual(actual[0][0], sum(u for u, v in points)/3)

    def test_all_prefab_centers_bound_in_both_domains(self):
        result = dict(max_linear_rgb_error=5.e-6, uv_centroids=96, native_uv=dict(
            samples_per_pixel=64, uv_centroids=96, obj_rgb_error=1.e-6, decimal_rgb_error=2.e-6,
            stored_rgb_error=4.e-6, source_rgb_error=5.e-6))
        material_ready.verify_prefab_color(result, 96)
        for field in result["native_uv"]:
            invalid = [None, True, -1]
            if field.endswith("_error"):
                invalid.extend([1.e-5, float("nan"), float("inf")])
            elif field == "samples_per_pixel":
                invalid.extend([1, 16, 64.])
            else:
                invalid.extend([95, 97, 96.])
            for value in invalid:
                wrong = deepcopy(result)
                wrong["native_uv"][field] = value
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    material_ready.verify_prefab_color(wrong, 96)
        for key, value in [("native_uv", {}), ("uv_centroids", 95), ("max_linear_rgb_error", 4.e-6)]:
            with self.subTest(field=key), self.assertRaises(ValueError):
                material_ready.verify_prefab_color(dict(result, **{key: value}), 96)

    def test_native_witness_not_interchangeable_with_an_ordinary_slot(self):
        from adapters.blender import export_static as export
        manifest = dict(profile=export.SLOT_PROFILE, source_scope="prefab", material_ids=["a"*64],
                        slots=[{}], mesh=dict(triangles=96))
        packet = {"manifest": manifest}
        report = dict(blend_sha256="b"*64, backface_culled=True, max_linear_rgb_error=5.e-6,
                      uv_centroids=96, chromatic=10)
        slot = dict(report, slot=0, material_id=manifest["material_ids"][0])
        report["slots"] = [slot]
        with self.assertRaises(ValueError):
            export.check_color_proof(packet, report, "b"*64)
        slot["native_uv"] = dict(samples_per_pixel=64, uv_centroids=96,
                                 obj_rgb_error=1.e-6, decimal_rgb_error=2.e-6,
                                 stored_rgb_error=4.e-6, source_rgb_error=5.e-6)
        export.check_color_proof(packet, report, "b"*64)
        del manifest["source_scope"]
        with self.assertRaises(ValueError):
            export.check_color_proof(packet, report, "b"*64)
