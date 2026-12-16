"""Run an offline Asset Browser metadata pass, or independently audit relocated copies."""

import json
import math
import os
import sys
import tempfile
from array import array
from hashlib import sha256
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from preview_static import digest, verify_views


def check(value, label):
    if not value:
        raise ValueError(label)


def fingerprint(mesh):
    """Stable binary datablock witness; triangle topology and corner UV/normals matter."""
    source = sha256()
    for seq, attr, size, kind in (
        (mesh.vertices, "co", 3, "f"),
        (mesh.loops, "vertex_index", 1, "i"),
        (mesh.polygons, "material_index", 1, "i"),
        (mesh.polygons, "loop_start", 1, "i"),
        (mesh.uv_layers["UV0"].data, "uv", 2, "f"),
        (mesh.corner_normals, "vector", 3, "f"),
    ):
        values = array(kind, [0]) * (len(seq) * size)
        seq.foreach_get(attr, values)
        if kind == "f":
            check(all(map(math.isfinite, values)), "nonfinite geometry")
        source.update(len(values).to_bytes(8, "little"))
        source.update(values)
    if "UV1" in mesh.uv_layers:
        layer = mesh.uv_layers["UV1"].data
        values = array("f", [0]) * (2 * len(layer))
        layer.foreach_get("uv", values)
        check(all(map(math.isfinite, values)), "nonfinite UV1")
        source.update(b"UV1")
        source.update(values)
    return source.hexdigest()


def origin(socket, node_type, label):
    check(
        len(socket.links) == 1 and socket.links[0].is_valid and not socket.links[0].is_muted,
        "disconnected shader",
    )
    node = socket.links[0].from_node
    check(node.type == node_type and socket.links[0].from_socket.name == label, "wrong shader socket")
    return node


def packed_path(image, key, append_source):
    # Blender expands //ID.png into <new library parent>/ID.png in memory
    # after wm.append. The packed filename must not change in either case.
    expected = "//" + key + ".png"
    allowed = {expected}
    if append_source:
        allowed.add(str(append_source.parent / expected[2:]))
    return (
        len(image.packed_files) == 1
        and image.packed_files[0].filepath == expected
        and image.filepath in allowed
    )


def image_proof(node, proof, append_source):
    image = node.image
    expected = proof["texture_id"]
    check(
        node.extension == "REPEAT"
        and node.interpolation == "Linear"
        and node.projection == "FLAT"
        and node.image
        and image.source == "FILE"
        and not image.is_dirty
        and image.get("gdatb_texture_id") == expected
        and packed_path(image, expected, append_source)
        and image.alpha_mode == "NONE"
        and image.colorspace_settings.name == proof["color_space"]
        and len(image.packed_files) == 1
        and sha256(image.packed_file.data).hexdigest() == proof["packed_sha256"],
        "packed texture mismatch",
    )
    check(
        image.size[0] > 0 and image.size[1] > 0 and image.has_data and image.channels == 4,
        "image is not decodable",
    )
    uv = origin(node.inputs["Vector"], "UVMAP", "UV")
    check(uv.uv_map == "UV0" and not uv.from_instancer, "UV binding")
    return image


