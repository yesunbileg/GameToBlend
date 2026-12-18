"""Pinned V2 map coordinator: verified aliases, exact authored pivots, no READY claims."""
from __future__ import annotations

from collections import Counter, defaultdict
import gzip
import hashlib
import json
from pathlib import Path
import tempfile
import time
from typing import NamedTuple

from . import dots, dots_v2, scene_audit, scene_export, scenes
from .dots import require
from .library_gate import BUILD, GAME, encode, file_hash, hex_id
from .scene_hierarchy import prefab_hierarchy, static_hierarchy, verify_static_hierarchy

__all__ = ["build_scenes", "prefab_hierarchy", "static_hierarchy", "verify_static_hierarchy"]
FIRST = ("BuildPlayer-TrainStation", "BuildPlayer-FiveAvenue")
_OMISSION_STATUSES = ("HOLD", "FAILED", "NOT_RUN_BUDGET")


def _transform(scene, row):
    nodes = scenes.chain(scene.nodes, row["instance_id"])
    trs = ("position", "rotation", "scale")
    parents = [{k:n[k] for k in ("member", "path_id", *trs)} for n in nodes[1:]]
    return dict(id=row["instance_id"], path_id=row["transform_path_id"], parents=parents,
                **{k:nodes[0][k] for k in trs})


def _alias_digest(case, *, rejected=False):
    """Keep compact bindings while the next native index is resident."""
    materials = case.get("material_ids", [case.get("material_id")])
    statuses = _OMISSION_STATUSES if rejected else ("PREVIEW",)
    require(case["runtime_verified"] is False and case["status"] in statuses
            and (len(materials) > 1 or type(case["slot"]) is int and case["slot"] == 0),
            "invalid static alias scope")
    return dots_v2.digest([case["owner_id"], case["renderer_id"], case["owner_path_id"],
                           case["renderer_path_id"], case["source_sha256"], case["scene"],
                           case["offset"], case["mesh_id"], materials, case["transform"]])


def verify_alias(scene, row, case):
    """A shared visual key is never per-owner authorization."""
    actual = _alias_digest(case) if isinstance(case, dict) else case
    expected = dots_v2.digest([row["owner_id"], row["renderer_id"], row["path_id"],
                               row["renderer_path_id"], row["source_sha256"], row["member"],
                               row["offset"], row["mesh_id"], row["material_ids"], _transform(scene,row)])
    require(actual == expected, "static alias/renderer source mismatch")


def missing(row):
    """Distinguish genuine null PPtrs and empty arrays from missing externals."""
    if "missing_mesh" in row["flags"]:
        cause = ("null_skinned_mesh" if row["class_id"] == 137 and row["mesh_path_id"] == "0"
                 and row["mesh_file_id"] == 0 else "unresolved_mesh_reference")
    elif "missing_material" in row["flags"]:
        cause = ("empty_material_array" if row["material_ids"] == [] else "unresolved_material_reference")
    elif any(flag.startswith("missing_") for flag in row["flags"]):
        cause = "unresolved_source_reference"
    else:
        return None
    fields = ("owner_id", "renderer_id", "path_id", "renderer_path_id", "renderer_sha256", "class_id",
              "active", "enabled", "mesh_file_id", "mesh_path_id", "mesh_id", "material_file_ids",
              "material_path_ids", "material_ids", "flags")
    return dict(cause=cause, status="HOLD", **{k:row[k] for k in fields})


def _scope(row, path):
    return dict(game_id=row["game_id"], build_id=row["build_id"], member=row["member"],
                source_sha256=row["source_sha256"], path_id=path)


def _public(row):
    keys = ("owner_id", "renderer_id", "instance_id", "parent_id", "mesh_id", "material_ids",
            "variant_id", "category", "script_context", "path_id", "renderer_path_id",
            "transform_path_id", "renderer_sha256", "active", "enabled", "lod", "rig_root_id")
    return dict(owner_path_id=row["path_id"], **{k:row[k] for k in keys if k in row})


def _manifests(plan):
    if "packets" not in plan:
        return plan["manifest_sha256"]
    hashes = {k:v["sha256"] for k,v in plan["packets"].items()}
    for rig in plan.get("rigs", []):
        for rid in rig["renderer_ids"]:
            hashes[scenes.rig_variant(rig, rid)] = rig["packet_sha256"]
    return hashes


