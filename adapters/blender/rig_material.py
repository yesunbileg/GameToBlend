"""Scoped LOD0 color preparation from exact, resolved native slots.

The reviewed pass is not a model for Unity's lights, rim, mip policy or events.
No bpy code from a player or user file is ever evaluated.
"""

import tempfile
from pathlib import Path

import bpy
from rig_contract import digest, palette_bins

from game_direct_api.dots import require


def image_from_packet(data):
    png = bytes.fromhex(data["png_hex"])
    require(digest(png) == data["output_sha256"], "texture digest")
    with tempfile.TemporaryDirectory(prefix="gda-rig-") as scratch:
        path = Path(scratch, "image.png")
        path.write_bytes(png)
        img = bpy.data.images.load(str(path), check_existing=False)
        img.name = data["name"]
        img.colorspace_settings.name = data["color_space"]
        img.alpha_mode = "CHANNEL_PACKED"
        require(list(img.size) == [data["width"], data["height"]], "image dimensions")
        img.filepath_raw = "//" + data["source"]["id"] + ".png"
        img.pack(data=png, data_len=len(png))
        require(
            img.packed_file and digest(img.packed_file.data) == data["output_sha256"],
            "failed to pack source texture",
        )
        img["source_id"] = data["source"]["id"]
    return img


def decorate(mesh, part, material):
    if material["kind"] != "awake":
        return
    palette = material["palette"]["colors"]
    require(len(palette) == 16, "wrong actor palette")
    indices = palette_bins(part["uv"][2], part["faces"])
    attr = mesh.color_attributes.new(name="UnityAwakePaletteRGB", type="FLOAT_COLOR", domain="POINT")
    attr.data.foreach_set("color", [x for i in indices for x in palette[i]])


def make_material(src, images):
    kind = src["kind"]
    colors, floats = src["colors"], src["floats"]
    want = {
        "core": {"_MainTex", "_EmissivieTexture"},
        "wrapped": {"_MainTex"},
        "awake": {"_MainTex"},
        "worm": {"_MainTex", "_EmissivieTexture", "_BloodTexture"},
    }[kind]
    active = {k for k, b in src["bindings"].items() if b["active"]}
    require(active == want, "unproven shader slot")
    mat = bpy.data.materials.new(src["name"])
    mat["source_id"] = src["source"]["id"]
    mat["shader_sha256"] = src["shader"]["sha256"]
    mat.use_nodes = True
    mat.use_backface_culling = True
    tree = mat.node_tree
    tree.nodes.clear()

    def node(name, label, x, y):
        n = tree.nodes.new(name)
        n.name = n.label = label
        n.location = (x, y)
        return n

    def bind(socket, value):
        if isinstance(value, bpy.types.NodeSocket):
            tree.links.new(value, socket)
        else:
            socket.default_value = value

    def vector(op, label, first, second, x, y):
        n = node("ShaderNodeVectorMath", label, x, y)
        n.operation = op
        bind(n.inputs[0], first)
        bind(n.inputs[1], second)
        return n.outputs[0]

    def sample(prop, y):
        b = src["bindings"][prop]
        expected = int(prop == "_BloodTexture")
        require(
            b["uv"] == expected and b["scale"] == [1, 1] and b["offset"] == [0, 0],
            "unsupported texture coordinate",
        )
        uv = node("ShaderNodeUVMap", prop + " UV", -1580, y)
        uv.uv_map = "UV" + str(expected)
        tex = node("ShaderNodeTexImage", prop, -1350, y)
        tex.image = images[b["texture_id"]]
        tex.interpolation = "Linear"
        tex.extension = "REPEAT"
        bind(tex.inputs["Vector"], uv.outputs["UV"])
        return tex

    signal = sample("_MainTex", 500).outputs["Color"]
    emission = None
    if "_EmissivieTexture" in active:
        glow = sample("_EmissivieTexture", -440).outputs["Color"]
        mult = [x * floats["_EmissiveIntensity"] for x in colors["_EmisColor"][:3]]
        emission = vector("MULTIPLY", "Emission", glow, mult, -960, -440)
    # WzCoreWar uses its serialized standalone color, not the character
    # shader's _TintColorHack. Emission remains independent of base tint.
    tint = "_StandaloneColor" if kind == "core" else "_TintColorHack"
    signal = vector("MULTIPLY", "Tint", signal, colors[tint][:3], -960, 500)
    if kind != "core":
        if kind == "awake":
            pal = node("ShaderNodeVertexColor", "Palette (source UV2)", -960, 160)
            pal.layer_name = "UnityAwakePaletteRGB"
            signal = vector("MULTIPLY", "Local palette", signal, pal.outputs["Color"], -730, 500)
        if kind == "worm":
            require(
                floats["_DISSOLVE"] == 0
                and not src["keywords"]
                and not src["bindings"]["_DissolveTexture"]["active"],
                "Worm pass changed",
            )
            mask = sample("_BloodTexture", 30)
            blood = colors["_BloodColor"]
            tinted = vector("MULTIPLY", "Mask tint", mask.outputs["Color"], blood[:3], -960, 80)
            fac = node("ShaderNodeMath", "Mask alpha", -960, -155)
            fac.operation = "MULTIPLY"
            bind(fac.inputs[0], mask.outputs["Alpha"])
            bind(fac.inputs[1], blood[3])
            mix = node("ShaderNodeMixRGB", "RGB coverage only", -720, 410)
            bind(mix.inputs[0], fac.outputs[0])
            bind(mix.inputs[1], signal)
            bind(mix.inputs[2], tinted)
            signal = vector("ADD", "Deferred source term", mix.outputs[0], emission, -510, 410)
        w = floats["_LambertWrapHack"]
        signal = vector("MULTIPLY", "Wrap", signal, [w] * 3, -290, 410)
        signal = vector("ADD", "Offset", signal, [1 - w] * 3, -80, 410)
        signal = vector("MAXIMUM", "Minimum", signal, [0.1] * 3, 130, 410)
        signal = vector("MINIMUM", "Maximum", signal, [3.0] * 3, 340, 410)

    bsdf = node("ShaderNodeBsdfPrincipled", "Prepared inputs", 580, 410)
    bind(bsdf.inputs["Base Color"], signal)
    if emission is not None:
        bind(bsdf.inputs["Emission Color"], emission)
        bind(bsdf.inputs["Emission Strength"], 1.0)
    # The viewport culling flag alone does not enforce the compiled Back
    # policy for a Cycles render. Route back faces to a transparent shader.
    geometry = node("ShaderNodeNewGeometry", "Geometry", 650, 990)
    back = node("ShaderNodeBsdfTransparent", "Back faces", 945, 620)
    bind(back.inputs[0], (1.0, 1.0, 1.0, 1.0))
    facing = node("ShaderNodeMixShader", "Face culling", 1200, 450)
    bind(facing.inputs[0], geometry.outputs["Backfacing"])
    bind(facing.inputs[1], bsdf.outputs[0])
    bind(facing.inputs[2], back.outputs[0])
    out = node("ShaderNodeOutputMaterial", "Material", 1450, 410)
    bind(out.inputs["Surface"], facing.outputs[0])
    tree.nodes.active = tree.nodes["_MainTex"]
    return mat
