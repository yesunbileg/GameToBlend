"""Fresh Blender open + actual collection Append, in separate factory scenes."""

import json
import math
import os
import shutil
import sys
import tempfile
import uuid
from pathlib import Path

import bpy
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
from rig_contract import (
    BUILD,
    check_delta,
    check_packed_path,
    digest,
    palette_bins,
    read_packet,
    shader_edges,
)
from rig_oracle import (
    Vertices,
    error,
    verify_morph,
    verify_pose,
    verify_vertices,
    world_pose,
)

from examples.worm_pilot.qa_privacy import matches, plaintext
from game_direct_api.dots import loads, require, validate


def by_id(items, attr):
    rows = [v for v in items if v.get(attr)]
    result = {v[attr]: v for v in rows}
    require(len(result) == len(rows), "duplicate " + attr)
    return result


def check_maps(row, meshes, append_source):
    images = by_id(bpy.data.images, "source_id")
    require(set(images) == set(row["images"]), "wrong image set")
    for aid, native in row["images"].items():
        img = images[aid]
        require(
            img.source == "FILE"
            and len(img.packed_files) == 1
            and digest(img.packed_file.data) == native["output_sha256"]
            and img.colorspace_settings.name == native["color_space"]
            and list(img.size) == [native["width"], native["height"]]
            and img.alpha_mode == "CHANNEL_PACKED",
            "unpacked, changed or misread texture",
        )
        check_packed_path(aid, img.filepath, img.packed_files[0].filepath, append_source)
    proofs = []
    for part in row["surfaces"]:
        obj = meshes[part["renderer"]["id"]]
        (mat,) = obj.data.materials
        native = row["materials"][part["material_id"]]
        require(
            mat.get("source_id") == part["material_id"]
            and obj.material_slots[0].link == "DATA"
            and obj.active_material == mat
            and all(f.material_index == 0 for f in obj.data.polygons)
            and mat["shader_sha256"] == native["shader"]["sha256"]
            and mat.use_nodes
            and mat.use_backface_culling,
            "wrong material",
        )
        tree = mat.node_tree
        require(tree.nodes.active == tree.nodes["_MainTex"], "wrong active texture")
        seen = set()

        def visit(node, seen=seen):
            if node in seen:
                return
            seen.add(node)
            require(not node.mute, "muted shader")
            for port in node.inputs:
                for link in port.links:
                    require(not link.is_muted and link.is_valid, "disconnected node")
                    visit(link.from_node)

        (target,) = [n for n in tree.nodes if n.type == "OUTPUT_MATERIAL" and n.is_active_output]
        visit(target)
        require(
            target.name == "Material"
            and target.target == "ALL"
            and tree.nodes["Geometry"].type == "NEW_GEOMETRY"
            and tree.nodes["Face culling"].type == "MIX_SHADER"
            and tree.nodes["Back faces"].type == "BSDF_TRANSPARENT"
            and tuple(tree.nodes["Back faces"].inputs[0].default_value) == (1.0, 1.0, 1.0, 1.0)
            and tree.nodes["Prepared inputs"].type == "BSDF_PRINCIPLED",
            "unverified source culling path",
        )
        require(len(seen) == len(tree.nodes), "orphan shader")
        expected_edges = shader_edges(native["kind"])
        require(len(tree.links) == len(expected_edges), "unexpected surface links")
        for (dest, socket), (source, lane) in expected_edges.items():
            (link,) = tree.nodes[dest].inputs[socket].links
            require(link.from_socket == tree.nodes[source].outputs[lane], "wrong shader input: " + dest)
        for name in ("Tint", "Local palette", "Emission", "Mask tint", "Mask alpha"):
            if name in tree.nodes:
                require(tree.nodes[name].operation == "MULTIPLY", "wrong shader operation")
        if native["kind"] == "worm":
            require(
                tree.nodes["Deferred source term"].operation == "ADD"
                and tree.nodes["RGB coverage only"].blend_type == "MIX",
                "wrong mask operation",
            )
        if native["kind"] == "awake":
            require(
                tree.nodes["Palette (source UV2)"].layer_name == "UnityAwakePaletteRGB",
                "palette disconnected",
            )
        for prop, slot in native["bindings"].items():
            if not slot["active"]:
                require(prop not in tree.nodes, "dormant map in graph")
                continue
            tex = tree.nodes[prop]
            (uv,) = tex.inputs["Vector"].links
            require(
                tex in seen
                and tex.image == images[slot["texture_id"]]
                and uv.from_node.uv_map == "UV" + str(slot["uv"])
                and tex.interpolation == "Linear"
                and tex.extension == "REPEAT",
                "sampler",
            )
        if native["palette"]:
            cells = palette_bins(part["uv"][2], part["faces"])
            palette = native["palette"]["colors"]
            attr = obj.data.color_attributes["UnityAwakePaletteRGB"]
            error([list(v.color) for v in attr.data], [palette[i] for i in cells], "palette values")
        colors, scalars = native["colors"], native["floats"]
        tint = "_StandaloneColor" if native["kind"] == "core" else "_TintColorHack"
        require(
            tree.nodes["Tint"].type == "VECT_MATH" and not tree.nodes["Tint"].inputs[1].is_linked,
            "tint input",
        )
        error(tree.nodes["Tint"].inputs[1].default_value, colors[tint][:3], "tint")
        if native["kind"] != "core":
            w = scalars["_LambertWrapHack"]
            for name, op, value in (
                ("Wrap", "MULTIPLY", w),
                ("Offset", "ADD", 1 - w),
                ("Minimum", "MAXIMUM", 0.1),
                ("Maximum", "MINIMUM", 3.0),
            ):
                n = tree.nodes[name]
                require(n.operation == op and not n.inputs[1].is_linked, "wrapped RGB operation")
                error(n.inputs[1].default_value, [value] * 3, name)
        if "_EmissivieTexture" in native["bindings"]:
            expected = [x * scalars["_EmissiveIntensity"] for x in colors["_EmisColor"][:3]]
            error(tree.nodes["Emission"].inputs[1].default_value, expected, "emission")
            require(
                tree.nodes["Prepared inputs"].inputs["Emission Strength"].default_value == 1.0,
                "wrong emission gain",
            )
        if native["kind"] == "worm":
            error(tree.nodes["Mask tint"].inputs[1].default_value, colors["_BloodColor"][:3], "mask")
            error(
                tree.nodes["Mask alpha"].inputs[1].default_value,
                colors["_BloodColor"][3],
                "mask alpha",
            )
        bsdf = tree.nodes["Prepared inputs"]
        require(
            bsdf.inputs["Base Color"].is_linked
            and not bsdf.inputs["Alpha"].is_linked
            and bsdf.inputs["Alpha"].default_value == 1.0
            and bsdf.inputs["Emission Color"].is_linked == ("_EmissivieTexture" in native["bindings"]),
            "missing prepared input",
        )
        require(
            obj["source_mesh"] == part["mesh"]["id"]
            and len(obj.data.polygons) == len(part["faces"])
            and obj.data.uv_layers.active.name == "UV0"
            and obj.data.uv_layers[0].active_render,
            "shader geometry mismatch",
        )
        main_texture_id = native["bindings"]["_MainTex"]["texture_id"]
        main_texture = row["images"][main_texture_id]
        proofs.append(
            {
                "renderer_id": obj["source_renderer"],
                "main_texture_id": main_texture_id,
                "main_png_sha256": main_texture["output_sha256"],
                "main_pixel_sha256": main_texture["source_rgba_sha256"],
                "mesh_id": obj["source_mesh"],
                "material_id": mat["source_id"],
                "triangles": len(obj.data.polygons),
                "kind": native["kind"],
                "tint_property": tint,
                "tint_rgb": colors[tint][:3],
                "cull": "Back",
                "cycles_backface_linked": True,
            }
        )
    return proofs


