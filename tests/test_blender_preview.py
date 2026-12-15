"""Run the geometry boundary in two independent, scripts-disabled Blender processes."""
import copy
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

BLENDER = shutil.which(os.environ.get('BLENDER', 'blender'))
ADAPTER = Path(__file__).resolve().parents[1] / 'adapters/blender/preview_mesh.py'
TRIANGLE = b"""v 0 0 0
v 1 0 0
v 0 1 0
vt 0 0
vt 1 0
vt 0 1
vn 0 0 1
vn 0 0 1
vn 0 0 1
g submesh_0
f 1/1/1 2/2/2 3/3/3
"""


@unittest.skipUnless(BLENDER, 'Blender not installed; set BLENDER to its executable')
class BlenderPreview(unittest.TestCase):
    def blender(self, *args, expect_ok=True):
        run = subprocess.run(
            [BLENDER, '--background', '--factory-startup', '--disable-autoexec',
             '--threads', '1', '--python-exit-code', '91', *args],
            cwd=self.root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, timeout=90, check=False,
        )
        self.assertEqual(run.returncode, 0 if expect_ok else 91, run.stdout)
        return run.stdout

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = self.root / 'data'
        self.output = self.root / 'preview'
        self.selection = self.root / 'selection.json'
        self.mesh = self.source / 'Meshes/triangle.obj'
        self.mesh.parent.mkdir(parents=True)
        self.mesh.write_bytes(TRIANGLE)
        self.row = dict(
            name='Fixture', category='mesh', source='owned/demo.bundle',
            source_sha256='a' * 64, container='CAB-fixture', path_id=-15,
            result=dict(file='Meshes/triangle.obj', sha256=hashlib.sha256(TRIANGLE).hexdigest(),
                        vertices=3, triangles=1, normals=True, uv0=True, submeshes=1,
                        status='GEOMETRY_PREVIEW'),
        )
        self.adapter('export')
        self.saved = self.output / 'triangle.blend'
        self.assertTrue(self.saved.is_file())

    def adapter(self, mode, *, row=None, expect_ok=True):
        self.selection.write_text(json.dumps([self.row if row is None else row]))
        return self.blender('--python', ADAPTER, '--', mode, self.selection,
                            self.source, self.output, expect_ok=expect_ok)

    def reject(self, field, **changes):
        row = copy.deepcopy(self.row)
        row.update(changes)
        out = self.adapter('verify', row=row, expect_ok=False)
        self.assertIn('ValueError:', out)
        self.assertIn(field, out)
        self.assertFalse((self.output / 'verification.json').exists())

    def test_control_geometry_is_not_ready(self):
        self.adapter('verify')
        report = json.loads((self.output / 'verification.json').read_text())
        self.assertEqual(len(report), 1)
        self.assertEqual(report[0]['status'], 'GEOMETRY_REOPEN_PASS')
        self.assertEqual(report[0]['sha256'], hashlib.sha256(self.saved.read_bytes()).hexdigest())

    def test_reject_other_container(self):
        self.reject('container', container='CAB-other')

    def test_reject_other_source(self):
        self.reject('source', source='other/demo.bundle')

    def test_reject_rotated_normal(self):
        script = """
import bpy, sys
path = sys.argv[-1]
bpy.ops.wm.open_mainfile(filepath=path, load_ui=False, use_scripts=False)
mesh = list(bpy.context.scene.objects)[0].data
mesh.normals_split_custom_set_from_vertices([(1, 0, 0)] * 3)
bpy.ops.wm.save_as_mainfile(filepath=path)
bpy.ops.wm.open_mainfile(filepath=path, load_ui=False, use_scripts=False)
mesh = list(bpy.context.scene.objects)[0].data
if len(mesh.corner_normals) != 3 or min(n.vector.x for n in mesh.corner_normals) < .999:
    raise ValueError('negative control failed to rotate normals')
"""
        self.blender('--python-expr', script, '--', self.saved)
        self.reject('normal[0]')

    def test_reject_missing_uv(self):
        self.blender('--python-expr', """
import bpy, sys
path = sys.argv[-1]
bpy.ops.wm.open_mainfile(filepath=path, load_ui=False, use_scripts=False)
mesh = list(bpy.context.scene.objects)[0].data
mesh.uv_layers.remove(mesh.uv_layers['UV0'])
bpy.ops.wm.save_as_mainfile(filepath=path)
""", '--', self.saved)
        self.reject('UV0')

    def test_reject_displaced_evaluated_mesh(self):
        self.blender('--python-expr', """
import bpy, sys
path = sys.argv[-1]
bpy.ops.wm.open_mainfile(filepath=path, load_ui=False, use_scripts=False)
obj = list(bpy.context.scene.objects)[0]
mod = obj.modifiers.new('unexpected displacement', 'DISPLACE')
mod.direction = 'Z'
mod.strength = 1.0
mod.mid_level = 0.0
bpy.ops.wm.save_as_mainfile(filepath=path)
""", '--', self.saved)
        self.reject('evaluated vertex[0]')

    def test_reject_detached_uv_index(self):
        tampered = TRIANGLE.replace(b'2/2/2', b'2/3/2')
        self.mesh.write_bytes(tampered)
        self.row['result']['sha256'] = hashlib.sha256(tampered).hexdigest()
        self.reject('OBJ line')

    def test_reject_unsigned_path_alias(self):
        self.reject('path_id', path_id=(1 << 64) - 15)


if __name__ == '__main__':
    unittest.main()
