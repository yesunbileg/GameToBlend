"""Actual Blender subprocess with an owned, authored trail, not Unity parity."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


BLENDER = os.environ.get("GAMETOBLEND_BLENDER") or shutil.which("blender")
SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "capture_blender_trail.py"
FIXTURE = """
import bpy
import sys

mode, path = sys.argv[sys.argv.index("--") + 1:]
scene = bpy.context.scene
scene.frame_start = 1
scene.frame_end = 4
scene.render.fps = 20
scene.unit_settings.system = "METRIC"
scene.unit_settings.scale_length = 0.5
mesh = bpy.data.meshes.new("Trail Geometry")
mesh.from_pydata([(2, 0, 0), (0, 0, 0), (1, 0, 0)], [(1, 2), (2, 0)], [])
mesh.attributes.new("trail_order", "INT", "POINT").data.foreach_set("value", [2, 0, 1])
if mode != "no_width":
    mesh.attributes.new("trail_width_m", "FLOAT", "POINT").data.foreach_set("value", [.5, .125, .25])
obj = bpy.data.objects.new("Trail", mesh)
scene.collection.objects.link(obj)
obj.location = (4, 2, 0)
obj.scale = (2, 1, 1)
obj.shape_key_add(name="Basis")
wave = obj.shape_key_add(name="Wave")
wave.data[0].co.z = 2
wave.value = 0
wave.keyframe_insert(data_path="value", frame=1)
wave.value = 1
wave.keyframe_insert(data_path="value", frame=4)
scene.frame_set(1)
bpy.ops.wm.save_as_mainfile(filepath=path)
"""


@unittest.skipUnless(BLENDER, "Blender missing")
class BlenderTrailCapture(unittest.TestCase):
    def headless(self, *args):
        return subprocess.run(
            [BLENDER, "--background", "--factory-startup", "--disable-autoexec",
             "--threads", "1", "--python-exit-code", "1", *args],
            capture_output=True, text=True, timeout=60,
        )

    def record(self, folder, mode):
        fixture_script = folder / "fixture.py"
        fixture_script.write_text(FIXTURE, encoding="utf-8")
        source = folder / "trail.blend"
        result = self.headless("--python", str(fixture_script), "--", mode, str(source))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        output = folder / "trail.json"
        result = self.headless(str(source), "--python", str(SCRIPT), "--", str(output),
                               "--object", "Trail", "--fixture-id", "Authored fixture",
                               "--emitter-motion-id", "Authored shape", "--seed", "7", "--ticks", "0", "3")
        return result, output

    def test_reopened_blender_capture_reads_evaluated_geometry_at_two_ticks(self):
        with tempfile.TemporaryDirectory() as directory:
            result, output = self.record(Path(directory), "valid")
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            capture = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(capture["engine"], "blender")
            self.assertEqual(capture["sample_ticks"], [0, 3])
            self.assertAlmostEqual(capture["step_seconds"], 0.05)
            self.assertAlmostEqual(capture["samples"][1]["time_seconds"], 0.15)
            items = capture["samples"][0]["items"]
            self.assertEqual(items, [{"position": [x, 1, 0], "width": w}
                                     for x, w in [(2, .125), (3, .25), (4, .5)]])
            self.assertEqual(capture["samples"][1]["items"], items[:2] + [
                {"position": [4, 1, 1], "width": .5},
            ])

    def test_uninstrumented_evaluated_mesh_leaves_no_capture(self):
        with tempfile.TemporaryDirectory() as directory:
            result, output = self.record(Path(directory), "no_width")
            self.assertEqual(result.returncode, 1)
            self.assertIn("trail_width_m: expected FLOAT POINT attribute on evaluated mesh", result.stdout + result.stderr)
            self.assertFalse(output.exists())
