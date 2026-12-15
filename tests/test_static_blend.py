"""Scripts-off static preview boundary. This owned triangle is not gameplay."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

if __package__:
    from .test_static_proof import make_emission_packet, make_packet
else:
    from test_static_proof import make_emission_packet, make_packet


BLENDER = shutil.which(os.environ.get("BLENDER", "blender"))
DRIVER = Path(__file__).resolve().parents[1] / "adapters/blender/preview_static.py"


@unittest.skipUnless(BLENDER, "set BLENDER to the Blender executable")
class StaticBlend(unittest.TestCase):
    def run_blender(self, *args, ok=True):
        p = subprocess.run([BLENDER, "-b", "--factory-startup", "--disable-autoexec", "-t", "1",
                            "--python-exit-code", "91", *args], cwd=self.directory, text=True,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=90)
        self.assertEqual(p.returncode, 0 if ok else 91, p.stdout)
        return p.stdout

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.directory = Path(d.name)
        self.packet = self.directory / "packet"
        self.manifest, _, _ = make_packet(self.packet)
        self.asset = self.directory / "sample.blend"
        self.receipt = self.directory / "verified.json"
        self.run_blender("--python", DRIVER, "--", "export", self.packet, self.asset)
        self.assertTrue(self.asset.is_file())

    def verify(self, ok=True):
        return self.run_blender("--python", DRIVER, "--", "verify", self.packet, self.asset,
                                self.receipt, ok=ok)

    def test_fresh_open_fresh_append_and_no_overwrite(self):
        self.verify()
        report = json.loads(self.receipt.read_bytes())
        self.assertEqual(report["status"], "STATIC_PREVIEW")
        self.assertEqual(report["sha256"], hashlib.sha256(self.asset.read_bytes()).hexdigest())
        self.assertEqual(report["owner_id"], self.manifest["owner_id"])
        self.assertEqual(report["mesh_id"], self.manifest["mesh_id"])
        self.assertEqual(report["texture_id"], self.manifest["texture_id"])
        self.assertIs(report["runtime_verified"], False)
        self.assertIs(report["ready"], False)
        self.assertGreater(report["material_views"], 0)
        self.assertEqual(report["checks"], ["scripts_off_reopen", "fresh_object_append"])
        old = self.receipt.read_bytes()
        self.verify(ok=False)
        self.assertEqual(self.receipt.read_bytes(), old)
        self.run_blender("--python", DRIVER, "--", "export", self.packet, self.asset, ok=False)
        self.assertEqual(report["sha256"], hashlib.sha256(self.asset.read_bytes()).hexdigest())

    def test_cycles_cpu_mixed_texel_order(self):
        result = self.run_blender("--python", DRIVER.with_name("verify_swatches.py"),
                                  "--", self.packet, self.asset)
        line = next(s for s in result.splitlines() if s.startswith("CPU_SWATCH_PASS "))
        proof = json.loads(line.partition(" ")[2])
        self.assertEqual(proof["blend_sha256"], hashlib.sha256(self.asset.read_bytes()).hexdigest())
        self.assertEqual(proof["uv_centroids"], 1)
        self.assertEqual(proof["chromatic"], 1)
        self.assertTrue(proof["backface_culled"])
        self.assertEqual(proof["sampling"], "bilinear_repeat_then_srgb_decode")
        self.assertGreater(proof["max_delta_if_decoded_before_filtering"], 0.15)
        self.assertLess(proof["max_linear_rgb_error"], 1e-5)

    def mutate(self, expression):
        script = """
import bpy, sys
file = sys.argv[-1]
bpy.ops.wm.open_mainfile(filepath=file, use_scripts=False, load_ui=True)
obj = bpy.context.scene.objects[0]
""" + expression + """
bpy.ops.wm.save_as_mainfile(filepath=file)
"""
        self.run_blender("--python-expr", script, "--", self.asset)
        error = self.verify(ok=False)
        self.assertFalse(self.receipt.exists())
        return error

    def test_emission_survives_reopen_append_and_rejects_rewiring(self):
        self.manifest, _, _ = make_emission_packet(self.packet)
        self.asset = self.directory / "emission.blend"
        self.run_blender("--python", DRIVER, "--", "export", self.packet, self.asset)
        self.verify()
        data = json.loads(self.receipt.read_bytes())
        from adapters.blender.export_static import check_packet, check_shader_proof
        checked = check_packet(self.packet)
        check_shader_proof(checked, data["material"])
        branch = data["material"]["emission"]
        self.assertEqual(branch["texture_id"], self.manifest["emission_texture_id"])
        self.assertEqual(branch["packed_sha256"], self.manifest["files"]["emission.png"])
        self.assertAlmostEqual(branch["strength"], 1.8)
        for wrong in ({"strength": 0.0}, {"packed_sha256": self.manifest["files"]["texture.png"]}):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                check_shader_proof(checked, dict(data["material"], emission=branch | wrong))
        result = self.run_blender("--python", DRIVER.with_name("verify_swatches.py"),
                                  "--", self.packet, self.asset)
        line = next(s for s in result.splitlines() if s.startswith("CPU_SWATCH_PASS "))
        glow = json.loads(line.partition(" ")[2])["emission"]
        self.assertAlmostEqual(glow["control_peak"], 1.8, places=5)
        self.assertLess(glow["max_linear_rgb_error"], 1e-5)
        self.assertEqual(glow["nonzero_centroids"], 1)
        self.receipt.unlink()
        error = self.mutate("""
tree = obj.active_material.node_tree
shader = next(n for n in tree.nodes if n.type == 'BSDF_PRINCIPLED')
tree.links.new(tree.nodes.active.outputs["Color"], shader.inputs["Emission Color"])
""")
        self.assertIn("ValueError", error)

    def test_inactive_layer_override_rejected(self):
        error = self.mutate("""
bpy.context.scene.view_layers.new('secondary').material_override = obj.data.materials[0]
""")
        self.assertIn("material override", error)

    def test_monochrome_layout_rejected(self):
        error = self.mutate("""
for area in bpy.context.screen.areas:
    if area.type == 'VIEW_3D':
        area.spaces.active.shading.type = 'SOLID'
        area.spaces.active.shading.color_type = 'SINGLE'
""")
        self.assertIn("material preview", error)

    def test_unbound_geometry_rejected(self):
        error = self.mutate("""
bpy.context.collection.objects.link(obj.copy())
""")
        self.assertIn("one mesh", error)

    def test_provenance_substitution_rejected(self):
        error = self.mutate("""
obj['gdatb_owner_id'] = '0' * 64
""")
        self.assertIn("gdatb_owner_id", error)

    def test_missing_base_color_link_rejected(self):
        error = self.mutate("""
tree = obj.data.materials[0].node_tree
shader = next(n for n in tree.nodes if n.type == 'BSDF_PRINCIPLED')
tree.links.remove(shader.inputs['Base Color'].links[0])
""")
        self.assertIn("ValueError", error)


if __name__ == "__main__":
    unittest.main()
