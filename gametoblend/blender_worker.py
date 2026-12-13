"""Executed by Blender's Python in the local file-decoding sandbox."""
import hashlib
import math
import struct
import sys
from contextlib import contextmanager
from functools import cache
from pathlib import Path
from time import perf_counter

import bpy
from mathutils import Matrix, Quaternion, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from gametoblend.animation import channel_sample
from gametoblend.blender_layers import (
    map_diffuse_clamp,
    map_layer,
    verify_diffuse_clamp,
    verify_layer,
)
from gametoblend.blender_retime import TIMEBASE, note_native_timebase
from gametoblend.common import (
    Hold,
    artifact,
    data_hash,
    dump,
    encode,
    error_text,
    file_hash,
    read,
    safe_name,
)
from gametoblend.materials import SHADERS, material_approximations, material_checks

UNITY_TO_BLEND = Matrix(((1, 0, 0, 0), (0, 0, 1, 0), (0, 1, 0, 0), (0, 0, 0, 1)))
AXES = (0, 2, 1)
FPS = 30
TOL = 2e-5
NORMAL_TOL = 0.0012
MAX_FRAME = bpy.types.Scene.bl_rna.properties["frame_end"].hard_max


def axes(vector):
    return tuple(vector[i] for i in AXES)


def named(label, uid):
    return safe_name(label).encode("utf-8")[:43].decode("utf-8", errors="ignore") + " · " + uid[:12]


def tag(block, uid, name):
    block["unity_id"] = uid
    block["unity_name"] = name
    return block


def activate(obj):
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj


def transform(spec):
    x, y, z, w = spec["rotation"]
    q = Quaternion((w, -x, -z, -y))
    if abs(q.magnitude - 1) > 0.002:
        raise Hold(f"Source Transform {spec['name']!r} does not have a unit rotation")
    return Matrix.LocRotScale(axes(spec["position"]), q.normalized(), axes(spec["scale"]))


def bind_frame(values):
    """Factor a positive uniform scale out of the bone's rest frame."""
    source = UNITY_TO_BLEND @ Matrix(values) @ UNITY_TO_BLEND
    check(all(math.isfinite(x) for row in source for x in row) and tuple(source[3]) == (0., 0., 0., 1.),
          "Source bind pose is not a finite affine matrix")
    try:
        converted = source.inverted()
    except ValueError as exc:
        raise Hold("Singular source bind pose") from exc
    rotation = converted.to_3x3()
    if (abs(rotation.determinant() - 1) <= TOL
            and close_flat(rotation.transposed() @ rotation, Matrix.Identity(3))):
        return converted, 1.
    # A Blender rest bone has no scale. For a rest frame R S, the
    # deformation is pose S^-1 R^-1. Keep R in the rig and S^-1 on a
    # local child of the source Transform. Never discard shear or reflection.
    factor = source.col[0].to_3d().length
    rest = converted @ Matrix.Scale(factor, 4)
    rotation = rest.to_3x3()
    if (abs(rotation.determinant() - 1) > TOL
            or not close_flat(rotation.transposed() @ rotation, Matrix.Identity(3))
            or not close_flat(Matrix.Scale(factor, 4) @ rest.inverted(), source)):
        raise Hold("Scaled, sheared, or mirrored bind matrices require a verified rig adapter")
    return rest, factor


def translated_bind(values):
    return bind_frame(values)[0]


def source_normals(mesh, values):
    if len(values) != len(mesh.vertices):
        raise Hold("Source vertex normal count differs from vertex count")
    normals = []
    for value in values:
        if (len(value) != len(values[0]) or len(value) not in {3, 4}
                or len(value) == 4 and value[3] != 0 or not all(math.isfinite(v) for v in value)):
            raise Hold("Source vertex normal has invalid components")
        normal = Vector(axes(value)).normalized()
        if not all(math.isfinite(v) for v in normal) or normal.length_squared == 0:
            raise Hold("Source vertex normal has invalid direction")
        normals.append(normal)
    return normals


def normal_mismatch(mesh, normals):
    if not mesh.has_custom_normals or len(mesh.corner_normals) != len(mesh.loops):
        return f"Source vertex normals changed on mesh {mesh.name!r}: missing custom corner normals"
    for loop, corner in zip(mesh.loops, mesh.corner_normals, strict=True):
        expected = normals[loop.vertex_index]
        if not close_flat(corner.vector, expected, tol=NORMAL_TOL):
            error = max(abs(a - b) for a, b in zip(corner.vector, expected, strict=True))
            return (f"Source vertex normals changed on mesh {mesh.name!r} at corner {loop.index} "
                    f"(vertex {loop.vertex_index}): component error {error:.8g}, tolerance {NORMAL_TOL}")
    return None


def has_loose_vertices(mesh):
    return len({loop.vertex_index for loop in mesh.loops}) < len(mesh.vertices)


def verify_source_normals(mesh, values):
    normals = source_normals(mesh, values)
    if reason := normal_mismatch(mesh, normals):
        raise Hold(reason)
    if len(values[0]) == 4:
        w = mesh.attributes.get("UnityNormalW")
        check(w and w.domain == "POINT" and w.data_type == "FLOAT"
              and [v.value for v in w.data] == [v[3] for v in values],
              "Source normal fourth components changed")
    if has_loose_vertices(mesh):
        attr = mesh.attributes.get("UnityNormal")
        check(attr is not None and attr.domain == "POINT" and attr.data_type == "FLOAT_VECTOR"
              and close_flat([item.vector for item in attr.data], normals),
              "Source point vertex normals changed")


def set_source_normals(mesh, values):
    normals = source_normals(mesh, values)
    mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
    mesh.normals_split_custom_set_from_vertices([axes(value) for value in values])
    # Blender 5.1.2 supports a native float corner attribute. Keep the
    # conventional encoding unless it demonstrably loses source precision.
    if reason := normal_mismatch(mesh, normals):
        if bpy.app.version < (5, 1, 2):
            raise Hold(f"{reason}. Blender {bpy.app.version_string} uses legacy normal encoding. "
                       "Retry in Blender 5.1.2 or newer for float corner normals.")
        legacy = mesh.attributes.get("custom_normal")
        if legacy is None or legacy.domain != "CORNER" or legacy.data_type != "INT16_2D":
            raise Hold(reason)
        mesh.attributes.remove(legacy)
        attr = mesh.attributes.new(name="custom_normal", type="FLOAT_VECTOR", domain="CORNER")
        attr.data.foreach_set("vector", [v for loop in mesh.loops for v in normals[loop.vertex_index]])
        mesh.update()
        if reason := normal_mismatch(mesh, normals):
            raise Hold(reason)
    # The displayed normal layer is per-corner. Retain a per-point copy only
    # when some source normals cannot be represented by a face corner.
    if has_loose_vertices(mesh):
        attr = mesh.attributes.new(name="UnityNormal", type="FLOAT_VECTOR", domain="POINT")
        attr.data.foreach_set("vector", [component for normal in normals for component in normal])


def uv_float(value):
    # Blender UV layers and FLOAT attributes both store IEEE-754 float32.
    return struct.unpack("=f", struct.pack("=f", value))[0]


def uv_dimensions(spec):
    dimensions = {}
    for name, coords in spec["uvs"].items():
        label = f"Source mesh {spec['name']!r} {name}"
        if not coords or len(coords) != len(spec["vertices"]):
            raise Hold(f"{label}: UV count differs from the vertex count")
        dimension = len(coords[0])
        if dimension not in {2, 3, 4} or any(len(row) != dimension for row in coords):
            raise Hold(f"{label}: unsupported or inconsistent UV component counts")
        for row in coords:
            for value in row:
                try:
                    converted = uv_float(value)
                except (OverflowError, struct.error) as exc:
                    raise Hold(f"{label}: UV value is outside Blender's float32 range") from exc
                if not math.isfinite(converted):
                    raise Hold(f"{label}: non-finite UV value")
        dimensions[name] = dimension
    return dimensions


def uv_needs_point_xy(mesh, dimensions):
    # Blender's UV layer is CORNER data; a loose vertex has no corner to store XY.
    return bool(dimensions) and has_loose_vertices(mesh)


def write_source_uvs(mesh, spec):
    dimensions = uv_dimensions(spec)
    point_xy = uv_needs_point_xy(mesh, dimensions)
    for name, coords in spec["uvs"].items():
        layer = mesh.uv_layers.new(name=name)
        for datum, loop in zip(layer.data, mesh.loops, strict=True):
            datum.uv = coords[loop.vertex_index][:2]
        if point_xy:
            attribute = mesh.attributes.new(name=f"{name}_PointXY", type="FLOAT_VECTOR", domain="POINT")
            attribute.data.foreach_set("vector", [value for row in coords for value in (*row[:2], 0.)])
        for column, axis in enumerate("ZW", start=2):
            if dimensions[name] > column:
                attribute = mesh.attributes.new(name=f"{name}_{axis}", type="FLOAT", domain="POINT")
                attribute.data.foreach_set("value", [row[column] for row in coords])
    if dimensions:
        mesh["unity_uv_dimensions"] = encode(dimensions)


def verify_source_uvs(data, spec):
    dimensions = uv_dimensions(spec)
    label = f"Source mesh {spec['name']!r}"
    point_xy = uv_needs_point_xy(data, dimensions)
    check(set(data.uv_layers.keys()) == set(dimensions), f"{label}: UV layers changed")
    if dimensions:
        check(data.get("unity_uv_dimensions") == encode(dimensions), f"{label}: UV dimension metadata changed")
    for name, coords in spec["uvs"].items():
        check(all(tuple(uv.uv) == tuple(uv_float(value) for value in coords[loop.vertex_index][:2])
                  for uv, loop in zip(data.uv_layers[name].data, data.loops, strict=True)),
              f"{label}: source {name} XY values changed")
        xy = data.attributes.get(f"{name}_PointXY")
        if point_xy:
            check(xy is not None and xy.domain == "POINT" and xy.data_type == "FLOAT_VECTOR",
                  f"{label}: source {name} point XY attribute missing or wrong type")
            check(all(tuple(item.vector) == (uv_float(row[0]), uv_float(row[1]), 0.)
                      for item, row in zip(xy.data, coords, strict=True)),
                  f"{label}: source {name} point XY values changed")
        for column, axis in enumerate("ZW", start=2):
            attribute = data.attributes.get(f"{name}_{axis}")
            if dimensions[name] > column:
                check(attribute is not None and attribute.domain == "POINT" and attribute.data_type == "FLOAT",
                      f"{label}: source {name}_{axis} attribute missing or wrong type")
                check([item.value for item in attribute.data] == [uv_float(row[column]) for row in coords],
                      f"{label}: source {name}_{axis} values changed")
            else:
                check(attribute is None, f"{label}: source {name} gained a {axis} component")
    return any(dimension > 2 for dimension in dimensions.values())


def create_mesh(spec):
    mesh = tag(bpy.data.meshes.new(named(spec["name"], spec["id"])), spec["id"], spec["name"])
    mesh.from_pydata([axes(co) for co in spec["vertices"]], [], [face[::-1] for face in spec["faces"]])
    if mesh.validate():
        raise Hold(f"Blender rejected source mesh topology for {spec['name']!r} ({spec['id']})")
    mesh.update()
    if spec.get("source_vertices"):
        indices = mesh.attributes.new(name="UnitySourceVertex", type="INT", domain="POINT")
        indices.data.foreach_set("value", spec["source_vertices"])
    write_source_uvs(mesh, spec)
    if spec["normals"]:
        set_source_normals(mesh, spec["normals"])
        if len(spec["normals"][0]) == 4:
            w = mesh.attributes.new(name="UnityNormalW", type="FLOAT", domain="POINT")
            w.data.foreach_set("value", [value[3] for value in spec["normals"]])
    if spec["colors"]:
        attr = mesh.color_attributes.new(name="UnityColor", type="FLOAT_COLOR", domain="POINT")
        attr.data.foreach_set("color", [v for color in spec["colors"] for v in color])
    if spec["tangents"]:
        attr = mesh.attributes.new(name="UnityTangent", type="FLOAT_VECTOR", domain="POINT")
        attr.data.foreach_set("vector", [v for tangent in spec["tangents"] for v in axes(tangent)])
        attr = mesh.attributes.new(name="UnityTangentSign", type="FLOAT", domain="POINT")
        attr.data.foreach_set("value", [-tangent[3] for tangent in spec["tangents"]])
    return mesh


def load_images(spec, staging):
    images = {}
    by_data = {}
    for uid, settings in spec["images"].items():
        # Filtering & wrap settings live on the texture node. Color space lives on the image.
        alpha_mode = settings.get("alpha_mode", "STRAIGHT")
        key = (settings["sha256"], settings["color_space"], alpha_mode)
        if key not in by_data:
            image = bpy.data.images.load(str(artifact(staging, settings["path"])), check_existing=False)
            image.name = named(settings["name"], uid)
            image.alpha_mode = alpha_mode
            if settings["color_space"] == 0:
                image.colorspace_settings.name = "Non-Color"
            elif settings["color_space"] == 1:
                image.colorspace_settings.name = "sRGB"
            elif settings["color_space"] is not None:
                raise Hold(f"Unsupported Unity texture color space {settings['color_space']}")
            by_data[key] = image
        images[uid] = by_data[key]
    return images


def emission_parameters(spec):
    r, g, b, a = spec["color"]
    strength = spec["strength"]
    if min(r, g, b, strength) < 0 or not math.isfinite(strength):
        raise Hold("Invalid source emission color or strength")
    gain = max(r, g, b, 1)
    return (r / gain, g / gain, b / gain, a), strength * gain


def texture_sampler(settings):
    # Native single-mip trilinear sampling reduces to linear. Authored mip
    # chains are rejected or explicitly planned as a base-level preview.
    mode, wrap = settings["filter"], settings["wrap"]
    check(mode in {0, 1, 2}, f"Unsupported source texture filter mode {mode!r}")
    check(wrap in {0, 1}, f"Unsupported source texture wrap mode {wrap!r}")
    return ("Closest" if mode == 0 else "Linear"), ("REPEAT" if wrap == 0 else "EXTEND")


def map_texture(graph, label, binding, textures, metadata, uv_map, y):
    create = graph.nodes.new
    uv = create("ShaderNodeUVMap")
    uv.uv_map = uv_map
    uv.location = (-830, y)
    mapping = create("ShaderNodeMapping")
    mapping.name = "Source UV Transform" if label == "Base" else f"Source {label} UV Transform"
    mapping.location = (-630, y)
    mapping.inputs["Scale"].default_value = (*binding["scale"], 1)
    mapping.inputs["Location"].default_value = (*binding["offset"], 0)
    graph.links.new(uv.outputs[0], mapping.inputs["Vector"])
    tex = create("ShaderNodeTexImage")
    tex.name = f"Source {label} Texture"
    tex.location = (-390, y)
    tex.image = textures[binding["image"]]
    tex["unity_image_id"] = binding["image"]
    tex.interpolation, tex.extension = texture_sampler(metadata[binding["image"]])
    graph.links.new(mapping.outputs[0], tex.inputs["Vector"])
    return tex


def link_tinted_texture(graph, label, socket, binding, tint_value, textures, metadata, uv_map, y):
    tex = map_texture(graph, label, binding, textures, metadata, uv_map, y)
    tint = graph.nodes.new("ShaderNodeMixRGB")
    tint.name = "Source Tint" if label == "Base" else f"Source {label} Tint"
    tint.location = (0, y)
    tint.blend_type = "MULTIPLY"
    tint.inputs[0].default_value = 1
    tint.inputs[2].default_value = tint_value
    graph.links.new(tex.outputs["Color"], tint.inputs[1])
    graph.links.new(tint.outputs[0], socket)
    return tex


def data_node(graph, kind, name, location):
    node = graph.nodes.new(kind)
    node.name = name
    node.location = location
    return node


