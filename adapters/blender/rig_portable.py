"""Read-only isolated Blender verifier for versioned local Action receipts.

This file travels with the trusted Blender driver. Never import the game reader,
the repository package, the source packet, an external path or add-ons here.
"""

import hashlib
import json
import math
import struct


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _digest(value):
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(raw.encode()).hexdigest()


def _index(items, label):
    rows = {}
    for obj in items:
        key = obj.get(label)
        _require(key and key not in rows, "duplicate or missing rig identifier")
        rows[key] = obj
    return rows


def _strips(nodes, actions, assets):
    """Map each live Action slot to exactly one source Transform via its strip."""
    order = {a["source_clip"]: i for i, a in enumerate(assets)}
    targets = {cid: {} for cid in actions}
    for key, obj in nodes.items():
        data = obj.animation_data
        if data is None:
            continue
        _require(
            data.use_nla and data.action is None and not data.drivers and len(data.nla_tracks) > 0,
            "unbound, overridden or driven NLA",
        )
        previous = -1
        for track in data.nla_tracks:
            _require(len(track.strips) == 1 and not track.is_solo, "unexpected NLA track")
            strip = track.strips[0]
            cid = strip.action.get("source_clip") if strip.action else None
            _require(
                cid in actions and strip.action == actions[cid] and strip.action_slot,
                "foreign NLA target",
            )
            index = order[cid]
            slot = strip.action_slot.handle
            end = assets[index]["end_frame"]
            _require(
                index > previous
                and slot not in targets[cid]
                and track.mute == (index != 0)
                and not strip.mute
                and not strip.modifiers
                and not strip.use_animated_time
                and not strip.use_animated_influence
                and not strip.use_reverse
                and strip.scale == strip.repeat == strip.influence == 1
                and strip.blend_type == "REPLACE"
                and strip.extrapolation == "NOTHING"
                and strip.frame_start == strip.action_frame_start == 1
                and abs(strip.frame_end - end) <= max(1e-5, end * 6e-8)
                and abs(strip.action_frame_end - end) <= max(1e-5, end * 6e-8),
                "wrong source NLA slot, order, mute state or time map",
            )
            previous = index
            targets[cid][slot] = key
    return targets


def _curve(curve, controls):
    points = curve.keyframe_points
    n = len(points)
    _require(
        n
        and not curve.mute
        and not curve.modifiers
        and not curve.sampled_points
        and curve.extrapolation == "CONSTANT",
        "uneditable or overridden local curve",
    )
    mode = "BEZIER" if n > 1 else "CONSTANT"
    for i, point in enumerate(points):
        _require(
            point.interpolation == mode and point.handle_left_type == point.handle_right_type == "FREE",
            "altered interpolation",
        )
        x, y = point.co
        lx, ly = point.handle_left
        rx, ry = point.handle_right
        # Only outward, unused endpoint handle times can change (Blender
        # separates coincident handles). Preserve their values and all inner times.
        values = (x, y, lx if i else x, ly, rx if i + 1 < n else x, ry)
        controls.update(struct.pack("<6f", *(v or 0.0 for v in values)))
    return [curve.data_path, curve.array_index, n]


def _verify_take(action, asset, take, witness, targets):
    cid = asset["source_clip"]
    _require(
        action.is_editable
        and not action.library
        and action.asset_data
        and action["source_clip"] == cid == take["id"] == witness["source_clip"]
        and action.name == asset["name"] == take["name"]
        and action["source_fps"] == asset["fps"] == take["fps"]
        and action["stop_seconds"] == asset["stop"] == take["stop"]
        and action.asset_data.catalog_id == asset["catalog_id"]
        and sorted(t.name for t in action.asset_data.tags) == asset["tags"] == ["Animations", "PREVIEW"]
        and len(action.layers) == 1
        and len(action.layers[0].strips) == 1,
        "changed editable Action or asset identity",
    )
    rest = json.loads(action["source_unkeyed_trs"])
    _require(
        isinstance(rest, dict) and _digest(rest) == witness["sparse_sha256"],
        "altered static defaults for sparse take",
    )
    bags = action.layers[0].strips[0].channelbags
    by_handle = {bag.slot_handle: bag for bag in bags}
    _require(
        len(targets) == len(action.slots) == len(bags) == len(by_handle) == witness["slots"] > 0
        and set(targets) == set(by_handle) == {s.handle for s in action.slots},
        "missing or repeated source slot",
    )
    controls = hashlib.sha256()
    slots = []
    for slot in action.slots:
        _require(slot.target_id_type == "OBJECT", "unexpected Action slot type")
        group = by_handle[slot.handle]
        lanes = [_curve(f, controls) for f in group.fcurves]
        _require(lanes, "empty Action slot")
        slots.append([targets[slot.handle], lanes])
    _require(_digest(slots) == witness["layout_sha256"], "different source slot or channel order")
    _require(controls.hexdigest() == witness["controls_sha256"], "different source key or tangent")
    _require(
        sum(len(lanes) for _, lanes in slots) == witness["channels"]
        and sum(lane[2] for _, lanes in slots for lane in lanes) == take["keys"],
        "wrong source curve or key count",
    )