def inspect_material(obj, proof, append_source):
    mesh, evidence = obj.data, proof["material"]
    attr = mesh.attributes.get("unity_submesh")
    check(
        len(obj.material_slots) == 1
        and obj.material_slots[0].link == "DATA"
        and attr
        and attr.domain == "FACE"
        and attr.data_type == "INT"
        and all(
            p.material_index == attr.data[p.index].value == 0 and p.loop_total == 3 for p in mesh.polygons
        ),
        "wrong material slot",
    )
    mat = obj.active_material
    check(
        mat
        and mat.node_tree
        and mat == mesh.materials[0]
        and not mat.animation_data
        and not mat.node_tree.animation_data,
        "wrong material",
    )
    for key in ("material_id", "texture_id", "shader_sha256", "mapping", "property"):
        check(mat.get("gdatb_" + key) == evidence[key], "material identity: " + key)
    tree = mat.node_tree
    emit = evidence.get("emission")
    check(
        len(tree.nodes) == (9 if emit else 8)
        and len(tree.links) == (9 if emit else 7)
        and all(not n.mute for n in tree.nodes),
        "unreviewed shader",
    )
    output = next(n for n in tree.nodes if n.type == "OUTPUT_MATERIAL" and n.is_active_output)
    check(output.target == "ALL", "material target")
    mix = origin(output.inputs["Surface"], "MIX_SHADER", "Shader")
    origin(mix.inputs[0], "NEW_GEOMETRY", "Backfacing")
    origin(mix.inputs[2], "BSDF_TRANSPARENT", "BSDF")
    shader = origin(mix.inputs[1], "BSDF_PRINCIPLED", "BSDF")
    mul = origin(shader.inputs["Base Color"], "MIX_RGB", "Color")
    base = origin(mul.inputs[1], "TEX_IMAGE", "Color")
    check(
        base == tree.nodes.active
        and mul.blend_type == "MULTIPLY"
        and mul.inputs[0].default_value == 1
        and not mul.use_alpha
        and not mul.use_clamp
        and shader.inputs["Alpha"].default_value == 1,
        "base color or opacity",
    )
    for tint in (
        mat.diffuse_color,
        mul.inputs[2].default_value,
        shader.inputs["Base Color"].default_value,
    ):
        check(all(abs(x - y) < 1e-6 for x, y in zip(tint, evidence["tint"], strict=True)), "shader tint")
    image = image_proof(base, evidence, append_source)
    check(tuple(image.size) == (evidence["width"], evidence["height"]), "wrong image size")
    check(
        shader.inputs["Emission Strength"].default_value == (emit["strength"] if emit else 0),
        "emission strength",
    )
    if emit:
        glow = origin(shader.inputs["Emission Color"], "TEX_IMAGE", "Color")
        check(
            glow != base and mat.get("gdatb_emission_texture_id") == emit["texture_id"],
            "wrong emission mapping",
        )
        image_proof(glow, emit, append_source)
    return image


def inspect(request, append_source=None):
    bpy.context.view_layer.update()
    proof = request["proof"]
    typed = proof["material"]["mapping"] == "gdatb.static.slots.v1"
    prefab = proof.get("source_scope") == "prefab"
    scene = bpy.context.scene
    check(
        len(bpy.data.scenes)
        == len(bpy.data.objects)
        == len(scene.objects)
        == len(bpy.data.meshes)
        == len(bpy.data.materials)
        == 1
        and len(bpy.data.images)
        == (len(proof["texture_ids"]) if typed else 2 if "emission" in proof["material"] else 1),
        "unexpected datablocks",
    )
    obj = scene.objects[0]
    check(
        obj.type == "MESH"
        and (prefab or obj.matrix_world == Matrix.Identity(4))
        and not obj.parent
        and not obj.modifiers
        and not obj.constraints
        and not obj.data.shape_keys
        and not obj.hide_render
        and not obj.hide_viewport
        and obj.display_type == "TEXTURED"
        and all(
            not layer.material_override and obj.visible_get(view_layer=layer)
            for layer in scene.view_layers
        ),
        "hidden, modified or overridden object",
    )
    check(
        not bpy.data.texts
        and not bpy.data.actions
        and not any(
            getattr(data, "animation_data", None) or data.library for data in bpy.data.user_map()
        ),
        "script, linked data or unverified animation",
    )
    allowed = {append_source.resolve()} if append_source else set()
    check(
        all(Path(x).resolve() in allowed for x in bpy.utils.blend_paths(absolute=True, packed=False))
        and all(Path(lib.filepath).resolve() in allowed for lib in bpy.data.libraries),
        "external dependency",
    )
    marked = "file" in request
    ready = marked and "READY" in request["tags"]
    scope = request.get("scope")
    check(obj.get("gda_state") == ("STATIC_READY" if ready else "STATIC_PREVIEW"), "unreviewed scope")
    if prefab:
        from prefab_root import verify as verify_root

        verify_root(obj, proof["prefab_root"]["source"])
    if typed:
        for field in ("material_ids", "texture_ids"):
            check(json.loads(obj["gdatb_" + field]) == proof[field], "wrong ordered " + field)
    if ready:
        check(
            scope and prefab and not scope["material"]["blockers"] and not scope["hierarchy"]["blockers"],
            "incomplete READY scope",
        )
    if scope and marked:
        check(
            obj.get("gdatb_scope_binding") == scope["binding"] == request["expected"]["scope_binding"]
            and request["expected"]["source_mesh_sha256"] == scope["packet_files"]["mesh.obj"],
            "copied source scope or mesh",
        )
    for key in (
        "game",
        "build",
        "owner_id",
        "renderer_id",
        "mesh_id",
        "texture_id",
        "manifest_sha256",
        "emission_texture_id",
    ):
        check(obj.get("gdatb_" + key) == proof.get(key), "object proof: " + key)
    mesh = obj.data
    check(
        len(mesh.vertices) == proof["vertices"]
        and len(mesh.polygons) == proof["triangles"]
        and mesh.uv_layers.active
        and mesh.uv_layers.active.name == "UV0"
        and mesh.uv_layers.active.active_render,
        "wrong topology or UV",
    )
    if typed:
        from material_ready import inspect_typed_object

        image = inspect_typed_object(obj, proof, append_source)
    else:
        image = inspect_material(obj, proof, append_source)
    if scope and not scope["material"]["blockers"]:
        from material_ready import verify_diffuse_object

        verify_diffuse_object(obj, scope["material"], append_source)
    return obj, image, fingerprint(mesh)


