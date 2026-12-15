"""Protect the Creator Library against plausible rig receipt and graph regressions."""

import hashlib
import os
from pathlib import Path
import subprocess
import sys
import unittest
import zlib


class RigBrowser(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("BLENDER"), "BLENDER must name a Blender 5.3 binary")
    def test_graph_and_packed_image_mutations(self):
        result = subprocess.run(
            [
                os.environ["BLENDER"],
                "--factory-startup",
                "--disable-autoexec",
                "--background",
                "--threads",
                "1",
                "--python-exit-code",
                "91",
                "--python",
                str(Path(__file__).resolve()),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            check=False,
            timeout=120,
        )
        self.assertEqual(result.returncode, 0, result.stdout[-3000:])
        self.assertIn("Rig mutations rejected", result.stdout)


def inside_blender():
    root = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(root), str(root / "adapters" / "blender"), str(root / "tests")]
    import bpy
    from library_asset import rig_materials
    from rig_material import image_from_packet, make_material
    from test_static_proof import png

    # A test-owned unfiltered 2x2 PNG: compare the independent Blender reload with
    # its actual source rows in bottom-up order, not an image datablock label.
    data = png()
    raw = zlib.decompress(data[41:-16])
    assert len(raw) == 18 and raw[0] == raw[9] == 0
    texture = "7" * 64
    digest = hashlib.sha256(data).hexdigest()
    image = image_from_packet(
        dict(
            png_hex=data.hex(),
            output_sha256=digest,
            width=2,
            height=2,
            source={"id": texture},
            name="Test",
            color_space="sRGB",
        )
    )
    tint = [118 / 255] * 3
    binding = dict(active=True, uv=0, scale=[1, 1], offset=[0, 0], texture_id=texture)
    source = dict(
        name="Core",
        kind="core",
        shader={"sha256": "c" * 64},
        source={"id": "6" * 64},
        colors={"_StandaloneColor": tint + [1], "_EmisColor": [1, 1, 1, 1]},
        floats={"_EmissiveIntensity": 1.0},
        bindings={"_MainTex": binding, "_EmissivieTexture": binding},
    )
    mat = make_material(source, {texture: image})
    mesh = bpy.data.meshes.new("Triangle")
    mesh.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [], [(0, 1, 2)])
    mesh.uv_layers.new(name="UV0")
    mesh.materials.append(mat)
    body = bpy.data.objects.new("Test", mesh)
    body["source_renderer"], body["source_mesh"] = "3" * 64, "5" * 64
    row = dict(
        renderer_id="3" * 64,
        mesh_id="5" * 64,
        material_id="6" * 64,
        triangles=1,
        kind="core",
        tint_rgb=tint,
        main_texture_id=texture,
        main_png_sha256=digest,
        main_pixel_sha256=hashlib.sha256(raw[10:18] + raw[1:9]).hexdigest(),
    )
    expectation = unittest.TestCase()
    rig_materials([body], [row])
    for key in ("main_png_sha256", "main_pixel_sha256", "main_texture_id", "renderer_id"):
        with expectation.assertRaises(ValueError):
            rig_materials([body], [{**row, key: "e" * 64}])
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    for slot, wrong, right in (
        (nodes["Prepared inputs"].inputs["Base Color"], nodes["_MainTex"], nodes["Tint"]),
        (nodes["Material"].inputs["Surface"], nodes["Prepared inputs"], nodes["Face culling"]),
    ):
        links.new(wrong.outputs[0], slot)
        with expectation.assertRaises(ValueError):
            rig_materials([body], [row])
        links.new(right.outputs[0], slot)
        rig_materials([body], [row])
    nodes["Tint"].inputs[1].default_value = (1, 1, 1)
    with expectation.assertRaises(ValueError):
        rig_materials([body], [row])
    print("Rig mutations rejected")


if __name__ == "__main__":
    if "--python-exit-code" in sys.argv:
        inside_blender()
    else:
        unittest.main()
