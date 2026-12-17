"""Census regression on the authorized, pinned offline RoadCityOfSun build."""
import os
import subprocess
import unittest

from game_direct_api import scenes

MEMBER = "BuildPlayer-RoadCityOfSun"


@unittest.skipUnless(os.getenv("GDATB_SCENE_BINARY") and os.getenv("GDATB_TEST_SOURCE"),
                     "requires the opt-in pinned native source")
class NativeLightmap(unittest.TestCase):
    def test_renderer_uv1_atlas_transforms_are_distinct_and_source_bound(self):
        p = subprocess.run([os.environ["GDATB_SCENE_BINARY"], "scene-census",
                            os.environ["GDATB_TEST_SOURCE"], MEMBER, "--uv1"],
                           capture_output=True, check=True)
        build = "938c808469fde00f4878eb4b2991f88e82dbda0ff7b39c8f95810a6fa1694549"
        scene, = scenes.read_scenes(p.stdout.splitlines(keepends=True), build)
        rows = {r["renderer_path_id"]: r for r in scene.placements}
        self.assertEqual(len(scene.placements), 532)
        self.assertEqual(rows["2645"]["mesh_id"], rows["2648"]["mesh_id"])
        for path, offsets in {
            "2645": [0.3343247175216675, 0.4349159300327301],
            "2648": [0.020115705206990242, 0.7511852979660034],
        }.items():
            row = rows[path]
            self.assertEqual(row["lightmap_indexes"], [0, 65535])
            self.assertEqual(row.get("lightmap_scale_offsets", [None])[0],
                             [0.18858620524406433, 0.18858620524406433, *offsets])
            self.assertEqual(row["flags"], ["lightmap"])
            self.assertFalse(scenes.can_project(row, 0, typed=True))
        self.assertEqual(scene.summary['environment']['lightmaps'][0][0]['texture_id'],
                         "1b938940a80b4474784219fb4555f199d04e725292269f9dbb12c5fb6c6578db")