def thumbnail(obj, image, tint):
    """Small orthographic index icon, *not* shader proof or an external render.

    Rasterize the actual mesh. Flat sample per source UV centroid (nearest
    texel); no guessed materials, invented details or Blender GUI needed.
    """
    side = 128
    mesh = obj.data
    view = Vector((0.72, -1, 0.54)).normalized()
    if not any(p.normal.dot(view) > 1e-5 for p in mesh.polygons):
        view = max(mesh.polygons, key=lambda p: p.area).normal.copy()
    up = Vector((0, 0, 1)) if abs(view.z) < 0.99 else Vector((0, 1, 0))
    right = up.cross(view).normalized()
    up = view.cross(right).normalized()
    coords = [(right.dot(v.co), up.dot(v.co), view.dot(v.co)) for v in mesh.vertices]
    xs, ys, _ = zip(*coords)
    span = max(max(xs) - min(xs), max(ys) - min(ys))
    check(span > 0, "invalid thumbnail extent")
    scale = (side - 10) / span
    dx = (side - scale * (max(xs) + min(xs))) / 2
    dy = (side - scale * (max(ys) + min(ys))) / 2
    coords = [(x * scale + dx, y * scale + dy, z) for x, y, z in coords]
    zbuffer = [-math.inf] * (side * side)
    pixels = [0] * len(zbuffer)
    uv = mesh.uv_layers["UV0"].data
    w, h = image.size
    check(w * h <= 16_777_216, "oversized thumbnail input")
    texture = array("f", [0.0]) * (4 * w * h)
    image.pixels.foreach_get(texture)
    is_srgb = image.colorspace_settings.name == "sRGB"

    def linear(c):
        if not is_srgb:
            return c
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    def srgb(x):
        x = max(0.0, min(1.0, x))
        return round((12.92 * x if x <= 0.0031308 else 1.055 * x ** (1 / 2.4) - 0.055) * 255)

    for face in mesh.polygons:
        indices = face.vertices
        (x0, y0, z0), (x1, y1, z1), (x2, y2, z2) = (coords[i] for i in indices)
        area = (x1 - x0) * (y2 - y0) - (y1 - y0) * (x2 - x0)
        if area <= 1e-8:
            continue
        a, b, c = (uv[i].uv for i in face.loop_indices)
        u, v = (a + b + c) / 3
        offset = 4 * ((int((v % 1.0) * h) % h) * w + int((u % 1.0) * w) % w)
        rgb = [srgb(linear(x) * t) for x, t in zip(texture[offset : offset + 3], tint)]
        color = int.from_bytes(bytes([*rgb, 255]), sys.byteorder, signed=True)
        for y in range(int(min(y0, y1, y2)), math.ceil(max(y0, y1, y2))):
            for x in range(int(min(x0, x1, x2)), math.ceil(max(x0, x1, x2))):
                b1 = ((x + 0.5 - x0) * (y2 - y0) - (y + 0.5 - y0) * (x2 - x0)) / area
                b2 = ((x1 - x0) * (y + 0.5 - y0) - (y1 - y0) * (x + 0.5 - x0)) / area
                if b1 < 0 or b2 < 0 or b1 + b2 > 1:
                    continue
                i = x + y * side
                z = z0 + b1 * (z1 - z0) + b2 * (z2 - z0)
                if z > zbuffer[i]:
                    pixels[i], zbuffer[i] = color, z
    check(any(pixels), "empty asset thumbnail")
    preview = obj.preview_ensure()
    preview.image_size = (side, side)
    preview.image_pixels = pixels


def metadata(obj, request):
    asset = obj.asset_data
    check(
        asset
        and obj.name == request["name"]
        and asset.catalog_id == request["catalog"]
        and sorted(t.name for t in asset.tags) == sorted(request["tags"])
        and obj.get("gdatb_variant_id") == request["variant_id"]
        and asset.description == request["description"],
        "asset browser metadata",
    )
    icon = obj.preview_ensure()
    data = array("i", icon.image_pixels)
    check(tuple(icon.image_size) == (128, 128) and any(data), "blank or missing preview")
    return sha256(data).hexdigest(), sum(1 for p in data if p)


