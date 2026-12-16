"""Blender 5.3: one packed, editable collection for each native local take.

Usage: blender -b --factory-startup --disable-autoexec --threads 1
  --python-exit-code 91 --python adapters/blender/rig_source.py --
  packet.json PACKET_SHA256 NEW_OUTPUT_DIRECTORY
"""

import json
import math
import sys
import uuid
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
from preview_mesh import set_source_normals
from rig_contract import (
    collection_label,
    curve_points,
    digest,
    hierarchy,
    morph_defaults,
    read_packet,
    source_default_normals,
    sparse_defaults,
    standalone_origin,
    take_set,
    tracks,
)
from rig_material import decorate, image_from_packet, make_material

from game_direct_api.dots import require

SWAP = Matrix(((1, 0, 0, 0), (0, 0, 1, 0), (0, 1, 0, 0), (0, 0, 0, 1)))


def xyz(vector):
    x, y, z = vector
    return x, z, y


def transform(collection, row, targets):
    obj = bpy.data.objects.new(row["name"], None)
    collection.objects.link(obj)
    if row["parent_id"]:
        obj.parent = targets[row["parent_id"]]
    obj["source_id"] = row["id"]
    obj.empty_display_type = "PLAIN_AXES"
    obj.empty_display_size = 0.025
    obj.rotation_mode = "QUATERNION"
    x, y, z, w = row["rotation"]
    obj.rotation_quaternion = (w, -x, -z, -y)
    obj.location = xyz(row["position"])
    obj.scale = xyz(row["scale"])
    return obj


def mesh_object(collection, surface, row, materials, targets):
    mesh = bpy.data.meshes.new(surface["name"])
    verts = [xyz(x) for x in surface["positions"]]
    # Swap Y/Z changes handedness. Preserve Unity's authored corner order
    # relative to normals when mapping to Blender's right-handed axes.
    mesh.from_pydata(verts, [], [(a, c, b) for a, b, c in surface["faces"]])
    mesh.update()
    require(not mesh.validate(verbose=False), "mesh changed during validation")
    for index, data in enumerate(surface["uv"]):
        uv = mesh.uv_layers.new(name=f"UV{index}", do_init=False)
        uv.data.foreach_set("uv", [x for loop in mesh.loops for x in data[loop.vertex_index]])
    mesh.uv_layers.active_index = 0
    mesh.uv_layers[0].active_render = True
    set_source_normals(mesh, [xyz(x) for x in source_default_normals(row, surface)])
    mid = surface["material_id"]
    decorate(mesh, surface, row["materials"][mid])
    mesh.materials.append(materials[mid])
    obj = bpy.data.objects.new(surface["name"], mesh)
    collection.objects.link(obj)
    obj.parent = targets[surface["transform_id"]]
    obj["source_renderer"] = surface["renderer"]["id"]
    obj["source_mesh"] = surface["mesh"]["id"]
    return obj


def shape_keys(body, row):
    morph = row["morphs"]
    if not morph["channels"]:
        return
    basis = body.shape_key_add(name="Basis", from_mix=False)
    body["weight_source"] = "renderer" if row["shape_weights"] else "neutral_no_serialized_weights"
    for ch, value in zip(morph["channels"], morph_defaults(row), strict=True):
        frame = morph["frames"][ch["frame"]]
        key = body.shape_key_add(name=ch["name"], from_mix=False)
        start = frame["first"]
        for vertex, delta, _, _ in morph["deltas"][start : start + frame["count"]]:
            key.data[vertex].co = basis.data[vertex].co + Vector(xyz(delta))
        # Each relative key is the single authored frame. Preserve the
        # serialized renderer default without creating animation curves.
        key.value = value
        require(key.name == ch["name"] and abs(key.value - value) <= 3e-8, "morph name or default")
    body.active_shape_key_index = 0