def exchange(plan, checks):
    """Reproducible from a final public report alone, including every omission."""
    rows, omitted = plan["placements"], plan["omitted"]
    records = [*rows, *omitted]
    fixed = sum(any(lod["enabled"] and lod["level"] == 0 for lod in r["lod"]) for r in rows)
    require(rows and plan["status"] == "PREVIEW" and plan["runtime_verified"] is False
            and plan.get("ready", False) is False and plan.get("full_scene", False) is False
            and plan["scene_id"] == scenes.scene_id(plan) and type(plan["lod_level"]) is int
            and plan["lod_level"] == 0 and plan.get("fixed_lod0", fixed) == fixed
            and plan.get("placed", len(rows)) == len(rows) and plan["root"] is None
            and plan["outside_scope"] == 0 and plan["selected"] == plan["scene_total"] == len(records)
            and len({r["renderer_id"] for r in records}) == len(records)
            and len({r["owner_id"] for r in records}) == len(records)
            and set(_manifests(plan)) == {r["variant_id"] for r in rows},
            "incomplete map scope or duplicate placement")
    for r in records:
        owner = r.get("owner_path_id", r.get("path_id"))
        require(r.get("path_id", owner) == owner and dots.asset_id(_scope(plan,owner)) == r["owner_id"]
                and dots.asset_id(_scope(plan,r["renderer_path_id"])) == r["renderer_id"]
                and scenes.valid_lod(r["lod"]), "wrong map owner or renderer")
    for r in rows:
        require(r["active"] is True and r["enabled"] is True
                and dots.asset_id(_scope(plan,r["transform_path_id"])) == r["instance_id"]
                and [lod["level"] for lod in r["lod"] if lod["enabled"]] in ([],[0]),
                "wrong map pivot or LOD")
    for r in omitted:
        require(r["status"] in _OMISSION_STATUSES and isinstance(r["reason"], str)
                and r["reason"].strip(), "unaccounted renderer")
    deps = [dict(role="placed_renderer", id=r["renderer_id"],
                 source=_scope(plan,r["renderer_path_id"]), sha256=hex_id(r["renderer_sha256"])) for r in rows]
    rig_rows = {r["renderer_id"]:r for r in rows if "rig_root_id" in r}
    rigs = plan.get("rigs", [])
    require(len(rigs) <= 1 and bool(rig_rows) == bool(rigs), "unbound map rig")
    if rigs:
        rig, = rigs
        require(set(rig_rows) == set(rig["renderer_ids"]) and len(rig_rows) == len(rig["renderer_ids"])
                and len(rig_rows) == len(rig["mesh_ids"]) == len(rig["material_ids"]) == len(rig["shader_ids"])
                and rig["clip_ids"][0] == rig["clip_id"], "actor dependency mismatch")
        for index, key in enumerate(rig["renderer_ids"]):
            row = rig_rows[key]
            require(row["rig_root_id"] == rig["root_id"] and row["mesh_id"] == rig["mesh_ids"][index]
                    and row["material_ids"] == [rig["material_ids"][index]]
                    and row["variant_id"] == scenes.rig_variant(rig, key)
                    and _manifests(plan)[row["variant_id"]] == rig["packet_sha256"], "changed actor link")
    first = rows[0]
    job = dict(schema="gdatb.job.v2", kind="scene", recipe_version="scene-projection-2",
               game_id=plan["game_id"], build_id=plan["build_id"], owner=_scope(plan,first["path_id"]),
               renderer=_scope(plan,first["renderer_path_id"]), slot=None, dependencies=deps,
               dependency_sha256=dots_v2.digest(deps), plan_sha256=hex_id(checks["plan_sha256"]),
               lod_level=plan["lod_level"], scene_id=plan["scene_id"],
               placements_sha256=dots_v2.digest([_public(r) for r in rows]),
               omissions_sha256=dots_v2.digest(omitted), rigs_sha256=dots_v2.digest(rigs),
               manifests_sha256=dots_v2.digest(_manifests(plan)))
    receipt = dict(schema="gdatb.receipt.v2", job_sha256=dots_v2.digest(job), runtime_verified=False,
                   status="PREVIEW", reason="partial authored projection; no runtime, dynamic LOD or lighting",
                   sha256=checks["sha256"], evidence=dict(readback=dots_v2.digest(checks["checks"]),
                                                         plan=checks["plan_sha256"]))
    dots_v2.validate(job, receipt, plan["game_id"], plan["build_id"])
    return dict(job=job,receipt=receipt)


