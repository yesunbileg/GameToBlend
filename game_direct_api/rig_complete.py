"""Automatic V2 local Action exports and checked private receipt bridge.

An effective controller link is not a verified import. Every admitted skin
must pass a separate player read, Blender motion checks and CPU swatches.
"""

import hashlib
import json
import os
import struct
import subprocess
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from types import SimpleNamespace

from adapters.blender.rig_contract import (
    AUTHORED_MORPH_RENDERER,
    PROFILES,
    active_controls,
    check_delta,
    collection_label,
    curve_points,
    read_packet,
    sparse_defaults,
    standalone_origin,
    take_set,
    tracks,
    validate_clock,
)
from adapters.blender.verify_geometry import NORMAL_TOLERANCE
from examples.rig_source.color_reference import TOLERANCE as RGB_TOLERANCE

from . import dots_v2 as v2
from .dots import loads, require, validate
from .library_gate import BUILD, GAME, ROOT, encode, file_hash, hex_id

ROLE_CLASSES = {
    "avatar": (90,),
    "clip": (74,),
    "controller": (91, 221),
    "base_controller": (91,),
    "animator": (95,),
    "owner": (1,),
    "root": (4,),
    "renderer": (137, 23),
    "material": (21,),
    "texture": (28,),
    "shader": (48,),
    "mesh": (43,),
}


def _source(ref):
    source = {k: ref[k] for k in ("member", "path_id", "source_sha256")}
    source.update(game_id=GAME, build_id=BUILD)
    require(v2.source_id(source, GAME, BUILD) == ref["id"], "wrong rig source key")
    hex_id(ref["sha256"])
    return source


def _index(rows, classes):
    result = {}
    for row in rows:
        _source(row)
        key = row["id"]
        require(
            key not in result
            and row["class_id"] in classes
            and row.get("ready", False) is False
            and row.get("reason"),
            "duplicate or invalid rig evidence row",
        )
        result[key] = row
    return result


def validate_discovery(data):
    """Reconstruct every effective Animator–clip occurrence before relying on counts."""
    require(
        data["schema"] == "gdatb.rig-census.v2"
        and data["game_id"] == GAME
        and data["build_id"] == BUILD
        and data["runtime_verified"] is False,
        "wrong rig census",
    )
    clips = _index(data["clips"], (74,))
    avatars = _index(data["avatars"], (90,))
    controllers = _index(data["controllers"], (91, 221))
    animators = _index(data["animators"], (95,))
    for key, ctrl in controllers.items():
        if "clip_ids" not in ctrl:
            continue
        ids = ctrl["clip_ids"]
        base = controllers.get(ctrl["base_id"])
        require(
            base and base["class_id"] == 91 and all(k in clips for k in ids), "invalid typed controller"
        )
        if ctrl["class_id"] == 91:
            require(ctrl["base_id"] == key, "wrong base controller")
        else:
            original = ctrl["original_ids"]
            require(
                original == base["clip_ids"]
                and len(original) == len(ids)
                and len(set(zip(original, ids, strict=True))) == len(set(original)),
                "inconsistent controller override",
            )
    expected, backrefs = {}, defaultdict(list)
    all_occurrences, with_avatar = Counter(), Counter()
    for key, animator in animators.items():
        avatar = animator["avatar_id"]
        if avatar is not None:
            require(avatar in avatars, "uncatalogued avatar")
            backrefs[avatar].append(key)
        if "controller_id" not in animator:
            continue
        ctrl = controllers.get(animator["controller_id"])
        require(ctrl is not None, "uncatalogued controller")
        for i, clip in enumerate(ctrl.get("clip_ids", [])):
            all_occurrences[clip] += 1
            if avatar is not None:
                with_avatar[clip] += 1
            if clips[clip]["local_layout"] == "local_layout":
                expected.setdefault((key, clip), []).append(i)
    for key, avatar in avatars.items():
        require(sorted(backrefs[key]) == avatar["animator_ids"], "wrong avatar link")
    by_clip, by_animator = Counter(), Counter()
    for item in data["candidates"]:
        aid, cid = item["animator_id"], item["clip_id"]
        require(
            (aid, cid) in expected
            and item["positions"] == expected.pop((aid, cid))
            and all(type(i) is int for i in item["positions"])
            and item["avatar_id"] == animators[aid]["avatar_id"]
            and item["controller_id"] == animators[aid]["controller_id"]
            and item["reason"],
            "wrong or duplicate effective assignment",
        )
        if "target_count" in item:
            hex_id(item["root_id"])
            require(item["target_count"] > 0, "missing targets")
            by_clip[cid] += 1
            by_animator[aid] += 1
    require(not expected, "missing animation candidates")
    for key, clip in clips.items():
        require(
            all_occurrences[key] == clip["typed_clip_occurrences"]
            and with_avatar[key] == clip["typed_clip_occurrences_via_avatar"]
            and by_clip[key] == clip["matching_animators"],
            "missing clip links",
        )
    for key, animator in animators.items():
        require(by_animator[key] == animator.get("matched_local_clips", 0), "animator scope")
    return {
        "avatars": len(avatars),
        "clips": len(clips),
        "controllers": len(controllers),
        "animators": len(animators),
        "controller_tables": sum("clip_ids" in x for x in controllers.values()),
        "effective_clip_occurrences": all_occurrences.total(),
        "effective_unique_clips": len(all_occurrences),
        "avatar_clip_occurrences": with_avatar.total(),
        "avatar_unique_clips": len(with_avatar),
        "possible_local_assignments": len(data["candidates"]),
        "bound_local_assignments": by_clip.total(),
        "bound_unique_clips": len(by_clip),
    }


