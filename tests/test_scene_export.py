"""Opt-in native Blender Collection smoke. No pre-made .blend or legacy parser."""
from contextlib import redirect_stderr
import copy
import io
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import uuid
from unittest.mock import patch

class PreviewPublication(unittest.TestCase):
    def render(self, stage, delivery, *, rejected=False, leaked=False):
        from game_direct_api import scene_export

        # Only stand in for the external process. Run the real publication,
        # relocation, file hashes, receipt gate and path privacy checks.
        data = b"BLENDER-fixture" + (b"\0/home/fixture/private" if leaked else b"")
        actual_modes = []

        def invoke(binary, script, argv, work, log, deadline):
            mode, staged, sha, asset, receipt = argv
            actual_modes.append(mode)
            self.assertEqual(sha, hashlib.sha256(staged.read_bytes()).hexdigest())
            if mode == "make":
                asset.write_bytes(data)
                return
            self.assertNotEqual(asset, stage/"map.blend")
            self.assertEqual(asset.read_bytes(), data)
            if rejected:
                raise subprocess.CalledProcessError(91, "Blender verifier", output=b"failed material")
            self.assertFalse((delivery/"Preview/map.blend").exists())
            check = {"renderers": 1}
            receipt.write_text(json.dumps(dict(plan_sha256=sha, sha256=hashlib.sha256(data).hexdigest(),
                                               checks=dict(reopen=check, append=check), material_views=1)))

        with patch.object(scene_export.workers, "blender_call", side_effect=invoke), redirect_stderr(io.StringIO()):
            result = scene_export.render(Path("unused-Blender"), {"placements": [{}]}, [], stage, delivery)
        self.assertEqual(actual_modes, ["make", "verify"])
        return result, data

    def test_failed_blender_reopen_never_publishes_preview(self):
        with tempfile.TemporaryDirectory() as tmp:
            stage, delivery = Path(tmp)/"stage", Path(tmp)/"delivery"
            stage.mkdir()
            delivery.mkdir()
            with self.assertRaises(subprocess.CalledProcessError):
                self.render(stage, delivery, rejected=True)
            self.assertEqual(list(delivery.iterdir()), [])
            self.assertTrue((stage/"map.blend").is_file())

    def test_path_privacy_failure_never_publishes_preview(self):
        with tempfile.TemporaryDirectory() as tmp:
            stage, delivery = Path(tmp)/"stage", Path(tmp)/"delivery"
            stage.mkdir()
            delivery.mkdir()
            with self.assertRaisesRegex(ValueError, "nonportable map"):
                self.render(stage, delivery, leaked=True)
            self.assertEqual(list(delivery.iterdir()), [])

    def test_preview_appears_after_all_checks(self):
        with tempfile.TemporaryDirectory() as tmp:
            stage, delivery = Path(tmp)/"stage", Path(tmp)/"delivery"
            stage.mkdir()
            delivery.mkdir()
            result, data = self.render(stage, delivery)
            self.assertEqual([p.name for p in delivery.iterdir()], ["Preview"])
            published = delivery/result["asset_path"]
            self.assertEqual(published.read_bytes(), data)
            self.assertEqual(published.stat().st_nlink, 1)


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
            row = report["placements"][0]
            mutations = [
                ("parent_id", None if row["parent_id"] else row["instance_id"]),
                ("instance_id", row["renderer_id"]), ("mesh_id", row["owner_id"]),
                ("material_ids", []),
            ]
            for field, value in mutations:
                altered = copy.deepcopy(report)
                altered["placements"][0][field] = value
                with self.subTest(field=field), self.assertRaisesRegex(ValueError, "relocated Append"):
                    _portable(blender, artifact, meta, altered)
            duplicated = copy.deepcopy(report)
            duplicated["placements"][1] = row
            with self.assertRaisesRegex(ValueError, "relocated Append"):
                _portable(blender, artifact, meta, duplicated)