def _textures(images, materials, job, portable):
    packed = _index(images, "source_id")
    _require(set(packed) == set(job["images"]), "incomplete rig images")
    for key, image in packed.items():
        expected = job["images"][key]
        _require(
            image.packed_file
            and not image.library
            and not image.is_dirty
            and image.alpha_mode == "CHANNEL_PACKED"
            and image.colorspace_settings.name == expected["color_space"]
            and hashlib.sha256(image.packed_file.data).hexdigest() == expected["output_sha256"],
            "wrong packed rig image or color space",
        )
    samplers = {}
    by_id = _index(materials, "source_id")
    deps = job["dependencies"]
    pairs = zip(
        (d["id"] for d in deps if d["role"] == "material"),
        (d["sha256"] for d in deps if d["role"] == "shader"),
        strict=True,
    )
    shaders = dict(pairs)
    _require(set(shaders) == set(by_id), "missing rig material")
    for mid, mat in by_id.items():
        _require(mat["shader_sha256"] == shaders[mid] and mat.node_tree, "wrong rig shader")
        slots = samplers[mid] = {}
        for node in mat.node_tree.nodes:
            if node.type != "TEX_IMAGE":
                continue
            links = node.inputs["Vector"].links
            _require(
                node.image
                and not node.mute
                and node.extension == "REPEAT"
                and node.projection == "FLAT"
                and node.interpolation == "Linear"
                and len(links) == 1
                and links[0].is_valid
                and not links[0].is_muted
                and node.name not in slots,
                "invalid rig sampler",
            )
            uv = links[0].from_node
            tex = node.image["source_id"]
            _require(
                uv.type == "UVMAP"
                and uv.uv_map in ("UV0", "UV1")
                and not uv.mute
                and not uv.from_instancer
                and packed.get(tex) == node.image,
                "wrong rig sampler or UV",
            )
            slots[node.name] = [tex, int(uv.uv_map[-1])]
    _require(_digest(samplers) == portable["samplers_sha256"], "wrong non-base texture binding")


def _skin(rig, body, nodes, job):
    _require(
        len(body.modifiers) == 1
        and rig.parent == body.parent
        and rig.is_editable
        and rig.data.is_editable
        and not rig.library
        and not rig.data.library,
        "missing local armature",
    )
    mod = body.modifiers[0]
    _require(
        mod.type == "ARMATURE"
        and mod.object == rig
        and mod.show_viewport
        and mod.show_render
        and mod.use_vertex_groups
        and not mod.use_bone_envelopes
        and not mod.use_deform_preserve_volume,
        "disabled or altered skin modifier",
    )
    bones = sorted(rig.data.bones, key=lambda b: b["bind_index"])
    _require(
        len(bones) == job["joints"] == len(body.vertex_groups)
        and _digest([b["source_id"] for b in bones]) == job["joint_order_sha256"],
        "changed armature joint order",
    )
    for i, bone in enumerate(bones):
        links = rig.pose.bones[bone.name].constraints
        _require(
            bone["bind_index"] == i
            and body.vertex_groups[i].name == bone.name
            and len(links) == 1
            and links[0].type == "COPY_TRANSFORMS"
            and links[0].target == nodes[bone["source_id"]]
            and links[0].influence == 1
            and not links[0].mute
            and links[0].owner_space == links[0].target_space == "WORLD"
            and links[0].mix_mode == "REPLACE",
            "wrong joint target",
        )
    skin = json.loads(rig["ordered_skin"])
    matrices = skin["inverse_binds"]
    records = skin["vertex_records"]
    _require(
        len(matrices) == len(bones)
        and len(records) == len(body.data.vertices) == job["records"]
        and (len(body.data.shape_keys.key_blocks) - 1 if body.data.shape_keys else 0) == job["morphs"],
        "changed skin dimensions",
    )
    morphs = body.data.shape_keys
    if morphs:
        blocks = list(morphs.key_blocks)
        basis = blocks[0]
        _require(
            morphs.use_relative and morphs.animation_data is None and basis.name == "Basis",
            "unexpected morph mode or animation",
        )
        defaults = job.get("source_morph_defaults")
        expected = (
            {d["name"]: struct.pack("<f", d["weight"] / d["full"]) for d in defaults}
            if defaults
            else {k.name: struct.pack("<f", 0) for k in blocks[1:]}
        )
        _require(
            len(expected) == len(blocks) - 1 == job["morphs"]
            and all(
                not k.mute
                and k.relative_key == basis
                and expected.get(k.name) == struct.pack("<f", k.value)
                for k in blocks[1:]
            ),
            "changed editable source morph defaults",
        )
    binds = b"".join(struct.pack("<4f", *row) for m in matrices for row in m)
    lanes = hashlib.sha256()
    for vertex, (weights, indices) in zip(body.data.vertices, records, strict=True):
        lanes.update(struct.pack("<4f4I", *weights, *indices))
        _require(
            {g.group: g.weight for g in vertex.groups}
            == {i: w for i, w in zip(indices, weights, strict=True) if w > 0},
            "changed vertex group weight",
        )
    for name, digest in (
        ("inverse_binds_sha256", hashlib.sha256(binds).hexdigest()),
        ("vertex_records_sha256", lanes.hexdigest()),
    ):
        _require(digest == skin[name] == body[name] == job[name], "changed stored skin ledger")


