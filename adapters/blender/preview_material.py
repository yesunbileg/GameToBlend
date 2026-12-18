"""Check the reviewed opaque RGB paths on a static Blender preview.

Only call after proof_static.check_packet has established exact serialized links
and UV transform. Native PNG output already converts Unity row order.
"""
from array import array
import hashlib
import json
import math
import struct
from pathlib import Path

import bpy

if __package__:
    from .material_sampling import mapped_uv
else:
    from material_sampling import mapped_uv

if __package__:
    from .proof_static import (
        CORE_SCHEMA, SLOT_PROFILE, NOFOG_SHADER, check_packet, EMISSION_PROPERTY, emission_strength,
        validate_bindings, TINT_COLOR, TINT_ID,
    )
else:
    from proof_static import (
        CORE_SCHEMA, SLOT_PROFILE, NOFOG_SHADER, check_packet, EMISSION_PROPERTY, emission_strength,
        validate_bindings, TINT_COLOR, TINT_ID,
    )


# The opaque diffuse fragment has no specular highlight of its own.
# Keep older V1 files readable, but never grant READY to a default glossy lobe.
DIFFUSE_INPUTS = {
    "Metallic": 0., "Roughness": 0., "Specular IOR Level": 0., "IOR": 1.,
    "Coat Weight": 0., "Transmission Weight": 0., "Subsurface Weight": 0.,
    "Sheen Weight": 0., "Alpha": 1., "Emission Strength": 0.,
}


def require(test, label):
    if not test:
        raise ValueError("static material: " + label)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def _bindings(manifest, root):
    if manifest.get("profile") == SLOT_PROFILE:
        # Never accept a caller-supplied "already validated" slot array.
        checked = check_packet(root)
        require(checked["manifest"] == manifest, "altered slot manifest")
        graph, doc = checked["selection"], checked["authored"]
        rows = manifest["slots"]
    else:
        def read(name):
            raw = (Path(root) / name).read_bytes()
            require(digest(raw) == manifest["files"][name], "sidecar SHA")
            return json.loads(raw)
        doc, graph = read("authored.json"), read("selection.json")
        validate_bindings(manifest, graph, doc)
        rows = [manifest]
    return [(m, *_binding(m, slot, graph)) for m, slot in zip(rows, doc["slots"], strict=True)]


def _binding(m, slot, graph):
    shader = next(n for n in graph["linked"] if n["id"] == slot["shader_id"])
    core = m["schema"] == CORE_SCHEMA
    tints = [c["rgba"] for c in slot["colors"] if c["property"] == "_StandaloneColor"]
    require(len(tints) == 1 and len(tints[0]) == 4 and all(0 <= c <= 1 for c in tints[0]),
            "missing or unsupported _StandaloneColor")
    tint = tints[0][:3] + [1.0]
    tex = m["texture"]
    require(type(tex["format"]) is int and tex["format"] in (3, 4, 10, 12, 25), "unsupported RGB format")
    # UnityCsReference GraphicsEnums.cs: TextureColorSpace.Linear=0, sRGB=1.
    require(type(tex["color_space"]) is int and tex["color_space"] in (0, 1), "unknown texture color space")
    tags = {"gdatb_material_id": slot["material_id"], "gdatb_shader_id": slot["shader_id"],
            "gdatb_property": m["main_property"], "gdatb_texture_id": m["texture_id"]}
    tags["gdatb_shader_sha256"] = shader["sha256"]
    tags["gdatb_mapping"] = "wzcorewar-forward-v1" if core else "wzdiffuse-v1"
    if slot["material_id"] == TINT_ID and "slot" in m:
        tags["gdatb_mapping"] = "wzcorewar-tint-v2"
    if shader["sha256"] == NOFOG_SHADER:
        tags["gdatb_mapping"] = "wzcorewar-nofog-v1"
    if "ao" in m:
        tags["gdatb_mapping"] = "wzcorewar-ao-v1"
        tags["gdatb_ao_texture_id"] = m["ao_texture_id"]
    if core:
        tags["gdatb_emission_texture_id"] = m["emission_texture_id"]
    tags["gdatb_serialized_slot"] = json.dumps(slot, sort_keys=True, separators=(",", ":"))
    color_space = "sRGB" if tex["color_space"] else "Non-Color"
    return tags, tint, color_space, emission_strength(slot) if core else 0.0


