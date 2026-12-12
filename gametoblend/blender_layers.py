"""Build and verify the multiplicative layer of a reviewed Unity forward pass."""

import math

from .common import Hold


def _clamp_steps(rule):
    # clamp(rgb * wrap + (1 - wrap), 0.1, 3.0), independently per channel.
    scale = rule["scale"]
    return (("Scale", "MULTIPLY_ADD", (scale, 1 - scale)),
            ("Floor", "MAXIMUM", (rule["min"],)),
            ("Ceiling", "MINIMUM", (rule["max"],)))


def map_diffuse_clamp(graph, color, rule, tint):
    source = color.links[0].from_socket if color.links else None
    for index, (name, operation, constants) in enumerate(_clamp_steps(rule)):
        node = graph.nodes.new("ShaderNodeVectorMath")
        node.name = "Diffuse " + name
        node.operation = operation
        node.location = (190 * index, 290)
        if source is None:
            node.inputs[0].default_value = tint[:3]
        else:
            graph.links.new(source, node.inputs[0])
        for i, value in enumerate(constants, 1):
            node.inputs[i].default_value = [value] * 3
        source = node.outputs["Vector"]
    graph.links.new(source, color)


def verify_diffuse_clamp(nodes, color, rule, linked_from, close_flat):
    for name, operation, constants in reversed(_clamp_steps(rule)):
        node = nodes.get("Diffuse " + name)
        if not (node and node.bl_idname == "ShaderNodeVectorMath" and not node.mute
                and node.operation == operation and linked_from(color, node.outputs["Vector"])
                and all(not node.inputs[i].is_linked and close_flat(node.inputs[i].default_value, [value] * 3)
                        for i, value in enumerate(constants, 1))):
            raise Hold(f"Source diffuse {name.lower()} changed or disconnected")
        color = node.inputs[0]
    return color


def map_layer(graph, color, layer, images, metadata, map_texture):
    """TINTED_BASE * RED(layer) ** exponent. Keep the mask independent of alpha."""
    texture = map_texture(graph, "Layer", layer["texture"], images, metadata, layer["uv_map"], 520)
    texture.label = layer["texture_slot"]
    channels = graph.nodes.new("ShaderNodeSeparateColor")
    channels.name = "Source Layer Channels"
    channels.location = (-120, 520)
    graph.links.new(texture.outputs["Color"], channels.inputs["Color"])
    mask = channels.outputs["Red"]
    if layer.get("exponent") is not None:
        power = graph.nodes.new("ShaderNodeMath")
        power.name = "Source AO Intensity"
        power.location = (60, 540)
        power.operation = "POWER"
        power.inputs[1].default_value = layer["exponent"]
        graph.links.new(mask, power.inputs[0])
        mask = power.outputs[0]
    multiply = graph.nodes.new("ShaderNodeMixRGB")
    multiply.name = "Source Layer Multiply"
    multiply.location = (180, 260)
    multiply.blend_type = "MULTIPLY"
    multiply.inputs[0].default_value = 1
    graph.links.new(graph.nodes["Source Tint"].outputs[0], multiply.inputs[1])
    graph.links.new(mask, multiply.inputs[2])
    graph.links.new(multiply.outputs[0], color)


def verify_layer(nodes, color, layer, images, verify_texture, linked_from):
    """Follow the evaluated mask branch back to its source. Return the tinted RGB socket."""
    tex = verify_texture(nodes, "Layer", layer["texture"], images, layer["uv_map"])
    channels = nodes.get("Source Layer Channels")
    if not (layer["channel"] == "red" and layer["operation"] == "multiply"
            and tex.image.alpha_mode == "CHANNEL_PACKED" and not tex.outputs["Alpha"].is_linked
            and channels and channels.bl_idname == "ShaderNodeSeparateColor"
            and not channels.mute and channels.mode == "RGB"
            and linked_from(channels.inputs["Color"], tex.outputs["Color"])):
        raise Hold("Source layer must read RGB independently of alpha")
    mask = channels.outputs["Red"]
    if layer.get("exponent") is not None:
        power = nodes.get("Source AO Intensity")
        if not (power and power.bl_idname == "ShaderNodeMath" and not power.mute
                and power.operation == "POWER" and not power.use_clamp
                and linked_from(power.inputs[0], mask) and not power.inputs[1].is_linked
                and math.isclose(power.inputs[1].default_value, layer["exponent"], rel_tol=1e-6)):
            raise Hold("Source AO red channel or intensity changed")
        mask = power.outputs[0]
    multiply = nodes.get("Source Layer Multiply")
    if not (multiply and multiply.bl_idname == "ShaderNodeMixRGB" and not multiply.mute
            and multiply.blend_type == "MULTIPLY" and not multiply.use_clamp and not multiply.use_alpha
            and not multiply.inputs[0].is_linked and multiply.inputs[0].default_value == 1
            and linked_from(multiply.inputs[2], mask) and linked_from(color, multiply.outputs[0])):
        raise Hold("Source layer red-channel multiplication changed or disconnected")
    return multiply.inputs[1]
