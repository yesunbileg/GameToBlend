"""Prove one opaque RGB base-map link for the static preview, not shader parity.

Only call after proof_static.check_packet has established exact serialized links
and UV transform. Native PNG output already converts Unity row order.
"""
import hashlib
import json
import math
from pathlib import Path

import bpy

# Reviewed WzDiffuse serialized shader, not its display name, object ID, or bundle hash.
WZ_DIFFUSE = "75fb554d3eddaff21fc48493db5992d8dedcaab8c6386c660384d002ccdb8143"


def require(test, label):
    if not test:
        raise ValueError("static material: " + label)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def _binding(m, root):
    raw = (Path(root) / "authored.json").read_bytes()
    require(digest(raw) == m["files"]["authored.json"], "authored SHA")
    doc = json.loads(raw)
    require(all(doc[k] == m[k] for k in ("game", "build", "renderer_id")), "authored identity")
    require(len(doc["slots"]) == 1 and doc["slots"][0]["slot"] == 0, "single source slot")
    slot = doc["slots"][0]
    selection = (Path(root) / "selection.json").read_bytes()
    require(digest(selection) == m["files"]["selection.json"], "selection SHA")
    shaders = [n for n in json.loads(selection)["linked"] if n["id"] == slot["shader_id"]]
    require(len(shaders) == 1 and shaders[0]["type"] == "shader"
            and shaders[0]["sha256"] == WZ_DIFFUSE, "unreviewed shader digest")
    prop = m["main_property"]
    bound = [t for t in slot["textures"] if t["texture_id"] != "unbound"]
    require(prop == "_MainTex" and bound == [{"property": prop, "texture_id": m["texture_id"]}],
            "one resolved base map only")
    # Other serialized colors may be stale. The reviewed opaque pass uses RGB
    # from _StandaloneColor only, and outputs alpha 1 independently of MainTex.
    tints = [c["rgba"] for c in slot["colors"] if c["property"] == "_StandaloneColor"]
    require(len(tints) == 1 and len(tints[0]) == 4 and all(0 <= c <= 1 for c in tints[0]),
            "missing or unsupported _StandaloneColor")
    tint = tints[0][:3] + [1.0]
    tex = m["texture"]
    require(type(tex["format"]) is int and tex["format"] in (3, 4, 10, 12, 25), "unsupported RGB format")
    # UnityCsReference GraphicsEnums.cs: TextureColorSpace.Linear=0, sRGB=1.
    require(type(tex["color_space"]) is int and tex["color_space"] in (0, 1), "unknown texture color space")
    tags = {"gdatb_material_id": slot["material_id"], "gdatb_shader_id": slot["shader_id"],
            "gdatb_property": prop, "gdatb_texture_id": m["texture_id"]}
    tags["gdatb_shader_sha256"] = WZ_DIFFUSE
    tags["gdatb_mapping"] = "wzdiffuse-v1"
    tags["gdatb_serialized_slot"] = json.dumps(slot, sort_keys=True, separators=(",", ":"))
    return tags, tint, "sRGB" if tex["color_space"] else "Non-Color"