def mark(request):
    source, target = Path(request["source"]), Path(request["target"])
    proof = request["proof"]
    check(
        not target.exists() and not target.is_symlink() and digest(source) == proof["sha256"],
        "unexpected source or existing destination",
    )
    check(
        "FINISHED" in bpy.ops.wm.open_mainfile(filepath=str(source), load_ui=True, use_scripts=False),
        "source reopen",
    )
    obj, image, geo = inspect(request)
    verify_views()
    binding = {}
    if request.get("scope"):
        from preview_static import check_packet, parse_obj, validate

        root = Path(request["packet"])
        packet = check_packet(root)
        scope = request["scope"]
        check(
            digest(root / "manifest.json") == proof["manifest_sha256"]
            and packet["manifest"]["files"] == scope["packet_files"],
            "wrong original packet",
        )
        mesh_sha = scope["packet_files"]["mesh.obj"]
        geometry = parse_obj(root / "mesh.obj", mesh_sha)
        validate(packet, root, proof["manifest_sha256"], geometry)
        obj["gdatb_scope_binding"] = scope["binding"]
        binding = dict(scope_binding=scope["binding"], source_mesh_sha256=mesh_sha)
        if "READY" in request["tags"]:
            check(
                proof.get("source_scope") == "prefab"
                and not scope["material"]["blockers"]
                and not scope["hierarchy"]["blockers"],
                "unverified root",
            )
            obj["gda_state"] = "STATIC_READY"
    else:
        check("READY" not in request["tags"], "unexpected READY")
    obj.name = request["name"]
    obj["gdatb_variant_id"] = request["variant_id"]
    obj.asset_mark()
    obj.asset_data.catalog_id = request["catalog"]
    obj.asset_data.description = request["description"]
    for entry in request["tags"]:
        obj.asset_data.tags.new(entry)
    mat = proof["material"]
    thumbnail(obj, image, (mat["slots"][0] if "slots" in mat else mat)["tint"])
    icon_hash, visible = metadata(obj, request)
    # As in the worm pilot, Blender also persists inactive UI preferences.
    # Replace the old path bytes before assigning the short portable path.
    bpy.context.scene.render.filepath = "x" * 1023
    bpy.context.scene.render.filepath = "//"
    for screen in bpy.data.screens:
        for area in screen.areas:
            for space in area.spaces:
                if space.type == "FILE_BROWSER" and space.params:
                    space.params.directory = b"x" * 2048
                    space.params.directory = b"//"
    check(
        "FINISHED"
        in bpy.ops.wm.save_as_mainfile(filepath=str(target), compress=True, relative_remap=False),
        "save asset",
    )
    check(digest(source) == proof["sha256"], "source changed")
    return dict(
        sha256=digest(target),
        geometry_sha256=geo,
        icon_sha256=icon_hash,
        visible_preview_pixels=visible,
        **binding,
    )


def verify(request):
    path, expected = Path(request["file"]), request["expected"]
    check(digest(path) == expected["sha256"], "relocated file hash")
    with bpy.data.libraries.load(str(path), link=False, assets_only=True) as (assets, _):
        check(assets.objects == [request["name"]], "expected one discoverable Asset Browser object")
    check(
        "FINISHED" in bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=True, use_scripts=False),
        "scripts-off reopen",
    )
    obj, _, geo = inspect(request)
    verify_views()
    icon_hash, visible = metadata(obj, request)
    check(
        geo == expected["geometry_sha256"]
        and icon_hash == expected["icon_sha256"]
        and visible == expected["visible_preview_pixels"],
        "changed geometry or thumbnail",
    )
    bpy.ops.wm.read_factory_settings(use_empty=True)
    check(not bpy.data.objects and not bpy.data.materials and not bpy.data.images, "not fresh")
    check(
        "FINISHED"
        in bpy.ops.wm.append(
            directory=str(path / "Object") + os.sep,
            link=False,
            filename=request["name"],
            do_reuse_local_id=False,
            use_recursive=True,
            clear_asset_data=False,
        ),
        "object append",
    )
    obj, _, appended = inspect(request, path)
    check(
        geo == appended and obj.get("gdatb_variant_id") == request["variant_id"],
        "appended identity or geometry mismatch",
    )
    check(obj.is_editable and obj.data.is_editable and obj.active_material.is_editable, "linked asset")
    vertex = obj.data.vertices[0]
    saved = vertex.co.x
    vertex.co.x = 1.0 if saved != 1.0 else 0.0
    check(vertex.co.x != saved, "vertex locked")
    vertex.co.x = saved
    tint = obj.active_material.diffuse_color
    saved = tint[0]
    tint[0] = 1.0 if saved != 1.0 else 0.0
    check(tint[0] != saved, "material locked")
    tint[0] = saved
    check(fingerprint(obj.data) == geo and digest(path) == expected["sha256"], "edit not reversible")
    return dict(
        **expected,
        appended_geometry_sha256=appended,
        blender=bpy.app.version_string,
        blender_build=bpy.app.build_hash.decode("ascii"),
        name=request["name"],
        runtime_verified=False,
        checks={
            name: True
            for name in (
                "geometry",
                "normals",
                "uv",
                "material",
                "alpha",
                "packed",
                "scripts_off_reopen",
                "fresh_append",
                "editable",
                "asset_metadata",
                "no_external_links",
                "no_scripts",
            )
        },
    )