def map_opacity(material, shader, spec):
    graph = material.node_tree
    material.surface_render_method = "DITHERED"
    below = data_node(graph, "ShaderNodeMath", "Below Source Alpha Cutoff", (-160, -1450))
    below.operation = "LESS_THAN"
    below.inputs[0].default_value = spec["tint_alpha"]
    below.inputs[1].default_value = spec["cutoff"]
    if spec["texture_alpha"]:
        combine = data_node(graph, "ShaderNodeMath", "Source Texture Alpha Times Tint", (-380, -1450))
        combine.operation = "MULTIPLY"
        combine.inputs[1].default_value = spec["tint_alpha"]
        graph.links.new(graph.nodes["Source Base Texture"].outputs["Alpha"], combine.inputs[0])
        graph.links.new(combine.outputs[0], below.inputs[0])
    mask = data_node(graph, "ShaderNodeMath", "Unity Alpha Cutout", (70, -1450))
    mask.operation = "SUBTRACT"
    mask.inputs[0].default_value = 1
    graph.links.new(below.outputs[0], mask.inputs[1])
    if shader.bl_idname != "ShaderNodeEmission":
        graph.links.new(mask.outputs[0], shader.inputs["Alpha"])
        return shader
    # Emission has no Alpha socket. Discard a failed cutout before applying culling.
    transparent = data_node(graph, "ShaderNodeBsdfTransparent", "Cutout Transparency", (340, -440))
    mix = data_node(graph, "ShaderNodeMixShader", "Unlit Cutout", (550, -160))
    graph.links.new(mask.outputs[0], mix.inputs[0])
    graph.links.new(transparent.outputs[0], mix.inputs[1])
    graph.links.new(shader.outputs[0], mix.inputs[2])
    return mix


def map_surface_inputs(graph, shader, spec, images, metadata, uv_map):
    normal = spec.get("normal")
    if normal:
        binding = normal["texture"]
        source = map_texture(graph, "Normal", binding, images, metadata, uv_map, -780).outputs["Color"]
        if binding["flip_green"]:
            separate = data_node(graph, "ShaderNodeSeparateColor", "Source Normal Channels", (-160, -780))
            invert = data_node(graph, "ShaderNodeMath", "Flip Source Green", (0, -950))
            combine = data_node(graph, "ShaderNodeCombineColor", "Recombine Source Normal", (160, -780))
            invert.operation = "SUBTRACT"
            invert.inputs[0].default_value = 1
            graph.links.new(source, separate.inputs["Color"])
            graph.links.new(separate.outputs["Green"], invert.inputs[1])
            graph.links.new(invert.outputs[0], combine.inputs["Green"])
            for name in ("Red", "Blue"):
                graph.links.new(separate.outputs[name], combine.inputs[name])
            source = combine.outputs["Color"]
        node = data_node(graph, "ShaderNodeNormalMap", "Unity Normal Map", (360, -780))
        node.uv_map = uv_map
        node.inputs["Strength"].default_value = normal["strength"]
        graph.links.new(source, node.inputs["Color"])
        graph.links.new(node.outputs["Normal"], shader.inputs["Normal"])

    metallic = spec.get("metallic_map")
    if metallic:
        texture = map_texture(graph, "Metallic", metallic, images, metadata, uv_map, -1180)
        separate = data_node(graph, "ShaderNodeSeparateColor", "Unity Metallic Channels", (-100, -1180))
        graph.links.new(texture.outputs["Color"], separate.inputs["Color"])
        graph.links.new(separate.outputs["Red"], shader.inputs["Metallic"])
    smoothness = spec.get("smoothness_map")
    if smoothness:
        label = "Base" if smoothness["source"] == "base" else "Metallic"
        alpha = graph.nodes[f"Source {label} Texture"].outputs["Alpha"]
        roughness = data_node(graph, "ShaderNodeMath", "Unity Smoothness to Roughness", (105, -1180))
        roughness.operation = "MULTIPLY_ADD"
        roughness.inputs[1].default_value = -smoothness["scale"]
        roughness.inputs[2].default_value = 1
        graph.links.new(alpha, roughness.inputs[0])
        graph.links.new(roughness.outputs[0], shader.inputs["Roughness"])


def map_directional_cull(material, shader, output, mode):
    # An Alpha-cutout mask remains attached to the Principled shader. This
    # independent closure only discards faces by their geometric orientation.
    graph = material.node_tree
    material.surface_render_method = "DITHERED"
    geometry = data_node(graph, "ShaderNodeNewGeometry", "Source Cull Facing", (180, 500))
    transparent = data_node(graph, "ShaderNodeBsdfTransparent", "Culled Face", (380, 300))
    mix = data_node(graph, "ShaderNodeMixShader", "Source Face Culling", (640, 200))
    output.location = (860, 0)
    graph.links.new(geometry.outputs["Backfacing"], mix.inputs[0])
    visible, discarded = (2, 1) if mode == "Front" else (1, 2)
    graph.links.new(shader.outputs[0], mix.inputs[visible])
    graph.links.new(transparent.outputs[0], mix.inputs[discarded])
    graph.links.new(mix.outputs[0], output.inputs["Surface"])


def assign_material(spec, images, source_images):
    uid = spec["id"]
    material = tag(bpy.data.materials.new(named(spec["name"], uid)), uid, spec["name"])
    material["unity_shader"] = spec["shader"]
    material["unity_shader_id"] = spec["shader_id"]
    material["unity_parameters"] = encode(spec["original"])
    if spec.get("approximation"):
        material["material_approximation"] = encode(spec["approximation"])
    material.diffuse_color = spec["tint"]
    material.use_nodes = True
    graph = material.node_tree
    graph.nodes.clear()
    output = graph.nodes.new("ShaderNodeOutputMaterial")
    output.location = (650, 0)
    shader = graph.nodes.new("ShaderNodeEmission" if spec["unlit"] else "ShaderNodeBsdfPrincipled")
    shader.name = "GameToBlend Shader"
    shader.location = (360, 0)
    color = shader.inputs["Color" if spec["unlit"] else "Base Color"]
    color.default_value = spec["tint"]
    if not spec["unlit"]:
        if not all(0 <= spec[key] <= 1 for key in ("metallic", "roughness")):
            raise Hold(f"Out of range material settings for {spec['name']}")
        shader.inputs["Metallic"].default_value = spec["metallic"]
        shader.inputs["Roughness"].default_value = spec["roughness"]
    uv_map = spec.get("uv_map", "UV0")
    base = spec["base"]
    if base:
        tex = link_tinted_texture(graph, "Base", color, base, spec["tint"], images, source_images, uv_map, 0)
    if spec.get("layer"):
        map_layer(graph, color, spec["layer"], images, source_images, map_texture)
    if spec.get("diffuse_clamp"):
        map_diffuse_clamp(graph, color, spec["diffuse_clamp"], spec["tint"])
        shader.location.x += 440
        output.location.x += 440
    if spec.get("vertex_color"):
        vertex = graph.nodes.new("ShaderNodeVertexColor")
        vertex.name = "Source Vertex Color"
        vertex.location = (0, 320)
        vertex.layer_name = spec["vertex_color"]
        multiply = graph.nodes.new("ShaderNodeMixRGB")
        multiply.name = "Source Vertex Color Multiply"
        multiply.location = (180, 230)
        multiply.blend_type = "MULTIPLY"
        multiply.inputs[0].default_value = 1.
        if base:
            graph.links.new(graph.nodes["Source Tint"].outputs[0], multiply.inputs[1])
        else:
            multiply.inputs[1].default_value = spec["tint"]
        graph.links.new(vertex.outputs["Color"], multiply.inputs[2])
        graph.links.new(multiply.outputs[0], color)
    emission = spec.get("emission")
    if emission:
        emission_color, strength = emission_parameters(emission)
        socket = shader.inputs["Emission Color"]
        socket.default_value = emission_color
        shader.inputs["Emission Strength"].default_value = strength
        if emission["texture"]:
            link_tinted_texture(graph, "Emission", socket, emission["texture"], emission_color,
                                images, source_images, uv_map, -410)
    map_surface_inputs(graph, shader, spec, images, source_images, uv_map)
    surface = map_opacity(material, shader, spec["opacity"]) if spec.get("opacity") else shader
    if spec.get("cull") in {"Front", "Back"}:
        map_directional_cull(material, surface, output, spec["cull"])
    else:
        graph.links.new(surface.outputs[0], output.inputs["Surface"])
    for i, (slot, binding) in enumerate(sorted(spec.get("retained_textures", {}).items())):
        extra = map_texture(graph, f"Unmapped {slot}", binding, images, source_images, uv_map, -1800-i*300)
        extra.label = f"{slot} | retained source, not shader-mapped"
    if base:
        graph.nodes.active = tex
    return material


# Signed permutations keep the rig and source frame related without
# introducing arbitrary angles or a scale. Try identity for existing rigs.
RIG_BIND_AXES = (
    Matrix.Identity(4),
    Matrix(((1., 0., 0., 0.), (0., 0., -1., 0.), (0., 1., 0., 0.), (0., 0., 0., 1.))),
    Matrix(((0., -1., 0., 0.), (1., 0., 0., 0.), (0., 0., 1., 0.), (0., 0., 0., 1.))),
)


def set_edit_bind(bone, matrix):
    # Use a longer tail when translation would otherwise swallow direction
    # precision. Give Blender the exact head, direction and roll as fallback.
    length = max(0.12, matrix.translation.length * .05)
    bone.length = length
    bone.matrix = matrix
    if not close_flat(bone.matrix, matrix):
        bone.head = matrix.translation
        bone.tail = bone.head + matrix.col[1].to_3d().normalized() * length
        bone.align_roll(matrix.col[2].to_3d())
    return close_flat(bone.matrix, matrix)


def create_skin(collection, renderer, mesh_obj, nodes):
    uid, spec = renderer["id"], renderer["skin"]
    data = bpy.data.armatures.new("Unity Bind Pose")
    rig = tag(bpy.data.objects.new(f"Armature · {uid[:12]}", data), uid, mesh_obj["unity_name"])
    rig["unity_role"] = "skin"
    collection.objects.link(rig)
    rig.parent = mesh_obj.parent
    rig.show_in_front = True
    activate(rig)
    names = [named(nodes[bone]["unity_name"], bone) for bone in spec["bones"]]
    frames = [bind_frame(bind) for bind in spec["bind"]]
    bpy.ops.object.mode_set(mode="EDIT")
    bones = []
    uid_to_index = {bone: index for index, bone in enumerate(spec["bones"])}
    try:
        bones = [data.edit_bones.new(name) for name in names]
        for basis in RIG_BIND_AXES:
            inverse = basis.transposed()
            if all(set_edit_bind(bone, inverse @ matrix)
                   for bone, (matrix, _) in zip(bones, frames, strict=True)):
                break
        else:
            raise Hold("Original bind pose matrix changed")
        for index, uid in enumerate(spec["bones"]):
            parent = nodes[uid].parent
            while parent:
                idx = uid_to_index.get(parent["unity_id"])
                if idx is not None:
                    bones[index].parent = bones[idx]
                    break
                parent = parent.parent
    finally:
        bpy.ops.object.mode_set(mode="OBJECT")
    rig.matrix_basis = basis
    for name, bone_id, bind, (_, factor) in zip(names, spec["bones"], spec["bind"], frames, strict=True):
        bone = rig.pose.bones[name]
        bone.bone["unity_transform"] = bone_id
        target = nodes[bone_id]
        if factor != 1.:
            correction = bpy.data.objects.new(f"Bind scale · {name}", None)
            collection.objects.link(correction)
            correction.parent = target
            correction.scale = (factor,) * 3
            correction.empty_display_size = .001
            correction["unity_role"] = "bind_scale"
            correction["unity_source_bind"] = encode(bind)
            target = correction
        constraint = bone.constraints.new("COPY_TRANSFORMS")
        constraint.name = "Unity Transform"
        constraint.target = target
        constraint.target_space = constraint.owner_space = "WORLD"
    groups = [mesh_obj.vertex_groups.new(name=name) for name in names]
    for vertex, weights in enumerate(spec["weights"]):
        for index, weight in weights:
            groups[index].add((vertex,), weight, "REPLACE")
    modifier = mesh_obj.modifiers.new("Unity Skin", "ARMATURE")
    modifier.object = rig
    modifier.use_deform_preserve_volume = False


def shape_property(channel_hash):
    return f'unity_weight_{channel_hash:08x}'


def shape_label_sets(channels):
    reserved = {channel["name"] for channel in channels}

    def available(base):
        result = base
        while result in reserved:
            result += "_"
        reserved.add(result)
        return result

    basis = available("Basis")
    labels = []
    for channel in channels:
        frames = [available(f"Unity frame {channel['hash']:08x} {i + 1}") for i in range(len(channel["frames"]) - 1)]
        labels.append([*frames, channel["name"]])
    return basis, labels


def shape_driver_expression(frames, index):
    current = frames[index]["weight"]
    previous = frames[index - 1]["weight"] if index else 0.
    if len(frames) == 1:
        return f"w / {current!r}"
    increasing = f"(w - {previous!r}) / {(current - previous)!r}"
    if index == len(frames) - 1:
        return f"max(0, {increasing})"
    following = frames[index + 1]["weight"]
    decreasing = f"({following!r} - w) / {(following - current)!r}"
    return f"max(0, min({increasing}, {decreasing}))"


def shape_attribute(channel, frame_index, vector):
    return f"UnityMorph{vector}_{channel['hash']:08x}_{frame_index}"


def create_shapes(obj, renderer, mesh):
    channels = mesh.get("blend_shapes", [])
    if not channels:
        return
    basis, labels = shape_label_sets(channels)
    obj.shape_key_add(name=basis)
    data = obj.data.shape_keys
    for channel, weight, names in zip(channels, renderer["blend_weights"], labels, strict=True):
        control = shape_property(channel["hash"])
        data[control] = float(weight)
        for index, (frame, name) in enumerate(zip(channel["frames"], names, strict=True)):
            key = obj.shape_key_add(name=name, from_mix=False)
            if key.name != name:
                raise Hold(f"Blender cannot preserve blend shape name {name!r}")
            key.slider_min = -10
            key.slider_max = 10
            for vertex, delta, _, _ in frame["deltas"]:
                key.data[vertex].co += Vector(axes(delta))
            curve = key.driver_add("value")
            driver = curve.driver
            variable = driver.variables.new()
            variable.name = "w"
            source = variable.targets[0]
            source.id_type = "KEY"
            source.id = data
            source.data_path = f'["{control}"]'
            driver.expression = shape_driver_expression(channel["frames"], index)
            if not driver.is_simple_expression:
                raise Hold(f"Blend shape {name!r} cannot evaluate with autoexec disabled")
            for vector, field, component in (("Normal", "normal", 2), ("Tangent", "tangent", 3)):
                if frame[field]:
                    attribute = obj.data.attributes.new(shape_attribute(channel, index, vector), "FLOAT_VECTOR", "POINT")
                    for delta in frame["deltas"]:
                        attribute.data[delta[0]].vector = axes(delta[component])


def shape_coordinates(obj, depsgraph):
    shapes = obj.data.shape_keys.evaluated_get(depsgraph)
    basis = shapes.reference_key
    coordinates = [point.co.copy() for point in basis.data]
    for key in shapes.key_blocks:
        if key == basis or not key.value:
            continue
        for index, point in enumerate(key.data):
            coordinates[index] += (point.co - basis.data[index].co) * key.value
    return coordinates


