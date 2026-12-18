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
        # Distinct meshes using the same WzDiffuse source material still need
        # one Blender Material. Map verification rejects duplicated datablocks.
        another = bpy.data.objects.new("second fixture", mesh.copy())
        bpy.context.collection.objects.link(another)
        cache = {}
        result = apply(obj, m, root, cache=cache)
        assert apply(another, m, root, cache=cache) == result
        assert another.active_material == obj.active_material, "diffuse material was duplicated"
        assert len(bpy.data.materials) == len(bpy.data.images) == 1
        assert result["packed_sha256"] == m["files"]["texture.png"]
        assert result["chromatic_samples"] == 1
        saved = str(root / "saved.blend")
        bpy.ops.wm.save_as_mainfile(filepath=saved)
        (root / "texture.png").unlink()
        bpy.ops.wm.open_mainfile(filepath=saved, load_ui=False, use_scripts=False)
        obj = bpy.data.objects["fixture"]
        assert result == verify(obj, m, root)
        mat = obj.active_material
        assert bpy.data.objects["second fixture"].active_material == mat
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

    # A real Blender graph must reject every mutation separately.
    from test_static_proof import make_emission_packet
    from preview_mesh import build_geometry, parse_obj
    from proof_static import check_packet
    with tempfile.TemporaryDirectory() as tmp:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        root = Path(tmp)
        m, _, _ = make_emission_packet(root)
        packet = check_packet(root)
        obj = build_geometry(packet["geometry"], parse_obj(root / "mesh.obj", m["files"]["mesh.obj"]))
        cache = {}
        result = apply(obj, m, root, cache=cache)
        other = obj.copy()
        bpy.context.collection.objects.link(other)
        assert apply(other, m, root, object_link=True, cache=cache) == result
        assert other.active_material == obj.active_material and len(bpy.data.images) == 2
        assert verify(other, m, root, object_link=True) == result
        assert verify(obj, m, root) == result
        tree = obj.active_material.node_tree
        shader = next(n for n in tree.nodes if n.type == "BSDF_PRINCIPLED")
        base = tree.nodes.active
        glow = next(n for n in tree.nodes if n.type == "TEX_IMAGE" and n != base)
        base.image, glow.image = glow.image, base.image
        must_fail("base and emission swapped")
        base.image, glow.image = glow.image, base.image
        strength = shader.inputs["Emission Strength"]
        strength.default_value = .5
        must_fail("wrong emission strength")
        strength.default_value = result["emission"]["strength"]
        glow.image.alpha_mode = "STRAIGHT"
        must_fail("wrong emission alpha")
        glow.image.alpha_mode = "NONE"
        glow.image.colorspace_settings.name = "Non-Color"
        must_fail("wrong emission color space")
        glow.image.colorspace_settings.name = "sRGB"
        glow.extension = "EXTEND"
        must_fail("wrong emission sampler")
        glow.extension = "REPEAT"
        assert verify(obj, m, root) == result
        tree.links.remove(shader.inputs["Emission Color"].links[0])
        must_fail("disconnected emission")
        print("MATERIAL_DUAL_NEGATIVE_PASS")

    sys.path.insert(0, str(here.parent))
    from test_material_rules import make_typed_packet
    with tempfile.TemporaryDirectory() as tmp:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        root = Path(tmp)
        make_typed_packet(root)
        packet = check_packet(root)
        m = packet["manifest"]
        obj = build_geometry(packet["geometry"], parse_obj(root / "mesh.obj", m["files"]["mesh.obj"]))
        result = apply(obj, m, root)
        assert [p.material_index for p in obj.data.polygons] == [0, 1]
        assert len(bpy.data.materials) == 2 and len(bpy.data.images) == 1
        assert verify(obj, m, root) == result
        obj.data.polygons[0].material_index = 1
        must_fail("wrong material index")
        obj.data.polygons[0].material_index = 0
        tree = obj.material_slots[1].material.node_tree
        st = next(n for n in tree.nodes if n.type == "VECT_MATH")
        st.inputs[1].default_value[1] = 1
        must_fail("wrong UV scale")
        st.inputs[1].default_value[1] = 2
        st.inputs[2].default_value[0] = 1
        must_fail("wrong UV offset")
        st.inputs[2].default_value[0] = .25
        assert verify(obj, m, root) == result
        print("MATERIAL_TYPED_SLOTS_PASS")