class _Omission(NamedTuple):
    status: str
    reason: str
    metadata: bool
    binding: str


def _metadata_digest(row):
    # Metadata-only HOLDs carry GameObject identity, not a renderer.
    return dots_v2.digest([row["member"], row["source_sha256"], row["owner_id"],
                           row["path_id"], row["offset"]])


def _omission(row, *, metadata):
    require(isinstance(row["reason"], str) and row["reason"].strip(), "missing omission reason")
    if metadata:
        require(row["member"] == row["scene"] and row["status"] == "HOLD","wrong metadata scope")
        binding = _metadata_digest(row)
    else:
        binding = _alias_digest(row,rejected=True)
    return _Omission(row["status"],row["reason"],metadata,binding)


def _packet_bank(batch):
    """Trust the verified worker route, not a scan of packet folders."""
    from .static_packets import verified_static_packets
    from .static_streams import records
    roots, packets, aliases = [], {}, defaultdict(dict)
    for case,path,proof in verified_static_packets(batch):
        owner, member = case["owner_id"], case["scene"]
        require(owner not in aliases[member], "duplicate static alias")
        status = dots.status(case["status"])
        if status != "PREVIEW":
            require(status == case["status"] and status in _OMISSION_STATUSES
                    and path is None and proof is None and case["sha256"] is None,
                    "unexplained static omission")
            aliases[member][owner] = _omission(case,metadata=False)
            continue
        dots_v2.validate(proof["job"],proof["receipt"],GAME,BUILD)
        require(proof["receipt"]["status"] == "PREVIEW" and proof["job"]["kind"] == "static",
                "unverified static packet")
        path = Path(path)
        require(path.is_dir() and not path.is_symlink() and path.resolve().is_relative_to(batch.resolve()),
                "packet outside private batch")
        if path.parent not in roots:
            roots.append(path.parent)
        vid = hex_id(case["variant_id"])
        require(path.name == vid, "changed static packet root")
        if vid not in packets:
            packet = scene_export.check_packet(path)
            key = scenes.packet_variant(packet)
            manifest = packet["manifest"]
            require(manifest["build"] == BUILD and manifest["game"] == GAME
                    and manifest["owner_id"] == case["representative_owner_id"], "foreign static packet")
            meta = dict(leaf=vid,scene_binding=key,group=roots.index(path.parent),
                        sha256=file_hash(path/"manifest.json"),proof_sha256=dots_v2.digest(proof))
            packets[vid] = key,meta
        key,meta = packets[vid]
        require(meta["group"] == roots.index(path.parent), "variant appears under two packet roots")
        aliases[member][owner] = (_alias_digest(case),key,meta)
    for item in records(batch,"census/instances.jsonl"):
        if item["status"] == "HOLD":
            owner, member = item["owner_id"], item["scene"]
            require(owner not in aliases[member], "duplicate static HOLD")
            aliases[member][owner] = _omission(item,metadata=True)
    return roots,aliases


def _plan(scene, aliases):
    found, excluded = {}, {}
    for row in scene.placements:
        result = aliases.pop(row["owner_id"],None)
        require(result is not None, "no upstream outcome for source owner")
        if isinstance(result,_Omission):
            if result.metadata:
                require(result.binding == _metadata_digest(row), "wrong metadata placement")
            else:
                verify_alias(scene,row,result.binding)
            excluded[row["renderer_id"]] = result.status,result.reason
        else:
            case,key,meta = result
            verify_alias(scene,row,case)
            require(key == scenes.variant(row), "wrong shader or slot set in checked packet")
            require(found.setdefault(key,meta) == meta, "ambiguous material recipe for placement")
    require(not aliases, "unknown static aliases in scene")
    return scenes.project(scene,None,0,found,{},typed=True,by_renderer=excluded)