def animation_points(curve, keys, *, frame_start=1., loop=False):
    if loop and len(keys) > 1:
        curve.modifiers.new("CYCLES")
    curve.keyframe_points.add(len(keys))
    offset = 0.
    for i, (point, (time, value, slope_in, slope_out, interpolation, jump)) in enumerate(
        zip(curve.keyframe_points, keys, strict=True)
    ):
        previous = keys[i - 1][0] if i else time - 1 / FPS
        following = keys[i + 1][0] if i + 1 < len(keys) else time + 1 / FPS
        left, right = (time - previous) / 3, (following - time) / 3
        frame = time * FPS + frame_start
        if jump:
            # Keep an editable continuous FCurve. Apply the serialized change of value at the key.
            offset += jump
            modifier = curve.modifiers.new("GENERATOR")
            modifier.use_additive = True
            modifier.coefficients = (jump, 0.)
            modifier.use_restricted_range = True
            modifier.frame_start = frame
            modifier.frame_end = modifier.bl_rna.properties["frame_end"].hard_max
        value -= offset
        point.co = (frame, value)
        point.interpolation = interpolation
        if interpolation == "BEZIER" or (i and keys[i - 1][4] == "BEZIER"):
            point.handle_left_type = point.handle_right_type = "FREE"
            point.handle_left = (frame - left * FPS, value - left * slope_in)
            point.handle_right = (frame + right * FPS, value + right * slope_out)
    curve.update()
    actual = len(curve.keyframe_points)
    if actual != len(keys):
        raise Hold(f"Blender merged source keyframes on {curve.data_path}[{curve.array_index}]: "
                   f"expected {len(keys)}, retained {actual}")


def create_action_channels(action, owner):
    if not hasattr(action, "slots"):
        return None, action.fcurves
    target = action.slots.new(id_type=owner.id_type, name=owner.name)
    layer = action.layers[0] if action.layers else action.layers.new(name="Unity Source")
    strip = layer.strips[0] if layer.strips else layer.strips.new(type="KEYFRAME")
    return target, strip.channelbag(target, ensure=True).fcurves


def action_channels(action):
    if not hasattr(action, "slots"):
        yield None, action.fcurves
        return
    for layer in action.layers:
        for strip in layer.strips:
            for channel in strip.channelbags:
                yield channel.slot_handle, channel.fcurves


def action_targets(clip, nodes, renders):
    targets = {}
    for binding in clip["curves"]:
        if "renderer" in binding:
            owner = renders[binding["renderer"]].data.shape_keys
        else:
            owner = nodes[binding["node"]]
        targets.setdefault(owner, []).append(binding)
    return targets


def action_scalar_curves(binding):
    path = binding["path"]
    if path == "activation":
        yield '["unity_active_self"]', 0, binding["channels"][0]
        return
    if "shape" in binding:
        yield f'["{shape_property(binding["shape"])}"]', 0, binding["channels"][0]
        return
    if "keys" in binding:
        for axis, component in enumerate(AXES):
            yield path, axis, [[t, v[component], slope_in[component], slope_out[component], "BEZIER", 0.]
                               for t, v, slope_in, slope_out in binding["keys"]]
        return

    channels = binding["channels"]
    if path == "rotation_quaternion":
        mapping = (3, 0, 2, 1)
        multipliers = (1, -1, -1, -1)
    elif path == "rotation_euler":
        mapping = AXES
        multipliers = (-math.pi / 180,) * 3
    else:
        mapping = AXES
        multipliers = (1, 1, 1)
    for axis, (component, multiplier) in enumerate(zip(mapping, multipliers, strict=True)):
        yield path, axis, [[t, v * multiplier, slope_in * multiplier, slope_out * multiplier, mode, jump * multiplier]
                           for t, v, slope_in, slope_out, mode, jump in channels[component]]


def action_duration(clip):
    if "duration" in clip:
        return clip["duration"]
    return max(curve["keys"][-1][0] for curve in clip["curves"])


def new_action(clip, name, target=None):
    action = tag(bpy.data.actions.new(named(name, clip["id"])), clip["id"], clip["name"])
    action["unity_animation_owner"] = clip["owner"]
    if target is not None:
        action["unity_target"] = target.get("unity_id", target.name)
    action["unity_wrap_mode"] = clip["wrap"]
    action["unity_duration_seconds"] = action_duration(clip)
    action.use_fake_user = True
    return action


def stable_rotation_modes(clips):
    """Select owners whose rotation tracks all use one Euler order."""
    modes = {}
    for _, targets in clips:
        for owner, bindings in targets.items():
            for binding in bindings:
                if binding["path"] == "rotation_euler":
                    modes.setdefault(owner, set()).add(binding["rotation_order"])
                elif binding["path"] == "rotation_quaternion":
                    modes.setdefault(owner, set()).add("QUATERNION")
    return {owner: next(iter(choices)) for owner, choices in modes.items()
            if len(choices) == 1 and "QUATERNION" not in choices}


def rest_actions(clips, stable_modes):
    owners = {}
    for clip, targets in clips:
        for owner, bindings in targets.items():
            controls = owners.setdefault(owner, {})
            for binding in bindings:
                for path, axis, _ in action_scalar_curves(binding):
                    if (path, axis) in controls:
                        continue
                    if path.startswith('["'):
                        value = owner.path_resolve(path)
                    elif path == "rotation_euler" and owner not in stable_modes:
                        value = owner.rotation_quaternion.to_euler("YXZ")[axis]
                    else:
                        value = getattr(owner, path)[axis]
                    controls[path, axis] = value
                if binding["path"].startswith("rotation") and owner not in stable_modes:
                    controls["rotation_mode", 0] = bpy.types.Object.bl_rna.properties[
                        "rotation_mode"].enum_items[owner.rotation_mode].value

    if not owners:
        return
    merged = (bpy.data.actions.new("Unity Rest Pose")
              if bpy.types.Action.bl_rna.properties.get("slots") is not None else None)
    for owner, controls in owners.items():
        action = merged if merged is not None else bpy.data.actions.new("Unity Rest Pose")
        action["unity_role"] = "rest_action"
        slot, channels = create_action_channels(action, owner)
        for (path, axis), value in controls.items():
            curve = channels.new(path, index=axis)
            animation_points(curve, [[0., value, 0., 0., "CONSTANT", 0.], [1 / FPS, value, 0., 0., "CONSTANT", 0.]])
            curve.update_autoflags(owner)
        track = owner.animation_data_create().nla_tracks.new()
        track.name = "Unity Rest Pose"
        strip = track.strips.new(action.name, 1, action)
        if slot is not None:
            strip.action_slot = slot
        strip.extrapolation = "HOLD"
        track.lock = True


def add_native_action_strip(owner, clip, action, action_slot, action_start, duration, looping):
    animation = owner.animation_data_create()
    track = animation.nla_tracks.new()
    track.name = named(clip["name"], clip["id"])
    strip = track.strips.new(action.name, 1, action)
    # Blender builds no time dependency for an owner with only muted tracks.
    strip.mute = True
    if action_slot is not None:
        strip.action_slot = action_slot
    strip.use_sync_length = False
    strip.action_frame_start = action_start
    strip.action_frame_end = action_start + max(0.001, duration * FPS)
    strip.frame_start = 1.
    preview_end = 1. + strip.action_frame_end - strip.action_frame_start
    strip.frame_end = preview_end
    strip.extrapolation = "HOLD_FORWARD" if clip["wrap"] == 8 else "NOTHING"
    if looping:
        # Blender's cyclic strip time wraps into a range starting at zero.
        # Keep the scene start at frame 1 and advance the Action from frame 0.
        strip.frame_end = MAX_FRAME
        strip.use_animated_time = True
        strip.use_animated_time_cyclic = True
        for frame, time in ((1., 0.), (preview_end, strip.action_frame_end)):
            strip.strip_time = time
            strip.keyframe_insert(data_path="strip_time", frame=frame)
        time_curve = strip.fcurves.find("strip_time")
        for key in time_curve.keyframe_points:
            key.interpolation = "LINEAR"
        time_curve.extrapolation = "LINEAR"
        preview_end += strip.action_frame_end
    bpy.context.scene.frame_end = max(bpy.context.scene.frame_end, math.ceil(preview_end))


def actions_for_nodes(spec, nodes, renders):
    clips = [(clip, action_targets(clip, nodes, renders)) for clip in spec["actions"]]
    stable_modes = stable_rotation_modes(clips)
    for owner, mode in stable_modes.items():
        # Switching the rotation-mode enum on the same NLA frame can
        # overwrite Blender's already evaluated Euler values with rest.
        # Convert the equivalent rest orientation once for uniform owners.
        rest = owner.rotation_quaternion.to_euler(mode)
        owner.rotation_mode = mode
        owner.rotation_euler = rest
    rest_actions(clips, stable_modes)
    for clip, targets in clips:
        duration = action_duration(clip)
        looping = clip["wrap"] == 2 and duration > 0
        action_start = 0. if looping else 1.
        shared = new_action(clip, clip["name"]) if clip.get("encoding") == "packed" and bpy.types.Action.bl_rna.properties.get("slots") is not None else None
        for owner, bindings in targets.items():
            name = clip["name"] if len(targets) == 1 else f"{clip['name']} / {owner.name}"
            action = shared if shared is not None else new_action(clip, name, owner)
            action_slot, channels = create_action_channels(action, owner)
            rotation = [binding for binding in bindings if binding["path"] in {"rotation_euler", "rotation_quaternion"}]
            if len(rotation) > 1:
                raise Hold(f"Clip {clip['name']!r} binds two rotation representations to {owner.name}")
            if rotation and owner not in stable_modes:
                binding = rotation[0]
                mode = binding["rotation_order"] if binding["path"] == "rotation_euler" else "QUATERNION"
                value = bpy.types.Object.bl_rna.properties["rotation_mode"].enum_items[mode].value
                curve = channels.new("rotation_mode")
                animation_points(curve, [[0., value, 0., 0., "CONSTANT", 0.]], frame_start=action_start)
                curve.update_autoflags(owner)
            for binding in bindings:
                for path, axis, keys in action_scalar_curves(binding):
                    curve = channels.new(path, index=axis)
                    animation_points(curve, keys, frame_start=action_start, loop=looping)
            add_native_action_strip(owner, clip, action, action_slot, action_start, duration, looping)


def preview_objects(meshes):
    candidates = [obj for obj in meshes if obj.get("unity_lod_preview_visible", True)]
    return [obj for obj in candidates if not obj.hide_render] or candidates


def preview_bounds(meshes):
    bpy.context.view_layer.update()
    depsgraph = bpy.context.evaluated_depsgraph_get()
    coords = [
        evaluated.matrix_world @ Vector(co)
        for obj in meshes for evaluated in [obj.evaluated_get(depsgraph)] for co in evaluated.bound_box
    ]
    minimum = Vector(tuple(min(co[i] for co in coords) for i in range(3)))
    maximum = Vector(tuple(max(co[i] for co in coords) for i in range(3)))
    return (minimum + maximum) / 2, max((maximum - minimum).length, 0.00001)


@contextmanager
def visible_preview_geometry(meshes):
    """Expose a fallback thumbnail without changing saved Unity visibility."""
    changed = []

    def override(owner, field, value):
        changed.append((owner, field, getattr(owner, field)))
        setattr(owner, field, value)

    try:
        for obj in meshes:
            if obj.hide_viewport and obj.get("unity_static_viewport_visibility"):
                override(obj, "hide_viewport", False)
            if not obj.hide_render:
                continue
            if obj.get("unity_activation_switch"):
                animation = obj.animation_data
                driver = animation.drivers.find("hide_render") if animation else None
                if driver is not None:
                    override(driver, "mute", True)
                # A closed activation switch emits no evaluated geometry even
                # when Blender is allowed to render the object.
                modifier = obj.modifiers.get("Unity Visual Activation")
                if modifier is not None:
                    override(modifier, "show_viewport", False)
                    override(modifier, "show_render", False)
            override(obj, "hide_render", False)
        bpy.context.view_layer.update()
        yield
    finally:
        for owner, field, value in reversed(changed):
            setattr(owner, field, value)
        bpy.context.view_layer.update()


def thumbnail(collection, meshes, filename):
    selected = preview_objects(meshes)
    with visible_preview_geometry(selected):
        _thumbnail_visible(collection, selected, filename)


def _thumbnail_visible(collection, meshes, filename):
    scene = bpy.context.scene
    render_fields = ("engine", "filepath", "resolution_percentage", "resolution_x", "resolution_y")
    previous_render = {field: getattr(scene.render, field) for field in render_fields}
    previous_camera = scene.camera
    shading = scene.display.shading
    previous_shading = {field: getattr(shading, field) for field in ("color_type", "light", "show_shadows", "show_cavity")}
    center, radius = preview_bounds(meshes)
    direction = Vector((4, -6, 3)).normalized()
    rotation = (-direction).to_track_quat("-Z", "Y")
    inverse = rotation.inverted()
    depsgraph = bpy.context.evaluated_depsgraph_get()
    projected = [
        inverse @ (evaluated.matrix_world @ Vector(co) - center)
        for obj in meshes for evaluated in [obj.evaluated_get(depsgraph)] for co in evaluated.bound_box
    ]
    left, bottom = (min(point[i] for point in projected) for i in (0, 1))
    right, top = (max(point[i] for point in projected) for i in (0, 1))
    # Fit the square thumbnail to the projected bounds rather than to the
    # 3-D diagonal, which leaves orientation-dependent space around the asset.
    frame_center = center + rotation @ Vector(((left + right) / 2, (bottom + top) / 2, 0))
    camera_data = bpy.data.cameras.new("Temporary Asset Preview")
    camera = bpy.data.objects.new(camera_data.name, camera_data)
    scene.collection.objects.link(camera)
    camera.location = frame_center + direction * (radius * 2)
    camera.rotation_euler = rotation.to_euler()
    camera_data.type = "ORTHO"
    camera_data.ortho_scale = max(right - left, top - bottom, 0.00001) * 1.10
    camera_data.clip_start = max(0.00001, radius / 1000)
    camera_data.clip_end = radius * 5
    scene.camera = camera
    scene.render.engine = "BLENDER_WORKBENCH"
    shading.color_type = "TEXTURE"
    shading.light = "STUDIO"
    shading.show_shadows = False
    shading.show_cavity = True
    scene.render.filepath = str(filename)
    scene.render.resolution_percentage = 100
    scene.render.resolution_x = scene.render.resolution_y = 192
    try:
        bpy.ops.render.render(write_still=True)
        with bpy.context.temp_override(id=collection):
            bpy.ops.ed.lib_id_load_custom_preview(filepath=str(filename))
        if min(collection.preview.image_size) < 1:
            raise Hold("Blender could not attach the asset thumbnail")
    finally:
        scene.camera = previous_camera
        for field, value in previous_render.items():
            setattr(scene.render, field, value)
        for field, value in previous_shading.items():
            setattr(shading, field, value)
        bpy.data.objects.remove(camera, do_unlink=True)
        bpy.data.cameras.remove(camera_data)
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                space = area.spaces.active
                space.region_3d.view_location = center
                space.region_3d.view_distance = radius * 1.4
                # Factory clipping can hide a whole miniature or large scene
                # even when its preview pivot and view distance are correct.
                space.clip_start = min(space.clip_start, max(0.000001, radius / 1000))
                space.clip_end = max(space.clip_end, radius * 5)
                space.region_3d.view_rotation = (-direction).to_track_quat("-Z", "Y")
                space.shading.color_type = "TEXTURE"


def fbx_animation_owners(lib):
    owners = set(lib.objects)
    for obj in lib.objects:
        if obj.data is not None:
            owners.add(obj.data)
            keys = getattr(obj.data, "shape_keys", None)
            if keys is not None:
                owners.add(keys)
    return sorted(owners, key=lambda owner: (owner.id_type, owner.name))