def _packed_pixels(image):
    """Read packed bytes without OCIO or alpha conversion. Never reload from source."""
    import numpy as np

    width, height = image.size
    check(0 < width * height <= 4194304, "unsupported rig texture dimensions")
    with tempfile.TemporaryDirectory() as temporary:
        probe = Path(temporary, "packed.png")
        probe.write_bytes(image.packed_file.data)
        raw = bpy.data.images.load(str(probe), check_existing=False)
        try:
            raw.alpha_mode = "CHANNEL_PACKED"
            raw.colorspace_settings.name = "Non-Color"
            check(tuple(raw.size) == (width, height) and not raw.is_float, "decoded rig dimensions")
            pixels = np.empty(width * height * 4, dtype=np.float32)
            raw.pixels.foreach_get(pixels)
            check(
                np.isfinite(pixels).all() and pixels.min() >= 0 and pixels.max() <= 1,
                "invalid rig pixels",
            )
            return sha256(np.rint(255 * pixels).astype(np.uint8)).hexdigest()
        finally:
            bpy.data.images.remove(raw)


def rig_materials(meshes, graphs):
    """Independent readback: compare every renderer to the new tint/cull evidence."""
    readback = {}
    by_id = {obj["source_renderer"]: obj for obj in meshes}
    check(
        len(by_id) == len(meshes) == len(graphs) and set(by_id) == {r["renderer_id"] for r in graphs},
        "wrong rig renderer set",
    )
    for row in graphs:
        obj = by_id[row["renderer_id"]]
        material = obj.active_material
        check(
            len(obj.material_slots) == 1
            and material["source_id"] == row["material_id"]
            and obj["source_mesh"] == row["mesh_id"]
            and len(obj.data.polygons) == row["triangles"]
            and all(len(poly.vertices) == 3 and poly.material_index == 0 for poly in obj.data.polygons),
            "rig face or slot mismatch",
        )
        nodes = material.node_tree.nodes

        def edge(dest, src):
            check(
                not dest.node.mute
                and not src.node.mute
                and len(dest.links) == 1
                and dest.links[0].is_valid
                and not dest.links[0].is_muted
                and dest.links[0].from_socket == src,
                "missing rig shader link",
            )

        out = nodes["Material"]
        mix = nodes["Face culling"]
        front = nodes["Prepared inputs"]
        back = nodes["Back faces"]
        tex = nodes["Tint"]
        check(
            material.use_backface_culling
            and out.type == "OUTPUT_MATERIAL"
            and out.is_active_output
            and nodes["Geometry"].type == "NEW_GEOMETRY"
            and mix.type == "MIX_SHADER"
            and front.type == "BSDF_PRINCIPLED"
            and back.type == "BSDF_TRANSPARENT"
            and not back.inputs["Color"].is_linked
            and all(v == 1 for v in back.inputs["Color"].default_value)
            and tex.type == "VECT_MATH"
            and tex.operation == "MULTIPLY"
            and not tex.mute
            and not tex.inputs[1].is_linked
            and tuple(tex.inputs[1].default_value) == tuple(array("f", row["tint_rgb"])),
            "rig tint or cull configuration",
        )
        edge(out.inputs["Surface"], mix.outputs[0])
        edge(mix.inputs[0], nodes["Geometry"].outputs["Backfacing"])
        edge(mix.inputs[1], front.outputs[0])
        edge(mix.inputs[2], back.outputs[0])
        base = nodes["_MainTex"]
        image = base.image
        check(
            base.type == "TEX_IMAGE"
            and image
            and base == nodes.active
            and base.projection == "FLAT"
            and base.interpolation == "Linear"
            and base.extension == "REPEAT"
            and image["source_id"] == row["main_texture_id"]
            and image.alpha_mode == "CHANNEL_PACKED"
            and image.colorspace_settings.name == "sRGB"
            and sha256(image.packed_file.data).hexdigest() == row["main_png_sha256"],
            "rig base texture, sampler or packing",
        )
        if image not in readback:
            readback[image] = _packed_pixels(image)
        check(readback[image] == row["main_pixel_sha256"], "rig base texels")
        uv = origin(base.inputs["Vector"], "UVMAP", "UV")
        check(uv.uv_map == "UV0" and not uv.from_instancer and not uv.mute, "wrong rig base UV")
        edge(tex.inputs[0], base.outputs[0])
        color = front.inputs["Base Color"]
        if row["kind"] != "core":
            for label, op in (
                ("Maximum", "MINIMUM"),
                ("Minimum", "MAXIMUM"),
                ("Offset", "ADD"),
                ("Wrap", "MULTIPLY"),
            ):
                node = nodes[label]
                check(node.type == "VECT_MATH" and node.operation == op, "wrong rig wrap")
                edge(color, node.outputs[0])
                color = node.inputs[0]
            if row["kind"] == "awake":
                edge(color, nodes["Local palette"].outputs[0])
                color = nodes["Local palette"].inputs[0]
            elif row["kind"] == "worm":
                edge(color, nodes["Deferred source term"].outputs[0])
                edge(nodes["Deferred source term"].inputs[0], nodes["RGB coverage only"].outputs[0])
                color = nodes["RGB coverage only"].inputs[1]
        edge(color, tex.outputs[0])


