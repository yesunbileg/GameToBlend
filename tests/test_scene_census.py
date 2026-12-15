"""Re-run the opt-in Block6 native witness without UnityPy or legacy project code."""
import os
import unittest
import subprocess
from game_direct_api import dots


@unittest.skipUnless(os.getenv("GDATB_SCENE_BINARY") and os.getenv("GDATB_TEST_SOURCE"),
                     "set GDATB_SCENE_BINARY, GDATB_TEST_SOURCE to verify TrainStation")
class NativeTrainStation(unittest.TestCase):
    def test_block6(self):
        data = subprocess.check_output([os.environ["GDATB_SCENE_BINARY"], "scene-census",
                                        os.environ["GDATB_TEST_SOURCE"], "BuildPlayer-TrainStation"])
        rows = [dots.loads(s) for s in data.splitlines()]
        self.assertEqual(rows[-1]["owners"], 1762)
        self.assertEqual(rows[-1]["renderer_count"], 1762)
        self.assertEqual(rows[-1]["duplicates"], 0)
        transforms = {r["instance_id"]: r for r in rows if r["schema"] == "gdatb.transform.v1"}
        expected = {"9809": ("6703", "1564", "1730381604083215889"),
                    "9591": ("5925", "1788", "-3206908011299381693"),
                    "9792": ("6655", "2088", "-3533028257829428325"),
                    "9799": ("6643", "2106", "-3533028257829428325")}
        seen, meshes, used = {}, set(), set()
        for r in rows:
            if r["schema"] != "gdatb.scene.v1":
                continue
            dots.validate(r, rows[-1]["build_id"])
            self.assertEqual(r["owner_id"], dots.asset_id(r))
            self.assertEqual(r["renderer_id"], dots.asset_id(dict(r, path_id=r["renderer_path_id"])))
            t = transforms[r["instance_id"]]
            self.assertEqual(r["parent_id"], t["parent_id"])
            self.assertEqual(r["owner_id"], t["owner_id"])
            chain = {}
            while t:
                self.assertNotIn(t["instance_id"], chain)
                chain[t["instance_id"]] = t["path_id"]
                t = transforms[t["parent_id"]] if t["parent_id"] else None
            if "4866" not in chain.values():
                continue
            self.assertEqual(r["flags"], [])
            self.assertTrue(r["active"] and r["enabled"])
            self.assertEqual(r["material_path_ids"], ["3635747343032837672"])
            self.assertNotIn(r["renderer_path_id"], seen)
            seen[r["renderer_path_id"]] = (r["transform_path_id"], r["path_id"], r["mesh_path_id"])
            used.update(chain)
            meshes.add(r["mesh_id"])
        self.assertEqual(seen, expected)
        self.assertEqual((len(used), len(meshes)), (10, 3))
