"""Order, coverage and negative controls for the offline census."""
from copy import deepcopy
import unittest

from examples.material_pilot import placement_v2 as review
from game_direct_api import dots


class OrderedPlacements(unittest.TestCase):
    def setUp(self):
        scope = dict(game_id="wz2", build_id=review.BUILD, member="A", source_sha256="a"*64)

        def identity(n):
            return dots.asset_id(dict(scope, path_id=str(n)))

        self.rows = [
            dict(scope, schema="gdatb.transform.v1", instance_id=identity(2), path_id="2"),
            dict(scope, schema="gdatb.scene.v1", renderer_id=identity(3), renderer_path_id="3",
                 owner_id=identity(1), path_id="1", instance_id=identity(2), transform_path_id="2",
                 mesh_id="c"*64, material_ids=["f"*64, "e"*64, "f"*64], submeshes=3, flags=[], runtime_verified=False,
                 shader_sha256=["d"*64, "b"*64, "d"*64]),
            dict(scope, schema="gdatb.scene_summary.v1", renderer_count=1, transforms=1, verified_sources=77,
                 runtime_verified=False, duplicates=0, missing=0, resolved=1, unowned_renderers=0, owners=1),
        ]
        self.materials = {"e"*64: dict(material_id="e"*64, shader_sha256="b"*64, shader_kind="shader",
                                        recipe=None, reason="unreviewed_shader_hash"),
                          "f"*64: dict(material_id="f"*64, shader_sha256="d"*64, shader_kind="shader",
                                        recipe="wzdiffuse-v1", reason="metadata_only")}

    def test_repeated_slots_and_incomplete_renderer(self):
        result = review.placements(self.rows, self.materials)
        self.assertEqual(result["references"], 3)
        self.assertEqual(result["counts"]["f"*64], {0: 1, 2: 1})
        multi, = result["multiple"]
        self.assertEqual(multi["blocked_slots"], [1])
        self.assertEqual(multi["status"], "HOLD")

    def test_swapped_hash_missing_summary_duplicate_and_missing_id(self):
        bad = deepcopy(self.rows)
        bad[1]["shader_sha256"][:2] = reversed(bad[1]["shader_sha256"][:2])
        for item in (bad, self.rows[:-1], self.rows + self.rows[:1], self.rows[1:],
                     [self.rows[0], dict(self.rows[1], material_ids=[None]), self.rows[2]]):
            with self.assertRaises(ValueError):
                review.placements(item, self.materials)

    def test_optional_uv_sidecar_is_validated_and_counted(self):
        summary = dict(self.rows[-1], uv1_requested=True, uv1_meshes=1)
        uv = dict(schema="gdatb.uv.v1", game_id="wz2", build_id=review.BUILD,
                  member="A", source_sha256="a"*64, mesh_id="c"*64, payload_sha256="2"*64,
                  vertices=1, layer=1, uv=[[.5, 1.]])
        result = review.placements([self.rows[0], uv, self.rows[1], summary], self.materials)
        self.assertEqual(result["uv1_sidecars"], 1)
        for sidecars in ([], [uv, uv], [dict(uv, uv=[[1.]])]):
            with self.assertRaises(ValueError):
                review.placements([self.rows[0], *sidecars, self.rows[1], summary], self.materials)

    def test_zero_slot_hold_is_an_observed_renderer_not_an_absent_row(self):
        node, renderer, summary = self.rows
        renderer = dict(renderer, material_ids=[], shader_sha256=[], flags=["missing_material"])
        result = review.placements([node, renderer, dict(summary, missing=1, resolved=0)], self.materials)
        self.assertEqual(result["unbound"][0]["status"], "HOLD")
        with self.assertRaises(ValueError):
            review.placements([node, renderer, summary], self.materials)