def _image(root, info, sha, identity, color_space, filename, cache):
    key = ("image", identity, sha, color_space)
    if key in cache:
        return cache[key]
    raw = (Path(root) / filename).read_bytes()
    require(digest(raw) == sha, "texture SHA")
    image = bpy.data.images.load(str(Path(root) / filename), check_existing=False)
    image.name = "RGB " + identity[:16]
    image["gdatb_texture_id"] = identity
    image.colorspace_settings.name = color_space
    # Both reviewed paths sample RGB even when stored alpha is zero.
    image.alpha_mode = "NONE"
    image.filepath_raw = "//" + identity + Path(filename).suffix
    image.pack(data=raw, data_len=len(raw))
    _verify_image(image, info, identity, sha, color_space)
    cache[key] = image
    return image


def _transforms(info):
    """Apply authored UV transform first. Never edit the source mesh's UVs."""
    scale, offset = info.get("scale", [1, 1]), info.get("offset", [0, 0])
    if scale != [1, 1] or offset != [0, 0]:
        yield "Scale + offset", (*scale, 1), (*offset, 0)
    if info.get("orientation", "identity") == "flip_v":
        yield "Storage rows: 1 - V", (1, -1, 1), (0, 1, 0)


def _connect(tree, uv, tex, info, label):
    src = uv.outputs["UV"]
    tex.label = label
    tex.extension = "EXTEND" if info.get("sampler") == "clamp" else "REPEAT"
    transforms = list(_transforms(info))
    for i, (operation, scale, offset) in enumerate(transforms):
        node = tree.nodes.new("ShaderNodeVectorMath")
        node.operation, node.label = "MULTIPLY_ADD", label + " · " + operation
        node.location = (tex.location.x - 245 * (len(transforms) - i), tex.location.y)
        node.inputs[1].default_value = scale
        node.inputs[2].default_value = offset
        tree.links.new(src, node.inputs[0])
        src = node.outputs[0]
    tree.links.new(src, tex.inputs["Vector"])


def _check_path(links, uv, tex, info):
    require(tex.extension == ("EXTEND" if info.get("sampler") == "clamp" else "REPEAT"),
            "sampler extension")
    dst = tex.inputs["Vector"]
    for _, scale, offset in reversed(list(_transforms(info))):
        require(len(dst.links) == 1, "missing UV transform")
        node = dst.links[0].from_node
        require(node.type == "VECT_MATH" and node.operation == "MULTIPLY_ADD"
                and _same(node.inputs[1].default_value, scale)
                and _same(node.inputs[2].default_value, offset), "altered UV transform")
        links.append((node.outputs[0], dst))
        dst = node.inputs[0]
    links.append((uv.outputs["UV"], dst))