def apply(obj, manifest, root):
    """Build the supported UV0 → image → Base Color → Surface path once."""
    tags, tint, color_space = _binding(manifest, root)
    require(not obj.material_slots, "refusing to replace materials")
    png = Path(root) / "texture.png"
    raw = png.read_bytes()
    require(digest(raw) == manifest["files"]["texture.png"], "PNG SHA")
    image = bpy.data.images.load(str(png), check_existing=False)
    image.name = "RGB " + manifest["texture_id"][:16]
    image["gdatb_texture_id"] = manifest["texture_id"]
    image.colorspace_settings.name = color_space
    # The opaque shader samples RGB even at texels whose stored alpha is zero.
    image.alpha_mode = "NONE"
    image.filepath_raw = "//" + manifest["texture_id"] + ".png"
    image.pack(data=raw, data_len=len(raw))
    mat = bpy.data.materials.new("Base map " + tags["gdatb_material_id"][:16])
    for key, value in tags.items():
        mat[key] = value
    mat.diffuse_color = tint
    mat.surface_render_method = "DITHERED"
    mat.use_nodes = True
    tree = mat.node_tree
    tree.nodes.clear()
    uv = tree.nodes.new("ShaderNodeUVMap")
    uv.uv_map = "UV0"
    tex = tree.nodes.new("ShaderNodeTexImage")
    tex.image = image
    multiply = tree.nodes.new("ShaderNodeMixRGB")
    multiply.label = "_StandaloneColor × _MainTex"
    multiply.blend_type = "MULTIPLY"
    multiply.inputs[0].default_value = 1
    multiply.inputs[2].default_value = tint
    shader = tree.nodes.new("ShaderNodeBsdfPrincipled")
    shader.inputs["Base Color"].default_value = tint
    facing = tree.nodes.new("ShaderNodeNewGeometry")
    back = tree.nodes.new("ShaderNodeBsdfTransparent")
    mix = tree.nodes.new("ShaderNodeMixShader")
    mix.label = "Cull back faces"
    out = tree.nodes.new("ShaderNodeOutputMaterial")
    for node, location in ((uv, (-910, 0)), (tex, (-700, 0)), (multiply, (-360, 0)),
                           (shader, (-100, 0)), (facing, (-40, 550)), (back, (235, 235)),
                           (mix, (475, 0)), (out, (700, 0))):
        node.location = location
    tree.links.new(uv.outputs["UV"], tex.inputs["Vector"])
    tree.links.new(tex.outputs["Color"], multiply.inputs[1])
    tree.links.new(multiply.outputs[0], shader.inputs["Base Color"])
    tree.links.new(facing.outputs["Backfacing"], mix.inputs[0])
    tree.links.new(shader.outputs["BSDF"], mix.inputs[1])
    tree.links.new(back.outputs[0], mix.inputs[2])
    tree.links.new(mix.outputs[0], out.inputs["Surface"])
    tree.nodes.active = tex
    obj.data.materials.append(mat)
    return verify(obj, manifest, root)


def _samples(mesh, uv, image, tint):
    """Bounded diagnostic, NOT a rendered pixel or a GPU-sampler comparison."""
    w, h = image.size
    step = max(1, math.ceil(len(mesh.polygons) / 1024))
    chromatic = count = 0
    for i in range(0, len(mesh.polygons), step):
        corners = [uv.data[j].uv for j in mesh.polygons[i].loop_indices]
        require(len(corners) == 3, "triangle topology")
        u, v = [sum(c[axis] for c in corners) / 3 for axis in (0, 1)]
        require(math.isfinite(u) and math.isfinite(v), "finite UVs")
        x, y = int((u % 1) * w) % w, int((v % 1) * h) % h
        index = 4 * (y * w + x)
        rgba = image.pixels[index:index + 4]
        require(len(rgba) == 4 and all(map(math.isfinite, rgba)), "image pixel data")
        # Blender exposes 8-bit PNG pixels as normalized storage values here.
        rgb = rgba[:3]
        if image.colorspace_settings.name == "sRGB":
            rgb = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
        rgb = [rgb[k] * tint[k] for k in range(3)]
        chromatic += int(max(rgb) - min(rgb) > 1e-5)
        count += 1
    return {"centroid_samples": count, "chromatic_samples": chromatic}


def _same(left, right):
    return all(abs(x - y) < 1e-6 for x, y in zip(left, right, strict=True))


