"""A synthetic, one-sided mesh: exercise the new command exactly as a user would."""
import os
from pathlib import Path
from hashlib import sha256
import shutil
import subprocess
import tempfile
import unittest

if __package__:
    from .test_static_proof import make_emission_packet
    from .test_material_rules import make_typed_packet
else:
    from test_static_proof import make_emission_packet
    from test_material_rules import make_typed_packet


BLENDER = shutil.which(os.environ.get("BLENDER", "blender"))
DRIVER = Path(__file__).resolve().parents[1] / "adapters/blender/preview_static.py"

# Check the bytes after relocation, without any of the exporter helpers.
READBACK = """
import sys, bpy
from mathutils import Vector
from hashlib import sha256
bpy.ops.wm.open_mainfile(filepath=sys.argv[-1], load_ui=True, use_scripts=False)
obj, = bpy.context.scene.objects
assert obj.select_get() and bpy.context.view_layer.objects.active == obj
assert obj.is_editable and obj.data.is_editable and not bpy.data.libraries
assert not bpy.utils.blend_paths(absolute=True, packed=False)
assert not bpy.data.actions and not bpy.data.texts and obj["gda_state"] == "STATIC_PREVIEW"
assert obj.location.length == 0 and tuple(obj.scale) == (1, 1, 1)
assert (obj.matrix_world @ Vector((0,1,0)) - Vector((0,0,1))).length < 1e-6
assert set(tuple(v.co) for v in obj.data.vertices) == {(0,0,0),(0,1,0),(1,0,0)}
assert len(obj.data.uv_layers["UV0"].data) == 3
assert bpy.context.scene.render.filepath == "//"
normal = obj.matrix_world.to_3x3() @ obj.data.polygons[0].normal
center = obj.matrix_world @ Vector((.5, .5, 0))
spaces = [a.spaces.active for a in bpy.context.screen.areas if a.type == 'VIEW_3D']
assert spaces
for s in spaces:
    assert s.shading.type == "MATERIAL" and s.overlay.show_overlays
    assert not s.overlay.show_floor and not s.overlay.show_cursor
    assert (s.region_3d.view_location-center).length < 1e-5
    assert normal.dot(s.region_3d.view_rotation @ Vector((0,0,1))) > .5
print("PACKED", *sorted(sha256(i.packed_file.data).hexdigest() for i in bpy.data.images))
"""


@unittest.skipUnless(BLENDER, "set BLENDER to a Blender executable")
class PortableStatic(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.root = self.folder / "packet"
        self.asset = self.folder / "portable.blend"
        self.manifest, _, _ = make_emission_packet(self.root)

    def blender(self, *args, ok=True):
        run = subprocess.run(
            [BLENDER, "-b", "--factory-startup", "--disable-autoexec", "-t", "1",
             "--python-exit-code", "91", *args], cwd=self.folder, text=True,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=90, check=False)
        self.assertEqual(run.returncode, 0 if ok else 91, run.stdout)
        return run.stdout

    def export(self, ok=True):
        return self.blender("--python", DRIVER, "--", "portable", self.root, self.asset, ok=ok)

    def test_upright_framed_editable_packed_after_relocation(self):
        log = self.export()
        self.assertIn("PORTABLE_STATIC_PREVIEW " + sha256(self.asset.read_bytes()).hexdigest(), log)
        self.assertTrue(self.asset.is_file())
        self.assertIn("new output", self.export(ok=False))
        # The existing packet-local verifier must still require its identity basis.
        proof = self.folder / "receipt.json"
        failure = self.blender("--python", DRIVER, "--", "verify", self.root, self.asset, proof, ok=False)
        self.assertIn("static local mesh", failure)
        self.assertFalse(proof.exists())
        self.root.rename(self.folder / "old-packet")
        relocated = self.folder / "fresh"
        relocated.mkdir()
        moved = self.asset.rename(relocated / "moved.blend")
        readback = self.blender("--python-expr", READBACK, "--", moved)
        maps = [self.manifest["files"][f] for f in ("texture.png", "emission.png")]
        self.assertIn("PACKED " + " ".join(sorted(maps)), readback)

    def test_tampered_texture_is_not_exported(self):
        (self.root / "texture.png").write_bytes(b"not a source texture")
        self.assertIn("texture.png", self.export(ok=False))
        self.assertFalse(self.asset.exists())

    def test_typed_slots_remain_distinct(self):
        self.root = self.folder / "slots"
        make_typed_packet(self.root)
        self.export()
        check = """
import bpy, sys
bpy.ops.wm.open_mainfile(filepath=sys.argv[-1], use_scripts=False)
obj, = bpy.context.scene.objects
assert len(obj.material_slots) == 2
assert [p.material_index for p in obj.data.polygons] == [0, 1]
assert obj.data.materials[0] != obj.data.materials[1]
assert len(bpy.data.images) == 1 and bpy.data.images[0].packed_file
"""
        self.blender("--python-expr", check, "--", self.asset)