def _material(root, manifest, tags, tint, color_space, strength, cache):
    def image_for(role, identity, space):
        file = manifest.get(role + "_file", role + ".png")
        return _image(root, manifest[role], manifest["files"][file], identity, space, file, cache)

    key = ("material", tags["gdatb_material_id"], tags["gdatb_serialized_slot"],
           json.dumps([manifest["texture"], manifest.get("emission"), manifest.get("ao")], sort_keys=True))
    if key in cache:
        return cache[key]
    image = image_for("texture", manifest["texture_id"], color_space)
    label = "Base + emission " if strength else "Base map "
    mat = bpy.data.materials.new(label + tags["gdatb_material_id"][:16])
    for tag, value in tags.items():
        mat[tag] = value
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
    if tags["gdatb_mapping"] == "wzdiffuse-v1":
        mat["gdatb_diffuse_response"] = "opaque-diffuse-v2"
        for socket_name, value in DIFFUSE_INPUTS.items():
            shader.inputs[socket_name].default_value = value
    facing = tree.nodes.new("ShaderNodeNewGeometry")
    back = tree.nodes.new("ShaderNodeBsdfTransparent")
    mix = tree.nodes.new("ShaderNodeMixShader")
    mix.label = "Cull back faces"
    out = tree.nodes.new("ShaderNodeOutputMaterial")
    for node, location in ((uv, (-910 - 245 * max(len(list(_transforms(manifest[r])))
                                              for r in ("texture", "emission") if r in manifest), 0)), (tex, (-700, 0)), (multiply, (-360, 0)),
                           (shader, (-100, 0)), (facing, (-40, 550)), (back, (235, 235)),
                           (mix, (475, 0)), (out, (700, 0))):
        node.location = location
    _connect(tree, uv, tex, manifest["texture"], "_MainTex")
    tree.links.new(tex.outputs["Color"], multiply.inputs[1])
    base = multiply.outputs[0]
    if "ao" in manifest:
        # FORWARDBASE: base *= pow(AO.r, _AOIntensity); independent UV1.
        # The same multiplier must never be applied to the emission branch.
        secondary = tree.nodes.new("ShaderNodeUVMap")
        secondary.uv_map = "UV1"
        ao = tree.nodes.new("ShaderNodeTexImage")
        ao.image = image_for("ao", manifest["ao_texture_id"], "sRGB")
        channels = tree.nodes.new("ShaderNodeSeparateColor")
        channels.mode, channels.label = "RGB", "_AO · R"
        power = tree.nodes.new("ShaderNodeMath")
        power.operation, power.label = "POWER", "_AOIntensity"
        power.inputs[1].default_value = manifest["ao_intensity"]
        blend = tree.nodes.new("ShaderNodeMixRGB")
        blend.label, blend.blend_type = "Base × AO", "MULTIPLY"
        blend.inputs[0].default_value = 1
        for node in (uv, tex, multiply):
            node.location.x -= 450
        for node, location in ((secondary, (-1450, -800)), (ao, (-1150, -800)),
                               (channels, (-800, -800)), (power, (-595, -800)), (blend, (-355, 0))):
            node.location = location
        _connect(tree, secondary, ao, manifest["ao"], "_AO")
        tree.links.new(ao.outputs["Color"], channels.inputs[0])
        tree.links.new(channels.outputs[0], power.inputs[0])
        tree.links.new(base, blend.inputs[1])
        tree.links.new(power.outputs[0], blend.inputs[2])
        base = blend.outputs[0]
    tree.links.new(base, shader.inputs["Base Color"])
    tree.links.new(facing.outputs["Backfacing"], mix.inputs[0])
    tree.links.new(shader.outputs["BSDF"], mix.inputs[1])
    tree.links.new(back.outputs[0], mix.inputs[2])
    tree.links.new(mix.outputs[0], out.inputs["Surface"])
    if strength:
        glow = tree.nodes.new("ShaderNodeTexImage")
        glow.label = EMISSION_PROPERTY
        glow.location = (tex.location.x, -390)
        glow.image = image_for("emission", manifest["emission_texture_id"], "sRGB")
        _connect(tree, uv, glow, manifest["emission"], EMISSION_PROPERTY)
        light = glow.outputs["Color"]
        if tags["gdatb_mapping"] == "wzcorewar-tint-v2":
            factor = tree.nodes.new("ShaderNodeMixRGB")
            factor.location = (-360, -390)
            factor.label, factor.blend_type = "_EmisColor × _EmissivieTexture", "MULTIPLY"
            factor.inputs[0].default_value = 1.
            colors = json.loads(tags["gdatb_serialized_slot"])["colors"]
            color, = [row["rgba"] for row in colors if row["property"] == "_EmisColor"]
            require(color == TINT_COLOR, "unreviewed emission multiplier")
            factor.inputs[2].default_value = color
            tree.links.new(light, factor.inputs[1])
            light = factor.outputs[0]
        tree.links.new(light, shader.inputs["Emission Color"])
        shader.inputs["Emission Strength"].default_value = strength
    tree.nodes.active = tex
    cache[key] = mat
    return mat


def _indices(mesh, count):
    groups = mesh.attributes.get("unity_submesh")
    require(groups and groups.domain == "FACE" and groups.data_type == "INT" and mesh.polygons,
            "missing submesh attribute")
    indices = [groups.data[p.index].value for p in mesh.polygons]
    require(set(indices) == set(range(count)), "empty or unbound submesh")
    return indices


