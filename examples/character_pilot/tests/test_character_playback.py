"""Optional source-backed mutation controls for verify_character_playback.py.

GDATB_NEXT_CHARACTER_BLEND=/private/character-Source-Walk.blend
GDATB_NEXT_CHARACTER_ORACLE=/private/action-oracle.json BLENDER=blender
python3 -B -m unittest -v test_character_playback
"""
from hashlib import sha256
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


BL = shutil.which(os.environ.get("BLENDER", "blender"))
ASSET = os.environ.get("GDATB_NEXT_CHARACTER_BLEND")
ORACLE = os.environ.get("GDATB_NEXT_CHARACTER_ORACLE")
CHECK = Path(__file__).resolve().parents[1] / "verify_character_playback.py"
MUTATE = """
import bpy, sys
asset, out, change = sys.argv[sys.argv.index('--')+1:]
if 'FINISHED' not in bpy.ops.wm.open_mainfile(filepath=asset, use_scripts=False, load_ui=False):
    raise ValueError('negative control failed to open')
strips = [st for o in bpy.data.objects if (a:=o.animation_data) for tr in a.nla_tracks
          for st in tr.strips if st.action.get('unity_id')]
if len(strips) != 30:
    raise ValueError('fixture does not have 30 live source slots')
if change == 'mute':
    strips[0].mute = True
elif change == 'surplus':
    bag = strips[0].action.layers[0].strips[0].channelbag(strips[0].action_slot)
    curve = bag.fcurves.new('delta_location', index=0)
    curve.keyframe_points.insert(1, 0.1)
elif change == 'value':
    bag = strips[0].action.layers[0].strips[0].channelbag(strips[0].action_slot)
    f = next(x for x in bag.fcurves if x.data_path == 'rotation_quaternion')
    f.keyframe_points[0].co.y += 0.16
    f.update()
else:
    raise ValueError('unknown negative control')
bpy.ops.wm.save_as_mainfile(filepath=out, compress=True)
print('SAVED_MUTANT', change)
"""


@unittest.skipUnless(BL and ASSET and ORACLE, "provide Blender and the authorized exact character fixture")
class ActiveActionGuards(unittest.TestCase):
    def test_original_passes_and_mutations_fail(self):
        original = Path(ASSET).resolve(strict=True)
        oracle = Path(ORACLE).resolve(strict=True)
        digest = sha256(original.read_bytes()).hexdigest()
        flags = [BL, "-b", "--factory-startup", "--disable-autoexec", "-t", "1", "--python-exit-code", "91"]
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            receipt = root / "check.json"
            baseline = subprocess.run(flags + ["--python", CHECK, "--", oracle, original, receipt],
                                      stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=90)
            self.assertEqual(baseline.returncode, 0, baseline.stdout)
            self.assertTrue(receipt.is_file())
            for kind, reason in (("mute", "not active"), ("surplus", "surplus authored scalar"),
                                 ("value", "curve/eval errors")):
                with self.subTest(mutation=kind):
                    edited = root / (kind + ".blend")
                    report = root / (kind + ".json")
                    changed = subprocess.run(flags + ["--python-expr", MUTATE, "--", original, edited, kind],
                                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=90)
                    self.assertEqual(changed.returncode, 0, changed.stdout)
                    self.assertIn("SAVED_MUTANT " + kind, changed.stdout)
                    self.assertNotEqual(digest, sha256(edited.read_bytes()).hexdigest())
                    audited = subprocess.run(flags + ["--python", CHECK, "--", oracle, edited, report],
                                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=90)
                    self.assertEqual(audited.returncode, 91, audited.stdout)
                    self.assertIn(reason, audited.stdout)
                    self.assertFalse(report.exists())
        self.assertEqual(sha256(original.read_bytes()).hexdigest(), digest)