def fbx_action_bindings(lib):
    bindings = []
    for owner in fbx_animation_owners(lib):
        anim = owner.animation_data
        if not anim:
            continue
        def assigned(action, slot):
            return (action.name, slot.handle if slot else None) if action else None
        active = assigned(anim.action, getattr(anim, "action_slot", None))
        tracks = [
            (track.name, track.mute, [
                (strip.name, strip.mute, assigned(strip.action, getattr(strip, "action_slot", None)),
                 strip.frame_start, strip.frame_end, strip.action_frame_start, strip.action_frame_end)
                for strip in track.strips
            ])
            for track in anim.nla_tracks
        ]
        if active is not None or tracks:
            bindings.append((owner.id_type, owner.name, active, tracks))
    return bindings


def import_fbx_with_owners(model, anim_offset):
    """Use the stock importer's exact owner table, never Action-name heuristics."""
    owners = {}
    try:
        from io_scene_fbx import import_fbx
    except ImportError:
        import_fbx = None
    original = getattr(import_fbx, "blen_read_animations", None)
    scripts = bpy.utils.system_resource("SCRIPTS")
    bundled = Path(scripts, "addons_core", "io_scene_fbx", "import_fbx.py") if scripts else None
    code = getattr(original, "__code__", None)
    if code is not None and (bundled is None or Path(code.co_filename).resolve() != bundled.resolve()):
        code = None
    # The bundled Python importer leaves the mapping in its local scope:
    # {(FBX stack UUID, FBX layer UUID, Blender ID): Action}. New importers
    # can still use already linked Actions; unlinked ones fail closed.
    def observe(*args, **kwargs):
        previous = sys.getprofile()
        def profile(frame, event, arg):
            if previous is not None:
                previous(frame, event, arg)
            if event == "return" and frame.f_code is code:
                mapping = frame.f_locals.get("actions")
                if isinstance(mapping, dict) and all(
                    isinstance(key, tuple) and len(key) == 3
                    and isinstance(key[2], bpy.types.ID) and isinstance(action, bpy.types.Action)
                    for key, action in mapping.items()
                ):
                    for (_, _, owner), action in mapping.items():
                        owners.setdefault(action, set()).add(owner)
        sys.setprofile(profile)
        try:
            return original(*args, **kwargs)
        finally:
            sys.setprofile(previous)
    if code is not None:
        import_fbx.blen_read_animations = observe
    try:
        bpy.ops.import_scene.fbx(filepath=str(model), use_image_search=False, use_custom_props=False,
                                anim_offset=anim_offset)
    finally:
        if code is not None:
            import_fbx.blen_read_animations = original
    return owners


def retain_fbx_takes(lib, actions, importer_owners):
    """Make orphan takes reachable from the exact Object/data/Key owner."""
    reachable = fbx_animation_owners(lib)
    attached = {action for owner in reachable if owner.animation_data
                for action in (owner.animation_data.action, *(
                    strip.action for track in owner.animation_data.nla_tracks for strip in track.strips))
                if action is not None}
    for action in sorted(actions - attached, key=lambda action: action.name):
        owners = importer_owners.get(action, set())
        check(len(owners) == 1, f"Cannot prove the imported owner for FBX Action {action.name!r}")
        owner, = owners
        check(owner in reachable, f"FBX Action {action.name!r} targets {owner.name!r}, which is not packaged")
        slots = getattr(action, "slots", None)
        if slots is not None:
            check(len(slots) == 1 and slots[0].target_id_type == owner.id_type,
                  f"Cannot prove the imported slot for FBX Action {action.name!r}")
        check(any(len(curves) for _, curves in action_channels(action)),
              f"FBX Action {action.name!r} has no imported curves")
        first, last = action.frame_range
        check(math.isfinite(first) and math.isfinite(last),
              f"FBX Action {action.name!r} has non-finite frame bounds")
        check(last > first, f"FBX Action {action.name!r} has non-positive duration")
        tracks = owner.animation_data_create().nla_tracks
        track = tracks.new()
        try:
            track.name = "FBX Take: " + action.name
            track.mute = True
            strip = track.strips.new(action.name, 0, action)
            if slots is not None:
                strip.action_slot = slots[0]
            # The constructor accepts an integer start. Set both endpoints
            # without UI setters rounding, clamping or changing playback scale.
            strip.frame_start_raw = first
            strip.frame_end_raw = last
            check((strip.frame_start, strip.frame_end, strip.action_frame_start, strip.action_frame_end)
                  == (first, last, first, last) and strip.scale == 1. and strip.repeat == 1.,
                  f"Cannot preserve the exact FBX Action frame range for {action.name!r}")
        except (AttributeError, RuntimeError, TypeError, ValueError, OverflowError, Hold):
            tracks.remove(track)
            raise Hold(f"Cannot preserve the exact FBX Action frame range for {action.name!r}")


def fbx_signature(lib):
    """Check that publishing the material assignments preserves Blender's FBX import."""
    objects = []
    for obj in sorted(lib.objects, key=lambda item: item.name):
        animation = obj.animation_data
        item = {"name": obj.name, "parent": obj.parent.name if obj.parent else None, "type": obj.type,
                "location": list(obj.location), "rotation_mode": obj.rotation_mode,
                "rotation": list(obj.rotation_quaternion if obj.rotation_mode == "QUATERNION" else obj.rotation_euler),
                "scale": list(obj.scale), "parent_inverse": [list(row) for row in obj.matrix_parent_inverse],
                "action": animation.action.name if animation and animation.action else None}
        if obj.type == "MESH":
            mesh = obj.data
            item.update(vertices=[list(v.co) for v in mesh.vertices],
                        polygons=[(list(p.vertices), p.material_index) for p in mesh.polygons],
                        uvs={layer.name: [list(uv.vector) for uv in layer.uv] for layer in mesh.uv_layers},
                        uv_active=mesh.uv_layers.active.name if mesh.uv_layers.active else None,
                        uv_render=[layer.name for layer in mesh.uv_layers if layer.active_render],
                        groups=[group.name for group in obj.vertex_groups],
                        weights=[[(g.group, g.weight) for g in v.groups] for v in mesh.vertices],
                        armatures=[mod.object.name for mod in obj.modifiers if mod.type == "ARMATURE" and mod.object])
            if mesh.shape_keys:
                item["shapes"] = {key.name: [list(v.co) for v in key.data] for key in mesh.shape_keys.key_blocks}
                anim = mesh.shape_keys.animation_data
                item["shape_action"] = anim.action.name if anim and anim.action else None
        elif obj.type == "ARMATURE":
            item["bones"] = [(bone.name, bone.parent.name if bone.parent else None,
                              [list(row) for row in bone.matrix_local]) for bone in obj.data.bones]
        objects.append(item)
    actions = []
    for action in bpy.data.actions:
        channels = []
        for handle, curves in action_channels(action):
            keys = [
                (curve.data_path, curve.array_index, curve.mute, [(list(key.co), key.interpolation,
                  list(key.handle_left), list(key.handle_right)) for key in curve.keyframe_points])
                for curve in curves
            ]
            channels.append((handle, keys))
        actions.append((action.name, channels))
    return data_hash({"objects": objects, "actions": actions, "bindings": fbx_action_bindings(lib)})


def material_list_options(label, library):
    exact = library.get(label, [])
    name, _, hint = label.rpartition(" (")
    if not name or not hint.endswith(")"):
        return exact
    hint = hint[:-1]
    annotated = [item for item in library.get(name, [])
                 if hint == "Uses custom shader" or any(image["name"] == hint for image in item.get("images", {}).values())]
    return [*exact, *annotated]


def import_package_fbx(spec, stage, lib):
    model = artifact(stage, spec["fbx"])
    check(file_hash(model) == spec["asset"]["source"]["sha256"], "Staged FBX differs from source")
    # Blender's default shifts all imported FBX key times by one frame. Use
    # the FBX timestamp origin instead of forcing any take to start on frame 1.
    anim_offset = 0.0
    existing_actions = set(bpy.data.actions)
    importer_owners = import_fbx_with_owners(model, anim_offset)
    for obj in list(bpy.context.scene.objects):
        if lib not in obj.users_collection:
            lib.objects.link(obj)
        for collection in list(obj.users_collection):
            if collection != lib:
                collection.objects.unlink(obj)
    meshes = [obj for obj in lib.objects if obj.type == "MESH" and obj.data.polygons]
    check(meshes, "FBX contains no polygon mesh")
    retain_fbx_takes(lib, set(bpy.data.actions) - existing_actions, importer_owners)
    spec["fbx_action_bindings"] = fbx_action_bindings(lib)
    lib["fbx_action_bindings"] = encode(spec["fbx_action_bindings"])
    spec["fbx_signature"] = fbx_signature(lib)
    armatures = [obj for obj in lib.objects if obj.type == "ARMATURE"]
    scene = bpy.context.scene
    action_ranges = {action.name: list(action.frame_range) for action in bpy.data.actions}
    if action_ranges:
        earliest = min(span[0] for span in action_ranges.values())
        latest = max(span[1] for span in action_ranges.values())
        # Keep keys outside the scene's supported range intact; expand playback
        # to cover the imported keys wherever Blender allows it.
        minimum = scene.bl_rna.properties["frame_start"].hard_min
        scene.frame_start = min(scene.frame_start, max(minimum, math.floor(earliest)))
        scene.frame_end = max(scene.frame_end, min(MAX_FRAME, math.ceil(latest)))
    timing = {
        "anim_offset": anim_offset, "fps": scene.render.fps, "fps_base": scene.render.fps_base,
        "action_ranges": action_ranges, "playback_range": [scene.frame_start, scene.frame_end],
    }
    spec["fbx_timing"] = timing
    lib["fbx_timing"] = encode(timing)
    spec["fbx_import"] = {
        "meshes": len(meshes), "armatures": len(armatures),
        "bones": sum(len(obj.data.bones) for obj in armatures), "actions": len(bpy.data.actions),
    }
    library = read(artifact(stage, spec["materials"]))
    declared = spec["asset"].get("material_list", {}).get("slots", {})
    for name in declared:
        matches = [obj for obj in meshes if name in (obj.name, obj.data.name)]
        check(len(matches) == 1, f"MaterialList mesh {name!r} matches {len(matches)} FBX polygon meshes")
    spec.update(materials={}, images={}, dependencies={}, edges=[], material_bindings={})
    for obj in meshes:
        explicit = [declared[name] for name in dict.fromkeys((obj.name, obj.data.name)) if name in declared]
        check(len(explicit) < 2 or explicit[0] == explicit[1], f"Conflicting MaterialList mesh matches for {obj.name!r}")
        names = explicit[0] if explicit else [slot.material.name if slot.material else "" for slot in obj.material_slots]
        check(names and len(names) == len(obj.material_slots),
              f"Material slot count differs from FBX on {obj.name!r}")
        check(all(0 <= poly.material_index < len(names) for poly in obj.data.polygons),
              f"FBX has an invalid face material index on {obj.name!r}")
        ids = []
        for index, name in enumerate(names):
            options = material_list_options(name, library) if explicit else library.get(name, [])
            check(len(options) == 1, f"Missing or ambiguous package material {name!r} on {obj.name!r} slot {index}")
            material = options[0]
            check("error" not in material, f"Cannot map package material {name!r}: {material.get('error', '')}")
            source = material["spec"]
            uid = source["id"]
            check(obj.data.uv_layers or not material["images"],
                  f"FBX mesh {obj.name!r} lacks UVs for material {name!r}")
            if uid not in spec["materials"]:
                spec["materials"][uid] = source | {"uv_map": ""}
                spec["images"].update(material["images"])
                spec["dependencies"].update(material["dependencies"])
                spec["dependencies"][uid] = material["source"]
                spec["edges"].extend(material["edges"])
            ids.append(uid)
        spec["material_bindings"][obj.name] = {
            "method": "MaterialList exact mesh" if explicit else "FBX material exact name",
            "slots": ids,
        }

    # Use per-object slots so instances of one FBX mesh may use different materials.
    images = load_images(spec, stage)
    materials = {uid: assign_material(item, images, spec["images"]) for uid, item in spec["materials"].items()}
    for obj in meshes:
        for slot, uid in zip(obj.material_slots, spec["material_bindings"][obj.name]["slots"], strict=True):
            slot.link = "OBJECT"
            slot.material = materials[uid]
    for material in list(bpy.data.materials):
        if not material.get("unity_id"):
            bpy.data.materials.remove(material)
    for image in list(bpy.data.images):
        if image not in images.values() and not image.users:
            bpy.data.images.remove(image)
    lib["fbx_material_slots"] = encode(spec["material_bindings"])
    return meshes, images