def create_skin(collection, body, row, targets):
    data = bpy.data.armatures.new("Source skeleton")
    rig = bpy.data.objects.new("Source skeleton", data)
    collection.objects.link(rig)
    rig.parent = body.parent
    rig["source_id"] = row["avatar"]["id"]
    data.display_type = "STICK"
    nodes = hierarchy(row["nodes"])
    skin = row["skin"]
    used = {i for w, j in skin["vertex_records"] for v, i in zip(w, j) if v > 0}
    rig.select_set(True)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode="EDIT")
    try:
        bones = {}
        for index, (key, inv) in enumerate(zip(row["joint_ids"], skin["inverse_binds"], strict=True)):
            bone = data.edit_bones.new(nodes[key]["name"])
            basis = SWAP @ Matrix(inv).inverted() @ SWAP
            lengths = [basis.col[i].to_3d().length for i in range(3)]
            # GenericMan includes a non-unit, zero-use marker. Its local
            # authored basis is preserved in the ledger; never deform with it.
            require(
                index not in used or max(abs(v - 1) for v in lengths) < 1.0e-5, "non-rigid deform bind"
            )
            bone.head = basis.translation
            bone.tail = bone.head + basis.col[1].to_3d().normalized() * 0.12
            bone.align_roll(basis.col[2].to_3d())
            bone.use_deform = index in used
            bone["source_id"] = key
            bone["bind_index"] = index
            bones[key] = bone
        for key, bone in bones.items():
            parent = nodes[key]["parent_id"]
            while parent and parent not in bones:
                parent = nodes[parent]["parent_id"]
            if parent:
                bone.parent = bones[parent]
        names = [bones[k].name for k in row["joint_ids"]]
    finally:
        bpy.ops.object.mode_set(mode="OBJECT")
    groups = []
    for key, name in zip(row["joint_ids"], names, strict=True):
        constraint = rig.pose.bones[name].constraints.new("COPY_TRANSFORMS")
        constraint.target = targets[key]
        constraint.owner_space = constraint.target_space = "WORLD"
        constraint.mix_mode = "REPLACE"
        groups.append(body.vertex_groups.new(name=name))
    for index, (weights, indices) in enumerate(skin["vertex_records"]):
        for w, j in zip(weights, indices, strict=True):
            if w > 0:
                groups[j].add([index], w, "REPLACE")
    mod = body.modifiers.new("Source skin", "ARMATURE")
    mod.object = rig
    mod.use_deform_preserve_volume = False
    mod.use_bone_envelopes = False
    mod.use_vertex_groups = True
    for attr in ("inverse_binds_sha256", "vertex_records_sha256"):
        body[attr] = skin[attr]
    # Blender groups omit zero weights. Store their original lane order too.
    rig["ordered_skin"] = json.dumps(skin, separators=(",", ":"))
    rig.select_set(False)
    return rig


def create_action(clip, targets, index=0):
    action = bpy.data.actions.new(clip["name"])
    action["source_clip"] = clip["source"]["id"]
    action["stop_seconds"] = clip["stop"]
    action["source_fps"] = clip["sample_rate"]
    action["scope"] = "single_pass_local_transform"
    action.asset_mark()
    action.asset_data.catalog_id = str(uuid.uuid5(uuid.NAMESPACE_URL, "urn:gdatb:preview:1:Animations"))
    for tag in ("PREVIEW", "Animations"):
        action.asset_data.tags.new(tag)
    action.asset_data.description = "Local object slots; use with the matching source character."
    layer = action.layers.new(name="Source")
    strip = layer.strips.new(type="KEYFRAME")
    bags = {}
    for key, field, lane, sign, keys in tracks(clip):
        if key not in bags:
            slot = action.slots.new(id_type="OBJECT", name=targets[key].name)
            bags[key] = (slot, strip.channelbag(slot, ensure=True))
        _, bag = bags[key]
        curve = bag.fcurves.new(data_path=field, index=lane)
        points = list(curve_points(keys, clip["sample_rate"], sign))
        curve.keyframe_points.add(count=len(points))
        for k, (co, left, right) in zip(curve.keyframe_points, points, strict=True):
            k.interpolation = "BEZIER" if len(points) > 1 else "CONSTANT"
            k.handle_left_type = k.handle_right_type = "FREE"
            k.co = co
            k.handle_left = left
            k.handle_right = right
        curve.extrapolation = "CONSTANT"
        curve.update()
    end = 1 + clip["stop"] * clip["sample_rate"]
    for key, (slot, _) in bags.items():
        data = targets[key].animation_data_create()
        track = (
            data.nla_tracks.new(prev=data.nla_tracks[-1]) if data.nla_tracks else data.nla_tracks.new()
        )
        track.mute = index != 0
        track.name = clip["name"]
        nla = track.strips.new(clip["name"], 1, action)
        nla.action_slot = slot
        nla.influence = 1.0
        nla.extrapolation = "NOTHING"
        nla.action_frame_start = 1.0
        nla.action_frame_end = end
        nla.frame_start = 1.0
        nla.frame_end = end
        nla.repeat = 1.0
        nla.scale = 1.0
    return action


