"""Map-scoped actor assembly. Never center, retarget or flatten an actor here."""
from __future__ import annotations

import hashlib
import json
import math

if __package__:
    from .verify_geometry import NORMAL_TOLERANCE, require
else:
    from verify_geometry import NORMAL_TOLERANCE, require


def image_roles(images, objects):
    """Bind every packed image to its actual static or actor node usage."""
    records, payloads, modes = {}, {}, {}
    for image in images:
        key = image.get("gdatb_texture_id")
        mode = image.alpha_mode
        space = image.colorspace_settings.name
        require(key and mode in ("NONE", "CHANNEL_PACKED") and image.source == "FILE"
                and not image.is_dirty and len(image.packed_files) == 1 and image.packed_file,
                "missing map image role or payload")
        value = hashlib.sha256(image.packed_file.data).hexdigest()
        role = (key, mode, space)
        require(role not in records and payloads.setdefault(key, value) == value,
                "duplicate map role or conflicting source image")
        records[role] = dict(texture_id=key, alpha_mode=mode, color_space=space, packed_sha256=value)
        modes[image] = mode
    checked, used = set(), set()
    for obj in objects:
        if obj.type != "MESH":
            continue
        expected = "CHANNEL_PACKED" if obj.get("gdatb_actor_root") else "NONE"
        for slot in obj.material_slots:
            material = slot.material
            require(material and material.node_tree, "missing map material")
            key = (material.as_pointer(), expected)
            if key in checked:
                continue
            checked.add(key)
            for node in material.node_tree.nodes:
                if node.type == "TEX_IMAGE":
                    require(node.image and not node.mute and modes.get(node.image) == expected,
                            "misbound actor or static map texture")
                    used.add(node.image)
    require(records and set(modes) == used, "unused map texture")
    return [records[k] for k in sorted(records)]


def check_roles(evidence, roles):
    """A texture ID may have two alpha interpretations, never two payloads."""
    packed = {r["texture_id"]: r["packed_sha256"] for r in roles}
    actor = {r["texture_id"]: r["packed_sha256"] for r in roles if r["alpha_mode"] == "CHANNEL_PACKED"}
    require(roles == evidence.get("image_roles") and len(roles) == evidence["image_datablocks"]
            and evidence["images"] == len(packed) and packed == evidence["packed_sha256"]
            and actor == evidence.get("rig_check", {}).get("packed", {}), "map image role proof")


def projection_tags(row):
    return dict(gdatb_active=row["active"], gdatb_enabled=row["enabled"],
                gdatb_lod=json.dumps(row["lod"], sort_keys=True, separators=(",", ":")),
                gdatb_fixed_lod0=any(layer["enabled"] and layer["level"] == 0 for layer in row["lod"]))


def verify_map_actions(proof, col):
    """Independent public-collection guard; a standalone asset is not a placement."""
    import bpy
    objects = list(col.all_objects)
    if "exchange" in proof:
        check_roles(proof["checks"]["reopen"], image_roles(bpy.data.images, objects))
    pivots = [obj.get("gdatb_instance_id") for obj in objects if obj.type == "EMPTY"]
    require(None not in pivots and len(set(pivots)) == len(pivots), "missing or repeated actor/static pivot")
    placements = {obj.get("gdatb_renderer_id"):obj for obj in objects if obj.type == "MESH"}
    require(len(placements) == len(proof["placements"])
            and col.get("gdatb_fixed_lod0") == (proof["lod_level"] == 0), "map placement/LOD scope")
    for row in proof["placements"]:
        obj = placements[row["renderer_id"]]
        require(all(obj.get(key) == value for key,value in projection_tags(row).items()),
                "map visibility or LOD changed")
    return verify_embedded_bindings(proof,objects)