def planned_profiles(census):
    """The original four scopes are required; every additional admitted skin is too."""
    plans = dict(PROFILES)
    scopes = {a["id"]: a.get("visual_scope") for a in census["animators"]}
    requested = {}
    for item in census["candidates"]:
        if item["reason"] != "surface_and_blender_proof_required":
            continue
        key = item["animator_id"]
        scope = scopes[key]
        require(scope and scope["reason"] == "direct_visible_surface_match", "missing visual proof")
        rid = hex_id(scope["renderer_id"])
        skins = [s for s in item["skins"] if s["renderer_id"] == rid]
        require(
            len(skins) == 1 and skins[0].get("joints", 0) > 0 and requested.setdefault(key, rid) == rid,
            "missing or ambiguous admitted skin",
        )
    for key in sorted(requested):
        rid = requested[key]
        name = "actor-" + rid[:24]
        require(rid not in plans.values() and name not in plans, "duplicate admitted actor")
        plans[name] = rid
    return plans


def _dependency(role, ref):
    return {
        "role": role,
        "source": _source(ref),
        "sha256": ref["sha256"],
        "class_id": ref["class_id"],
        "id": ref["id"],
    }


def _direct_ids(dependencies):
    result = defaultdict(list)
    for dep in dependencies:
        role, key = dep["role"], dep["id"]
        if role in ROLE_CLASSES:
            require(dep["class_id"] in ROLE_CLASSES[role], "unexpected direct dependency class")
            result[role].append(key)
    for role in ROLE_CLASSES.keys() - {"base_controller"}:
        require(result[role], "missing rig dependency: " + role)
    return dict(result)


def _evidence(doc):
    return {
        field: v2.digest(doc[field])
        for field in (
            "checks",
            "player",
            "swatches",
            "source_max_rgba_delta",
            "placement",
            "direct_ids",
            "action_assets",
            "source_layout_sha256",
        )
    }


def _validate_surfaces(job, doc, ids):
    from .library_blender import catalog

    require(
        job["action_catalog_id"] == catalog("Animations")
        and doc["catalog_id"] == catalog("Characters"),
        "wrong preview catalogs",
    )
    require(
        (ROLE_CLASSES.keys() - {"base_controller"}) <= ids.keys()
        and all(len(ids[k]) == 1 for k in ("owner", "root", "animator", "avatar", "controller")),
        "ambiguous rig identity",
    )
    by_role = defaultdict(list)
    for dep in job["dependencies"]:
        by_role[dep["role"]].append(dep)
    require(
        (by_role["controller"][0]["class_id"] == 221) == ("base_controller" in ids)
        and len(ids.get("base_controller", [])) <= 1
        and len(by_role["renderer_owner"]) == 1
        and by_role["renderer_owner"][0]["source"] == job["owner"]
        and by_role["renderer_owner"][0]["class_id"] == 1
        and by_role["renderer"][0]["source"] == job["renderer"]
        and by_role["renderer"][0]["class_id"] == 137
        and all(d["class_id"] == 23 for d in by_role["renderer"][1:]),
        "wrong owner or controller type",
    )
    graphs = doc["checks"]["reopen"]["material_proof"]
    require(
        len(job["surfaces"]) == len(graphs) == len(ids["renderer"])
        and len(set(ids["renderer"])) == len(ids["renderer"]),
        "duplicate or missing surface",
    )
    require(
        set(doc["source_max_rgba_delta"]) == set(job["images"]) == set(ids["texture"]),
        "texture set mismatch",
    )
    for key, image in job["images"].items():
        check_delta(image["format"], doc["source_max_rgba_delta"][key])
        for field in ("payload_sha256", "source_rgba_sha256", "output_sha256"):
            hex_id(image[field])
        require(
            image["orientation"] == "identity" and image["color_space"] in ("sRGB", "Non-Color"),
            "invalid rig texture role",
        )
    for part, graph in zip(job["surfaces"], graphs, strict=True):
        require(
            part["renderer"] == graph["renderer_id"]
            and part["mesh"] == graph["mesh_id"]
            and part["material"] == graph["material_id"]
            and part["material"] in ids["material"]
            and part["slot"] == 0
            and part["transform"] in doc["placement"]["transform_ids"]
            and graph["main_texture_id"] in job["images"]
            and graph["main_png_sha256"] == job["images"][graph["main_texture_id"]]["output_sha256"]
            and graph["main_pixel_sha256"]
            == job["images"][graph["main_texture_id"]]["source_rgba_sha256"]
            and graph["cycles_backface_linked"] is True
            and graph["cull"] == "Back",
            "renderer/slot/texture mismatch",
        )
    require(job["surfaces"][0]["owner"] == doc["owner_id"], "wrong skin renderer owner")
    accounted = ids["clip"] + [e["clip_id"] for e in job["held_clips"]]
    require(
        len(accounted) == len(set(accounted))
        and set(accounted) == set(job["controller_table"])
        and len(job["controller_table"]) == len(job["original_table"])
        and all(hex_id(k) for k in job["controller_table"] + job["original_table"])
        and (job["controller_table"] == job["original_table"] or "base_controller" in ids)
        and len(set(zip(job["original_table"], job["controller_table"], strict=True)))
        == len(set(job["original_table"]))
        and all(
            e["reason"]
            and e["positions"]
            == [i for i, k in enumerate(job["controller_table"]) if k == e["clip_id"]]
            for e in job["held_clips"]
        ),
        "unaccounted effective clip",
    )