def check_skin(row, body, rig):
    (modifier,) = body.modifiers
    require(
        modifier.type == "ARMATURE"
        and modifier.object == rig
        and modifier.show_viewport
        and modifier.show_render
        and modifier.use_vertex_groups
        and not modifier.use_bone_envelopes
        and not modifier.use_deform_preserve_volume,
        "skin modifier",
    )
    require(loads(rig["ordered_skin"]) == row["skin"], "original skin ledger changed")
    bones = by_id(rig.data.bones, "source_id")
    require(set(bones) == set(row["joint_ids"]), "joint ID set")
    source = {n["id"]: n for n in row["nodes"]}
    ordinal = {}
    swap = np.eye(4)[[0, 2, 1, 3]]
    max_error = 0.0
    for i, k in enumerate(row["joint_ids"]):
        bone = bones[k]
        require(bone["bind_index"] == i, "bone index")
        ordinal[body.vertex_groups[bone.name].index] = i
        parent = source[k]["parent_id"]
        while parent and parent not in bones:
            parent = source[parent]["parent_id"]
        require(bone.parent == bones.get(parent), "parent bone")
        expected = swap @ np.linalg.inv(np.asarray(row["skin"]["inverse_binds"][i])) @ swap
        expected[:3, :3] /= np.linalg.norm(expected[:3, :3], axis=0)
        max_error = max(max_error, error(bone.matrix_local, expected, "edit-bone basis", 1.5e-4))
    for v, (weights, joints) in zip(body.data.vertices, row["skin"]["vertex_records"], strict=True):
        expected = {j: w for j, w in zip(joints, weights) if w > 0}
        current = {ordinal[x.group]: x.weight for x in v.groups}
        require(current.keys() == expected.keys(), "wrong positive joint")
        error([current[k] for k in expected], list(expected.values()), "joint weight")
    return max_error