def verify_embedded_bindings(proof, objects):
    """The exact armature, Action and slot proof shared by source-backed map views."""
    import bpy
    from mathutils import Matrix
    rigs = proof.get("rigs", [])
    actor = [obj for obj in objects if obj.get("gdatb_actor_root")]
    for obj in objects:
        if obj not in actor:
            require(not obj.animation_data and not obj.modifiers and obj.type in ("EMPTY", "MESH"),
                    "unbound actor, modifier or motion")
        if obj.type == "MESH":
            require(not obj.data.animation_data
                    and (not obj.data.shape_keys or not obj.data.shape_keys.animation_data), "mesh motion")
    if not rigs:
        require(not actor and not bpy.data.actions and not bpy.data.armatures, "unsourced rig")
        return True
    rig, = rigs
    root_id = rig["root_id"]
    arm, = [obj for obj in actor if obj.type == "ARMATURE"]
    root, = [obj for obj in actor if obj.type == "EMPTY" and obj.get("source_id") == root_id]
    parent = [obj for obj in objects if obj.type == "EMPTY" and obj.get("gdatb_instance_id") == rig["parent_id"]]
    require(len(parent) == int(rig["parent_id"] is not None)
            and root.parent == (parent[0] if parent else None)
            and root.matrix_parent_inverse == Matrix.Identity(4)
            and len(bpy.data.armatures) == 1 and arm.get("source_id") == rig["avatar_id"]
            and set(rig["renderer_ids"]) == {obj.get("source_renderer") for obj in actor if obj.type == "MESH"},
            "wrong actor source attachment")
    actions = {a.get("source_clip"):a for a in bpy.data.actions}
    require(len(actions) == len(bpy.data.actions) == len(rig["clip_ids"])
            and set(actions) == set(rig["clip_ids"]) and rig["clip_ids"][0] == rig["clip_id"],
            "unexpected map Actions")
    slots = {key:set() for key in actions}
    for obj in actor:
        require(obj["gdatb_actor_root"] == root_id and obj.type in ("EMPTY", "MESH", "ARMATURE")
                and (obj == root or obj.parent in actor)
                and obj.matrix_parent_inverse == Matrix.Identity(4)
                and tuple(obj.delta_location) == (0., 0., 0.)
                and tuple(obj.delta_scale) == (1., 1., 1.), "extra, shifted or orphan actor objects")
        if obj.type == "MESH" and obj.get("source_renderer") == rig["renderer_ids"][0]:
            mod, = obj.modifiers
            require(mod.type == "ARMATURE" and mod.object == arm and mod.show_viewport and mod.show_render,
                    "unbound actor modifier")
        else:
            require(not obj.modifiers, "unexpected actor modifier")
        data = obj.animation_data
        if not data:
            continue
        require(obj.type == "EMPTY" and data.action is None and data.use_nla and not data.drivers,
                "unverified actor animation")
        for track in data.nla_tracks:
            strip, = track.strips
            cid = strip.action.get("source_clip")
            require(actions.get(cid) == strip.action and strip.action_slot
                    and track.mute == (cid != rig["clip_id"]) and not track.is_solo and not strip.mute
                    and not strip.modifiers and not strip.use_animated_time and not strip.use_animated_influence
                    and strip.scale == strip.repeat == strip.influence == 1.
                    and strip.action_slot.handle not in slots[cid], "unbound or repeated actor Action slots")
            slots[cid].add(strip.action_slot.handle)
    for key, action in actions.items():
        require(slots[key] and slots[key] == {s.handle for s in action.slots}, "missing actor Action slots")
    return True


def build(plan, nodes, group):
    import bpy
    import rig_contract
    import rig_source
    row, = plan["actors"]
    meta, = plan["rigs"]
    rig_contract.check(row)
    scene = bpy.context.scene
    scene.render.fps = int(row["clip"]["sample_rate"])
    scene.render.fps_base = 1.
    scene.frame_end = 1 + math.floor(row["clip"]["stop"] * scene.render.fps)
    nested, meshes = rig_source.build(row)
    require(nested.get("source_root") == meta["root_id"], "source actor root")
    targets = {}
    for obj in list(nested.objects):
        group.objects.link(obj)
        nested.objects.unlink(obj)
        obj["gdatb_actor_root"] = meta["root_id"]
        if obj.type == "EMPTY":
            obj["gdatb_instance_id"] = obj["source_id"]
            targets[obj["source_id"]] = obj
    bpy.data.collections.remove(nested)
    root = targets[meta["root_id"]]
    require(root.parent is None and (meta["parent_id"] is None or meta["parent_id"] in nodes),
            "root attachment disagreement")
    root.parent = nodes.get(meta["parent_id"])
    rows = {r["renderer_id"]:r for r in plan["placements"] if "rig_root_id" in r}
    for obj in meshes:
        p = rows[obj["source_renderer"]]
        for key in ("instance_id", "owner_id", "renderer_id", "renderer_path_id", "mesh_id", "variant_id"):
            obj["gdatb_" + key] = p[key]
        obj.data["gdatb_mesh_id"] = p["mesh_id"]
        mat, = obj.data.materials
        mat["gdatb_material_id"] = mat["source_id"]
    for im in bpy.data.images:
        if im.get("source_id"):
            im["gdatb_texture_id"] = im["source_id"]
    bpy.context.view_layer.update()
    scene.frame_set(1)


def _geometry(mesh, part):
    import numpy as np
    require(len(mesh.uv_layers) == len(part["uv"]) and mesh.has_custom_normals
            and [tuple(f.vertices) for f in mesh.polygons] == [(a, c, b) for a,b,c in part["faces"]]
            and np.array_equal([list(v.co) for v in mesh.vertices],
                               np.asarray(part["positions"], dtype="f4")[:, [0, 2, 1]]),
            "actor positions, topology or channels")
    corners = np.asarray([loop.vertex_index for loop in mesh.loops])
    for index, channel in enumerate(part["uv"]):
        data = mesh.uv_layers[f"UV{index}"].data
        require(len(data) == len(corners) and np.array_equal([list(x.uv) for x in data],
                np.asarray(channel, dtype="f4")[corners]), "actor UVs")
    normals = np.asarray(part["normals"], dtype=float)[:, [0, 2, 1]]
    lengths = np.linalg.norm(normals,axis=1)
    require(len(corners) and np.isfinite(lengths).all() and (lengths > 0).all(), "invalid actor normal")
    expected = (normals / lengths[:,None])[corners]
    actual = np.asarray([list(c.vector) for c in mesh.corner_normals])
    require(expected.shape == actual.shape, "missing corner normal")
    peak = float(np.max(np.linalg.norm(actual - expected, axis=1)))
    require(peak <= NORMAL_TOLERANCE, "actor corner normal error")
    return peak