def attach_rig(scene, plan, descriptor, packet_sha256):
    """Attach only a verified, scene-native actor from its own exact PPtrs."""
    d = descriptor
    matched = scene_audit.rig_surfaces(scene,d)
    root = d["animator_transform_id"]
    renderer_ids = [p["renderer"]["id"] for p in d["surfaces"]]
    require(not plan.get("rigs") and not plan.get("actor_nodes"), "duplicate or unsupported second rig")
    require(set(matched["renderer_ids"]) == set(renderer_ids)
            and set(renderer_ids) <= {o["renderer_id"] for o in plan["omitted"]},
            "rig renderer repeated or not selected")
    require(not set(plan["nodes"]).intersection(n["id"] for n in d["nodes"]),
            "duplicate rig pivot in static projection")
    path = scenes.chain(scene.nodes, root)
    actor = dict(root_id=root, parent_id=path[0]["parent_id"], renderer_ids=renderer_ids,
                 avatar_id=d["avatar"]["id"], clip_id=d["clip"]["source"]["id"],
                 mesh_ids=[p["mesh"]["id"] for p in d["surfaces"]],
                 material_ids=[p["material_id"] for p in d["surfaces"]],
                 shader_ids=[d["materials"][p["material_id"]]["shader"]["id"] for p in d["surfaces"]],
                 controller_id=(d["controller"].get("override") or d["controller"]["source"])["id"],
                 clip_ids=[c["source"]["id"] for c in (d["clip"], *d.get("additional_clips", []))],
                 packet_sha256=hex_id(packet_sha256), descriptor_sha256=dots_v2.digest(d))
    rows = {p["renderer_id"]: p for p in scene.placements}
    for key in renderer_ids:
        row = rows[key]
        require([group["level"] for group in row["lod"] if group["enabled"]] in ([],[0])
                and row["renderer_sha256"] == next(p["renderer"]["sha256"] for p in d["surfaces"]
                                                    if p["renderer"]["id"] == key), "wrong rig LOD or bytes")
    for n in reversed(path[1:]):
        plan["nodes"][n["instance_id"]] = n
    plan["actor_nodes"], plan["rigs"], plan["actors"] = {}, [actor], [d]
    for key in renderer_ids:
        row = rows[key]
        for node in scenes.chain(scene.nodes,row["instance_id"]):
            plan["actor_nodes"][node["instance_id"]] = node
            if node["instance_id"] == root:
                break
        plan["placements"].append(dict(row,category="Characters",rig_root_id=root,
                                       variant_id=scenes.rig_variant(actor,key)))
    plan["omitted"] = [p for p in plan["omitted"] if p["renderer_id"] not in renderer_ids]
    plan["status"] = "PREVIEW"


def _scene_rigs(rig_reports):
    """Never match an actor from a prefab or from a similarly named asset."""
    from adapters.blender.rig_contract import read_packet
    from .rig_complete import validate_report
    actors = {}
    for path in rig_reports:
        path = Path(path)
        require(path.is_file() and not path.is_symlink() and path.stat().st_size <= 16 << 20,
                "expected bounded rig report")
        reports = dots.loads(path.read_bytes())
        candidates = None
        for report in reports:
            validate_report(report)
            place = report["placement"]
            if not place["scene"]:
                continue
            require(report["recipe_version"] == "rig-local-2" and report["status"] == "PREVIEW"
                    and report["runtime_verified"] is False and report["build_id"] == BUILD,
                    "unverified rig producer")
            if candidates is None:
                native = path.parent.parent / "input.json"
                sha = file_hash(native)
                candidates = read_packet(native, sha)
            descriptor, = [d for d in candidates if d["scene"] and d["renderer_id"] == report["renderer_id"]
                           and d["clip"]["source"]["id"] == report["source_take"]]
            member = descriptor["root"]["member"]
            direct = report["direct_ids"]
            raw = json.dumps(descriptor, sort_keys=True, separators=(",", ":")).encode()
            require(hashlib.sha256(raw).hexdigest() == report["dependency_sha256"], "altered rig packet")
            require(member not in actors and direct["root"] == [descriptor["animator_transform_id"]]
                    and direct["renderer"] == [s["renderer"]["id"] for s in descriptor["surfaces"]]
                    and direct["clip"] == [c["source"]["id"] for c in
                                            (descriptor["clip"], *descriptor.get("additional_clips", []))]
                    and direct["avatar"] == [descriptor["avatar"]["id"]],
                    "ambiguous rig root, surfaces or clip")
            actors[member] = (descriptor, sha, place.get("center_offset", [0,0,0]))
    return actors