def collection_data(request, appended):
    """Independently check every local ID, packed image and source association."""
    proof = request["proof"]
    name = request["name"]
    col = bpy.data.collections[name]
    scene = bpy.context.scene
    bpy.context.view_layer.update()
    allowed = {Path(request["file"]).resolve()} if appended else set()
    check(
        not bpy.data.texts
        and not any(
            data.library or getattr(getattr(data, "animation_data", None), "drivers", ())
            for data in bpy.data.user_map()
        )
        and all(Path(x).resolve() in allowed for x in bpy.utils.blend_paths(absolute=True, packed=False))
        and all(Path(lib.filepath).resolve() in allowed for lib in bpy.data.libraries),
        "scripts, drivers, linked object or external dependency",
    )
    check(
        col.is_editable
        and col.asset_data
        and col.asset_data.catalog_id == proof["catalog_id"]
        and sorted(t.name for t in col.asset_data.tags) == sorted(request["tags"])
        and len(bpy.data.scenes) == 1
        and set(col.all_objects) == set(scene.objects) == set(bpy.data.objects)
        and all(not layer.material_override for layer in scene.view_layers),
        "wrong collection, missing objects or override",
    )
    meshes = [o for o in col.all_objects if o.type == "MESH"]
    check(
        meshes
        and all(
            o.is_editable
            and o.data.is_editable
            and o.data.vertices
            and o.active_material
            and o.active_material.is_editable
            and o.active_material.node_tree
            and not o.hide_render
            and not o.hide_viewport
            and o.data.uv_layers.active
            and o.data.uv_layers.active.active_render
            for o in meshes
        ),
        "incomplete mesh, read-only materials or no UV",
    )
    id_key = "gdatb_texture_id" if request["category"] == "Maps" else "source_id"
    source = Path(request["file"]) if appended else None
    check(
        bpy.data.images
        and all(
            packed_path(i, i[id_key], source)
            and not i.is_dirty
            and i.source == "FILE"
            and i.size[0] > 0
            and i.size[1] > 0
            for i in bpy.data.images
        ),
        "missing or external image",
    )
    if request["category"] == "Maps":
        no_unbound_actions = not bpy.data.actions and not bpy.data.armatures
        if "exchange" in proof:
            from scene_rig import verify_map_actions

            no_unbound_actions = verify_map_actions(proof, col)
        check(
            no_unbound_actions
            and len(meshes) == proof["placed"]
            and all(
                col.get("gdatb_" + key) == proof[key]
                for key in ("scene_id", "source_sha256", "build_id", "member", "status", "plan_sha256")
            ),
            "wrong static scene or coverage",
        )
        objects = {o["gdatb_renderer_id"]: o for o in meshes}
        check(
            len(objects) == len(meshes) == len(proof["placements"])
            and set(objects) == {r["renderer_id"] for r in proof["placements"]},
            "duplicate or missing scene renderer",
        )
        for row in proof["placements"]:
            obj = objects[row["renderer_id"]]
            check(
                all(
                    obj["gdatb_" + k] == row[k]
                    for k in ("instance_id", "owner_id", "mesh_id", "variant_id")
                )
                and obj.parent
                and obj.parent["gdatb_instance_id"] == row["instance_id"]
                and (obj.parent.parent["gdatb_instance_id"] if obj.parent.parent else None)
                == row["parent_id"]
                and [s.material["gdatb_material_id"] for s in obj.material_slots] == row["material_ids"],
                "wrong scene dependency or parent",
            )
        packed = {i["gdatb_texture_id"]: sha256(i.packed_file.data).hexdigest() for i in bpy.data.images}
        check(packed == proof["checks"]["reopen"]["packed_sha256"], "scene texture bytes")
    else:
        check(
            col["source_renderer"] == proof["renderer_id"]
            and col["build_id"] == proof["build_id"]
            and not col["runtime_verified"]
            and col["status"] == "PREVIEW"
            and len(bpy.data.armatures) == 1
            and len(bpy.data.actions) == len(proof.get("action_assets", [None]))
            and all(a.is_editable for a in bpy.data.actions)
            and proof["source_take"] in {a["source_clip"] for a in bpy.data.actions},
            "wrong rig or clip",
        )
        if "exchange" in proof:
            from rig_portable import verify_actor

            check(verify_actor(col, proof, appended=appended), "invalid local Action, channel or rig")
            actions = {a["source_clip"]: a for a in bpy.data.actions}
            check(
                set(actions) == set(proof["direct_ids"]["clip"])
                and len(actions) == len(bpy.data.actions),
                "changed Action set",
            )
            for doc in proof["action_assets"]:
                a = actions[doc["source_clip"]]
                check(
                    a.name == doc["name"]
                    and a.asset_data
                    and a["stop_seconds"] == doc["stop"]
                    and a["source_fps"] == doc["fps"]
                    and a.asset_data.catalog_id == doc["catalog_id"]
                    and sorted(t.name for t in a.asset_data.tags)
                    == doc["tags"]
                    == ["Animations", "PREVIEW"]
                    and len(a.layers) == 1
                    and len(a.layers[0].strips) == 1
                    and len(a.slots) > 0,
                    "wrong editable Action identity or asset metadata",
                )
        rig_materials(meshes, proof["checks"]["reopen"]["material_proof"])
        dependencies = proof["dependencies"]
        packed = {i["source_id"]: sha256(i.packed_file.data).hexdigest() for i in bpy.data.images}
        check(
            set(packed) == set(dependencies["texture"])
            and {o["source_mesh"] for o in meshes} == set(dependencies["mesh"])
            and {m["source_id"] for m in bpy.data.materials} == set(dependencies["material"]),
            "rig dependency mismatch",
        )
    return dict(
        meshes=len(meshes),
        fingerprints=sorted(fingerprint(o.data) for o in meshes),
        packed=packed,
        actions=len(bpy.data.actions),
    )