def check_action(row, objects):
    clip = row["clip"]
    (action,) = bpy.data.actions
    require(
        action["source_clip"] == clip["source"]["id"]
        and action["stop_seconds"] == clip["stop"]
        and len(action.layers) == 1,
        "wrong local take",
    )
    (strip,) = action.layers[0].strips
    bags = {bag.slot_handle: bag for bag in strip.channelbags}
    expect = {}
    for b in clip["bindings"]:
        name = {1: "location", 2: "rotation_quaternion", 3: "scale"}[b["attribute"]]
        expect.setdefault(b["node"], set()).update((name, i) for i in range(b["width"]))
    require(len(action.slots) == len(bags) == len(expect), "incorrect slot count")
    keys = 0
    for k, obj in objects.items():
        if k not in expect:
            require(obj.animation_data is None, "unexpected animated target")
            continue
        data = obj.animation_data
        (track,) = data.nla_tracks
        (nla,) = track.strips
        require(
            data.use_nla
            and data.action is None
            and not data.drivers
            and not track.mute
            and not nla.mute
            and nla.action == action
            and nla.scale == nla.repeat == 1.0
            and nla.extrapolation == "NOTHING"
            and not nla.use_animated_time
            and nla.frame_start == 1.0
            and abs(nla.frame_end - (1 + 30 * clip["stop"])) < 1e-5,
            "NLA mapping",
        )
        bag = bags.pop(nla.action_slot.handle)
        require(
            len(bag.fcurves) == len(expect[k])
            and {(c.data_path, c.array_index) for c in bag.fcurves} == expect[k],
            "channel mismatch",
        )
        for f in bag.fcurves:
            require(not f.mute and not f.modifiers and not f.sampled_points, "not editable")
            keys += len(f.keyframe_points)
    require(
        not bags
        and keys
        == sum(len(t["keys"]) for t in clip["streamed"]) + len(clip["constants"]) - clip["opaque_count"],
        "not source keys",
    )
    return keys