def _secondary_uv(mesh, manifest, *, create=False):
    """An existing UV1 on a shared mesh must agree. Never replace or repair it."""
    row = manifest.get("mesh", {}).get("uv1")
    if not row:
        return
    require(len(mesh.vertices) == row["vertices"], "UV1 vertex count")
    expected = array("f", (v for loop in mesh.loops for v in row["uv"][loop.vertex_index]))
    layer = mesh.uv_layers.get("UV1")
    if create and layer is None:
        layer = mesh.uv_layers.new(name="UV1", do_init=False)
        layer.data.foreach_set("uv", expected)
        mesh.uv_layers.active = mesh.uv_layers["UV0"]
        mesh.uv_layers["UV0"].active_render = True
    require(layer and len(layer.data) == len(mesh.loops), "missing UV1")
    actual = array("f", [0]) * len(expected)
    layer.data.foreach_get("uv", actual)
    require(actual == expected, "altered secondary UV coordinates")


def apply_slots(obj, manifest, root, *, object_link=False, cache=None):
    """Build all verified slots. A caller-owned cache is valid for one Blender file only."""
    bindings = _bindings(manifest, root)
    cache = {} if cache is None else cache
    indices = _indices(obj.data, len(bindings))
    existing = len(obj.material_slots)
    if existing:
        require(object_link and existing == len(bindings), "refusing to replace mesh materials")
        require(all(p.material_index == i for p, i in zip(obj.data.polygons, indices, strict=True)),
                "shared mesh slot layout")
    _secondary_uv(obj.data, manifest, create=True)
    materials = [_material(root, *binding, cache) for binding in bindings]
    for i, mat in enumerate(materials):
        if not existing:
            obj.data.materials.append(None if object_link else mat)
        if object_link:
            obj.material_slots[i].link = "OBJECT"
            obj.material_slots[i].material = mat
    if not existing:
        for polygon, index in zip(obj.data.polygons, indices, strict=True):
            polygon.material_index = index
    return verify_slots(obj, manifest, root, object_link=object_link)


apply = apply_slots


def _samples(mesh, uv, image, tint, slot, info):
    """Bounded diagnostic, NOT a rendered pixel or a GPU-sampler comparison."""
    w, h = image.size
    faces = [p for p in mesh.polygons if p.material_index == slot]
    step = max(1, math.ceil(len(faces) / 1024))
    chromatic = count = 0
    # Blender can expand the whole image on every pixel read. Read the
    # buffer once, within the same 16 MP budget as the CPU color check.
    pixels = image.pixels
    if w * h <= 16_777_216:
        pixels = array("f", [0.0]) * (4 * w * h)
        image.pixels.foreach_get(pixels)
    for face in faces[::step]:
        corners = [uv.data[j].uv for j in face.loop_indices]
        require(len(corners) == 3, "triangle topology")
        u, v = [sum(c[axis] for c in corners) / 3 for axis in (0, 1)]
        require(math.isfinite(u) and math.isfinite(v), "finite UVs")
        u, v = mapped_uv((u, v), info.get("scale", [1, 1]), info.get("offset", [0, 0]),
                         info.get("orientation", "identity"))
        if info.get("sampler") == "clamp":
            x, y = max(0, min(w-1, int(u*w))), max(0, min(h-1, int(v*h)))
        else:
            x, y = int((u % 1) * w) % w, int((v % 1) * h) % h
        index = 4 * (y * w + x)
        rgba = pixels[index:index + 4]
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


def verify_slots(obj, manifest, root, *, object_link=False):
    bindings = _bindings(manifest, root)
    indices = _indices(obj.data, len(bindings))
    require(len(obj.material_slots) == len(bindings)
            and all(p.material_index == i for p, i in zip(obj.data.polygons, indices, strict=True)),
            "face to material slot mismatch")
    _secondary_uv(obj.data, manifest)
    results = []
    for i, binding in enumerate(bindings):
        slot = obj.material_slots[i]
        require(slot.link == ("OBJECT" if object_link else "DATA"), "material link mode")
        require(object_link or slot.material == obj.data.materials[i], "mesh material")
        results.append(_verify_material(obj.data, slot.material, i, *binding))
    if manifest.get("profile") != SLOT_PROFILE:
        return results[0]
    return dict(mapping=SLOT_PROFILE, slots=results,
                centroid_samples=sum(r["centroid_samples"] for r in results),
                chromatic_samples=sum(r["chromatic_samples"] for r in results))


verify = verify_slots