def build(row):
    """Called after strict packet validation. Does not reset or save a scene."""
    scene = bpy.context.scene
    collection = bpy.data.collections.new(collection_label(row))
    scene.collection.children.link(collection)
    collection["source_renderer"] = row["renderer_id"]
    collection["source_game_object"] = row["root"]["id"]
    control = row["controller"]
    collection["controller_id"] = (control["override"] or control["source"])["id"]
    collection["base_controller_id"] = control["source"]["id"]
    collection["animator_id"] = row["animator"]["id"]
    collection["avatar_id"] = row["avatar"]["id"]
    collection["build_id"] = row["build_id"]
    collection["runtime_verified"] = False
    collection["status"] = "PREVIEW"
    collection.asset_mark()
    collection.asset_data.catalog_id = str(
        uuid.uuid5(uuid.NAMESPACE_URL, "urn:gdatb:preview:1:Characters")
    )
    for tag in ("PREVIEW", "Characters"):
        collection.asset_data.tags.new(tag)
    collection.asset_data.description = (
        "Single-pass authored local motion. No runtime transitions or lighting."
    )
    targets = {}
    for node in row["nodes"]:
        targets[node["id"]] = transform(collection, node, targets)
    images = {k: image_from_packet(v) for k, v in row["images"].items()}
    materials = {k: make_material(v, images) for k, v in row["materials"].items()}
    meshes = [mesh_object(collection, part, row, materials, targets) for part in row["surfaces"]]
    shape_keys(meshes[0], row)
    create_skin(collection, meshes[0], row, targets)
    collection["source_root"] = row["nodes"][0]["id"]
    for index, clip in enumerate(take_set(row)):
        action = create_action(clip, targets, index)
        action["source_unkeyed_trs"] = json.dumps(
            sparse_defaults(row, clip), sort_keys=True, separators=(",", ":")
        )
    return collection, meshes


def compose(row, out):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps = int(row["clip"]["sample_rate"])
    scene.render.fps_base = 1.0
    scene.frame_start = 1
    # Clear stale bytes in the serialized fixed-length path buffers too.
    scene.render.filepath = "x" * 1023
    scene.render.filepath = "//"
    bpy.context.preferences.filepaths.save_version = 0
    scene.frame_end = 1 + math.floor(row["clip"]["stop"] * scene.render.fps)
    collection, meshes = build(row)
    # Map builds call build() directly. Split out the translation only in
    # dedicated actor files, where a distant map origin hurts float32 LBS.
    origin = standalone_origin(row["profile"], row["scene"], row["nodes"][0])
    (root,) = [o for o in collection.objects if o.get("source_id") == collection["source_root"]]
    root.delta_location = tuple(-v for v in origin)
    collection["standalone_origin"] = origin
    scene.frame_set(1)
    bpy.context.view_layer.update()
    points = [o.matrix_world @ Vector(x) for o in meshes for x in o.bound_box]
    center = sum(points, Vector()) / len(points)
    span = max((p - center).length for p in points)
    require(math.isfinite(span) and span > 0.0, "empty preview")
    for screen in bpy.data.screens:
        for area in screen.areas:
            for slot in area.spaces:
                if slot.type == "FILE_BROWSER" and slot.params:
                    slot.params.directory = b"x" * 2048
                    slot.params.directory = b"//"
            if area.type == "VIEW_3D":
                space = area.spaces.active
                space.overlay.show_overlays = False
                space.shading.type = "MATERIAL"
                space.region_3d.view_location = center
                space.region_3d.view_distance = span * 2.6
    bpy.context.view_layer.objects.active = meshes[0]
    meshes[0].select_set(True)
    path = out / (row["profile"] + ".blend")
    require(not path.exists() and not path.is_symlink(), "existing result")
    result = bpy.ops.wm.save_as_mainfile(filepath=str(path), check_existing=True, compress=True)
    require("FINISHED" in result, "save failed")
    return {
        "file": path.name,
        "collection": collection.name,
        "sha256": digest(path.read_bytes()),
        "renderer_id": row["renderer_id"],
        "source_clip": row["clip"]["source"]["id"],
        "version": bpy.app.version_string,
        "runtime_verified": False,
        "status": "UNVERIFIED",
    }


if __name__ == "__main__":
    packet, sha, directory = sys.argv[sys.argv.index("--") + 1 :]
    rows = read_packet(packet, sha)
    output = Path(directory).resolve()
    output.mkdir(mode=0o700, exist_ok=False)
    manifests = [compose(row, output) for row in rows]
    with (output / "exports.json").open("x") as stream:
        json.dump(manifests, stream, sort_keys=True)
