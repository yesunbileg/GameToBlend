"""Run with Blender --background --factory-startup --disable-autoexec -P this_file.py."""
from pathlib import Path
import sys
import tempfile

if __name__ == "__main__":
    import bpy

    here = Path(__file__).resolve().parent
    sys.path[:0] = [str(here.parent / "adapters/blender"), str(here)]
    from test_static_proof import make_packet, sha
    import struct
    import zlib
    from preview_material import apply, verify

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        m, _, _ = make_packet(root)
        # The bottom-left source pixel is blue with zero alpha. This opaque
        # shader must retain its RGB; using alpha as opacity is not equivalent.
        png = root / "texture.png"
        pixels = b"\0\xff\0\0\xff\0\xff\0\xff\0\0\0\xff\0\xff\xff\0\xff"
        chunk = b"IDAT" + zlib.compress(pixels)
        raw = png.read_bytes()
        png.write_bytes(raw[:33] + struct.pack(">I", len(chunk)-4) + chunk
                        + struct.pack(">I", zlib.crc32(chunk)) + raw[-12:])
        m["files"]["texture.png"] = sha(png.read_bytes())
        bpy.ops.wm.read_factory_settings(use_empty=True)
        mesh = bpy.data.meshes.new("triangle")
        mesh.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [], [(0, 1, 2)])
        mesh.update()
        uv = mesh.uv_layers.new(name="UV0")
        for corner, pair in zip(uv.data, [(0, 0), (1, 0), (0, 1)], strict=True):
            corner.uv = pair
        mesh.attributes.new(name="unity_submesh", type="INT", domain="FACE")
        obj = bpy.data.objects.new("fixture", mesh)
        bpy.context.collection.objects.link(obj)
        result = apply(obj, m, root)
        assert result["packed_sha256"] == m["files"]["texture.png"]
        assert result["chromatic_samples"] == 1
        saved = str(root / "saved.blend")
        bpy.ops.wm.save_as_mainfile(filepath=saved)
        (root / "texture.png").unlink()
        bpy.ops.wm.open_mainfile(filepath=saved, load_ui=False, use_scripts=False)
        obj = bpy.data.objects["fixture"]
        assert result == verify(obj, m, root)
        mat = obj.active_material
        nodes = mat.node_tree.nodes
        tex = next(n for n in nodes if n.type == "TEX_IMAGE")
        uv_node = next(n for n in nodes if n.type == "UVMAP")
        output = next(n for n in nodes if n.type == "OUTPUT_MATERIAL")
        image = tex.image
        assert not bpy.utils.blend_paths(absolute=True, packed=False)
        assert image.packed_files[0].filepath == "//" + m["texture_id"] + ".png"

        def must_fail(desc):
            try:
                verify(obj, m, root)
            except ValueError:
                return
            raise AssertionError(f"accepted {desc}")

        assert result["mapping"] == "wzdiffuse-v1"
        assert image.alpha_mode == "NONE"
        assert tuple(image.pixels[:4]) == (0., 0., 1., 1.)
        image.alpha_mode = "STRAIGHT"
        must_fail("opaque base replaced by alpha premultiplication")
        image.alpha_mode = "NONE"
        tint = next(n for n in nodes if n.type == "MIX_RGB")
        shader = next(n for n in nodes if n.type == "BSDF_PRINCIPLED")
        geometry = next(n for n in nodes if n.type == "NEW_GEOMETRY")
        tint.inputs[2].default_value[0] = 1
        must_fail("wrong or stale tint")
        tint.inputs[2].default_value = result["tint"]
        shader.inputs["Alpha"].default_value = 0
        must_fail("invisible surface")
        shader.inputs["Alpha"].default_value = 1
        geometry.mute = True
        must_fail("bypassed face culling")
        geometry.mute = False
        nodes.active = output
        must_fail("inactive image")
        nodes.active = tex
        uv_node.uv_map = "Other"
        must_fail("wrong UV assignment")
        uv_node.uv_map = "UV0"
        mat.diffuse_color[0] = 0
        must_fail("wrong material tint")
        mat.diffuse_color = result["tint"]
        image.colorspace_settings.name = "Non-Color"
        must_fail("wrong color space")
        image.colorspace_settings.name = "sRGB"
        tex.mute = True
        must_fail("muted texture")
        tex.mute = False
        obj.data.attributes["unity_submesh"].data[0].value = 1
        must_fail("other submesh")
        obj.data.attributes["unity_submesh"].data[0].value = 0
        m["texture"]["format"] = 1
        must_fail("Alpha8 is not an RGB texture")
        m["texture"]["format"] = 25
        assert result == verify(obj, m, root)
        m["texture"]["format"] = 4
        assert result == verify(obj, m, root)
        mat.node_tree.links.remove(tex.outputs["Color"].links[0])
        must_fail("white disconnected Base Color")
        print("MATERIAL_ROUND_TRIP_PASS", result)