def check(row, library, append_source=None):
    # Blender keeps a weak provenance path even when all IDs are local.
    # The private copy is already gone before any playback is evaluated.
    allowed = set() if append_source is None else {append_source}
    external = bpy.utils.blend_paths(absolute=True, packed=False)
    require(
        library.asset_data
        and library.get("source_renderer") == row["renderer_id"]
        and all(Path(lib.filepath).resolve() in allowed for lib in bpy.data.libraries)
        and all(Path(p).resolve() in allowed for p in external)
        and all(data.library is None for data in bpy.data.user_map())
        and not bpy.data.texts
        and not bpy.data.sounds
        and not bpy.context.preferences.filepaths.use_scripts_auto_execute,
        "local asset scope",
    )
    require(
        library.asset_data.catalog_id
        == str(uuid.uuid5(uuid.NAMESPACE_URL, "urn:gdatb:preview:1:Characters"))
        and {t.name for t in library.asset_data.tags} == {"PREVIEW", "Characters"},
        "wrong catalog or tags",
    )
    require(
        all(not o.library and o.is_editable and not o.hide_render for o in library.objects),
        "noneditable object",
    )
    nodes = by_id(library.objects, "source_id")
    (rig,) = [o for o in library.objects if o.type == "ARMATURE"]
    require(nodes.pop(row["avatar"]["id"]) == rig, "avatar")
    require(set(nodes) == {r["id"] for r in row["nodes"]}, "transform coverage")
    for n in row["nodes"]:
        require(nodes[n["id"]].parent == nodes.get(n["parent_id"]), "transform parent")
    meshes = by_id(library.objects, "source_renderer")
    require(
        len(meshes) == len(row["surfaces"]) and len(library.objects) == len(nodes) + 1 + len(meshes),
        "visible mesh coverage",
    )
    sources = {}
    for part in row["surfaces"]:
        key = part["renderer"]["id"]
        obj = meshes[key]
        require(
            obj.parent == nodes[part["transform_id"]] and obj["source_mesh"] == part["mesh"]["id"],
            "surface binding",
        )
        native = sources[key] = Vertices(row, part)
        mesh = obj.data
        error([list(v.co) for v in mesh.vertices], native.base[:, [0, 2, 1]], "source positions")
        require(
            [list(f.vertices) for f in mesh.polygons] == [[a, c, b] for a, b, c in part["faces"]],
            "triangle order",
        )
        require(
            len(mesh.uv_layers) == len(part["uv"]) and mesh.has_custom_normals,
            "UV or normal missing",
        )
        corners = np.asarray([loop.vertex_index for loop in mesh.loops])
        for index, layer in enumerate(part["uv"]):
            actual = mesh.uv_layers["UV" + str(index)]
            error([list(x.uv) for x in actual.data], np.asarray(layer)[corners], "UV order")
    for layer in bpy.context.scene.view_layers:
        require(
            layer.material_override is None
            and all(
                obj.visible_get(view_layer=layer) and obj.display_type == "TEXTURED"
                for obj in meshes.values()
            ),
            "hidden or overridden actor",
        )
    material_proof = check_maps(row, meshes, append_source)
    body = meshes[row["renderer_id"]]
    rest_error = check_skin(row, body, rig)
    keys = check_action(row, nodes)
    scene = bpy.context.scene
    dg = bpy.context.evaluated_depsgraph_get()
    maxima = np.zeros(4)
    scalar_count, vertex_count = 0, 0
    for t, sample in zip(row["clip"]["times"], row["clip"]["samples"], strict=True):
        frame = 1.0 + t * row["clip"]["sample_rate"]
        scene.frame_set(int(frame), subframe=frame - int(frame))
        values, world = world_pose(row, sample)
        maxima[:2] = np.maximum(maxima[:2], verify_pose(values, world, nodes, rig, dg))
        for key, native in sources.items():
            maxima[2:] = np.maximum(maxima[2:], verify_vertices(meshes[key], native, world, dg))
            vertex_count += len(native.base)
        scalar_count += len(sample)
    morph_errors = verify_morph(row, body, sources[row["renderer_id"]], world, dg)
    return {
        "joints": len(row["joint_ids"]),
        "material_proof": material_proof,
        "packed": len(row["images"]),
        "rest_error": rest_error,
        "authored_keys": keys,
        "source_points": len(row["clip"]["times"]),
        "max_channel": maxima[0],
        "max_pose": maxima[1],
        "max_local": maxima[2],
        "max_world": maxima[3],
        "checked_vertices": vertex_count,
        "scalar_checks": scalar_count,
        "morphs": len(row["morphs"]["channels"]),
        "edit_errors": morph_errors,
    }


