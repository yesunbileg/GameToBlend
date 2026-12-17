"""Blender-only UV raster measurements in the unsaved swatch scene."""
import bpy
from swatch_precision import MAX_FIXED_CONTROLS, RGB_TOLERANCE, raster_coordinates


def rgb_errors(actual, reference):
    return [max(abs(a[j] - b[j]) for j in range(3))
            for a, b in zip(actual[:-1], reference, strict=True)]


def _need(ok, why):
    if not ok:
        raise ValueError(why)


def _uv(tree):
    node, = [n for n in tree.nodes if n.type == "UVMAP" and n.uv_map == "UV0"]
    return node


def reproduce(n, samples, actual, reference, reference_at, target, emit, offenders,
              initial, *, sample, validate):
    # Both independent controls must pass. Never pick the closer reference.
    _need(0 < len(offenders) <= MAX_FIXED_CONTROLS, "bounded exact UV controls")
    material = target.active_material
    tree = material.node_tree
    color, strength = emit.inputs["Color"], emit.inputs["Strength"]
    link, intensity = color.links[0].from_socket, strength.default_value
    meter = tree.nodes.new("ShaderNodeVectorMath")
    try:
        meter.operation = "ABSOLUTE"
        tree.links.new(_uv(tree).outputs["UV"], meter.inputs[0])
        tree.links.new(meter.outputs[0], color)
        strength.default_value = 1.0
        measured = sample(n, len(samples))
        validate(measured)
        seen, ulp = raster_coordinates(samples[:-1], (m[:2] for m in measured[:-1]))
    finally:
        tree.nodes.remove(meter)
        tree.links.new(link, color)
        strength.default_value = intensity
    raster_error = max(rgb_errors(actual, map(reference_at, seen)))
    _need(raster_error < RGB_TOLERANCE, f"raster RGB error {raster_error:.8g}")
    copies = []
    mesh = target.data
    initial_slots = len(mesh.materials)
    try:
        for index in offenders:
            witness = material.copy()
            copies.append(witness)
            mesh.materials.append(witness)
            mesh.polygons[index].material_index = len(mesh.materials) - 1
            nt = witness.node_tree
            position = nt.nodes.new("ShaderNodeCombineXYZ")
            position.inputs[0].default_value, position.inputs[1].default_value = samples[index]
            # Override only coordinates; preserve all sampler transforms and graph values.
            for socket in [edge.to_socket for edge in _uv(nt).outputs["UV"].links]:
                nt.links.new(position.outputs[0], socket)
        fixed = sample(n, len(samples))
        validate(fixed)
        fixed_error = max(rgb_errors(fixed, reference))
        _need(fixed_error < RGB_TOLERANCE, f"fixed-coordinate RGB error {fixed_error:.8g}")
    finally:
        for index in offenders:
            mesh.polygons[index].material_index = 0
        while len(mesh.materials) > initial_slots:
            mesh.materials.pop(index=len(mesh.materials) - 1)
        for witness in copies:
            bpy.data.materials.remove(witness)
    return fixed, dict(raster_error=raster_error, fixed_error=fixed_error,
                       ideal_error=initial, max_ulp=ulp, fixed_count=len(offenders))