def verify_collection(request):
    """No package, game folder or private input location is passed to this process."""
    path, name = Path(request["file"]), request["name"]
    check(digest(path) == request["sha256"], "relocated collection hash")
    with bpy.data.libraries.load(str(path), link=False, assets_only=True) as (assets, _):
        check(assets.collections == [name], "expected one discoverable Asset Browser collection")
        if request["category"] == "Characters" and "exchange" in request["proof"]:
            check(
                sorted(assets.actions) == sorted(t["name"] for t in request["proof"]["action_assets"]),
                "missing or extra Action assets",
            )
    check(
        "FINISHED" in bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=True, use_scripts=False),
        "collection scripts-off reopen",
    )
    data = collection_data(request, False)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    check(not bpy.data.objects and not bpy.data.materials and not bpy.data.images, "not fresh")
    check(
        "FINISHED"
        in bpy.ops.wm.append(
            directory=str(path / "Collection") + os.sep,
            link=False,
            filename=name,
            do_reuse_local_id=False,
            use_recursive=True,
            clear_asset_data=False,
        ),
        "collection append",
    )
    check(collection_data(request, True) == data, "collection readback changed")
    mesh = bpy.data.meshes[0]
    vertex = mesh.vertices[0]
    saved = vertex.co.x
    vertex.co.x = 1.0 if saved != 1.0 else 0.0
    check(vertex.co.x != saved, "vertex locked")
    vertex.co.x = saved
    check(
        digest(path) == request["sha256"] and fingerprint(mesh) in data["fingerprints"],
        "cannot restore edited vertex",
    )
    return dict(
        sha256=digest(path),
        editable=True,
        runtime_verified=False,
        blender=bpy.app.version_string,
        blender_build=bpy.app.build_hash.decode("ascii"),
        relocated=True,
        source_and_staging_hidden=False,
        fresh_append=True,
        scripts_off_reopen=True,
        **data,
    )