def action_layout(row):
    """Derive a compact readback witness from the independent, player-checked packet.

    The isolated Blender reader has no packet. Bind each target's source ID,
    ordered channels, every operative float32 control and every sparse default
    instead of trusting Action names or retained NLA counts alone.
    """
    layouts = []
    for clip in take_set(row):
        groups = {}
        for node, field, axis, sign, keys in tracks(clip):
            groups.setdefault(node, []).append((field, axis, sign, keys))
        slots = []
        controls = hashlib.sha256()
        for node, lanes in groups.items():
            channels = []
            for field, axis, sign, keys in lanes:
                channels.append([field, axis, len(keys)])
                for i, points in enumerate(curve_points(keys, clip["sample_rate"], sign)):
                    # Blender is free to canonicalize negative zero on save.
                    values = active_controls(points, i, len(keys))
                    controls.update(struct.pack("<6f", *(v or 0.0 for v in values)))
            slots.append([node, channels])
        layouts.append(
            {
                "source_clip": clip["source"]["id"],
                "slots": len(slots),
                "channels": sum(len(s[1]) for s in slots),
                "layout_sha256": v2.digest(slots),
                "controls_sha256": controls.hexdigest(),
                "sparse_sha256": v2.digest(sparse_defaults(row, clip)),
            }
        )
    samplers = {
        mid: {name: [b["texture_id"], b["uv"]] for name, b in mat["bindings"].items() if b["active"]}
        for mid, mat in row["materials"].items()
    }
    return {
        "schema": "gdatb.rig-action-layout.v1",
        "parents_sha256": v2.digest([[n["id"], n["parent_id"]] for n in row["nodes"]]),
        "samplers_sha256": v2.digest(samplers),
        "takes": layouts,
    }


def _validate_layout(doc, job):
    layout = job.get("portable_actions")
    require(
        isinstance(layout, dict)
        and layout.get("schema") == "gdatb.rig-action-layout.v1"
        and doc.get("source_layout_sha256") == v2.digest(layout),
        "missing or changed portable Action witness; regenerate from source",
    )
    hex_id(layout["parents_sha256"])
    hex_id(layout["samplers_sha256"])
    for proof, take in zip(layout["takes"], job["takes"], strict=True):
        require(
            proof["source_clip"] == take["id"]
            and type(proof["slots"]) is int
            and type(proof["channels"]) is int
            and 0 < proof["slots"] <= job["transform_count"]
            and 3 * proof["slots"] <= proof["channels"] <= 10 * proof["slots"]
            and proof["channels"] * take["points"] == take["scalars"],
            "incorrect source Action layout",
        )
        for k in ("layout_sha256", "controls_sha256", "sparse_sha256"):
            hex_id(proof[k])