def readback(plan, col, nodes, source, asset):
    """Rebuild each expected sample from native local TRS and source bind matrices."""
    import bpy
    import numpy as np
    import rig_contract as contract
    import rig_oracle as oracle
    import verify_rig as checks
    meta, = plan["rigs"]
    row, = plan["actors"]
    contract.check(row)
    actor = [obj for obj in col.all_objects if obj.get("gdatb_actor_root")]
    targets = checks.by_id([obj for obj in actor if obj.type == "EMPTY"], "source_id")
    meshes = checks.by_id(actor, "source_renderer")
    rig, = [obj for obj in actor if obj.type == "ARMATURE"]
    require(set(targets) == {item["id"] for item in row["nodes"]}
            and len(actor) == len(targets) + len(meshes) + 1
            and set(meshes) == set(meta["renderer_ids"]), "missing or duplicate actor targets")
    root_parent = nodes.get(meta["parent_id"])
    for item in row["nodes"]:
        obj = targets[item["id"]]
        expected_parent = targets[item["parent_id"]] if item["parent_id"] else root_parent
        require(obj.parent == expected_parent and obj["gdatb_instance_id"] == item["id"]
                and obj.rotation_mode == "QUATERNION", "actor pivot disagreement")
    body = meshes[row["renderer_id"]]
    require(rig.parent == body.parent, "wrong armature parent")
    checks.check_skin(row, body, rig)
    checks.check_action(row, targets)
    checks.check_maps(row, meshes, asset)
    sources = {}
    normal = 0.
    for part in row["surfaces"]:
        key = part["renderer"]["id"]
        sources[key] = oracle.Vertices(row, part)
        obj = meshes[key]
        require(obj.parent == targets[part["transform_id"]] and obj.get("source_mesh") == part["mesh"]["id"]
                and obj.get("gdatb_instance_id") == part["transform_id"], "actor surface ownership")
        normal = max(normal, _geometry(obj.data, part))

    scene = bpy.context.scene
    if asset is None:
        require(scene.render.fps == row["clip"]["sample_rate"] and scene.render.fps_base == 1.
                and scene.frame_start == 1 and scene.frame_end ==
                1 + math.floor(row["clip"]["stop"] * scene.render.fps), "actor playback clock")
    outer = source(meta["parent_id"]) if root_parent else np.eye(4)
    swap = np.eye(4)[[0, 2, 1, 3]]
    matrix_max = pose_max = world_max = 0.
    checked = points = 0
    dg = bpy.context.evaluated_depsgraph_get()
    for clip in contract.take_set(row):
        contract.select_take(targets.values(), clip["source"]["id"])
        bpy.context.view_layer.update()
        active = dict(row, clip=clip)
        samples = clip["samples"] or contract.scalar_samples(clip)
        for t, sample in zip(clip["times"], samples, strict=True):
            frame = 1. + t * clip["sample_rate"]
            scene.frame_set(int(frame), subframe=frame - int(frame))
            values, local = oracle.world_pose(active, sample)
            world = {k:outer @ m for k,m in local.items()}
            _, pose = oracle.verify_pose(values, world, targets, rig, dg)
            pose_max = max(pose_max, pose)
            expected = swap @ np.stack([world[key] for key in targets]) @ swap
            actual = np.asarray([obj.evaluated_get(dg).matrix_world for obj in targets.values()])
            matrix_max = max(matrix_max, oracle.error(actual, expected, "actor map matrices", 1.5e-4))
            if not points:
                oracle.verify_morph(row, body, sources[row["renderer_id"]], world, dg)
            if row["morphs"]["channels"]:
                require(all(k.value == 0. for k in body.data.shape_keys.evaluated_get(dg).key_blocks[1:]),
                        "unexpected actor morph")
            for key, native in sources.items():
                _, error = oracle.verify_vertices(meshes[key], native, world, dg)
                checked += len(native.base)
                world_max = max(world_max, error)
            points += 1
    contract.select_take(targets.values(), meta["clip_id"])
    scene.frame_set(1)
    bpy.context.view_layer.update()
    verify_map_actions(plan, col)
    require(checked and points, "empty actor playback")
    return dict(checked_vertices=checked, source_points=points, max_world_error=world_max,
                max_pose_error=pose_max, max_matrix_error=matrix_max, max_normal_error=normal,
                renderers=len(meshes), transforms=len(targets), meshes=len(meshes),
                vertices=sum(len(obj.data.vertices) for obj in meshes.values()),
                triangles=sum(len(obj.data.polygons) for obj in meshes.values()),
                uv_loops=sum(len(obj.data.loops) for obj in meshes.values()),
                uv1_loops=sum(len(obj.data.loops) for obj in meshes.values() if "UV1" in obj.data.uv_layers),
                materials=len(row["materials"]), packed={k:v["output_sha256"] for k,v in row["images"].items()})