def _verify_material(mesh, mat, slot, manifest, tags, tint, color_space, strength):
    require(mat and mat.node_tree, "missing material")
    require(all(mat.get(k) == v for k, v in tags.items()), "material identity")
    require(_same(mat.diffuse_color, tint) and mat.surface_render_method == "DITHERED",
            "diffuse tint or surface settings")
    layer = mesh.uv_layers.get("UV0")
    require(layer and layer.active_render and layer == mesh.uv_layers.active, "active UV0")
    tree = mat.node_tree
    nodes = {n.type: n for n in tree.nodes}
    ambient = "ao" in manifest
    tinted = tags["gdatb_mapping"] == "wzcorewar-tint-v2"
    changes = sum(len(list(_transforms(manifest[r]))) for r in ("texture", "emission", "ao") if r in manifest)
    extra = {"SEPARATE_COLOR", "MATH"} if ambient else set()
    require(len(tree.nodes) == (14 if ambient else 10 if tinted else 9 if strength else 8) + changes
            and set(nodes) - {"VECT_MATH"} - extra == {
        "UVMAP", "TEX_IMAGE", "BSDF_PRINCIPLED", "OUTPUT_MATERIAL",
        "MIX_RGB", "NEW_GEOMETRY", "BSDF_TRANSPARENT", "MIX_SHADER"
    } and not any(n.mute for n in tree.nodes), "missing, muted or extra nodes")
    textures = [n for n in tree.nodes if n.type == "TEX_IMAGE"]
    uv_maps = {n.uv_map: n for n in tree.nodes if n.type == "UVMAP"}
    require(set(uv_maps) == ({"UV0", "UV1"} if ambient else {"UV0"}), "UV inputs")
    uv, tex = uv_maps["UV0"], tree.nodes.active
    require(tex in textures and len(textures) == (3 if ambient else 2 if strength else 1), "active base map")
    shader, out = nodes["BSDF_PRINCIPLED"], nodes["OUTPUT_MATERIAL"]
    if mat.get("gdatb_diffuse_response") or manifest.get("source_scope") == "prefab":
        require(mat.get("gdatb_diffuse_response") == "opaque-diffuse-v2"
                and all(shader.inputs[k].default_value == v and not shader.inputs[k].is_linked
                        for k, v in DIFFUSE_INPUTS.items()), "unreviewed diffuse lobe")
    require(out.is_active_output and out.target == "ALL" and tree.nodes.active == tex,
            "active output or texture")
    require(uv.uv_map == "UV0" and not uv.from_instancer and all(
        t.projection == "FLAT" and t.interpolation == "Linear"
        for t in textures), "texture mapping")
    factors = [node for node in tree.nodes if node.type == "MIX_RGB"]
    multiply = next((n for n in factors if n.inputs[1].links and n.inputs[1].links[0].from_node == tex), None)
    require(multiply and len(factors) == (2 if ambient or tinted else 1), "base tint binding")
    facing = nodes["NEW_GEOMETRY"]
    mix, back = nodes["MIX_SHADER"], nodes["BSDF_TRANSPARENT"]
    require(multiply.blend_type == "MULTIPLY" and not multiply.use_alpha and not multiply.use_clamp
            and multiply.inputs[0].default_value == 1
            and _same(multiply.inputs[2].default_value, tint), "disconnected tint or factor")
    require(_same(shader.inputs["Base Color"].default_value, tint)
            and shader.inputs["Alpha"].default_value == 1
            and shader.inputs["Emission Strength"].default_value == strength
            and _same(back.inputs["Color"].default_value, (1, 1, 1, 1)),
            "shader defaults")
    links = [
        (tex.outputs["Color"], multiply.inputs[1]),

        (facing.outputs["Backfacing"], mix.inputs[0]),
        (shader.outputs["BSDF"], mix.inputs[1]),
        (back.outputs[0], mix.inputs[2]),
        (mix.outputs[0], out.inputs["Surface"]),
    ]
    _check_path(links, uv, tex, manifest["texture"])
    ao = None
    base = multiply.outputs[0]
    if ambient:
        ao = next((t for t in textures if t.image and t.image.get("gdatb_texture_id") ==
                   manifest["ao_texture_id"]), None)
        power, channels = nodes["MATH"], nodes["SEPARATE_COLOR"]
        blend = next(n for n in factors if n != multiply)
        require(ao and not uv_maps["UV1"].from_instancer and channels.mode == "RGB"
                and power.operation == "POWER" and not power.use_clamp
                and power.inputs[1].default_value == manifest["ao_intensity"]
                and blend.blend_type == "MULTIPLY" and not blend.use_alpha and not blend.use_clamp
                and blend.inputs[0].default_value == 1, "AO input or exponent")
        _check_path(links, uv_maps["UV1"], ao, manifest["ao"])
        links.extend([(ao.outputs["Color"], channels.inputs[0]), (channels.outputs[0], power.inputs[0]),
                      (base, blend.inputs[1]), (power.outputs[0], blend.inputs[2])])
        base = blend.outputs[0]
    links.append((base, shader.inputs["Base Color"]))
    if strength:
        glow = next(t for t in textures if t != tex and t != ao)
        _check_path(links, uv, glow, manifest["emission"])
        light = glow.outputs["Color"]
        if tinted:
            factor = next(n for n in factors if n != multiply)
            require(factor.blend_type == "MULTIPLY" and not factor.use_alpha and not factor.use_clamp
                    and factor.inputs[0].default_value == 1 and _same(factor.inputs[2].default_value, TINT_COLOR),
                    "wrong emission tint")
            links.append((light, factor.inputs[1]))
            light = factor.outputs[0]
        links.append((light, shader.inputs["Emission Color"]))
    require(len(tree.links) == len(links), "unexpected shader links")
    for src, dst in links:
        require(len(dst.links) == 1 and dst.links[0].from_socket == src
                and dst.links[0].is_valid and not dst.links[0].is_muted, "disconnected shader")
    sha = _verify_image(tex.image, manifest["texture"], manifest["texture_id"],
                        manifest["files"][manifest.get("texture_file", "texture.png")], color_space)
    info = manifest["texture"]
    result = dict(material_id=tags["gdatb_material_id"], texture_id=manifest["texture_id"],
                  packed_sha256=sha, color_space=color_space, property=tags["gdatb_property"],
                  width=info["width"], height=info["height"], mapping=tags["gdatb_mapping"],
                  shader_sha256=tags["gdatb_shader_sha256"], tint_property="_StandaloneColor",
                  tint=tint, cull="Back", **_samples(mesh, layer, tex.image, tint, slot, info))
    if strength:
        identity = manifest["emission_texture_id"]
        sha = _verify_image(glow.image, manifest["emission"], identity,
                            manifest["files"][manifest.get("emission_file", "emission.png")], "sRGB")
        result["emission"] = dict(property=EMISSION_PROPERTY, texture_id=identity,
                                  color_space="sRGB", packed_sha256=sha, strength=strength)
    if tinted:
        result["emission"].update(tint=TINT_COLOR[:], tint_property="_EmisColor")
    result["shader_id"] = tags["gdatb_shader_id"]
    result["serialized_slot_sha256"] = digest(tags["gdatb_serialized_slot"].encode())
    if ambient:
        identity = manifest["ao_texture_id"]
        sha = _verify_image(ao.image, manifest["ao"], identity, manifest["files"][manifest["ao_file"]], "sRGB")
        result["ao"] = dict(property="_AO", texture_id=identity, channel="R", uv_set=1, color_space="sRGB",
                            packed_sha256=sha, power=manifest["ao_intensity"], uv_sha256=manifest["uv1_sha256"])
    if "slot" in manifest:
        result["slot"] = slot
        for key in ("UV0", "UV1") if ambient else ("UV0",):
            coords = mesh.uv_layers[key].data
            result[key.lower() + "_corner_sha256"] = digest(
                b"".join(struct.pack("<2f", *loop.uv) for loop in coords))
        for role in ("texture", "emission", "ao"):
            if role in manifest:
                entry = result if role == "texture" else result[role]
                entry.update({k: manifest[role][k] for k in ("sampler", "orientation", "scale", "offset")})
    return result


def _verify_image(image, info, identity, expected_sha, color_space):
    require(image and image.source == "FILE" and image.get("gdatb_texture_id") == identity
            and not image.is_dirty and len(image.packed_files) == 1, "unpacked or edited image")
    sha = digest(image.packed_file.data)
    require(sha == expected_sha, "packed image SHA")
    require(image.colorspace_settings.name == color_space and image.alpha_mode == "NONE",
            "texture color settings")
    require(tuple(image.size) == (info["width"], info["height"]) and image.channels == 4
            and image.has_data and len(image.pixels) == info["width"] * info["height"] * 4,
            "texture decode or dimensions")
    return sha