def verify(row, record, path):
    require(
        path.is_file()
        and not path.is_symlink()
        and digest(path.read_bytes()) == record["sha256"]
        and record["renderer_id"] == row["renderer_id"]
        and record["source_clip"] == row["clip"]["source"]["id"]
        and record["version"] == bpy.app.version_string,
        "wrong delivery or build",
    )
    # Only the standalone, bounded metadata reader; no v43 module.
    path_counts = matches(plaintext(path))
    require(not any(path_counts.values()), "export contains a private path")
    name = record["collection"]
    with bpy.data.libraries.load(str(path), link=False, assets_only=True) as (available, _):
        require(list(available.collections) == [name], "not discoverable as one collection")
    bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=True, use_scripts=False)
    scene = bpy.context.scene
    require(
        scene.frame_start == 1
        and scene.frame_end == 1 + math.floor(30 * row["clip"]["stop"])
        and scene.render.fps == 30
        and scene.render.fps_base == 1.0
        and scene.frame_current == 1
        and scene.render.filepath == "//"
        and all(
            a.spaces.active.shading.type == "MATERIAL"
            for s in bpy.data.screens
            for a in s.areas
            if a.type == "VIEW_3D"
        ),
        "saved timeline",
    )
    reopened = check(row, bpy.data.collections[name])
    asset = bpy.data.collections[name].asset_data
    catalog_id = asset.catalog_id
    tags = sorted(t.name for t in asset.tags)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.render.fps = 30
    with tempfile.TemporaryDirectory(prefix="rig-append-") as tmp:
        copy = Path(tmp).resolve() / path.name
        shutil.copyfile(path, copy)
        require(digest(copy.read_bytes()) == record["sha256"], "copy changed")
        result = bpy.ops.wm.append(
            directory=str(copy / "Collection") + os.sep,
            filename=name,
            link=False,
            do_reuse_local_id=False,
            use_recursive=True,
            clear_asset_data=False,
        )
        require("FINISHED" in result, "Append operation failed")
    require(not copy.parent.exists(), "append source retained")
    appended = check(row, bpy.data.collections[name], copy)
    appended["removed_source_before_playback"] = True
    reason = "Authored local LOD0 take only; no root-motion replay, transitions or full shader parity."
    receipt = {
        "schema": "gdatb.receipt.v1",
        "game_id": row["game_id"],
        "build_id": BUILD,
        "renderer_id": row["renderer_id"],
        "owner_id": row["owner_id"],
        "sha256": record["sha256"],
        "status": "PREVIEW",
        "reason": reason,
        "runtime_verified": False,
        "recipe_version": "rig-local-2",
        "dependency_sha256": digest(json.dumps(row, sort_keys=True, separators=(",", ":")).encode()),
        "checks": {"reopen": reopened, "append": appended},
        "blender": bpy.app.version_string,
        "source_take": row["clip"]["source"]["id"],
        "profile": row["profile"],
    }
    receipt.update(
        file=path.name,
        collection=name,
        catalog_id=catalog_id,
        asset_tags=tags,
        path_evidence=path_counts,
        asset_browser_discovered=True,
        dependencies={
            "mesh": sorted({s["mesh"]["id"] for s in row["surfaces"]}),
            "material": sorted(row["materials"]),
            "texture": sorted(row["images"]),
        },
    )
    return validate(receipt, BUILD)


if __name__ == "__main__":
    packet, sha, player, folder, report = sys.argv[sys.argv.index("--") + 1 :]
    proof = loads(Path(player).read_bytes())
    rows = read_packet(packet, sha)
    require(
        proof["schema"] == "gdatb.rig-player-check.v1"
        and proof["sha256"] == sha
        and proof["runtime_verified"] is False,
        "wrong player cross-check",
    )
    folder = Path(folder).resolve(strict=True)
    manifest = loads((folder / "exports.json").read_bytes())
    receipts = []
    for row, record, check_row in zip(rows, manifest, proof["proofs"], strict=True):
        require(
            record["file"] == row["profile"] + ".blend"
            and check_row["renderer_id"] == row["renderer_id"]
            and check_row["clip_id"] == row["clip"]["source"]["id"],
            "wrong proof or path",
        )
        receipt = verify(row, record, folder / record["file"])
        deltas = {key: proof["source_max_rgba_delta"][key] for key in row["images"]}
        for key, peak in deltas.items():
            check_delta(row["images"][key]["format"], peak)
        receipt["source_max_rgba_delta"] = deltas
        receipts.append(receipt)
        print("Verified:", row["profile"], receipt["checks"], flush=True)
    with Path(report).open("x") as out:
        json.dump(receipts, out, sort_keys=True)