def _join_actor(scene, plan, descriptor, sha, center_offset):
    if not any(center_offset):
        attach_rig(scene, plan, descriptor, sha)
        return
    # The standalone actor needs a local origin compensation. Never silently
    # reproduce it in a map, nor infer world-space precision from local QA.
    matched = scene_audit.rig_surfaces(scene, descriptor)
    targets = set(matched["renderer_ids"])
    require(targets <= {o["renderer_id"] for o in plan["omitted"]}, "actor overlaps static map")
    for row in plan["omitted"]:
        if row["renderer_id"] in targets:
            row.update(status="HOLD", reason="scene_world_precision_requires_standalone_offset")


def _report(plan, check):
    rows = [_public(r) for r in plan["placements"]]
    fields = ("game_id","build_id","scene_id","source_sha256","member","root","lod_level",
              "status","runtime_verified","selected","scene_total","outside_scope","omitted")
    report = {k:plan[k] for k in fields}
    report.update(check, schema="gdatb.scene_preview.v1", ready=False, full_scene=False, placed=len(rows),
                  placements=rows, rigs=plan.get("rigs",[]), variants=len(_manifests(plan)),
                  categories=dict(Counter(r["category"] for r in rows)),
                  omissions=dict(Counter(r["status"] for r in plan["omitted"])),
                  manifest_sha256=_manifests(plan), fixed_lod0=sum(
                      any(v["enabled"] and v["level"] == 0 for v in r["lod"]) for r in rows),
                  scope="Partial map only. Explicit authored fixed LOD 0 where indicated. "
                        "No dynamic LOD, scripts, renderer-free runtime or lighting reconstruction.")
    if rows:
        report["exchange"] = exchange(plan, check)
        require(report["exchange"] == exchange(report, report), "map exchange is not reproducible")
    return report


def _spool(source, binary, batch, rig_reports, scratch):
    """Close the native index before running Blender. Keep one raw scene at a time."""
    roots, aliases = _packet_bank(batch)
    rigs = _scene_rigs(rig_reports) if rig_reports else {}
    index = {}
    for scene in scene_export.native_scenes(binary, source, None):
        member = scene.summary["member"]
        require(member not in index and scene.summary["build_id"] == BUILD
                and scene.summary["game_id"] == GAME, "wrong scene corpus")
        audit = scene_audit.inspect(scene, set(), {})
        gaps = [detail for r in scene.placements if (detail := missing(r))]
        require(len(gaps) == audit["missing"], "missing dependency not traced")
        plan = _plan(scene, aliases.pop(member, {}))
        if member in rigs:
            _join_actor(scene, plan, *rigs.pop(member))
        # Keep failed renderers visible in the ledger, never as placed geometry.
        # The final complete-library gate still rejects any FAILED outcome.
        destination = scratch / audit["scene_id"]
        with gzip.open(destination, "xb", compresslevel=1) as handle:
            handle.write(encode(plan))
        index[member] = {k:audit[k] for k in (
            "member", "scene_id", "renderer_count", "transforms", "resolved", "missing",
            "inactive", "duplicates", "unsupported", "unowned", "external_count", "unresolved_externals",
            "environment_classes", "enabled_lights", "lightmap_textures", "skybox_materials")}
        index[member].update(source_sha256=scene.summary["source_sha256"],missing_dependencies=gaps,
                             plan_file_sha256=file_hash(destination))
    require(not aliases and not rigs, "orphan static or rig placement")
    require(len(index) == 50 and sum(r["renderer_count"] for r in index.values()) == 117_268
            and sum(r["transforms"] for r in index.values()) == 141_080
            and {k for k,v in index.items() if not v["renderer_count"]} == {"level0", "level1"},
            "pinned scene coverage changed")
    return roots, index


def _emit_ledger(handle, report, seen):
    fields = ("owner_id", "renderer_id", "owner_path_id", "transform_path_id",
              "renderer_path_id", "active", "enabled", "lod")
    scope = {key:report[key] for key in ("game_id","build_id","member","scene_id","source_sha256")}
    for row in [*report["placements"], *report["omitted"]]:
        require(row["renderer_id"] not in seen, "renderer counted twice")
        seen.add(row["renderer_id"])
        entry = {k:row[k] for k in fields}
        entry.update(scope, status=row.get("status", "PREVIEW"), variant_id=row.get("variant_id"),
                     reason=row.get("reason", "verified authored placement; map incomplete"))
        handle.write(encode(entry))