def challenge(jobs):
    path = Path(jobs).parent / "isolation.json"
    if not path.exists():
        return None
    payload = json.loads(path.read_bytes())
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from game_direct_api import dots_v2

    check(
        Path(dots_v2.__file__) == Path("/trusted/game_direct_api/dots_v2.py"),
        "unexpected contract origin",
    )
    root = Path("/trusted")
    mounted = {str(f.relative_to(root)): digest(f) for f in root.rglob("*.py")}
    check(
        payload["trusted_sha256"] == dots_v2.digest(mounted)
        and payload["driver_sha256"] == digest(Path(__file__))
        and os.readlink("/proc/self/ns/mnt") != payload["namespace"],
        "mount isolation missing",
    )
    targets = payload["targets"]
    check(sorted(targets) == ["cache", "review", "source", "stage"], "missing isolation probes")
    for forbidden in targets.values():
        try:
            with open(forbidden, "rb") as f:
                f.read(1)
        except (FileNotFoundError, PermissionError):
            continue
        raise ValueError("unexpected access to private input")
    return dict(
        driver_sha256=payload["driver_sha256"],
        trusted_sha256=payload["trusted_sha256"],
        mount_namespace_changed=True,
        denied=sorted(targets),
    )


def saved_edit(job):
    """Persist a change to the appended copy only, reopen and read it back."""
    original = Path(job["file"])
    original_sha = digest(original)
    mesh = bpy.data.meshes[0]
    check(mesh.is_editable and not mesh.library and len(mesh.vertices), "cannot edit geometry")
    name = mesh.name
    vertex = mesh.vertices[0]
    changed = 1.0 if vertex.co.x != 1.0 else 0.0
    vertex.co.x = changed
    mesh.update()

    def packed():
        return sorted(
            sha256(i.packed_file.data).hexdigest()
            for i in bpy.data.images
            if i.source == "FILE" and i.packed_file
        )

    before = packed()
    check(before, "no packed inputs in appended copy")
    with tempfile.TemporaryDirectory() as tmp:
        local = Path(tmp) / "edited.blend"
        check(
            "FINISHED"
            in bpy.ops.wm.save_as_mainfile(filepath=str(local), compress=False, relative_remap=False),
            "failed to save edited copy",
        )
        check(
            "FINISHED" in bpy.ops.wm.open_mainfile(filepath=str(local), load_ui=True, use_scripts=False),
            "failed to reopen edited copy",
        )
        check(
            bpy.data.meshes[name].vertices[0].co.x == changed
            and not bpy.data.libraries
            and not bpy.data.texts
            and packed() == before
            and digest(original) == original_sha,
            "edit persistence or link check failed",
        )
        if job.get("category") == "Characters" and "exchange" in job["proof"]:
            from rig_portable import verify_actor

            check(
                verify_actor(bpy.data.collections[job["name"]], job["proof"], appended=True),
                "Action or rig changed after local edit",
            )
    return True


def main():
    pos = sys.argv.index("--")
    args = sys.argv[:pos]
    check(
        bpy.app.background
        and "--factory-startup" in args
        and "--disable-autoexec" in args
        and not ({"-y", "--enable-autoexec"} & set(args))
        and not bpy.context.preferences.filepaths.use_scripts_auto_execute,
        "scripts must be off",
    )
    mode, jobs, output = sys.argv[pos + 1 :]
    mount = challenge(jobs)
    fn = {"mark": mark, "verify": verify, "collection": verify_collection}[mode]
    with Path(output).open("x") as reports:
        for job in json.loads(Path(jobs).read_bytes()):
            try:
                result = fn(job)
                if mount is not None:
                    check(mode in ("verify", "collection"), "unexpected isolated pass")
                    result["isolation"] = dict(mount, edit_saved_reopened=saved_edit(job))
                    if mode == "collection":
                        result["source_and_staging_hidden"] = True
            except (
                OSError,
                RuntimeError,
                ValueError,
                TypeError,
                KeyError,
                StopIteration,
                IndexError,
                AttributeError,
                ArithmeticError,
                ReferenceError,
            ) as e:
                # Do not persist filesystem paths or raw Blender logs in released metadata.
                import traceback

                traceback.print_exc()
                result = {"error": f"{mode}: {type(e).__name__}"}
            result["variant_id"] = job["variant_id"]
            reports.write(json.dumps(result, allow_nan=False) + "\n")
            reports.flush()


if __name__ == "__main__":
    main()