def activation_switch():
    group = bpy.data.node_groups.new("Unity Visual Activation", "GeometryNodeTree")
    group.interface.new_socket(name="Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    group.interface.new_socket(name="Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    active = group.interface.new_socket(name="Active", in_out="INPUT", socket_type="NodeSocketBool")
    inputs = group.nodes.new("NodeGroupInput")
    outputs = group.nodes.new("NodeGroupOutput")
    switch = group.nodes.new("GeometryNodeSwitch")
    switch.input_type = "GEOMETRY"
    group.links.new(inputs.outputs["Geometry"], switch.inputs["True"])
    group.links.new(inputs.outputs["Active"], switch.inputs["Switch"])
    group.links.new(switch.outputs["Output"], outputs.inputs["Geometry"])
    return group, active.identifier


def visual_activation_drivers(spec, nodes, render_objects):
    animated = {b["node"] for clip in spec["actions"] for b in clip["curves"]
                if b["path"] == "activation"}
    if not animated:
        return
    for uid in animated:
        nodes[uid]["unity_active_self"] = float(nodes[uid]["unity_active_self"])
    group, socket = activation_switch()
    for obj, renderer in render_objects:
        if not renderer.get("lod_visible", True):
            continue
        chain = []
        parent = obj.parent
        while parent:
            chain.append(parent)
            parent = parent.parent
        dynamic = [n for n in chain if n["unity_id"] in animated]
        if not dynamic:
            continue
        mod = obj.modifiers.new("Unity Visual Activation", "NODES")
        mod.node_group = group
        # Blender 5.3 stores Geometry Nodes inputs as typed RNA socket values.
        # Earlier releases expose the same inputs as modifier ID properties.
        if hasattr(mod, "properties"):
            getattr(mod.properties.inputs, socket).value = bool(renderer["enabled"])
            socket_path = f"{mod.path_from_id()}.properties.inputs.{socket}.value"
        else:
            mod[socket] = bool(renderer["enabled"])
            socket_path = f'{mod.path_from_id()}["{socket}"]'
        obj["unity_activation_switch"] = True
        if not renderer["component_enabled"] or any(
                not n["unity_active_self"] for n in chain if n["unity_id"] not in animated):
            continue
        for prop in ("hide_render", socket_path):
            curve = obj.driver_add(prop)
            driver = curve.driver
            driver.type = "SCRIPTED"
            names = []
            for i, node in enumerate(dynamic):
                variable = driver.variables.new()
                variable.name = f"a{i}"
                variable.type = "SINGLE_PROP"
                variable.targets[0].id = node
                variable.targets[0].data_path = '["unity_active_self"]'
                names.append(variable.name)
            expression = "min(1," + ",".join(names) + ")"
            driver.expression = ("1-" if prop == "hide_render" else "") + expression


def shadow_off_material(material):
    """Clone a source material for an Off renderer; materials on On renderers stay shared."""
    check(material.surface_render_method == "DITHERED", "Shadow Off needs a dithered Blender material")
    variant = material.copy()
    variant.name = f"{material.name} (Shadow Off)"
    variant["unity_cast_shadows_mode"] = 0
    tree = variant.node_tree
    output = tree.get_output_node("ALL").inputs["Surface"]
    check(len(output.links) == 1, "Shadow Off requires a connected surface shader")
    original = output.links[0].from_socket
    path = tree.nodes.new("ShaderNodeLightPath")
    path.name = "Source Shadow Ray"
    transparent = tree.nodes.new("ShaderNodeBsdfTransparent")
    transparent.name = "Source Shadow Off Transparency"
    mix = tree.nodes.new("ShaderNodeMixShader")
    mix.name = "Source Shadow Off Switch"
    tree.links.new(path.outputs["Is Shadow Ray"], mix.inputs[0])
    tree.links.new(original, mix.inputs[1])
    tree.links.new(transparent.outputs[0], mix.inputs[2])
    tree.links.new(mix.outputs[0], output)
    return variant


def build_native_meshes(spec, lib, materials):
    shadow_off_materials = {}
    nodes = {}
    render_objects = []
    for node in spec["nodes"]:
        uid, name = node["id"], node["name"]
        empty = tag(bpy.data.objects.new(named(name, uid), None), uid, name)
        empty["unity_game_object"] = node["game_object"]
        empty["unity_active_self"] = node["active_self"]
        empty["unity_active_hierarchy"] = node["active"]
        empty.empty_display_size = 0.075
        empty.empty_display_type = "PLAIN_AXES"
        lib.objects.link(empty)
        if node["parent"]:
            empty.parent = nodes[node["parent"]]
        empty.rotation_mode = "QUATERNION"
        # Assign components directly, preserving negative scale axis signs.
        empty.location = axes(node["position"])
        x, y, z, w = node["rotation"]
        empty.rotation_quaternion = Quaternion((w, -x, -z, -y)).normalized()
        transform(node)
        empty.scale = axes(node["scale"])
        nodes[uid] = empty
        for renderer in node["renderers"]:
            mesh = create_mesh(spec["meshes"][renderer["mesh"]])
            obj = tag(bpy.data.objects.new(mesh.name, mesh), renderer["id"], mesh["unity_name"])
            obj["unity_role"] = "renderer"
            obj["unity_renderer_enabled"] = renderer["component_enabled"]
            if "lod_visible" in renderer:
                obj["unity_lod_preview_visible"] = renderer["lod_visible"]
            if renderer.get("morph_only"):
                obj["unity_morph_only"] = True
            create_shapes(obj, renderer, spec["meshes"][renderer["mesh"]])
            obj.parent = empty
            lib.objects.link(obj)
            obj.hide_render = not renderer["enabled"]
            shadow_mode = renderer.get("cast_shadows_mode")
            if shadow_mode is not None:
                obj["unity_cast_shadows_mode"] = shadow_mode
            if shadow_mode == 0:
                obj.visible_shadow = False  # Cycles, independent of the transparent-bounce limit.
            for uid in renderer["materials"]:
                material = materials[uid]
                if shadow_mode == 0:
                    if uid not in shadow_off_materials:
                        shadow_off_materials[uid] = shadow_off_material(material)
                    material = shadow_off_materials[uid]
                mesh.materials.append(material)
            mesh.polygons.foreach_set("material_index", spec["meshes"][renderer["mesh"]]["slots"])
            render_objects.append((obj, renderer))

    for obj, renderer in render_objects:
        if renderer["skin"]:
            create_skin(lib, renderer, obj, nodes)
    visual_activation_drivers(spec, nodes, render_objects)
    actions_for_nodes(spec, nodes, {renderer["id"]: obj for obj, renderer in render_objects})
    bpy.context.scene.frame_set(1)
    return [obj for obj, _ in render_objects]


def static_viewport_visibility(obj):
    # A static hide flag does not delete the mesh, weights, rig or shape keys.
    # Do not disable viewport evaluation for geometry controlled by an activation clip.
    return not obj.get("unity_activation_switch")


def build(spec, staging, destination, catalog, strategy, *, timings=None):
    start = perf_counter()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.preferences.filepaths.save_version = 0
    entry = spec["asset"]
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    scene.render.fps = FPS
    scene.frame_set(1)
    lib = tag(bpy.data.collections.new(entry["name"]), entry["id"], entry["name"])
    scene.collection.children.link(lib)
    lib.asset_mark()
    lib.asset_data.catalog_id = catalog
    lib.asset_data.description = f"Unity • {entry['source']['version']} • {entry['source']['file']}"
    lib.asset_data.tags.new("Unity")
    lib.asset_data.tags.new(entry["category"])
    lib.asset_data.tags.new("Geometry and texture thumbnail")
    if spec.get("fbx"):
        meshes, images = import_package_fbx(spec, staging, lib)
        lib.asset_data.tags.new("FBX preview")
    else:
        images = load_images(spec, staging)
        materials = {uid: assign_material(config, images, spec["images"]) for uid, config in spec["materials"].items()}
        meshes = build_native_meshes(spec, lib, materials)
        if spec["actions"]:
            note_native_timebase(lib, scene.render.fps, scene.render.fps_base)
            lib.asset_data.tags.new("Native NLA; adapt when scene FPS differs")
    if any(item.get("approximation") for item in spec["materials"].values()):
        lib.asset_data.tags.new("Approximate material")
    if spec.get("preview_reasons"):
        lib.asset_data.tags.new("Source feature preview")
        lib["unity_preview_reasons"] = encode(spec["preview_reasons"])
    if spec.get("static_preview"):
        lib.asset_data.tags.new("Static draft")
        lib["unity_static_preview"] = encode(spec["static_preview"])
    lib["unity_source"] = encode(entry["source"])
    lib["unity_source_graph"] = encode({"dependencies": spec["dependencies"], "edges": spec["edges"]})
    if spec.get("effects"):
        lib["unity_effects"] = encode(spec["effects"])
    if spec.get("lod_groups"):
        lib.asset_data.tags.new("Static LOD preview")
        lib["unity_lod_groups"] = encode(spec["lod_groups"])
    activate(preview_objects(meshes)[0] if spec.get("lod_groups") else meshes[0])

    if strategy == "pack-all-v1":
        bpy.ops.file.pack_all()
    elif strategy == "pack-images-v1":
        for image in set(images.values()):
            image.pack()
    else:
        raise Hold(f"Unknown approved build recipe {strategy}")
    for image in set(images.values()):
        # Avoid keeping staging paths in packed libraries.
        image.filepath = "//" + safe_name(image.name) + Path(image.filepath).suffix

    preview = destination.with_suffix(".png")
    before_preview = perf_counter()
    thumbnail(lib, meshes, preview)
    thumbnail_time = perf_counter() - before_preview
    if not spec.get("fbx"):
        by_id = {r["id"]: r for n in spec["nodes"] for r in n["renderers"]}
        for obj in meshes:
            r = by_id[obj["unity_id"]]
            # Preserve static visibility even when skin or shapes must remain editable.
            if static_viewport_visibility(obj):
                obj.hide_viewport = not r["enabled"]
                obj["unity_static_viewport_visibility"] = True
        bpy.context.view_layer.update()
    bpy.ops.wm.save_as_mainfile(filepath=str(destination), compress=True)
    if timings is not None:
        timings.update(build=perf_counter() - start - thumbnail_time, thumbnail=thumbnail_time)
    return preview


def close_flat(actual, expected, tol=TOL):
    if len(actual) != len(expected):
        return False
    for observed, wanted in zip(actual, expected, strict=True):
        if isinstance(wanted, (tuple, list, Vector)):
            if not close_flat(observed, wanted, tol):
                return False
        elif not math.isclose(observed, wanted, rel_tol=0.000003, abs_tol=tol):
            return False
    return True


def check(condition, statement):
    if not condition:
        raise Hold(statement)


def linked_from(target, output):
    if not target.enabled or not output.enabled or len(target.links) != 1:
        return False
    link = target.links[0]
    return (link.is_valid and not getattr(link, "is_muted", False) and not link.from_node.mute and not link.to_node.mute
            and link.to_socket == target and link.from_socket == output)


def verified_node(nodes, name, kind):
    node = nodes.get(name)
    check(node is not None and node.bl_idname == kind, f"Missing or incorrect {name} node")
    check(not node.mute, f"{name} is muted")
    return node


def constant(socket, value):
    return (not socket.is_linked and socket.enabled
            and math.isclose(socket.default_value, value, rel_tol=1e-6, abs_tol=TOL))


def verified_math(nodes, name, operation):
    node = verified_node(nodes, name, "ShaderNodeMath")
    check(node.operation == operation and not node.use_clamp, f"{name} operation changed")
    return node


def socket_default(socket):
    value = getattr(socket, "default_value", None)
    return tuple(value) if hasattr(value, "__iter__") else value


@cache
def shader_defaults(kind):
    # Blender's socket set and defaults vary by version. Snapshot plain values,
    # never RNA references that become invalid when opening the next file.
    scratch = bpy.data.materials.new("GameToBlend validation defaults")
    try:
        scratch.use_nodes = True
        shader = scratch.node_tree.nodes.new(kind)
        return {socket.identifier: socket_default(socket) for socket in shader.inputs}
    finally:
        bpy.data.materials.remove(scratch)


def verify_unused_inputs(node, mapped):
    defaults = shader_defaults(node.bl_idname)
    for socket in node.inputs:
        if socket.identifier not in mapped:
            check(not socket.is_linked and socket_default(socket) == defaults[socket.identifier],
                  f"Unverified {node.name} input {socket.name!r} changed")


def verify_texture(nodes, label, binding, images, uv_map):
    tex = verified_node(nodes, f"Source {label} Texture", "ShaderNodeTexImage")
    name = "Source UV Transform" if label == "Base" else f"Source {label} UV Transform"
    mapping = verified_node(nodes, name, "ShaderNodeMapping")
    image = tex.image
    original = images[binding["image"]]
    check(tex.get("unity_image_id") == binding["image"] and image and image.source == "FILE"
          and image.library is None and len(image.packed_files) == 1 and image.packed_file,
          f"Missing source {label.lower()} texture in packed material")
    check(hashlib.sha256(image.packed_file.data).hexdigest() == original["sha256"]
          and list(image.size) == original["size"], f"Packed {label.lower()} texture differs from source")
    colorspace = {0: "Non-Color", 1: "sRGB"}.get(original["color_space"])
    check(image.colorspace_settings.name == colorspace
          and image.alpha_mode == original.get("alpha_mode", "STRAIGHT")
          and tex.projection == "FLAT" and (tex.interpolation, tex.extension) == texture_sampler(original),
          f"Source {label.lower()} texture color space, alpha, projection, wrap or filtering changed")
    check(mapping.vector_type == "POINT"
          and not any(mapping.inputs[name].is_linked for name in ("Scale", "Location", "Rotation"))
          and close_flat(mapping.inputs["Scale"].default_value, (*binding["scale"], 1))
          and close_flat(mapping.inputs["Location"].default_value, (*binding["offset"], 0))
          and close_flat(mapping.inputs["Rotation"].default_value, (0, 0, 0)),
          f"Source {label.lower()} UV transform changed")
    vector = mapping.inputs["Vector"]
    uv = vector.links[0].from_node if len(vector.links) == 1 else None
    check(uv is not None and uv.bl_idname == "ShaderNodeUVMap" and not uv.from_instancer and uv.uv_map == uv_map
          and linked_from(vector, uv.outputs["UV"])
          and linked_from(tex.inputs["Vector"], mapping.outputs["Vector"]),
          f"Source {label.lower()} UV input changed")
    return tex


def verify_tinted_texture(nodes, label, color, binding, tint_value, images, uv_map, *, rgb_only=False):
    tex = verify_texture(nodes, label, binding, images, uv_map)
    tint = verified_node(nodes, "Source Tint" if label == "Base" else f"Source {label} Tint", "ShaderNodeMixRGB")
    check(linked_from(color, tint.outputs[0]) and linked_from(tint.inputs[1], tex.outputs["Color"])
          and tint.blend_type == "MULTIPLY" and not tint.use_clamp and not tint.use_alpha
          and not tint.inputs[0].is_linked and tint.inputs[0].default_value == 1
          and not tint.inputs[2].is_linked and close_flat(tint.inputs[2].default_value, tint_value),
          f"Source {label.lower()} RGB texture or tint is disconnected")
    if rgb_only:
        check(not tex.outputs["Alpha"].is_linked,
              f"RGB-only preview must not sample source {label.lower()} texture alpha")


def verify_opacity(material, shader, spec):
    nodes = material.node_tree.nodes
    mask = verified_math(nodes, "Unity Alpha Cutout", "SUBTRACT")
    below = verified_math(nodes, "Below Source Alpha Cutoff", "LESS_THAN")
    if shader.bl_idname == "ShaderNodeEmission":
        mix = verified_node(nodes, "Unlit Cutout", "ShaderNodeMixShader")
        transparent = verified_node(nodes, "Cutout Transparency", "ShaderNodeBsdfTransparent")
        verify_unused_inputs(transparent, set())
        check(linked_from(mix.inputs[1], transparent.outputs[0]) and linked_from(mix.inputs[2], shader.outputs[0]),
              "Unlit cutout transparency changed")
        alpha = mix.inputs[0]
    else:
        alpha = shader.inputs["Alpha"]
    check(material.surface_render_method == "DITHERED" and constant(mask.inputs[0], 1)
          and linked_from(mask.inputs[1], below.outputs[0])
          and linked_from(alpha, mask.outputs[0]),
          "Source alpha cutout output is disconnected")
    check(constant(below.inputs[1], spec["cutoff"]), "Source opacity cutoff changed")
    if spec["texture_alpha"]:
        combine = verified_math(nodes, "Source Texture Alpha Times Tint", "MULTIPLY")
        check(constant(combine.inputs[1], spec["tint_alpha"])
              and linked_from(combine.inputs[0], nodes["Source Base Texture"].outputs["Alpha"])
              and linked_from(below.inputs[0], combine.outputs[0]), "Source texture or tint alpha changed")
    else:
        check(constant(below.inputs[0], spec["tint_alpha"]), "Source tint-only alpha changed")


def verify_surface_inputs(nodes, shader, spec, images, uv_map):
    normal = spec.get("normal")
    if normal:
        binding = normal["texture"]
        texture = verify_texture(nodes, "Normal", binding, images, uv_map)
        source = texture.outputs["Color"]
        if binding["flip_green"]:
            separate = verified_node(nodes, "Source Normal Channels", "ShaderNodeSeparateColor")
            invert = verified_math(nodes, "Flip Source Green", "SUBTRACT")
            combine = verified_node(nodes, "Recombine Source Normal", "ShaderNodeCombineColor")
            check(separate.mode == combine.mode == "RGB" and linked_from(separate.inputs["Color"], source)
                  and constant(invert.inputs[0], 1)
                  and linked_from(invert.inputs[1], separate.outputs["Green"])
                  and linked_from(combine.inputs["Green"], invert.outputs[0])
                  and all(linked_from(combine.inputs[name], separate.outputs[name]) for name in ("Red", "Blue")),
                  "Normal map green-channel conversion changed")
            source = combine.outputs["Color"]
        node = verified_node(nodes, "Unity Normal Map", "ShaderNodeNormalMap")
        check(node.space == "TANGENT" and node.uv_map == uv_map
              and constant(node.inputs["Strength"], normal["strength"])
              and linked_from(node.inputs["Color"], source)
              and linked_from(shader.inputs["Normal"], node.outputs["Normal"]),
              "Tangent-space normal mapping changed")
    metallic = spec.get("metallic_map")
    if metallic:
        texture = verify_texture(nodes, "Metallic", metallic, images, uv_map)
        channels = verified_node(nodes, "Unity Metallic Channels", "ShaderNodeSeparateColor")
        check(channels.mode == "RGB" and linked_from(channels.inputs["Color"], texture.outputs["Color"])
              and linked_from(shader.inputs["Metallic"], channels.outputs["Red"]),
              "Metallic must read the red channel")
    smoothness = spec.get("smoothness_map")
    if smoothness:
        label = "Base" if smoothness["source"] == "base" else "Metallic"
        alpha = nodes[f"Source {label} Texture"].outputs["Alpha"]
        transform = verified_math(nodes, "Unity Smoothness to Roughness", "MULTIPLY_ADD")
        check(constant(transform.inputs[1], -smoothness["scale"]) and constant(transform.inputs[2], 1)
              and linked_from(transform.inputs[0], alpha)
              and linked_from(shader.inputs["Roughness"], transform.outputs[0]),
              "Roughness must use 1 minus the scaled source alpha")


def verify_material(material, spec, images):
    check(material.get("unity_id") == spec["id"] and material.get("unity_shader") == spec["shader"]
          and material.get("unity_shader_id") == spec["shader_id"]
          and material.get("unity_parameters") == encode(spec["original"]), "Source shader metadata changed")
    if spec.get("approximation"):
        check(material.get("material_approximation") == encode(spec["approximation"]), "Preview material metadata changed")
    tree = material.node_tree
    check(material.use_nodes and tree and not material.animation_data and not tree.animation_data,
          "Source material nodes are disabled or animated")
    nodes = tree.nodes
    kind = "ShaderNodeEmission" if spec["unlit"] else "ShaderNodeBsdfPrincipled"
    shader = verified_node(nodes, "GameToBlend Shader", kind)
    output = tree.get_output_node("ALL")
    check(output and output.bl_idname == "ShaderNodeOutputMaterial" and output.is_active_output
          and not output.mute and output.target == "ALL"
          and all(tree.get_output_node(target) == output for target in ("CYCLES", "EEVEE")),
          "Active Material Output differs for Cycles or Eevee")
    verify_unused_inputs(output, {"Surface"})
    surface = output.inputs["Surface"]
    if material.get("unity_cast_shadows_mode") == 0:
        path = nodes.get("Source Shadow Ray")
        transparent = nodes.get("Source Shadow Off Transparency")
        mix = nodes.get("Source Shadow Off Switch")
        check(material.surface_render_method == "DITHERED"
              and path and path.bl_idname == "ShaderNodeLightPath" and not path.mute
              and transparent and transparent.bl_idname == "ShaderNodeBsdfTransparent" and not transparent.mute
              and not transparent.inputs["Color"].is_linked
              and close_flat(transparent.inputs["Color"].default_value, (1, 1, 1, 1))
              and mix and mix.bl_idname == "ShaderNodeMixShader" and not mix.mute
              and linked_from(mix.inputs[0], path.outputs["Is Shadow Ray"])
              and linked_from(mix.inputs[2], transparent.outputs[0])
              and linked_from(surface, mix.outputs[0]),
              "Renderer Shadow Off switch changed or disconnected")
        surface = mix.inputs[1]
    visible_shader = (verified_node(nodes, "Unlit Cutout", "ShaderNodeMixShader")
                      if spec["unlit"] and spec.get("opacity") else shader)
    cull = spec.get("cull")
    if cull in {"Front", "Back"}:
        geometry = nodes.get("Source Cull Facing")
        transparent = nodes.get("Culled Face")
        mix = nodes.get("Source Face Culling")
        visible, discarded = (2, 1) if cull == "Front" else (1, 2)
        check(material.surface_render_method == "DITHERED" and not material.use_backface_culling
              and geometry is not None and geometry.bl_idname == "ShaderNodeNewGeometry" and not geometry.mute
              and transparent is not None and transparent.bl_idname == "ShaderNodeBsdfTransparent" and not transparent.mute
              and not transparent.inputs["Color"].is_linked
              and close_flat(transparent.inputs["Color"].default_value, (1, 1, 1, 1))
              and mix is not None and mix.bl_idname == "ShaderNodeMixShader" and not mix.mute
              and linked_from(mix.inputs[0], geometry.outputs["Backfacing"])
              and linked_from(mix.inputs[visible], visible_shader.outputs[0])
              and linked_from(mix.inputs[discarded], transparent.outputs[0])
              and linked_from(surface, mix.outputs[0]),
              "Source directional face culling is disconnected or changed")
    else:
        check(linked_from(surface, visible_shader.outputs[0]), "Material shader is not connected")
        if cull == "Off":
            check(not material.use_backface_culling, "Source two-sided rendering changed")
    color = shader.inputs["Color" if spec["unlit"] else "Base Color"]
    mapped = {color.identifier}
    if not spec["unlit"]:
        for name, key, texture in (("Metallic", "metallic", "metallic_map"), ("Roughness", "roughness", "smoothness_map")):
            socket = shader.inputs[name]
            check((spec.get(texture) or not socket.is_linked)
                  and math.isclose(socket.default_value, spec[key], rel_tol=1e-6, abs_tol=TOL),
                  f"Source {name} parameter changed")
            mapped.add(name)
        if spec.get("normal"):
            mapped.add("Normal")
    uv_map = spec.get("uv_map", "UV0")
    approximation = spec.get("approximation") or {}
    if spec.get("diffuse_clamp"):
        color = verify_diffuse_clamp(nodes, color, spec["diffuse_clamp"], linked_from, close_flat)
    if spec.get("vertex_color"):
        vertex = verified_node(nodes, "Source Vertex Color", "ShaderNodeVertexColor")
        mix = verified_node(nodes, "Source Vertex Color Multiply", "ShaderNodeMixRGB")
        check(vertex.layer_name == spec["vertex_color"]
              and mix.blend_type == "MULTIPLY" and not mix.use_alpha and not mix.use_clamp
              and constant(mix.inputs[0], 1.) and linked_from(mix.inputs[2], vertex.outputs["Color"])
              and linked_from(color, mix.outputs[0]), "Source vertex-color multiplication changed")
        color = mix.inputs[1]
    if spec["base"]:
        rgb_only = approximation.get("base_texture_alpha") == "not_sampled"
        if spec.get("layer"):
            color = verify_layer(nodes, color, spec["layer"], images, verify_texture, linked_from)
        verify_tinted_texture(nodes, "Base", color, spec["base"], spec["tint"], images, uv_map,
                              rgb_only=rgb_only)
        if spec["shader"] in SHADERS or rgb_only or spec.get("opacity"):
            check(nodes["Source Base Texture"].image.alpha_mode == "CHANNEL_PACKED",
                  "Source base texture must sample RGB independently of alpha")
        if rgb_only and not spec["unlit"]:
            check(not shader.inputs["Alpha"].is_linked and shader.inputs["Alpha"].default_value == 1,
                  "RGB-only preview must remain opaque")
    else:
        tint = spec["tint"][:3] if spec.get("diffuse_clamp") else spec["tint"]
        check(not color.is_linked and close_flat(color.default_value, tint), "Material color changed")
    emission = spec.get("emission")
    if emission:
        tint, strength = emission_parameters(emission)
        socket = shader.inputs["Emission Color"]
        mapped.update(("Emission Color", "Emission Strength"))
        check(constant(shader.inputs["Emission Strength"], strength), "Source emission strength changed")
        if emission["texture"]:
            rgb_only = approximation.get("emission", {}).get("preview_texture_alpha") == "not_sampled"
            verify_tinted_texture(nodes, "Emission", socket, emission["texture"], tint, images, uv_map,
                                  rgb_only=rgb_only)
        else:
            check(not socket.is_linked and close_flat(socket.default_value, tint), "Source emission color changed")
    verify_surface_inputs(nodes, shader, spec, images, uv_map)
    if spec.get("opacity"):
        mapped.add("Alpha")
        verify_opacity(material, shader, spec["opacity"])
    for slot, binding in spec.get("retained_textures", {}).items():
        extra = verify_texture(nodes, f"Unmapped {slot}", binding, images, uv_map)
        check(not any(output.is_linked for output in extra.outputs),
              f"Unmapped source texture {slot!r} must not imply a verified shader connection")
    verify_unused_inputs(shader, mapped)


def verify_material_bindings(spec, assignments):
    """Inspect every effective object slot, even when several slots share one material."""
    seen = set()
    image_ids = set()
    check(bpy.context.view_layer.material_override is None, "View layer overrides the source materials")
    for obj, expected, shadow_off in assignments:
        check(len(obj.material_slots) == len(expected), f"Source material slot count changed on {obj.name!r}")
        for index, (slot, uid) in enumerate(zip(obj.material_slots, expected, strict=True)):
            material = slot.material
            label = f"Renderer {obj.name!r} slot {index} material {uid}"
            check(slot.link == ("OBJECT" if spec.get("fbx") else "DATA")
                  and material and material.get("unity_id") == uid and uid in spec["materials"],
                  f"{label}: material assignment changed")
            check(material.get("unity_cast_shadows_mode") == (0 if shadow_off else None),
                  f"{label}: renderer cast shadow mode changed")
            source = spec["materials"][uid]
            if material not in seen:
                try:
                    verify_material(material, source, spec["images"])
                except Hold as exc:
                    raise Hold(f"{label}: {exc}") from exc
                seen.add(material)
                image_ids.update(node.get("unity_image_id") for node in material.node_tree.nodes
                                 if node.bl_idname == "ShaderNodeTexImage")
            if (source["base"] or source.get("normal") or source.get("metallic_map")
                    or source.get("emission") and source["emission"]["texture"]):
                uv_map = source.get("uv_map", "UV0")
                layers = obj.data.uv_layers
                if uv_map:
                    check(uv_map in layers, f"{label}: missing source UV layer {uv_map!r}")
                else:
                    check(layers and layers[0].active_render,
                          f"{label}: FBX first UV layer is unavailable for rendering")
            if source.get("vertex_color"):
                layer = obj.data.color_attributes.get(source["vertex_color"])
                check(layer is not None and layer.domain == "POINT" and layer.data_type == "FLOAT_COLOR",
                      f"{label}: missing source vertex colors")
            if source.get("layer"):
                uv_map = source["layer"]["uv_map"]
                check(uv_map in obj.data.uv_layers, f"{label}: missing source layer UV {uv_map!r}")
    check({material["unity_id"] for material in seen} == set(spec["materials"]),
          "Source renderer material set changed")
    check(image_ids == set(spec["images"]), "Source material texture bindings changed")


def verify_skin(obj, source, nodes, depsgraph):
    spec = source["skin"]
    modifier = obj.modifiers.get("Unity Skin")
    check(modifier and modifier.type == "ARMATURE" and modifier.object and
          modifier.show_viewport and modifier.show_render and modifier.use_vertex_groups and
          not modifier.use_bone_envelopes and not modifier.vertex_group and
          not modifier.use_deform_preserve_volume, "Missing or altered original skin modifier")
    rig = modifier.object
    check(rig.parent == obj.parent and rig["unity_id"] == source["id"], "Skin is bound to a different renderer")
    check(rig.data.pose_position == "POSE", "Original rig pose deformation is disabled")
    basis = rig.matrix_basis
    check(not rig.constraints and not rig.animation_data
          and rig.parent_type == "OBJECT"
          and close_flat(rig.matrix_parent_inverse, Matrix.Identity(4))
          and any(close_flat(basis, candidate) for candidate in RIG_BIND_AXES),
          "Skin bind coordinate frame changed")
    bones = {bone["unity_transform"]: bone for bone in rig.data.bones}
    check(len(rig.data.bones) == len(spec["bones"]) and set(bones) == set(spec["bones"]),
          "Unity bone count or bindings changed")
    deform = []
    evaluated = obj.evaluated_get(depsgraph)
    mesh_inverse = evaluated.matrix_world.inverted()
    for uid, bind in zip(spec["bones"], spec["bind"], strict=True):
        bone = bones[uid]
        check(bone.use_deform, "Original bone deformation is disabled")
        rest, factor = bind_frame(bind)
        check(close_flat(basis @ bone.matrix_local, rest), "Original bind pose matrix changed")
        parent = nodes[uid].parent
        while parent and parent["unity_id"] not in bones:
            parent = parent.parent
        check(bone.parent == (bones[parent["unity_id"]] if parent else None), "Original bone parent changed")
        pose = rig.pose.bones[bone.name]
        link = pose.constraints.get("Unity Transform")
        target = nodes[uid]
        if factor != 1.:
            helper = link.target if link else None
            check(helper and helper.type == "EMPTY" and helper.get("unity_role") == "bind_scale"
                  and helper.parent == target and helper.parent_type == "OBJECT"
                  and not helper.constraints and not helper.animation_data
                  and helper.get("unity_source_bind") == encode(bind)
                  and close_flat(helper.matrix_parent_inverse, Matrix.Identity(4))
                  and close_flat(helper.matrix_basis, Matrix.Scale(factor, 4)), "Bind scale correction changed")
            target = helper
        check(len(pose.constraints) == 1 and link and link.type == "COPY_TRANSFORMS" and
              not link.mute and link.influence == 1.0 and link.mix_mode == "REPLACE" and
              link.target == target and not link.subtarget and
              link.target_space == link.owner_space == "WORLD",
              "Skin does not follow the source Transform")
        bone_world = nodes[uid].evaluated_get(depsgraph).matrix_world
        deform.append(mesh_inverse @ bone_world @ UNITY_TO_BLEND @ Matrix(bind) @ UNITY_TO_BLEND)
    group_bones = {obj.vertex_groups[bones[uid].name].index: index for index, uid in enumerate(spec["bones"])}
    coordinates = shape_coordinates(obj, depsgraph) if obj.data.shape_keys else [v.co for v in obj.data.vertices]
    for vertex, point, wanted, actual in zip(
        obj.data.vertices, coordinates, spec["weights"], evaluated.data.vertices, strict=True
    ):
        groups = sorted([[group_bones[item.group], item.weight] for item in vertex.groups])
        check(close_flat(groups, sorted(wanted)), "Source skin weights changed")
        expected = sum((deform[index] @ point * weight for index, weight in wanted), Vector())
        # Blender normalizes the total influence when the Unity storage is quantized.
        expected /= sum(weight for _, weight in wanted)
        check(close_flat(actual.co, expected, tol=0.00015),
              f"Skin vertex {vertex.index} at frame {bpy.context.scene.frame_current_final}: "
              f"expected {tuple(expected)}, got {tuple(actual.co)}")


def verify_preview_center(objects):
    meshes = [obj for obj in objects if obj.type == "MESH" and obj.data.polygons]
    selected = preview_objects(meshes)
    # An initially invisible asset can have a presentation thumbnail of its source mesh.
    # Temporarily enable static viewport geometry for the bounds calculation only.
    with visible_preview_geometry(selected):
        center, _ = preview_bounds(selected)
    views = [area.spaces.active.region_3d.view_location for screen in bpy.data.screens
             for area in screen.areas if area.type == "VIEW_3D"]
    check(views and all(close_flat(view, center) for view in views),
          f"Saved preview center differs from visible geometry center {tuple(center)}")


def shape_values(frames, weight):
    weights = [item["weight"] for item in frames]
    if len(weights) == 1:
        return [weight / weights[0]]
    if not 0 <= weight <= weights[-1]:
        raise Hold(f"Blend shape weight {weight:g} is outside the authored in-between range 0–{weights[-1]:g}")
    result = [0.] * len(weights)
    lower = 0.
    for index, upper in enumerate(weights):
        if weight <= upper:
            fraction = (weight - lower) / (upper - lower)
            result[index] = fraction
            if index:
                result[index - 1] = 1 - fraction
            return result
        lower = upper
    return result


def verify_shape_data(obj, mesh):
    channels = mesh["blend_shapes"]
    basis, labels = shape_label_sets(channels)
    shapes = obj.data.shape_keys
    check(shapes and list(shapes.key_blocks.keys()) == [basis, *(name for names in labels for name in names)],
          "Blend shape channel or in-between names changed")
    # Zero-weight samples cannot distinguish a live source delta from a muted
    # or differently referenced key. The saved shape settings must work at any weight.
    reference = shapes.reference_key
    check(shapes.use_relative and reference == shapes.key_blocks[basis] and not obj.show_only_shape_key,
          "Blend shape relative deformation mode differs from source")
    check(close_flat([point.co for point in reference.data], [axes(co) for co in mesh["vertices"]]),
          "Blend shape basis differs from source mesh")
    for channel, names in zip(channels, labels, strict=True):
        for index, (frame, name) in enumerate(zip(channel["frames"], names, strict=True)):
            key = shapes.key_blocks[name]
            check(not key.mute and key.relative_key == reference and not key.vertex_group,
                  f"Blend shape {name!r} relative deformation differs from source")
            deltas = {delta[0]: delta[1:] for delta in frame["deltas"]}
            for vertex, point in enumerate(key.data):
                source = Vector(axes(mesh["vertices"][vertex]))
                if vertex in deltas:
                    source += Vector(axes(deltas[vertex][0]))
                check(close_flat(point.co, source),
                      f"Blend shape {name!r}, vertex {vertex}: expected {tuple(source)}, got {tuple(point.co)}")
            for vector, field, component in (("Normal", "normal", 1), ("Tangent", "tangent", 2)):
                if frame[field]:
                    attribute = obj.data.attributes.get(shape_attribute(channel, index, vector))
                    check(attribute and all(close_flat(datum.vector, axes(deltas[vertex][component]) if vertex in deltas
                                                       else (0., 0., 0.)) for vertex, datum in enumerate(attribute.data)),
                          f"Blend shape {name!r} {field} deltas changed")


def verify_shape_controls(obj, mesh, weights, depsgraph, label):
    data = obj.data.shape_keys.evaluated_get(depsgraph)
    channels = mesh["blend_shapes"]
    _, labels = shape_label_sets(channels)
    expected = [Vector(axes(co)) for co in mesh["vertices"]]
    for channel, weight, names in zip(channels, weights, labels, strict=True):
        control = shape_property(channel["hash"])
        check(close_flat((data[control],), (weight,), tol=0.00015),
              f"{label}, blend shape {channel['name']!r}: expected weight {weight:g}, got {data[control]:g}")
        factors = shape_values(channel["frames"], weight)
        for factor, frame, name in zip(factors, channel["frames"], names, strict=True):
            actual = data.key_blocks[name].value
            check(close_flat((actual,), (factor,), tol=0.00015),
                  f"{label}, blend shape {name!r}: expected factor {factor:g}, got {actual:g}")
            if factor:
                for vertex, delta, _, _ in frame["deltas"]:
                    expected[vertex] += Vector(axes(delta)) * factor
    actual = shape_coordinates(obj, depsgraph)
    check(close_flat(actual, expected, tol=0.00015), f"{label}: evaluated blend shape positions changed")
    return expected


def action_evidence(clip, dependencies):
    source = dependencies[clip["id"]]
    return f"{source['file']} PathID {source['path_id']} clip {clip['name']!r}"


def native_action_slots():
    """Every generated slot has exactly one channel bag, claimed by one NLA strip."""
    slots = {}
    for action in bpy.data.actions:
        handles = {slot.handle for slot in action.slots} if hasattr(action, "slots") else {None}
        check(handles, f"Action {action.name!r} has no slots")
        for handle, curves in action_channels(action):
            check(handle in handles, f"Action {action.name!r} has a duplicate or unknown channel bag")
            handles.remove(handle)
            slots[action, handle] = curves
        check(not handles, f"Action {action.name!r} has slots without channels")
    return slots


def claim_action_slot(slots, strip, owner, label):
    slot = getattr(strip, "action_slot", None)
    curves = slots.pop((strip.action, slot.handle if slot else None), None)
    check(curves is not None, f"{label}: missing or reused Action slot on {owner.name}")
    by_path = {(curve.data_path, curve.array_index): curve for curve in curves}
    check(len(by_path) == len(curves), f"{label}: duplicate Action channels on {owner.name}")
    return by_path


def source_rest_values(source_nodes, nodes, stable_modes, morph_meshes, animated):
    """Use serialized controls, never the current pose evaluated from the keys under test."""
    values = {}
    for node in source_nodes:
        owner = nodes[node["id"]]
        if owner not in animated:
            continue
        x, y, z, w = node["rotation"]
        rotation = Quaternion((w, -x, -z, -y)).normalized()
        values[owner] = {
            "location": axes(node["position"]), "scale": axes(node["scale"]),
            "rotation_quaternion": rotation,
            "rotation_euler": rotation.to_euler(stable_modes.get(owner, "YXZ")),
            "rotation_mode": (bpy.types.Object.bl_rna.properties["rotation_mode"].enum_items["QUATERNION"].value,),
            '["unity_active_self"]': (node["active_self"],),
        }
    for obj, renderer, mesh in morph_meshes:
        values[obj.data.shape_keys] = {
            f'["{shape_property(channel["hash"])}"]': (weight,)
            for channel, weight in zip(mesh["blend_shapes"], renderer["blend_weights"], strict=True)
        }
    return values


def verify_rest_action(owner, defaults, slots, values):
    animation = owner.animation_data
    poses = [(track, strip) for track in animation.nla_tracks for strip in track.strips
             if strip.action and strip.action.get("unity_role") == "rest_action"]
    check(len(poses) == 1, f"Missing or duplicate rest Action slot for {owner.name}")
    track, strip = poses[0]
    check(animation.use_nla and animation.action is None and track == animation.nla_tracks[0]
          and track.lock and not track.mute and not track.is_solo and len(track.strips) == 1,
          f"Rest Action track changed on {owner.name}")
    check(strip.type == "CLIP" and not strip.mute and strip.extrapolation == "HOLD"
          and strip.blend_type == "REPLACE" and not strip.use_auto_blend and not strip.blend_in and not strip.blend_out
          and strip.frame_start == strip.action_frame_start == 1. and strip.frame_end == strip.action_frame_end == 2.
          and strip.repeat == strip.scale == 1. and not strip.use_reverse and not strip.use_animated_time
          and not strip.use_animated_influence and not strip.fcurves and not strip.modifiers,
          f"Rest Action mapping changed on {owner.name}")
    curves = claim_action_slot(slots, strip, owner, "Rest pose")
    if curves.keys() != defaults:
        raise Hold(f"Rest Action channels changed on {owner.name}: {sorted(curves.keys() ^ defaults)}")
    for (path, axis), curve in curves.items():
        points = curve.keyframe_points
        check(not curve.mute and not curve.modifiers and curve.extrapolation == "CONSTANT" and len(points) == 2
              and points[0].interpolation == points[1].interpolation == "CONSTANT"
              and points[0].co.x == 1. and points[1].co.x == 2.
              and math.isfinite(points[0].co.y) and points[0].co.y == points[1].co.y,
              f"Rest Action keys changed on {owner.name}: {path}[{axis}]")
        check(path in values and close_flat((points[0].co.y,), (values[path][axis],)),
              f"Rest Action source value changed on {owner.name}: {path}[{axis}]")


def verify_actions(expected, nodes, renders, skins, morph_meshes, dependencies, *, appended=False, source_nodes=()):
    rest_active = {uid: bool(node["unity_active_self"]) for uid, node in nodes.items()}
    clips = [(clip, action_targets(clip, nodes, renders)) for clip in expected]
    stable_modes = stable_rotation_modes(clips)
    slots = native_action_slots()
    rest_channels = {}
    for clip, targets in clips:
        duration = action_duration(clip)
        looping = clip["wrap"] == 2 and duration > 0
        action_start = 0. if looping else 1.
        label = action_evidence(clip, dependencies)
        strips = []
        for owner, bindings in targets.items():
            stashed = [(track, strip) for track in owner.animation_data.nla_tracks for strip in track.strips
                       if strip.action.get("unity_id") == clip["id"] and strip.action["unity_animation_owner"] == clip["owner"]]
            check(len(stashed) == 1, f"{label}: Action is not stashed on {owner.name}")
            track, strip = stashed[0]
            action = strip.action
            check((appended or action.use_fake_user) and action["unity_wrap_mode"] == clip["wrap"] and strip.mute and not track.mute,
                  f"{label}: Action settings changed on {owner.name}")
            check(strip.repeat == 1. and strip.use_animated_time == looping
                  and strip.use_animated_time_cyclic == looping and strip.action_frame_start == action_start,
                  f"{label}: NLA frame mapping changed")
            if looping:
                time_curve = strip.fcurves.find("strip_time")
                check(strip.frame_end == MAX_FRAME and time_curve and time_curve.extrapolation == "LINEAR"
                      and len(time_curve.keyframe_points) == 2
                      and all(key.interpolation == "LINEAR" for key in time_curve.keyframe_points),
                      f"{label}: cyclic NLA strip time was not preserved")
            extrapolation = "HOLD_FORWARD" if clip["wrap"] == 8 else "NOTHING"
            check(strip.extrapolation == extrapolation, f"{label}: NLA wrap extrapolation changed on {owner.name}")
            curves = claim_action_slot(slots, strip, owner, label)
            strips.append(strip)
            defaults = rest_channels.setdefault(owner, set())
            for binding in bindings:
                if owner not in stable_modes and binding["path"] in {"rotation_euler", "rotation_quaternion"}:
                    mode = binding["rotation_order"] if binding["path"] == "rotation_euler" else "QUATERNION"
                    value = bpy.types.Object.bl_rna.properties["rotation_mode"].enum_items[mode].value
                    helper = curves.pop(("rotation_mode", 0), None)
                    check(helper and len(helper.keyframe_points) == 1 and not helper.modifiers
                          and helper.keyframe_points[0].interpolation == "CONSTANT"
                          and tuple(helper.keyframe_points[0].co) == (action_start, value),
                          f"{label}: rotation_mode helper channel changed on {owner.name}")
                    defaults.add(("rotation_mode", 0))
                for path, axis, keys in action_scalar_curves(binding):
                    curve = curves.pop((path, axis), None)
                    defaults.add((path, axis))
                    check(curve and len(curve.keyframe_points) == len(keys), f"{label}: {path}[{axis}] keyframes changed")
                    check(any(m.type == "CYCLES" for m in curve.modifiers) == (looping and len(keys) > 1),
                          f"{label}: {path}[{axis}] cycle changed")
                    for key, (time, value, _, _, interpolation, _) in zip(curve.keyframe_points, keys, strict=True):
                        frame = time * FPS + action_start
                        actual = curve.evaluate(frame)
                        check(close_flat((key.co[0], actual), (frame, value)) and key.interpolation == interpolation,
                              f"{label} frame {frame:g}: {path}[{axis}] expected {value:g}, got {actual:g}")
                    for left, right in zip(keys, keys[1:]):
                        for fraction in (0.25, 0.5, 0.75):
                            seconds = left[0] + fraction * (right[0] - left[0])
                            frame = seconds * FPS + action_start
                            actual = curve.evaluate(frame)
                            wanted = channel_sample(keys, seconds)
                            check(close_flat((actual,), (wanted,), tol=0.00015),
                                  f"{label} frame {frame:g}: {path}[{axis}] expected {wanted:g}, got {actual:g}")
            if curves:
                path, axis = next(iter(curves))
                raise Hold(f"{label}: unexpected Action channel {path}[{axis}] on {owner.name}")
        scene = bpy.context.scene

        def verify_sample(play_time, source_time):
            frame = play_time * FPS + 1
            scene.frame_set(int(frame), subframe=frame - int(frame))
            depsgraph = bpy.context.evaluated_depsgraph_get()
            sampled_shapes = {}
            for binding in clip["curves"]:
                curves = list(action_scalar_curves(binding))
                wanted = [channel_sample(keys, source_time) for _, _, keys in curves]
                if "renderer" in binding:
                    sampled_shapes[binding["renderer"], binding["shape"]] = wanted[0]
                    continue
                owner = nodes[binding["node"]].evaluated_get(depsgraph)
                prop = binding["path"]
                if prop == "activation":
                    check(close_flat((owner["unity_active_self"],), wanted),
                          f"{label} frame {frame:g}: GameObject {owner.name} activation differs")
                    continue
                actual = getattr(owner, prop)
                if prop.startswith("rotation"):
                    mode = binding["rotation_order"] if prop == "rotation_euler" else "QUATERNION"
                    check(owner.rotation_mode == mode,
                          f"{label} frame {frame:g}: expected rotation mode {mode}, got {owner.rotation_mode}")
                check(close_flat(actual, wanted, tol=0.00015),
                      f"{label} frame {frame:g} target {owner.name!r} {prop}: expected {wanted}, got {tuple(actual)}")
            if any(b["path"] == "activation" for b in clip["curves"]):
                animated = {b["node"]: channel_sample(b["channels"][0], source_time)
                            for b in clip["curves"] if b["path"] == "activation"}
                for obj in renders.values():
                    parent = obj.parent
                    active = bool(obj["unity_renderer_enabled"] and obj.get("unity_lod_preview_visible", True))
                    while parent:
                        uid = parent["unity_id"]
                        active = active and bool(animated.get(uid, rest_active[uid]))
                        parent = parent.parent
                    evaluated = obj.evaluated_get(depsgraph)
                    check(evaluated.hide_render == (not active),
                          f"{label} frame {frame:g}: renderer {obj.name} expected visible={active}")
                    if obj.get("unity_activation_switch"):
                        expected_vertices = len(obj.data.vertices) if active else 0
                        expected_faces = len(obj.data.polygons) if active else 0
                        check(len(evaluated.data.vertices) == expected_vertices
                              and len(evaluated.data.polygons) == expected_faces,
                              f"{label} frame {frame:g}: viewport geometry {obj.name} expected visible={active}")
                        if active:
                            check(close_flat([v.co for v in evaluated.data.vertices],
                                             [v.co for v in obj.data.vertices]),
                                  f"{label} frame {frame:g}: viewport geometry {obj.name} vertices changed")
            for obj, renderer, mesh in morph_meshes:
                weights = [sampled_shapes.get((renderer["id"], channel["hash"]), starting)
                           for channel, starting in zip(mesh["blend_shapes"], renderer["blend_weights"], strict=True)]
                wanted = verify_shape_controls(obj, mesh, weights, depsgraph, f"{label} frame {frame:g}")
                if not renderer["skin"]:
                    actual = [vertex.co for vertex in obj.evaluated_get(depsgraph).data.vertices]
                    check(close_flat(actual, wanted, tol=0.00015), f"{label} frame {frame:g}: morph vertices changed")
            for obj, renderer in skins:
                verify_skin(obj, renderer, nodes, depsgraph)

        try:
            for strip in strips:
                strip.mute = False
            if looping:
                for strip in strips:
                    # Run the inclusive source endpoint once before testing periodic playback.
                    strip.use_animated_time = False
                    strip.frame_end = 1. + strip.action_frame_end
            sample_times = {0., duration / 2, duration}
            for binding in clip["curves"]:
                if binding["path"] == "activation":
                    sample_times.update((duration / 4, duration * .75))
                    times = [key[0] for _, _, keys in action_scalar_curves(binding) for key in keys]
                    sample_times.update(times)
                    sample_times.update((a + b) / 2 for a, b in zip(times, times[1:]))
            for seconds in sorted(sample_times):
                verify_sample(seconds, seconds)
            if clip["wrap"] == 8:
                verify_sample(duration + 1, duration)
            if looping:
                for strip in strips:
                    strip.frame_end = MAX_FRAME
                    strip.use_animated_time = True
                verify_sample(duration * 1.25, duration * .25)
                verify_sample(duration * 2.5, duration * .5)
        finally:
            for strip in strips:
                strip.mute = True
            scene.frame_set(1)
    # The generated rest strip resets the union of this owner's channels across clips.
    values = source_rest_values(source_nodes, nodes, stable_modes, morph_meshes, rest_channels)
    for owner, defaults in rest_channels.items():
        verify_rest_action(owner, defaults, slots, values.get(owner, {}))
    if slots:
        action, handle = next(iter(slots))
        raise Hold(f"Unclaimed Action slot {handle} on {action.name!r}")



def verify_line(obj, source):
    line = source["line"]
    vertices = [obj.matrix_world @ vertex.co for vertex in obj.data.vertices]
    check(len(vertices) == 4, "LineRenderer ribbon vertex count differs")
    ends = [(vertices[0], vertices[3]), (vertices[1], vertices[2])]
    world_centerline = [obj.parent.matrix_world @ Vector(axes(point)) for point in line["positions"]]
    check(close_flat([(left + right) / 2 for left, right in ends], world_centerline),
          "LineRenderer world centerline differs from source points")
    check(close_flat([(right - left).length for left, right in ends], [line["width"]] * 2),
          "LineRenderer world width differs from source width")
    colors = obj.data.color_attributes.get("UnityColor")
    check(colors is not None and close_flat([value.color for value in colors.data], [line["color"]] * 4),
          "LineRenderer vertex color differs from source gradient")
    check(obj.hide_render == (not source["enabled"]) and obj.animation_data is None,
          "LineRenderer initial visibility or static lifetime differs from source")


def validate(spec, destination, catalog, *, appended=None):
    entry = spec["asset"]
    if appended is None:
        bpy.ops.wm.open_mainfile(filepath=str(destination), use_scripts=False)
        lib, = (col for col in bpy.data.collections if col.get("unity_id") == entry["id"])
    else:
        lib = appended
    check(lib.get("unity_id") == entry["id"] and lib.library is None, "Collection identity changed")
    check(lib.asset_data and lib.asset_data.catalog_id == catalog and min(lib.preview.image_size) >= 64,
          "Asset Browser catalog or preview missing")
    check(lib["unity_source"] == encode(entry["source"]) and lib["unity_source_graph"] ==
          encode({"dependencies": spec["dependencies"], "edges": spec["edges"]}), "Source graph changed")
    if spec.get("preview_reasons"):
        check(lib.get("unity_preview_reasons") == encode(spec["preview_reasons"]), "Preview reasons changed")
    if spec.get("static_preview"):
        check(lib.get("unity_static_preview") == encode(spec["static_preview"]) and not spec["actions"]
              and spec["static_preview"]["source_id"] == entry["source"]["id"]
              and entry["id"] != entry["source"]["id"] and spec["static_preview"]["omissions"],
              "Static preview source or omissions changed")
    if spec.get("effects"):
        check(lib.get("unity_effects") == encode(spec["effects"]), "Source effect properties changed")
    if spec.get("lod_groups"):
        check(lib.get("unity_lod_groups") == encode(spec["lod_groups"]), "Source LOD metadata changed")
    if appended is None:
        verify_preview_center(lib.objects)
    if spec.get("actions") and not spec.get("fbx"):
        scene = bpy.context.scene
        rate = lib.get(TIMEBASE, {})
        check(rate.get("version") == 1 and rate.get("source_fps") == FPS
              and rate.get("source_fps_base") == 1. and rate.get("zero_seconds_frame") == 1.
              and rate.get("current_effective_fps") == FPS
              and scene.render.fps == FPS and scene.render.fps_base == 1.,
              "Native Collection timebase metadata changed")
    if spec.get("fbx"):
        check(fbx_signature(lib) == spec["fbx_signature"], "FBX geometry, transform, rig or actions changed during packaging")
        check(lib.get("fbx_action_bindings") == encode(spec["fbx_action_bindings"]),
              "FBX Action owner evidence changed during packaging")
        scene = bpy.context.scene
        timing = spec["fbx_timing"]
        check(lib.get("fbx_timing") == encode(timing)
              and [scene.frame_start, scene.frame_end] == timing["playback_range"]
              and scene.render.fps == timing["fps"] and scene.render.fps_base == timing["fps_base"],
              "FBX frame rate or playback timing changed")
        check(lib["fbx_material_slots"] == encode(spec["material_bindings"]), "Source FBX material slot evidence changed")
        verify_material_bindings(spec, (
            (lib.objects[name], binding["slots"], False)
            for name, binding in spec["material_bindings"].items()
        ))
        checks = ["asset_catalog", "preview", "preview_center", "source_graph",
                  "fbx_import_preservation", "material_slot_order", "packed_images", "live_material_graph"]
        if spec["fbx_action_bindings"]:
            checks.append("fbx_action_owner_bindings")
        checks.extend(material_checks(spec["materials"]))
        return checks
    nodes = {obj["unity_id"]: obj for obj in lib.objects if obj.get("unity_game_object")}
    renders = {obj["unity_id"]: obj for obj in lib.objects if obj.get("unity_role") == "renderer"}
    check(len(nodes) == len(spec["nodes"]) and len(renders) == sum(len(n["renderers"]) for n in spec["nodes"]),
          "Source node or renderer count changed")
    bpy.context.view_layer.update()
    # Verify the saved visibility before enabling hidden static geometry for matrix QA.
    # Blender does not evaluate the world/local matrices of disabled viewport objects.
    static_hidden = []
    for node in spec["nodes"]:
        for renderer in node["renderers"]:
            obj = renders[renderer["id"]]
            if static_viewport_visibility(obj):
                check(obj.get("unity_static_viewport_visibility") and obj.hide_viewport == (not renderer["enabled"])
                      and obj.visible_get() == renderer["enabled"],
                      "Static renderer viewport visibility differs from Unity")
                if obj.hide_viewport:
                    static_hidden.append(obj)
                    obj.hide_viewport = False
    bpy.context.view_layer.update()
    depsgraph = bpy.context.evaluated_depsgraph_get()
    skins = []
    morph_meshes = []
    extended_uvs = False
    for node in spec["nodes"]:
        carrier = nodes[node["id"]]
        # Read the authored local basis directly. Blender's evaluated
        # matrix_local can lose precision when converting from a scaled parent.
        check(carrier.parent == nodes.get(node["parent"])
              and close_flat(carrier.matrix_parent_inverse, Matrix.Identity(4))
              and close_flat(carrier.matrix_basis, transform(node)),
              "Transform, pivot or parent differs from Unity")
        check(carrier.get("unity_active_self") == node["active_self"]
              and carrier.get("unity_active_hierarchy") == node["active"]
              and node["active"] == (node["active_self"] and
                  (bool(carrier.parent["unity_active_hierarchy"]) if carrier.parent else True)),
              "GameObject activation or inherited activation differs from Unity")
        for renderer in node["renderers"]:
            obj = renders[renderer["id"]]
            data = obj.data
            mesh = spec["meshes"][renderer["mesh"]]
            # matrix_local uses an inverse world matrix. Tiny or far-away
            # parents amplify rounding even with a perfectly aligned child.
            check(obj.parent == carrier and obj.parent_type == "OBJECT"
                  and close_flat(obj.matrix_parent_inverse, Matrix.Identity(4))
                  and close_flat(obj.matrix_basis, Matrix.Identity(4))
                  and close_flat(obj.matrix_world, carrier.matrix_world)
                  and obj.hide_render != renderer["enabled"], "Mesh pivot or preview visibility differs from source policy")
            lod_visible = renderer.get("lod_visible")
            check(obj.get("unity_lod_preview_visible") == lod_visible, "Renderer LOD preview visibility changed")
            check(obj.get("unity_renderer_enabled") == renderer["component_enabled"]
                  and renderer["enabled"] == (renderer["component_enabled"] and node["active"] and lod_visible is not False),
                  "Renderer component or inherited visibility differs from Unity")
            check(data["unity_id"] == mesh["id"] and close_flat([v.co for v in data.vertices], [axes(v) for v in mesh["vertices"]])
                  and [list(poly.vertices)[::-1] for poly in data.polygons] == mesh["faces"], "Source mesh topology changed")
            if mesh.get("source_vertices"):
                attr = data.attributes.get("UnitySourceVertex")
                check(spec.get("static_preview") and attr and attr.domain == "POINT" and attr.data_type == "INT"
                      and [v.value for v in attr.data] == mesh["source_vertices"],
                      "Repeated triangle source vertex IDs changed")
                restored = [[attr.data[i].value for i in reversed(data.polygons[index].vertices)]
                            for index in mesh["repeated_triangles"]]
                check(restored == mesh["repeated_source_faces"], "Repeated triangle source winding changed")
            check([poly.material_index for poly in data.polygons] == mesh["slots"] and
                  [slot.material["unity_id"] for slot in obj.material_slots] == renderer["materials"],
                  "Source mesh material slots changed")
            shadow_mode = renderer.get("cast_shadows_mode")
            check(obj.get("unity_cast_shadows_mode") == shadow_mode
                  and obj.visible_camera and obj.visible_shadow == (shadow_mode != 0)
                  and all(slot.material.get("unity_cast_shadows_mode") == (0 if shadow_mode == 0 else None)
                          for slot in obj.material_slots),
                  "Renderer source cast shadow mode or material ownership changed")
            extended_uvs |= verify_source_uvs(data, mesh)
            if mesh["normals"]:
                verify_source_normals(data, mesh["normals"])
            if mesh["colors"]:
                check(close_flat([color.color for color in data.color_attributes["UnityColor"].data], mesh["colors"]),
                      "Source vertex colors changed")
            if mesh["tangents"]:
                check(close_flat([item.vector for item in data.attributes["UnityTangent"].data],
                                 [axes(t) for t in mesh["tangents"]]) and
                      close_flat([item.value for item in data.attributes["UnityTangentSign"].data],
                                 [-t[3] for t in mesh["tangents"]]), "Source tangents changed")
            if renderer.get("line"):
                verify_line(obj, renderer)
            if mesh.get("blend_shapes"):
                verify_shape_data(obj, mesh)
                source = spec["dependencies"][mesh["id"]]
                verify_shape_controls(obj, mesh, renderer["blend_weights"], depsgraph,
                                      f"{source['file']} PathID {source['path_id']} at rest")
                morph_meshes.append((obj, renderer, mesh))
            if renderer.get("morph_only"):
                check(obj.get("unity_morph_only") and not renderer["skin"]
                      and not any(m.type == "ARMATURE" for m in obj.modifiers)
                      and not obj.vertex_groups,
                      "Bone-free source morph renderer must not gain an armature or weights")
            if renderer["skin"]:
                verify_skin(obj, renderer, nodes, depsgraph)
                skins.append((obj, renderer))
    verify_material_bindings(spec, (
        (renders[r["id"]], r["materials"], r.get("cast_shadows_mode") == 0)
        for node in spec["nodes"] for r in node["renderers"]
    ))
    verify_actions(spec["actions"], nodes, renders, skins, morph_meshes, spec["dependencies"],
                   appended=appended is not None, source_nodes=spec["nodes"])
    checks = ["asset_catalog", "preview", "preview_center", "source_graph", "geometry", "uv_layers",
              "material_mappings", "packed_images", "unity_transforms", "source_activation_state",
              "material_slot_order", "live_material_graph"]
    checks.extend(material_checks(spec["materials"]))
    if spec.get("static_preview"):
        checks.append("static_preview_omissions")
    if extended_uvs:
        checks.append("source_uv_extra_components")
    if any(r.get("source_vertices") for r in spec["meshes"].values()):
        checks.append("repeated_triangle_indices")
    if any(obj.data.attributes.get("UnityNormalW") for obj in renders.values()):
        checks.append("source_normal_w")
    if any(obj.get("unity_cast_shadows_mode") == 0 for obj in renders.values()):
        checks.append("source_shadow_cast_off")
    if any(obj.get("unity_static_viewport_visibility") for obj in renders.values()):
        checks.append("static_viewport_visibility")
    if spec.get("lod_groups"):
        checks.extend(("lod_source_metadata", "lod_static_visibility"))
    if any(renderer.get("line") for node in spec["nodes"] for renderer in node["renderers"]):
        checks.extend(("line_width", "line_centerline", "line_color", "line_initial_visibility", "source_effect_properties"))
    if any(r.get("morph_only") for node in spec["nodes"] for r in node["renderers"]):
        checks.append("morph_only_renderer")
    if spec["features"]["skin"]:
        checks.extend(("bind_pose", "skin_weights", "source_skin_deformation"))
    if spec["actions"]:
        checks.extend(("action_binding", "action_keyframes", "curve_interpolation", "action_playback"))
    if any(b["path"] == "activation" for clip in spec["actions"] for b in clip["curves"]):
        checks.extend(("activation_playback", "activation_viewport_geometry"))
    if spec["features"].get("packed_animation"):
        checks.append("packed_clip_binding")
    if any(c.get("encoding") != "packed" and any(b["path"] == "rotation_quaternion" for b in c["curves"])
           for c in spec["actions"]):
        checks.append("legacy_quaternion_playback")
    if any(key[5] for clip in spec["actions"] for binding in clip["curves"]
           for channel in binding.get("channels", []) for key in channel):
        checks.append("streamed_polynomial_endpoints")
    if any(clip["wrap"] == 2 and action_duration(clip) > 0 for clip in spec["actions"]):
        checks.append("action_loop")
    if any(clip["wrap"] == 8 for clip in spec["actions"]):
        checks.append("action_clamp_forever")
    if morph_meshes:
        checks.append("blend_shape_deltas")
    if any("renderer" in binding for clip in spec["actions"] for binding in clip["curves"]):
        checks.append("blend_shape_playback")
    for obj in static_hidden:
        obj.hide_viewport = True
    bpy.context.view_layer.update()
    return checks


def validate_append(spec, destination, catalog):
    # Use the source frame rate for playback comparisons in an otherwise empty scene.
    scene = bpy.context.scene
    fps, fps_base = scene.render.fps, scene.render.fps_base
    first, last = scene.frame_start, scene.frame_end
    uid = spec["asset"]["id"]
    name, = (col.name for col in bpy.data.collections if col.get("unity_id") == uid)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.preferences.filepaths.use_scripts_auto_execute = False
    with bpy.data.libraries.load(str(destination), link=False, assets_only=True) as (source, target):
        check(name in source.collections, "Saved Collection is absent from the Asset Browser")
        target.collections = [name]
    lib, = target.collections
    check(lib is not None, "Could not append the saved Collection")
    scene = bpy.context.scene
    scene.collection.children.link(lib)
    scene.render.fps = fps
    scene.render.fps_base = fps_base
    scene.frame_start, scene.frame_end = first, last
    scene.frame_set(1)
    return validate(spec, destination, catalog, appended=lib)


def main(argv):
    stage = Path(argv[0])
    jobs = read(stage / argv[1])
    outcome = stage / argv[2]
    checkpoint = outcome.with_suffix(".active")
    partial = outcome.with_suffix(".pending")
    results = []
    for job in jobs:
        uid = job["id"]
        dump(partial, uid)
        partial.replace(checkpoint)
        try:
            spec = read(artifact(stage, job["spec"]))
            path = stage / "candidates" / (uid + ".blend")
            check(spec["asset"]["id"] == uid, "Build request source identity differs from spec")
            timings = {}
            preview = build(spec, stage, path, job["catalog"], job["recipe"], timings=timings)
            start = perf_counter()
            checks = validate(spec, path, job["catalog"])
            timings["reopen"] = perf_counter() - start
            start = perf_counter()
            appended = validate_append(spec, path, job["catalog"])
            check(set(checks) == set(appended), "Collection checks changed after Append")
            timings["append"] = perf_counter() - start
            result = {"id": uid, "catalog": job["catalog"], "timings": timings,
                      "checks": [*checks, "collection_append"],
                      "file": path.relative_to(stage).as_posix(), "preview": preview.relative_to(stage).as_posix(),
                      "hashes": {"blend": file_hash(path), "preview": file_hash(preview)}}
            if spec.get("fbx"):
                result["provenance"] = {
                    "material_approximations": material_approximations(spec["materials"]),
                    "material_bindings": spec["material_bindings"], "fbx_import": spec["fbx_import"],
                    "fbx_timing": spec["fbx_timing"], "fbx_action_bindings": spec["fbx_action_bindings"],
                    "dependencies": spec["dependencies"], "edges": spec["edges"],
                }
            results.append(result)
        except Exception as exc:
            print(f"Asset {uid}: {error_text(exc)}", flush=True)
            results.append({"id": uid, "error": error_text(exc)})
        dump(partial, results)
        partial.replace(outcome)


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:])