def verify(obj, manifest, root):
    """Check the saved datablocks and their exact links, not just node existence."""
    tags, tint, color_space = _binding(manifest, root)
    mesh = obj.data
    require(len(obj.material_slots) == 1 and obj.material_slots[0].link == "DATA", "one mesh slot")
    mat = obj.active_material
    require(mat and mat == mesh.materials[0] and mat.node_tree, "missing material")
    require(all(mat.get(k) == v for k, v in tags.items()), "material identity")
    require(_same(mat.diffuse_color, tint) and mat.surface_render_method == "DITHERED",
            "diffuse tint or surface settings")
    groups = mesh.attributes.get("unity_submesh")
    require(groups and groups.domain == "FACE" and groups.data_type == "INT" and mesh.polygons
            and all(p.material_index == groups.data[p.index].value == 0 for p in mesh.polygons),
            "material index or submesh mismatch")
    layer = mesh.uv_layers.get("UV0")
    require(layer and layer.active_render and layer == mesh.uv_layers.active, "active UV0")
    tree = mat.node_tree
    nodes = {n.type: n for n in tree.nodes}
    require(len(tree.nodes) == 8 and set(nodes) == {
        "UVMAP", "TEX_IMAGE", "BSDF_PRINCIPLED", "OUTPUT_MATERIAL",
        "MIX_RGB", "NEW_GEOMETRY", "BSDF_TRANSPARENT", "MIX_SHADER"
    } and not any(n.mute for n in tree.nodes), "missing, muted or extra nodes")
    uv, tex = nodes["UVMAP"], nodes["TEX_IMAGE"]
    shader, out = nodes["BSDF_PRINCIPLED"], nodes["OUTPUT_MATERIAL"]
    require(out.is_active_output and out.target == "ALL" and tree.nodes.active == tex,
            "active output or texture")
    require(uv.uv_map == "UV0" and not uv.from_instancer and tex.projection == "FLAT"
            and tex.extension == "REPEAT" and tex.interpolation == "Linear", "texture mapping")
    multiply, facing = nodes["MIX_RGB"], nodes["NEW_GEOMETRY"]
    mix, back = nodes["MIX_SHADER"], nodes["BSDF_TRANSPARENT"]
    require(multiply.blend_type == "MULTIPLY" and not multiply.use_alpha and not multiply.use_clamp
            and multiply.inputs[0].default_value == 1
            and _same(multiply.inputs[2].default_value, tint), "disconnected tint or factor")
    require(_same(shader.inputs["Base Color"].default_value, tint)
            and shader.inputs["Alpha"].default_value == 1
            and shader.inputs["Emission Strength"].default_value == 0
            and _same(back.inputs["Color"].default_value, (1, 1, 1, 1)),
            "shader defaults")
    require(len(tree.links) == 7, "unexpected shader links")
    for src, dst in ((uv.outputs["UV"], tex.inputs["Vector"]),
                     (tex.outputs["Color"], multiply.inputs[1]),
                     (multiply.outputs[0], shader.inputs["Base Color"]),
                     (facing.outputs["Backfacing"], mix.inputs[0]),
                     (shader.outputs["BSDF"], mix.inputs[1]),
                     (back.outputs[0], mix.inputs[2]),
                     (mix.outputs[0], out.inputs["Surface"])):
        require(len(dst.links) == 1 and dst.links[0].from_socket == src
                and dst.links[0].is_valid and not dst.links[0].is_muted, "disconnected shader")
    image = tex.image
    require(image and image.source == "FILE" and image.get("gdatb_texture_id") == manifest["texture_id"]
            and not image.is_dirty and len(image.packed_files) == 1, "unpacked or edited image")
    sha = digest(image.packed_file.data)
    require(sha == manifest["files"]["texture.png"], "packed image SHA")
    require(image.colorspace_settings.name == color_space and image.alpha_mode == "NONE",
            "texture color settings")
    info = manifest["texture"]
    require(tuple(image.size) == (info["width"], info["height"]) and image.channels == 4
            and image.has_data and len(image.pixels) == info["width"] * info["height"] * 4,
            "texture decode or dimensions")
    return dict(material_id=tags["gdatb_material_id"], texture_id=manifest["texture_id"],
                packed_sha256=sha, color_space=color_space, property=tags["gdatb_property"],
                width=info["width"], height=info["height"], mapping=tags["gdatb_mapping"],
                shader_sha256=WZ_DIFFUSE, tint_property="_StandaloneColor", tint=tint,
                cull="Back", **_samples(mesh, layer, image, tint))