def _validate_morph_defaults(doc, job):
    proof = job.get("source_morph_defaults")
    checks = [r.get("morph_defaults") for r in doc["checks"].values()]
    if doc["renderer_id"] != AUTHORED_MORPH_RENDERER:
        require(
            proof is None
            and doc["player"].get("source_morph_defaults") is None
            and all(c is None for c in checks),
            "unreviewed portable morph defaults",
        )
        return
    require(
        isinstance(proof, list)
        and len(proof) == job["morphs"] == 1
        and proof == doc["player"].get("source_morph_defaults"),
        "missing independent authored morph default",
    )
    (shape,) = proof
    require(
        shape == {"name": "Eye_Closed", "weight": 45.79999923706055, "full": 100.0},
        "changed source renderer morph default",
    )
    observed = [
        {
            "name": shape["name"],
            "value_f32_le": struct.pack("<f", shape["weight"] / shape["full"]).hex(),
        }
    ]
    require(
        checks == [observed, observed]
        and all(
            len(c["normal_proof"]) == 1
            and c["normal_proof"][0].get("authored_default_morph_normals") is True
            for c in doc["checks"].values()
        ),
        "saved and appended morph default or its authored corner normals differ",
    )


def validate_report(doc):
    """Check portable cross-links, not just the receipt and dependency digests."""
    validate(doc, BUILD)
    require(
        doc["game_id"] == GAME
        and doc["status"] == "PREVIEW"
        and doc["recipe_version"] == "rig-local-2",
        "bad local receipt",
    )
    exchange = doc["exchange"]
    job, receipt = exchange["job"], exchange["receipt"]
    v2.validate(job, receipt, GAME, BUILD)
    _validate_layout(doc, job)
    _validate_morph_defaults(doc, job)
    require(
        job["kind"] == "rig"
        and job["recipe_version"] == doc["recipe_version"]
        and job["slot"] is None
        and receipt["status"] == doc["status"]
        and receipt["reason"] == doc["reason"]
        and receipt["sha256"] == doc["sha256"]
        and job["profile"] == doc["profile"]
        and job["blender"] == doc["blender"]
        and job["packet_sha256"] == doc["dependency_sha256"]
        and receipt["evidence"] == _evidence(doc),
        "rig proof changed",
    )
    ids = _direct_ids(job["dependencies"])
    require(
        ids == doc["direct_ids"]
        and ids["clip"][0] == doc["source_take"]
        and len(set(ids["clip"])) == len(ids["clip"])
        and ids["renderer"][0] == doc["renderer_id"]
        and doc["owner_id"] == v2.source_id(job["owner"], GAME, BUILD)
        and doc["renderer_id"] == v2.source_id(job["renderer"], GAME, BUILD)
        and all(sorted(set(ids[k])) == doc["dependencies"][k] for k in ("mesh", "material", "texture")),
        "wrong direct rig links",
    )
    _validate_surfaces(job, doc, ids)
    place = doc["placement"]
    profile = doc["profile"]
    rid = doc["renderer_id"]
    expected = next((k for k, v in PROFILES.items() if v == rid), "actor-" + rid[:24])
    require(
        profile == expected
        and doc["file"] == expected + ".blend"
        and doc["collection"]
        == collection_label({"profile": profile, "renderer_id": rid, "nodes": [place["root"]]})
        and doc["asset_browser_discovered"] is True
        and doc["asset_tags"] == ["Characters", "PREVIEW"]
        and doc["path_evidence"] == {"linux": 0, "desktop": 0, "file_uri": 0},
        "wrong or private local collection",
    )
    require(
        type(place["scene"]) is bool
        and type(job["source_apply_root_motion"]) is bool
        and type(job["joints"]) is int
        and job["joints"] > 0
        and type(job["records"]) is int
        and 0 < job["records"] <= job["vertices"]
        and type(job["morphs"]) is int
        and job["morphs"] >= 0,
        "invalid skin or playback scope",
    )
    require(
        ids["root"] == [place["root"]["id"]] == place["transform_ids"][:1]
        and place["root"]["owner_id"] == ids["owner"][0]
        and place["root"]["parent_id"] is None
        and len(place["transform_ids"]) == len(set(place["transform_ids"])) == job["transform_count"]
        and job["animator_transform_id"] in place["transform_ids"]
        and place["center_offset"] == standalone_origin(doc["profile"], place["scene"], place["root"])
        and job["placement_sha256"] == v2.digest(place),
        "wrong placement root",
    )
    player = doc["player"]
    require(
        player["renderer_id"] == doc["renderer_id"]
        and player["clip_id"] == doc["source_take"]
        and player["records"] == job["records"]
        and player["joints"] == job["joints"]
        and player["vertices"] == job["vertices"]
        and player["scalars"] == job["takes"][0]["scalars"],
        "wrong player evidence",
    )
    for attr in (
        "hierarchy_sha256",
        "joint_order_sha256",
        "morph_sha256",
        "inverse_binds_sha256",
        "vertex_records_sha256",
    ):
        require(hex_id(job[attr]) == player[attr], "changed independently checked " + attr)
    require(
        job["source_apply_root_motion"] == player["source_apply_root_motion"]
        and job["root_motion_replayed"] is False
        and [t["id"] for t in job["takes"]] == ids["clip"]
        and len(doc["action_assets"]) == len(player["takes"]) == len(job["takes"]),
        "wrong action count",
    )
    for take, asset, independent in zip(
        job["takes"], doc["action_assets"], player["takes"], strict=True
    ):
        hex_id(take["binding_sha256"])
        validate_clock(
            {"sample_rate": take["fps"], "start": 0, "stop": take["stop"], "times": take["times"]}
        )
        require(
            asset["source_clip"] == take["id"] == independent["clip_id"]
            and asset["name"] == take["name"]
            and asset["fps"] == take["fps"] == job["takes"][0]["fps"]
            and asset["stop"] == take["stop"]
            and asset["tags"] == ["Animations", "PREVIEW"]
            and asset["start_frame"] == 1
            and asset["end_frame"] == 1 + take["stop"] * take["fps"]
            and take["scalars"] > 0
            and take["keys"] > 0
            and independent["points"] == take["points"] == len(take["times"])
            and independent["scalars"] == take["scalars"]
            and independent["binding_sha256"] == take["binding_sha256"]
            and asset["catalog_id"] == job["action_catalog_id"]
            and take["positions"]
            == [i for i, c in enumerate(job["controller_table"]) if c == take["id"]],
            "wrong browser Action or controller mapping",
        )
    for stage in ("reopen", "append"):
        proof = doc["checks"][stage]
        require(
            proof["action_assets"] == doc["action_assets"]
            and len(proof["takes"]) == len(job["takes"])
            and proof["center_offset"] == place["center_offset"],
            "wrong playback count or center",
        )
        for normals, graph in zip(proof["normal_proof"], proof["material_proof"], strict=True):
            require(
                normals["renderer_id"] == graph["renderer_id"]
                and normals["corners"] == 3 * graph["triangles"] > 0
                and 0 <= normals["max_error"] <= NORMAL_TOLERANCE,
                "wrong or incomplete source normals",
            )
        for played, take in zip(proof["takes"], job["takes"], strict=True):
            require(
                played["source_take"] == take["id"]
                and played["authored_keys"] == take["keys"]
                and played["scalar_checks"] == take["scalars"]
                and played["root_samples"] == played["source_points"] == take["points"]
                and played["checked_vertices"] == job["vertices"] * take["points"]
                and played["morph_samples"] == job["morphs"] * take["points"]
                and played["root_motion_replayed"] is False
                and 0 <= played["max_root"] <= 2e-5
                and 0 <= played["max_world"] <= 2e-5
                and 0 <= played["max_channel"] <= 1.5e-4
                and 0 <= played["max_pose"] <= 1.5e-4
                and 0 <= played["max_local"] <= 1.5e-4,
                "incomplete per-take proof",
            )
        require(
            all(proof[k] == v for k, v in proof["takes"][0].items())
            and proof["joints"] == job["joints"]
            and proof["morphs"] == job["morphs"]
            and proof["packed"] == len(ids["texture"])
            and 0 <= proof["rest_error"] <= 1.5e-4
            and len(proof["edit_errors"]) == 2
            and 0 <= proof["edit_errors"][0] <= 1.5e-4
            and 0 <= proof["edit_errors"][1] <= 2e-5
            and [g["renderer_id"] for g in proof["material_proof"]] == ids["renderer"]
            and [g["mesh_id"] for g in proof["material_proof"]] == ids["mesh"]
            and proof["material_proof"] == doc["checks"]["reopen"]["material_proof"],
            "incomplete playback evidence",
        )
    require(
        doc["checks"]["append"]["removed_source_before_playback"] is True,
        "missing fresh Append evidence",
    )
    swatches = doc["swatches"]
    require(
        swatches["profile"] == doc["profile"]
        and swatches["sha256"] == doc["sha256"]
        and len(swatches["surfaces"]) == len(ids["renderer"]),
        "mismatched CPU samples",
    )
    for surface, graph in zip(
        swatches["surfaces"], doc["checks"]["reopen"]["material_proof"], strict=True
    ):
        require(
            surface["renderer"] == graph["renderer_id"]
            and surface["material"] == graph["material_id"]
            and graph["kind"] in ("core", "wrapped", "awake", "worm")
            and graph["tint_property"]
            == ("_StandaloneColor" if graph["kind"] == "core" else "_TintColorHack")
            and type(surface["base"]) is int
            and surface["base"] == graph["triangles"] > 0
            and type(surface.get("chromatic")) is int
            and 0 <= surface["chromatic"] <= surface["base"]
            and surface["backface_culled"] is True
            and 0 <= surface["base_error"] < RGB_TOLERANCE
            and ("emission" in surface) == (graph["kind"] in ("core", "worm"))
            and (
                graph["kind"] not in ("core", "worm")
                or (
                    surface["emission"] == graph["triangles"]
                    and type(surface.get("nonzero_emission")) is int
                    and 0 <= surface["nonzero_emission"] <= surface["emission"]
                    and 0 <= surface["emission_error"] < RGB_TOLERANCE
                    and surface["emission_control"] > RGB_TOLERANCE
                )
            ),
            "wrong CPU surface proof",
        )
        if graph["kind"] == "worm":
            # check_color compares both actual raster coordinates (bounded
            # there to three float32 ULPs) and a separate exact-UV control
            # at every center where the ideal-coordinate error crosses 1e-5.
            cells = surface.get("fixed_coordinate_controls")
            require(
                isinstance(cells, list)
                and len(cells) <= 32
                and all(type(i) is int and 0 <= i < surface["base"] for i in cells)
                and cells == sorted(set(cells))
                and 0 <= surface["raster_error"] < RGB_TOLERANCE
                and surface["raster_uv_absolute_error"] >= 0
                and surface["raster_vs_ideal"] >= 0
                and bool(cells) == (surface["raster_vs_ideal"] >= RGB_TOLERANCE),
                "incomplete mask interpolation controls",
            )
    return doc