def _build_one(blender, roots, directory, scratch, info):
    started = time.monotonic()
    path = scratch / info["scene_id"]
    require(file_hash(path) == info.pop("plan_file_sha256"), "staged map changed")
    with gzip.open(path, "rb") as handle:
        raw = handle.read((64 << 20) + 1)
        require(len(raw) <= 64 << 20, "map plan cap")
        plan = dots.loads(raw)
    del raw
    directory.mkdir(mode=0o700)
    if plan["placements"]:
        with tempfile.TemporaryDirectory(dir=scratch) as tmp:
            check = scene_export.render(blender, scenes.validate_plan(plan), roots, Path(tmp), directory)
    else:
        check = dict(sha256=None,asset_path=None,checks={},collection=None,blender=None)
    report = _report(plan, check)
    path = directory / "report.json"
    scene_export.put(path, report)
    info.update(status=report["status"], placed=report["placed"], sha256=report["sha256"],
                collection=report["collection"], omissions=report["omissions"],
                reasons=dict(Counter(p["reason"] for p in report["omitted"])),
                reason=("renderer-free member" if not report["scene_total"] else
                        "incomplete map" if report["placed"] else "no verified placement"),
                fixed_lod0=report["fixed_lod0"], manifest_count=report["variants"],
                repeated_links=report["placed"]-report["variants"], report_sha256=file_hash(path),
                seconds=round(time.monotonic()-started, 4))
    return report


def build_scenes(*, source, binary, blender, batch, private, rig_reports, scratch_root=None):
    """Return verified nonempty PREVIEW paths; include every member in accounting."""
    private, source, batch = map(Path, (private, source, batch))
    require(private.is_dir() and not private.is_symlink() and not any(private.iterdir())
            and not any(private.resolve().is_relative_to(p.resolve())
                        for p in (source, batch, scene_export.REPO)), "fresh private map root required")
    scratch_root = private if scratch_root is None else Path(scratch_root)
    require(scratch_root.is_dir() and not scratch_root.is_symlink()
            and not any(scratch_root.resolve().is_relative_to(p.resolve())
                        for p in (source, batch, scene_export.REPO)), "unsafe map scratch parent")
    directory = private / "scenes"
    directory.mkdir(mode=0o700)
    paths, summaries, seen, variants = [], [], set(), set()
    statuses = Counter(dict(PREVIEW=0,HOLD=0,FAILED=0,NOT_RUN_BUDGET=0))
    ledger = directory / "placements.jsonl.gz"
    started = time.monotonic()
    with tempfile.TemporaryDirectory(dir=scratch_root) as temp:
        scratch = Path(temp)
        roots, index = _spool(source,binary,batch,rig_reports,scratch)
        with gzip.GzipFile(filename=str(ledger), mode="xb", compresslevel=1, mtime=0) as stream:
            for member in (*FIRST, *sorted(set(index)-set(FIRST))):
                info = index[member]
                folder = directory / info["scene_id"]
                report = _build_one(blender,roots,folder,scratch,info)
                _emit_ledger(stream,report,seen)
                if report["placed"]:
                    paths.append(folder/"report.json")
                statuses["PREVIEW"] += report["placed"]
                statuses.update(report["omissions"])
                variants.update(report["manifest_sha256"])
                summaries.append(info)
    require(statuses.total() == len(seen) == 117_268, "incomplete map placement ledger")
    summary = dict(schema="gdatb.scene_census.v2",game_id=GAME,build_id=BUILD,scenes=summaries,
                   placements=len(seen),transforms=sum(r["transforms"] for r in summaries),
                   placed=statuses["PREVIEW"],omitted=len(seen)-statuses["PREVIEW"],
                   variants=len(variants),repeated_links=statuses["PREVIEW"]-len(variants),
                   status_counts=dict(statuses),ready=0,runtime_verified=False,
                   ledger_sha256=file_hash(ledger),seconds=round(time.monotonic()-started,4))
    scene_export.put(directory/"summary.json",summary)
    return paths
