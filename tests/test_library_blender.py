"""One owned triangle: imported, marked, isolated from its source and appended."""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from hashlib import sha256
from pathlib import Path

from game_direct_api import library_gate as gate

if __package__:
    from .test_static_proof import make_emission_packet
else:
    from test_static_proof import make_emission_packet

BLENDER = shutil.which(os.environ.get("BLENDER", "blender"))
DRIVER = gate.ROOT / "adapters/blender/preview_static.py"


@unittest.skipUnless(BLENDER, "set BLENDER to a Blender executable")
class AssetBrowser(unittest.TestCase):
    def test_moved_object_has_custom_preview_tags_geometry_and_packed_material(self):
        from game_direct_api.library_blender import checked_assets, tag

        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            private = folder / "private"
            private.mkdir()
            packet = private / "packet"
            manifest, _, _ = make_emission_packet(packet)
            old, receipt = private / "input.blend", private / "proof.json"
            final = folder / "object.blend"
            for args in (("export", packet, old), ("verify", packet, old, receipt)):
                proc = subprocess.run(
                    [
                        BLENDER,
                        "-b",
                        "--factory-startup",
                        "--disable-autoexec",
                        "-t",
                        "1",
                        "--python-exit-code",
                        "91",
                        "--python",
                        DRIVER,
                        "--",
                        *args,
                    ],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    check=False,
                    text=True,
                    timeout=90,
                )
                self.assertEqual(proc.returncode, 0, proc.stdout)
            proof = json.loads(receipt.read_bytes())
            row = dict(
                variant_id=sha256(b"example").hexdigest(), name="Гурвалжин", mesh_id=manifest["mesh_id"]
            )
            tags = tag(row, "Props", proof)
            request = {"source": str(old), "target": str(final), "proof": proof, **tags}
            results = list(checked_assets(Path(BLENDER), [request], private))
            self.assertEqual(len(results), 1)
            (result,) = results
            self.assertNotIn("error", result, result)
            self.assertTrue(final.is_file())
            self.assertEqual(gate.file_hash(final), result["sha256"])
            self.assertEqual(gate.file_hash(old), proof["sha256"])
            self.assertNotEqual(gate.file_hash(final), proof["sha256"])
            self.assertEqual(result["name"], tags["name"])
            self.assertEqual(result["geometry_sha256"], result["appended_geometry_sha256"])
            self.assertGreater(result["visible_preview_pixels"], 0)
            self.assertEqual(result["checks"]["editable"], True)
            self.assertEqual(result["checks"]["fresh_append"], True)
            self.assertEqual(result["checks"]["scripts_off_reopen"], True)
            self.assertEqual(result["checks"]["packed"], True)
            self.assertEqual(result["checks"]["relocated"], True)
            self.assertIs(result["checks"]["source_and_staging_hidden"], False)
            self.assertFalse(result["runtime_verified"])
            if shutil.which("bwrap"):
                from game_direct_api.library_isolation import verification_context
                probes = {"source":old,"cache":receipt,"stage":final,"review":packet/"manifest.json"}
                isolated = dict(request, target=str(folder/"verified.blend"))
                with verification_context(probes):
                    (detached,) = checked_assets(Path(BLENDER), [isolated], private)
                self.assertNotIn("error", detached, (private/"library-blender.log").read_text()[-2400:])
                self.assertTrue(detached["checks"]["source_and_staging_hidden"])
                self.assertTrue(detached["isolation"]["edit_saved_reopened"])
                self.assertEqual(sorted(probes),detached["isolation"]["denied"])
            with self.subTest("altered packed evidence rejected and not published"):
                proof["material"]["packed_sha256"] = "0" * 64
                broken = dict(request, target=str(folder / "bad.blend"))
                (denied,) = checked_assets(Path(BLENDER), [broken], private)
                self.assertIn("error", denied)
                self.assertFalse(Path(broken["target"]).exists())


if __name__ == "__main__":
    unittest.main()
