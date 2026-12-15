"""A pair of independent shader graphs, serialized and CPU-sampled in Blender."""
from copy import deepcopy
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from adapters.blender.export_static import check_color_proof, check_packet, check_shader_proof

if __package__:
    from .test_material_rules import make_typed_packet
else:
    from test_material_rules import make_typed_packet


BLENDER = shutil.which(os.environ.get("BLENDER", "blender"))
ROOT = Path(__file__).resolve().parents[1] / "adapters/blender"


@unittest.skipUnless(BLENDER, "set BLENDER to the Blender executable")
class BlenderSlots(unittest.TestCase):
    def check(self, **kw):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            packet, asset, receipt = path/"packet", path/"saved.blend", path/"verified.json"
            make_typed_packet(packet, **kw)
            checked = check_packet(packet)

            def run(script, *args):
                r = subprocess.run([BLENDER, "-b", "--factory-startup", "--disable-autoexec", "-t", "1",
                                    "--python-exit-code", "91", "--python", ROOT / script, "--", *args],
                                   cwd=tmp, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=90)
                self.assertEqual(r.returncode, 0, r.stdout)
                return r.stdout

            run("preview_static.py", "export", packet, asset)
            run("preview_static.py", "verify", packet, asset, receipt)
            report = json.loads(receipt.read_bytes())
            self.assertEqual(report["material_ids"], checked["manifest"]["material_ids"])
            self.assertEqual(report["texture_ids"], checked["manifest"]["texture_ids"])
            self.assertFalse(report["ready"] or report["runtime_verified"])
            m = report["material"]
            check_shader_proof(checked, m)
            for key, value in (("slot", 66), ("orientation", "flip_v"), ("sampler", "repeat"),
                               ("packed_sha256", "e" * 64), ("tint", [1, 1, 1, 1])):
                altered = deepcopy(m)
                altered["slots"][0][key] = value
                with self.assertRaises(ValueError):
                    check_shader_proof(checked, altered)
            out = run("verify_swatches.py", packet, asset)
            swatch = json.loads(next(s.partition(" ")[2] for s in out.splitlines()
                                     if s.startswith("CPU_SWATCH_PASS ")))
            check_color_proof(checked, swatch, report["sha256"])
            self.assertLess(swatch["max_linear_rgb_error"], 1e-5)
            self.assertTrue(swatch["backface_culled"])
            self.assertEqual(swatch["uv_centroids"], report["triangles"])
            self.assertEqual(len(swatch["slots"]), len(report["material_ids"]))
            return swatch["slots"]

    def test_shared_image_two_materials(self):
        slots = self.check()
        self.assertEqual([s["tint"][0] for s in slots], [.75, .125])
        self.assertEqual([s["uv_centroids"] for s in slots], [1, 1])

    def test_two_maps_one_slot(self):
        slots = self.check(emission=True)
        self.assertLess(slots[0]["emission"]["max_linear_rgb_error"], 1e-5)
        self.assertAlmostEqual(slots[0]["emission"]["control_peak"], 1.8, places=5)
