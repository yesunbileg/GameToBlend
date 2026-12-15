"""Opt-in native Blender Collection smoke. No pre-made .blend or legacy parser."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import uuid

REQUIREMENTS = ("GDATB_SCENE_BINARY", "GDATB_TEST_SOURCE", "BLENDER")


@unittest.skipUnless(all(os.getenv(k) for k in REQUIREMENTS),
                     "set GDATB_SCENE_BINARY, GDATB_TEST_SOURCE, BLENDER")
class Block6Collection(unittest.TestCase):
    def test_native_to_relocated_reopen_and_append(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "result"
            args = [sys.executable, "-B", "-m", "game_direct_api.scene_export",
                    "--binary", os.environ["GDATB_SCENE_BINARY"], "--blender", os.environ["BLENDER"],
                    "--source", os.environ["GDATB_TEST_SOURCE"], "--output", str(dest),
                    "--member", "BuildPlayer-TrainStation", "--root", "4866"]
            if os.getenv("GDATB_SCENE_PACKETS"):
                args += ["--packet-root", os.environ["GDATB_SCENE_PACKETS"], "--shared-only"]
            subprocess.run(args, check=True, timeout=400)
            report = json.loads((dest / "report.json").read_bytes())
            self.assertEqual(report["status"], "PREVIEW")
            self.assertFalse(report["runtime_verified"])
            self.assertTrue(report["asset_browser_discovered"])
            self.assertEqual(report["catalog_id"],str(uuid.uuid5(uuid.NAMESPACE_URL,"urn:gdatb:preview:1:Maps")))
            self.assertIn("PREVIEW", report["asset_tags"])
            self.assertIn("Maps", report["asset_tags"])
            self.assertEqual((report["scene_total"], report["selected"], report["placed"]), (1762, 4, 4))
            self.assertEqual(hashlib.sha256((dest / "Preview/map.blend").read_bytes()).hexdigest(),
                             report["sha256"])
            for k in ("reopen", "append"):
                result = report["checks"][k]
                self.assertEqual((result["transforms"], result["meshes"], result["renderers"]),
                                 (10, 3, 4))
                self.assertEqual((result["vertices"], result["triangles"], result["uv_loops"]),
                                 (2305, 1276, 3828))
                self.assertEqual(result["images"], 2)
                self.assertEqual(result["uv1_loops"], 1518)
                self.assertLess(result["max_world_error"], 5e-5)

            # A report with one altered Transform parent must not pass the
            # library's independent Append check, even with the exact .blend.
            from game_direct_api.library_collections import _portable
            meta = dict(category="Maps", name=report["collection"], tags=report["asset_tags"],
                        variant_id=report["scene_id"], sha256=report["sha256"])
            blender, artifact = Path(os.environ["BLENDER"]), dest / report["asset_path"]
            self.assertTrue(_portable(blender, artifact, meta, report)["editable"])
            changed = report["placements"][0]
            changed["parent_id"] = None if changed["parent_id"] else changed["instance_id"]
            with self.assertRaisesRegex(ValueError, "relocated Append"):
                _portable(blender, artifact, meta, report)
