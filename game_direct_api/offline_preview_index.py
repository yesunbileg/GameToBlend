"""Additive data-only inventory for already verified offline Blender PREVIEWs.

This module doesn't export, open Blender, or qualify production assets.
"""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import file_digest
import json
import os
import shutil
import tempfile
from pathlib import Path, PurePosixPath
import re

from .library_gate import BUILD, GAME
from .dots import loads, require

LANE = {"static": "object", "material": "object", "rig": "actor", "scene": "map", "motion": "animated_prop"}
ID = re.compile(r"[a-f0-9]{64}")
READBACK = "gdatb.preview-readback.v1"
BATCH = "gdatb.preview-batch.v1"
BASELINE = "gdatb.offline-preview-roster.v1"
INDEX = "gdatb.offline-preview-index.v1"
BLENDER_BUILD = "6dba84d904e6"
DISK_RESERVE = 420 << 20


def _id(value):
    require(isinstance(value, str) and ID.fullmatch(value) is not None, "invalid exact ID or SHA")
    return value


def _int(value, minimum):
    require(type(value) is int and value >= minimum, "invalid integer")
    return value


def _sha(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def _relative(root, name):
    require(isinstance(name, str) and name and "\\" not in name, "invalid artifact name")
    parts = PurePosixPath(name)
    require(not parts.is_absolute() and all(p not in ("..", ".") for p in parts.parts),
            "expected an artifact under the batch")
    root = Path(root).resolve(strict=True)
    f = root.joinpath(*parts.parts)
    require(f.is_file() and f == f.resolve(strict=True) and f.is_relative_to(root),
            "expected an existing regular batch member")
    return f


def file_record(root, name, sha, size):
    """Bind regular artifact bytes to the exact file size and digest."""
    f = _relative(root, name)
    require(_int(size, 1) == f.stat().st_size and _id(sha) == _sha(f),
            "artifact bytes no longer match")
    return f


def _texture_bindings(value, canonical):
    require(isinstance(value, dict) and value, "missing packed image bindings")
    for k, v in value.items():
        require(canonical.get(_id(k)) == _id(v), "noncanonical packed image")
    return dict(sorted(value.items()))


def _placement(value):
    return dict(
        renderer_id=_id(value.get("renderer_id")),
        owner_id=_id(value.get("owner_id")),
        mesh_id=_id(value.get("mesh_id")),
        material_ids=[_id(x) for x in value["material_ids"]],
    )


def _compact(row, canonical):
    k = row.get("kind")
    require(k in LANE.values() and row.get("status") == "PREVIEW" and
            row.get("runtime_verified", False) is False and row.get("ready", False) is False,
            "only offline PREVIEW files can enter this index")
    result = dict(kind=k, key=_id(row.get("key")), sha256=_id(row.get("sha256")),
                  size_bytes=_int(row.get("size_bytes"), 1), status="PREVIEW",
                  packed=_texture_bindings(row.get("packed"), canonical))
    if "mesh_id" in row:
        result["mesh_id"] = _id(row["mesh_id"])
    if k == "animated_prop":
        renderer = _id(row.get("renderer_id"))
        require(result["key"] == renderer, "rigid prop must use its exact source renderer key")
        result.update(clip_id=_id(row.get("clip_id")),renderer_id=renderer)
    if k == "map":
        need = ("placements", "placed", "scene_total")
        require(all(field in row for field in need), "map needs exact placement inventory")
        total = _int(row["scene_total"], 1)
        placed = _int(row["placed"], 1)
        identities = [_placement(x) for x in row["placements"]]
        require(len({p["renderer_id"] for p in identities}) == len(identities) == placed
                and all(p["material_ids"] for p in identities) and placed <= total
                and row.get("full_scene", False) is False, "unproved map coverage")
        result.update(placed=placed, scene_total=total, full_scene=False,
                      placements=sorted(identities, key=lambda p:p["renderer_id"]))
    return result


def _blender_observed(row, item):
    o = item.get("observed")
    require(isinstance(o, dict) and o.get("schema") == READBACK and o.get("status") == "PASS"
            and o.get("reopen") is True and o.get("append") is True
            and o.get("blender") == "5.3.1" and o.get("build") == BLENDER_BUILD
            and all(o.get(key) == row[key] for key in ("kind", "key", "sha256", "packed"))
            and o.get("source_receipt_sha256") == _id(item.get("source_receipt_sha256")),
            "missing or stale ordinary Blender readback")
    return dict(geometry_sha256=_id(o.get("geometry_sha256")), reopen=True, append=True,
                source_receipt_sha256=o["source_receipt_sha256"])


def _map_extension(old, new):
    require(old["kind"] == new["kind"] == "map" and old["key"] == new["key"]
            and new["scene_total"] == old["scene_total"] and new["placed"] > old["placed"],
            "replacement is not an exact map extension")
    updated = {p["renderer_id"]:p for p in new["placements"]}
    require(all(updated.get(p["renderer_id"]) == p for p in old["placements"]),
            "existing placements changed or disappeared")


def _carried_readback(row, item):
    if "readback" in item:
        o = item["readback"]
        if o.get("reopen") is True and o.get("append") is True:
            row["readback"] = dict(geometry_sha256=_id(o.get("geometry_sha256")),
                                   source_receipt_sha256=_id(o.get("source_receipt_sha256")),
                                   reopen=True,append=True)
    return row


def combine(base, additions, canonical, *, history=(), baseline_count=None):
    """Join validated batches without overwriting older versions or double-counting maps."""
    rows, old_maps, versions = {}, [], {}
    for item in base:
        row = _carried_readback(_compact(item,canonical),item) if baseline_count is not None else _compact(item,canonical)
        key = (row["kind"], row["key"])
        require(key not in rows and row["sha256"] not in versions, "duplicate baseline artifact")
        rows[key] = row
        versions[row["sha256"]] = row
    initial = len(rows) if baseline_count is None else _int(baseline_count, 1)
    require(initial <= len(rows), "invalid retained baseline size")
    for item in history:
        row = _carried_readback(_compact(item,canonical),item)
        h = row["sha256"]
        require(h not in versions and item.get("previous_sha256") == h, "duplicate or unbound map history")
        versions[h] = row
        old_maps.append(row | {"previous_sha256":h, "successor_sha256":_id(item.get("successor_sha256"))})
    require(len({v["successor_sha256"] for v in old_maps}) == len(old_maps), "branching map history")
    for row in old_maps:
        successor = versions.get(row["successor_sha256"])
        require(successor is not None, "missing map successor")
        _map_extension(row,successor)
    for item in additions:
        row = _compact(item, canonical)
        kind = row["kind"]
        key = (kind, row["key"])
        require(LANE.get(item.get("lane")) == kind and row["sha256"] not in versions,
                "duplicate artifact or wrong lane")
        row["readback"] = _blender_observed(row, item)
        if key in rows:
            old = rows[key]
            require(item.get("previous_sha256") == old["sha256"], "unmatched prior version")
            _map_extension(old,row)
            old_maps.append(old | {"previous_sha256":old["sha256"], "successor_sha256":row["sha256"]})
        else:
            require("previous_sha256" not in item, "unknown prior map")
        rows[key] = row
        versions[row["sha256"]] = row
    current = [rows[k] for k in sorted(rows)]
    counts = dict(sorted(Counter(r["kind"] for r in current).items()))
    totals = dict(current_files=len(current), baseline_files=initial, current_bytes=sum(r["size_bytes"] for r in current),
                  verified_artifact_versions=len(versions), map_revisions=len(old_maps),
                  new_distinct_assets=len(current)-initial, kinds=counts,
                  represented_texture_ids=len({key for row in current for key in row["packed"]}))
    return dict(schema=INDEX, game_id=GAME, build_id=BUILD, status="PREVIEW",
                ready=0, complete=False, runtime_verified=False, totals=totals, rows=current, map_history=old_maps)


def _json(path, expected=None):
    data = Path(path).read_bytes()
    if expected is not None:
        from hashlib import sha256
        require(sha256(data).hexdigest() == _id(expected), "changed report")
    return loads(data)


def _batch(path, texture_rows):
    root = path.parent
    batch = _json(path)
    require(batch.get("schema") == BATCH and batch.get("game_id") == GAME and batch.get("build_id") == BUILD,
            "foreign batch")
    obs_path = _relative(root,batch["observations"])
    observations = _json(obs_path,batch["observations_sha256"])
    require(isinstance(observations, list) and len(observations) == len(batch["rows"]) > 0, "incomplete batch size")
    by_key = {(o["kind"],o["key"]):o for o in observations}
    require(len(by_key) == len(observations), "duplicate Blender output")
    result = []
    for row in batch["rows"]:
        artifact = file_record(root,row["asset"],row["sha256"],row["size_bytes"])
        require(artifact.suffix == ".blend", "unexpected asset type")
        proof = _json(_relative(root,row["source_receipt"]),row["source_receipt_sha256"])
        _source_receipt(root, row, proof, texture_rows)
        result.append(row | {"observed":by_key.pop((row["kind"],row["key"]),None)})
    require(not by_key, "unmatched Blender observations")
    return result


def actor_packed(proof):
    """Project exact rig descriptors to the index's source-ID / encoded-SHA view."""
    images = proof["exchange"]["job"]["images"]
    require(isinstance(images,dict) and images, "missing rig source descriptors")
    packed = {_id(key):_id(data.get("output_sha256")) for key,data in images.items()}
    for stage in ("reopen","append"):
        readback = proof["checks"][stage]
        require(type(readback.get("packed")) is int and readback["packed"] == len(packed)
                and readback.get("material_proof"), "missing rig image readback")
        for material in readback["material_proof"]:
            texture = material.get("main_texture_id")
            require(texture in packed and material.get("main_png_sha256") == packed[texture]
                    and material.get("main_pixel_sha256") == _id(images[texture].get("source_rgba_sha256")),
                    "rig source descriptor differs from material readback")
    return packed


def map_plan(proof, plan, witness):
    """Bind a scoped partial-map report to its actual source and mesh witnesses."""
    require(proof.get("schema") == "gdatb.offline.partial-scene-receipt.v1"
            and plan.get("schema") == "gdatb.offline.partial-scene-plan.v1"
            and all(plan.get(k) == proof.get(k) for k in (
                "game_id","build_id","scene_id","collection","member","source_sha256",
                "source_census_sha256","source_preview_roster_sha256"))
            and all(plan.get(k) is proof.get(k) is False for k in (
                "ready","runtime_verified","full_scene"))
            and plan.get("status") == proof.get("status") == "PREVIEW"
            and proof.get("verified_sources") == plan.get("verified_sources") == 77
            and plan.get("previous_blend_sha256") == proof.get("prior_sha256")
            and plan.get("private_plan_sha256") == witness.get("plan_sha256") == proof["plan_sha256"]
            and witness.get("sha256") == proof["sha256"],
            "different partial map source plan")
    counts = proof["checks"]["reopen"]
    require(counts == proof["checks"]["append"] == witness["make"]
            and counts["renderers"] == proof["placed"]
            and proof["source_mesh_sha256"] == witness["mesh_geometry"]
            and proof["source_templates"] == witness["source_templates"]
            and set(plan["templates"]) == set(witness["source_templates"])
            and 0 <= witness["max_template_normal_error"] <= 2e-4,
            "different partial map geometry or readback")
    rigs = proof.get("rigs", [])
    require(isinstance(rigs, list) and len(rigs) <= 1, "unreviewed embedded rig scope")
    actors = {_id(rid) for rig in rigs for rid in rig["renderer_ids"]}
    if actors:
        check = counts["rig_check"]
        require(check["renderers"] == len(actors) and check["source_points"] > 0
                and check["checked_vertices"] > 0 and check["max_world_error"] < 2e-5,
                "missing embedded source playback")
    refs = {}
    for row in plan["placements"]:
        rid = _id(row["renderer_id"])
        require(rid not in refs, "duplicate source placement")
        refs[rid] = row
    require(len(refs) == len(proof["placements"]) == proof["placed"]
            and actors <= set(refs) and set(refs)-actors == set(witness["renders"])
            and len({_id(r["renderer_id"]) for r in proof["placements"]}) == len(refs)
            and all(row.get("instance_id") in plan["nodes"] or key in actors
                    for key,row in refs.items())
            and all(i == _id(n.get("instance_id")) for i,n in plan["nodes"].items()),
            "missing or repeated source placement")
    for now in proof["placements"]:
        original = refs[now["renderer_id"]]
        require(_placement(now) == _placement(original)
                and all(now.get(k) == original.get(k) for k in (
                    "instance_id","renderer_sha256","variant_id","active","enabled","lod")),
                "map placement does not match its source identity")
    omitted = plan["omitted"]
    require(omitted == proof["omitted"] and len(omitted)+len(refs) == plan["renderer_count"] == proof["scene_total"]
            and all(r.get("status") in ("HOLD","NOT_RUN_BUDGET") and r.get("reason") for r in omitted)
            and len(set(refs) | {_id(r["renderer_id"]) for r in omitted}) == proof["scene_total"]
            and dict(Counter(r["status"] for r in omitted)) == proof["omissions"],
            "incomplete map source placement partition")
    return plan


def prior_map_plan(proof, previous):
    """Bind inherited collection metadata to the one retained predecessor."""
    require(previous.get("schema") in ("gdatb.scene_preview.v1","gdatb.offline.partial-scene-receipt.v1")
            and previous.get("status") == "PREVIEW" and previous.get("runtime_verified") is False
            and _id(previous.get("sha256")) == proof.get("prior_sha256")
            and all(previous.get(k) == proof.get(k) for k in (
                "game_id","build_id","scene_id","member","scene_total"))
            and previous.get("placed") == proof.get("previous_placements"),
            "unmatched predecessor map receipt")
    old = {_id(r["renderer_id"]):_placement(r) for r in previous["placements"]}
    now = {_id(r["renderer_id"]):_placement(r) for r in proof["placements"]}
    require(0 < len(old) == len(previous["placements"]) == previous["placed"] < len(now)
            and all(now.get(k) == v for k,v in old.items()), "predecessor map placement changed")
    return _id(previous.get("plan_sha256"))


def scene_evidence(root,row,proof):
    plan = _json(_relative(root,row["scene_plan"]),row["scene_plan_sha256"])
    witness = _json(_relative(root,row["scene_witness"]),row["scene_witness_sha256"])
    prior = proof.get("prior_sha256")
    require(row.get("previous_sha256") == prior, "wrong map batch predecessor")
    stamp = None
    if prior is not None:
        prev = _json(_relative(root,row["prior_scene_receipt"]),row["prior_scene_receipt_sha256"])
        stamp = prior_map_plan(proof,prev)
    return map_plan(proof,plan,witness),witness,stamp


def prop_evidence(root,row,proof):
    """Check the reviewed rigid source packet and actual authored motion receipts."""
    from adapters.blender.rigid_contract import read_prop
    from .dots_v2 import digest

    scope = _json(_relative(root,row["motion_scope"]),row["motion_scope_sha256"])
    witness = _json(_relative(root,row["motion_witness"]),row["motion_witness_sha256"])
    native = read_prop(_relative(root,row["motion_packet"]),_id(proof.get("source_packet_sha256")))
    clip = native["clip"]
    views = native["surfaces"]
    ids = {
        "owner":[native["root"]["id"]], "root":[native["placement_root"]["id"]],
        "target":[native["transform_id"]],
        "animator":[native["animator"]["id"]], "controller":[native["controller"]["source"]["id"]],
        "clip":[clip["source"]["id"]], "renderer":[native["renderer_id"]], "mesh":[native["mesh_id"]],
        "material":list(native["materials"]), "shader":[m["shader"]["id"] for m in native["materials"].values()],
        "texture":list(native["images"]),
    }
    maps = {key:r["output_sha256"] for key,r in native["images"].items()}
    require(proof.get("schema") == "gdatb.rigid-local-preview.v1" and proof.get("kind") == "animated_prop"
            and proof.get("game_id") == GAME and proof.get("build_id") == BUILD
            and proof.get("status") == scope.get("status") == "PREVIEW"
            and proof.get("ready") is proof.get("runtime_verified") is scope.get("runtime_verified") is False
            and scope.get("kind") == "animated_prop" and row["key"] == row["renderer_id"]
            and scope.get("receipt_sha256") == row["source_receipt_sha256"]
            and row["sha256"] == proof["sha256"] == scope.get("sha256")
            and row["size_bytes"] == proof["size_bytes"] == scope.get("size_bytes")
            and proof["direct_ids"] == scope["direct_ids"] == ids
            and ids["renderer"] == [row["renderer_id"]] and ids["clip"] == [row["clip_id"]]
            and maps == proof["material_maps"] == row["packed"]
            and proof["source_asset_browser"] is True, "wrong animated prop source or artifact")
    instants, vertices = len(clip["times"]),len(views[0]["positions"])
    channels = sum(b["width"] for b in clip["bindings"])
    require(channels > 0 and proof["source_report"] == witness and witness.get("schema") == "gdatb.rigid-prop-source-witness.v1"
            and witness.get("runtime_verified") is False and witness["source_files"] == 77
            and witness["packet_sha256"] == proof["source_packet_sha256"]
            and witness["animator_id"] == ids["animator"][0] and witness["renderer_id"] == row["renderer_id"]
            and witness["clip_id"] == row["clip_id"] and witness["source_instants"] == instants
            and witness["vertices"] == vertices and witness["scalar_comparisons"] == channels*instants
            and witness["hierarchy_sha256"] == digest(native["nodes"])
            and witness["binding_sha256"] == digest(clip["bindings"])
            and witness["packed_map_deltas"] == {k:[0,0,0,0] for k in maps}, "source prop witness changed")
    for stage in ("reopen","append"):
        o = proof["checks"][stage]
        require(o["source_frames"] == instants and o["scalar_checks"] == channels*instants
                and o["vertex_checks"] == vertices*instants and o["slots"] == 1 and o["curves"] == channels
                and o["authored_keys"] > 0 and 1 < o["distinct_evaluated_states"] <= instants
                and o["source_action"]["source_clip"] == row["clip_id"]
                and o["packed"] == len(maps) and 0 <= o["max_world"] < 2e-5
                and 0 <= o["max_corner_normal"] <= 2e-4, "prop motion readback is incomplete")
    color = proof["swatches"]
    require(proof["checks"]["append"].get("removed_source_before_playback") is True
            and color["backface_culled"] is True and color["renderer"] == row["renderer_id"]
            and color["material"] == ids["material"][0]
            and color["base"] == len(views[0]["faces"]) == color["emission"]
            and 0 <= color["base_error"] < 1e-5 and 0 <= color["emission_error"] < 1e-5,
            "missing source prop material or fresh Append evidence")
    return native


def _source_receipt(root, row, proof, texture_rows):
    require(proof.get("sha256") == row["sha256"] and proof.get("runtime_verified") is False,
            "unmatched source receipt")
    if row["kind"] == "object":
        from .library_gate import validate_producer
        from .static_packets import binding
        from adapters.blender.proof_static import check_packet
        manifest = _relative(root,row["packet_manifest"])
        require(manifest.name == "manifest.json" and _sha(manifest) == proof.get("manifest_sha256"),
                "changed native packet")
        case = _json(_relative(root,row["job"]),row["job_sha256"])
        require(case["variant_id"] == row["key"] and case["mesh_id"] == row["mesh_id"], "wrong object key")
        checked = check_packet(manifest.parent)
        native_row = binding(checked, case)
        from .texture_v2 import packet_roles
        roles = packet_roles(checked,manifest.parent,texture_rows)
        require(row["packed"] == {r["texture_id"]:r["sha256"] for r in roles},
                "wrong packet textures")
        rgb = _json(_relative(root,row["color"]),row["color_sha256"])
        validate_producer(case | native_row | {"sha256":row["sha256"]},proof,rgb)
    elif row["kind"] == "animated_prop":
        prop_evidence(root,row,proof)
    elif row["kind"] == "actor":
        from .rig_complete import validate_report
        validate_report(proof)
        require(row["key"] == proof["renderer_id"] and proof.get("status") == "PREVIEW"
                and set(row["packed"]) == set(proof["direct_ids"]["texture"])
                and actor_packed(proof) == row["packed"],
                "wrong actor bindings")
    else:
        if proof.get("schema") == "gdatb.offline.partial-scene-receipt.v1":
            scene_evidence(root,row,proof)
        else:
            require(proof.get("schema") == "gdatb.scene_preview.v1", "unknown partial map proof")
        require(proof.get("game_id") == GAME and proof.get("build_id") == BUILD
                and row["key"] == proof["scene_id"] and proof.get("status") == "PREVIEW"
                and proof.get("full_scene") is False and row["scene_total"] == proof["scene_total"]
                and row["placed"] == proof["placed"] and
                [_placement(p) for p in row["placements"]] == [_placement(p) for p in proof["placements"]]
                and proof["checks"]["reopen"]["packed_sha256"] == row["packed"]
                and proof["checks"]["append"]["packed_sha256"] == row["packed"],
                "wrong scene bindings")


def write_index(path, value):
    """Persist one exact checkpoint without overwriting any earlier index."""
    path = Path(path)
    payload = (json.dumps(value,sort_keys=True,ensure_ascii=False,allow_nan=False,separators=(",",":"))
               + "\n").encode("utf-8")
    require(shutil.disk_usage(path.parent).free >= DISK_RESERVE + len(payload),
            "insufficient space above the 420 MiB PREVIEW checkpoint reserve")
    with tempfile.TemporaryDirectory(prefix=".preview-checkpoint-",dir=path.parent) as temp:
        source = Path(temp)/"index.json"
        with source.open("xb") as out:
            out.write(payload)
            out.flush()
            os.fsync(out.fileno())
        os.link(source,path)
    fd = os.open(path.parent,os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", required=True, type=Path)
    parser.add_argument("--baseline-sha256", required=True)
    parser.add_argument("--census", required=True, type=Path)
    parser.add_argument("--census-sha256", required=True)
    parser.add_argument("--batch", type=Path, action="append", default=[])
    parser.add_argument("--previous-index", type=Path)
    parser.add_argument("--previous-sha256")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    from .texture_v2 import validate_census
    census = _json(args.census,args.census_sha256)
    validate_census(census,complete=True)
    textures = {r["texture_id"]:r for r in census["rows"] if r["status"] == "DECODED"}
    canonical = {key:r["descriptor"]["sha256"] for key,r in textures.items()}
    base = _json(args.baseline,args.baseline_sha256)
    require(base.get("schema") == BASELINE and base.get("game_id") == GAME and base.get("build_id") == BUILD
            and base.get("status") == "PREVIEW" and base.get("runtime_verified") is False,
            "foreign baseline")
    additions = [row for path in args.batch for row in _batch(path,textures)]
    provenance = dict(baseline_sha256=args.baseline_sha256,census_sha256=args.census_sha256)
    require(bool(args.previous_index) == bool(args.previous_sha256), "previous checkpoint needs its digest")
    batch_sha = [_sha(f) for f in args.batch]
    if args.previous_index:
        prev = _json(args.previous_index,args.previous_sha256)
        require(prev.get("schema") == INDEX and prev.get("game_id") == GAME and prev.get("build_id") == BUILD
                and prev.get("runtime_verified") is False and prev.get("complete") is False
                and prev.get("ready") == 0 and all(prev.get(k) == v for k,v in provenance.items())
                and prev["totals"]["baseline_files"] == len(base["rows"]), "different checkpoint provenance")
        index = combine(prev["rows"],additions,canonical,history=prev["map_history"],
                        baseline_count=len(base["rows"]))
        index["previous_index_sha256"] = args.previous_sha256
        batch_sha = prev["batch_sha256"] + batch_sha
    else:
        index = combine(base["rows"],additions,canonical)
    index.update(provenance,batch_sha256=batch_sha)
    write_index(args.output,index)
    print(json.dumps(index["totals"],sort_keys=True))


if __name__ == "__main__":
    main()