def _enrich(doc, row, player, swatches):
    from .library_blender import catalog

    raw_hash = hashlib.sha256(
        json.dumps(row, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    require(raw_hash == doc["dependency_sha256"], "source packet hash changed")
    root = row["nodes"][0]
    placement = {
        "root": root,
        "scene": row["scene"],
        "ancestors": row["ancestors"]["parents"],
        "transform_ids": [n["id"] for n in row["nodes"]],
        "center_offset": standalone_origin(row["profile"], row["scene"], root),
    }
    refs = [
        ("owner", row["root"]),
        ("root", row["placement_root"]),
        ("renderer_owner", row["renderer_owner"]),
        ("animator", row["animator"]),
        ("avatar", row["avatar"]),
    ]
    controller = row["controller"]
    if controller["override"]:
        refs.extend([("controller", controller["override"]), ("base_controller", controller["source"])])
    else:
        refs.append(("controller", controller["source"]))
    refs.extend(("clip", c["source"]) for c in take_set(row))
    surfaces = []
    for part in row["surfaces"]:
        refs.extend([("renderer", part["renderer"]), ("mesh", part["mesh"])])
        surfaces.append(
            {
                "renderer": part["renderer"]["id"],
                "mesh": part["mesh"]["id"],
                "material": part["material_id"],
                "slot": 0,
                "owner": part["owner_id"],
                "transform": part["transform_id"],
            }
        )
    for mat in row["materials"].values():
        refs.extend([("material", mat["source"]), ("shader", mat["shader"])])
        if mat["palette"]:
            refs.extend(
                [
                    ("palette_setter", mat["palette"]["setter"]),
                    ("palette_script", mat["palette"]["script"]),
                ]
            )
    refs.extend(("texture", image["source"]) for image in row["images"].values())
    deps = [_dependency(role, ref) for role, ref in refs]
    takes = []
    for c in take_set(row):
        points = len(c["times"])
        keys = (
            sum(len(stream["keys"]) for stream in c["streamed"])
            + len(c["constants"])
            - c["opaque_count"]
        )
        takes.append(
            {
                "id": c["source"]["id"],
                "name": c["name"],
                "positions": c["controller_positions"],
                "points": points,
                "times": c["times"],
                "keys": keys,
                "fps": c["sample_rate"],
                "stop": c["stop"],
                "scalars": sum(b["width"] for b in c["bindings"]) * points,
                "binding_sha256": v2.digest(c["bindings"]),
                "loop_time": c["loop_time"],
            }
        )
    job = {
        "schema": "gdatb.job.v2",
        "game_id": GAME,
        "build_id": BUILD,
        "kind": "rig",
        "slot": None,
        "owner": _source(row["renderer_owner"]),
        "renderer": _source(row["renderer"]),
        "dependencies": deps,
        "dependency_sha256": v2.digest(deps),
        "recipe_version": doc["recipe_version"],
        "blender": doc["blender"],
        "profile": row["profile"],
        "packet_sha256": raw_hash,
        "transform_count": len(row["nodes"]),
        "placement_sha256": v2.digest(placement),
        "hierarchy_sha256": v2.digest(row["nodes"]),
        "animator_transform_id": row["animator_transform_id"],
        "joint_order_sha256": v2.digest(row["joint_ids"]),
        "joints": len(row["joint_ids"]),
        "records": len(row["skin"]["vertex_records"]),
        "inverse_binds_sha256": row["skin"]["inverse_binds_sha256"],
        "vertex_records_sha256": row["skin"]["vertex_records_sha256"],
        "morphs": len(row["morphs"]["channels"]),
        "morph_sha256": v2.digest(row["morphs"]),
        "vertices": sum(len(s["positions"]) for s in row["surfaces"]),
        "surfaces": surfaces,
        "controller_table": row["clip_ids"],
        "original_table": controller["originals"],
        "takes": takes,
        "portable_actions": action_layout(row),
        "held_clips": row["held_clips"],
        "action_catalog_id": catalog("Animations"),
        "source_apply_root_motion": row["apply_root_motion"],
        "root_motion_replayed": False,
        "images": {
            k: {
                name: img[name]
                for name in (
                    "payload_sha256",
                    "output_sha256",
                    "source_rgba_sha256",
                    "format",
                    "color_space",
                    "orientation",
                )
            }
            for k, img in row["images"].items()
        },
    }
    if "source_morph_defaults" in player:
        expected = [
            {"name": c["name"], "weight": weight, "full": row["morphs"]["frames"][c["frame"]]["weight"]}
            for c, weight in zip(row["morphs"]["channels"], row["shape_weights"], strict=True)
        ]
        require(player["source_morph_defaults"] == expected, "native and independent defaults differ")
        job["source_morph_defaults"] = expected
    doc["source_layout_sha256"] = v2.digest(job["portable_actions"])
    doc.update(placement=placement, direct_ids=_direct_ids(deps), player=player, swatches=swatches)
    receipt = {
        "schema": "gdatb.receipt.v2",
        "job_sha256": v2.validate_job(job, GAME, BUILD),
        "status": "PREVIEW",
        "reason": doc["reason"],
        "sha256": doc["sha256"],
        "runtime_verified": False,
        "evidence": _evidence(doc),
    }
    doc["exchange"] = {"job": job, "receipt": receipt}
    return validate_report(doc)


def _swatches(blender, private, folder, packet):
    log = private / "swatches.log"
    command = [
        blender,
        "--background",
        "--factory-startup",
        "--disable-autoexec",
        "--threads",
        "1",
        "--python-exit-code",
        "91",
        "--python",
        ROOT / "examples/rig_source/check_color.py",
        "--",
        packet,
        file_hash(packet),
        folder,
        "all",
    ]
    env = {
        "PATH": os.environ.get("PATH", os.defpath),
        "HOME": "/",
        "TMPDIR": str(private),
        "XDG_CACHE_HOME": str(private / "cache"),
        "OPENBLAS_NUM_THREADS": "1",
        "OMP_NUM_THREADS": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    with log.open("xb") as stream:
        subprocess.run(
            command, cwd=private, env=env, stdout=stream, stderr=subprocess.STDOUT, check=True
        )
    with log.open("rb") as stream:
        (result,) = [
            loads(line.split(b" ", 1)[1]) for line in stream if line.startswith(b"RIG_SWATCH_PASS ")
        ]
    return result


def _summary(census, docs):
    counts = validate_discovery(census)
    require(
        (counts["avatars"], counts["clips"], counts["controllers"]) == (555, 2538, 609),
        "catalog size changed",
    )
    candidates = {(x["animator_id"], x["clip_id"]): x for x in census["candidates"]}
    lookup = {
        r["id"]: r for key in ("controllers", "avatars", "animators", "clips") for r in census[key]
    }
    selected = Counter()
    total_positions = 0
    renderer_ids = set()
    for doc in docs:
        ids = doc["direct_ids"]
        job = doc["exchange"]["job"]
        require(doc["renderer_id"] not in renderer_ids, "duplicate output renderer")
        renderer_ids.add(doc["renderer_id"])
        for dep in job["dependencies"]:
            if dep["role"] in ("controller", "base_controller", "avatar", "animator", "clip"):
                require(lookup[dep["id"]]["sha256"] == dep["sha256"], "census source bytes differ")
        ctrl = lookup[ids["controller"][0]]
        require(
            ctrl["clip_ids"] == job["controller_table"]
            and ctrl.get("original_ids", ctrl["clip_ids"]) == job["original_table"],
            "controller table changed",
        )
        for take in job["takes"]:
            cid = take["id"]
            item = candidates[ids["animator"][0], cid]
            require(
                item["positions"] == take["positions"]
                and item["root_id"] == job["animator_transform_id"]
                and item.get("reviewed_skin", doc["profile"]) == doc["profile"]
                and item["avatar_id"] == ids["avatar"][0]
                and item["controller_id"] == ids["controller"][0],
                "unbound source association",
            )
            (skin,) = [s for s in item["skins"] if s["renderer_id"] == doc["renderer_id"]]
            require(
                skin["mesh_id"] == ids["mesh"][0]
                and all(
                    skin[k] == job[k]
                    for k in (
                        "joints",
                        "records",
                        "morphs",
                        "inverse_binds_sha256",
                        "vertex_records_sha256",
                    )
                ),
                "source skin drift",
            )
            item["preview_profile"] = doc["profile"]
            item["reason"] = "scoped_local_take_only"
            selected[cid] += 1
            total_positions += len(item["positions"])
    pending = {
        "surface_and_blender_proof_required",
        "reviewed_skin_local_candidate",
        "reviewed_local_profile",
    }
    require(
        not any(c["reason"] in pending for c in census["candidates"]), "missing admitted actor take"
    )
    represented = defaultdict(set)
    for doc in docs:
        for role in ("avatar", "animator", "controller", "base_controller"):
            for key in doc["direct_ids"].get(role, []):
                represented[key].add(doc["profile"])
    for table in ("avatars", "controllers", "animators"):
        for entry in census[table]:
            profiles = sorted(represented[entry["id"]])
            if profiles:
                entry["preview_profiles"] = profiles
                entry["reason"] = "scoped_skin_and_local_take_only"
            entry["status"] = "PREVIEW" if profiles else "HOLD"
    reasons = defaultdict(Counter)
    for item in census["candidates"]:
        item["status"] = "PREVIEW" if item.get("preview_profile") else "HOLD"
        reasons[item["clip_id"]][item["reason"]] += 1
    for c in census["clips"]:
        c["assignment_reasons"] = dict(reasons[c["id"]])
        c["preview_assignments"] = selected[c["id"]]
        c["status"] = "PREVIEW" if c["preview_assignments"] else "HOLD"
        if c["preview_assignments"]:
            c["reason"] = "scoped_local_take_only"
    counts.update(
        preview_profiles=len(docs),
        preview_avatars=sum(r["status"] == "PREVIEW" for r in census["avatars"]),
        preview_controllers=sum(r["status"] == "PREVIEW" for r in census["controllers"]),
        preview_assignments=selected.total(),
        preview_unique_clips=len(selected),
        preview_controller_positions=total_positions,
        repeated_clip_assignments=selected.total() - len(selected),
        duplicate_table_positions=total_positions - selected.total(),
        ready=0,
        runtime_verified=False,
    )
    return counts


def build_rigs(*, source, binary, blender, batch, private):
    """library --complete always rebuilds from original Source, never relabels old deliveries."""
    from examples.rig_source.run import run, verify_files

    source = Path(source).resolve(strict=True)
    private = Path(private)
    require(
        private.is_dir()
        and not private.is_symlink()
        and not any(private.iterdir())
        and not private.resolve().is_relative_to(source)
        and not private.resolve().is_relative_to(ROOT),
        "fresh private rig output required",
    )
    private = private.resolve()
    cli = Path(binary).resolve(strict=True)
    blender = Path(blender).resolve(strict=True)
    args = SimpleNamespace(
        cli=cli,
        source=source,
        blender=blender,
        lock=None,
        profile="all",
        multitake=True,
        oracle_python=os.environ.get("GDATB_CODEC_PYTHON") or sys.executable,
    )
    start = time.monotonic()
    result = subprocess.run(
        [cli, "rig-source", source, "discovery-v2"], check=True, stdout=subprocess.PIPE
    )
    census = loads(result.stdout)
    del result
    validate_discovery(census)
    args.profile_keys = planned_profiles(census)
    discovery_seconds = time.monotonic() - start
    folder, stats = run(args, private)
    packet = private / "input.json"
    swatch_start = time.monotonic()
    swatches = _swatches(blender, private, folder, packet)
    stats["swatch_seconds"] = time.monotonic() - swatch_start
    stats["discovery_seconds"] = discovery_seconds
    proof = loads((private / "oracle.json").read_bytes())
    require(proof["sha256"] == file_hash(packet), "source proof changed")
    rows = read_packet(packet, proof["sha256"])
    docs = loads((folder / "rig-receipts.json").read_bytes())
    verify_files(folder, docs)
    require([r["profile"] for r in docs] == list(args.profile_keys), "missing planned profiles")
    for doc, row, player, color in zip(docs, rows, proof["proofs"], swatches, strict=True):
        _enrich(doc, row, player, color)
    census["summary"] = _summary(census, docs)
    with (private / "rig-census.json").open("xb") as out:
        out.write(encode(census))
    stats["total_with_discovery_seconds"] = time.monotonic() - start
    with (private / "rig-timing.json").open("xb") as out:
        out.write(encode(stats))
    report = folder / "rig-v2-receipts.json"
    with report.open("xb") as out:
        out.write(encode(docs))
    return [report]