def verify_actor(col, proof, appended=False):
    """Read back a V2 collection without mutating the file, scene or current take.

    Geometry coordinates deliberately are not part of this readback: the caller
    also checks it after saving an intentional local vertex edit.
    """
    if "exchange" not in proof:
        _require(
            "direct_ids" not in proof and "source_layout_sha256" not in proof,
            "stripped V2 rig envelope",
        )
        return True
    import bpy

    job = proof["exchange"]["job"]
    portable = job.get("portable_actions")
    _require(
        isinstance(portable, dict)
        and portable.get("schema") == "gdatb.rig-action-layout.v1"
        and proof.get("source_layout_sha256") == _digest(portable),
        "unversioned portable Action proof",
    )
    ids = proof["direct_ids"]
    _require(
        col.name == proof["collection"]
        and col["source_game_object"] == ids["owner"][0]
        and col["source_root"] == ids["root"][0]
        and col["source_renderer"] == proof["renderer_id"] == ids["renderer"][0]
        and col["avatar_id"] == ids["avatar"][0]
        and col["animator_id"] == ids["animator"][0]
        and col["controller_id"] == ids["controller"][0]
        and col["base_controller_id"] == ids.get("base_controller", ids["controller"])[0]
        and col["build_id"] == proof["build_id"]
        and not col["runtime_verified"]
        and col["status"] == proof["status"] == "PREVIEW",
        "changed actor, placement or controller",
    )
    objects = list(col.all_objects)
    nodes = _index((o for o in objects if o.type == "EMPTY"), "source_id")
    meshes = _index((o for o in objects if o.type == "MESH"), "source_renderer")
    rigs = _index((o for o in objects if o.type == "ARMATURE"), "source_id")
    transforms = proof["placement"]["transform_ids"]
    _require(
        set(nodes) == set(transforms)
        and set(rigs) == set(ids["avatar"])
        and set(meshes) == set(ids["renderer"])
        and len(objects) == len(nodes) + len(meshes) + 1
        and all(o.is_editable and not o.library for o in objects)
        and _digest(
            [[k, nodes[k].parent["source_id"] if nodes[k].parent else None] for k in transforms]
        )
        == portable["parents_sha256"],
        "detached actor hierarchy",
    )
    for surface in job["surfaces"]:
        obj = meshes[surface["renderer"]]
        _require(
            obj.parent == nodes[surface["transform"]]
            and obj["source_mesh"] == surface["mesh"]
            and obj.active_material["source_id"] == surface["material"],
            "changed actor surface links",
        )
    _skin(rigs[ids["avatar"][0]], meshes[proof["renderer_id"]], nodes, job)
    _textures(bpy.data.images, bpy.data.materials, job, portable)
    actions = _index(bpy.data.actions, "source_clip")
    assets = proof["action_assets"]
    _require(
        set(actions) == set(ids["clip"])
        and len(actions) == len(assets)
        and [a["source_clip"] for a in assets] == ids["clip"]
        and proof["source_take"] == ids["clip"][0],
        "missing or duplicate source Action",
    )
    if not appended:
        scene = bpy.context.scene
        _require(
            scene.render.fps == assets[0]["fps"]
            and scene.render.fps_base == 1
            and scene.frame_start == 1
            and scene.frame_end == math.floor(assets[0]["end_frame"]),
            "wrong saved local timeline",
        )
    targets = _strips(nodes, actions, assets)
    for asset, take, expected in zip(assets, job["takes"], portable["takes"], strict=True):
        cid = asset["source_clip"]
        _verify_take(actions[cid], asset, take, expected, targets[cid])
    return True
