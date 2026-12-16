"""Recheckable, private transfer of exact static packets and all scene aliases.

No scene, hierarchy, lighting, animation or READY claim. A consumer must
exhaust the iterator before committing anything. No paths from a receipt are
used to choose files. The same decoder verifies current and retained packets.
"""
from __future__ import annotations

from collections import Counter
import os
from pathlib import Path
import shutil
import stat
import tempfile

from . import dots, dots_v2, library_gate as gate, static_streams
from .dots import require
from .dots_v2 import digest
from .static_archive import materialized

FIELDS = ("owner_id","renderer_id","mesh_id","material_id","texture_id","shader_id",
          "shader_sha256","source_sha256","dependency_sha256","slot","variant_id")
PROFILE = ("typed_slots","cohort","supplemental_tint","emission_texture_id","ao_texture_id","source_scope")
PLACEMENT = ("scene","offset","owner_id","renderer_id","slot","transform","variant_id",
             "representative_owner_id","dependency_sha256")
SCOPE = "OBJECT_LOCAL_REFERENCE_NOT_PLACED"


def _directory(path):
    require(not path.is_symlink() and path.is_dir() and path.absolute() == path.resolve(strict=True),
            "linked static directory")
    return path


def texture_catalog(batch, recipe):
    expected = recipe.get("texture_census_sha256")
    if expected is None:
        return None
    from .texture_v2 import validate_census
    path = gate.confined(batch, "texture-census.json")
    require(gate.file_hash(path) == gate.hex_id(expected), "changed texture source census")
    data = gate.document(batch, "texture-census.json")
    validate_census(data,complete=True)
    rows = {gate.hex_id(row["texture_id"]): row for row in data["rows"]}
    require(len(rows) == len(data["rows"]) and gate.file_hash(path) == expected,
            "duplicate or changing texture source")
    return rows


def _source(meta, node):
    source = dict(game_id=meta["game"], build_id=meta["build"],
                  **{k:node[k] for k in ("source_sha256","member","path_id")})
    require(dots.asset_id(source) == node["id"], "foreign source object")
    return source


def binding(checked, case):
    """Reconstruct the ordered native dependency chain, not the saved job's copy."""
    from adapters.blender import batch_census as census
    meta, graph = checked["manifest"], checked["selection"]
    owner = graph["root"]
    typed = case.get("typed_slots") is True
    require((meta.get("profile") == "gdatb.static.slots.v1") == typed, "wrong packet profile")
    if case.get("source_scope") == "prefab":
        from .prefab_worker import prefab_case
        row = prefab_case(checked)
    else:
        require("source_scope" not in meta and owner["type"] == "instance", "wrong source scope")
        row = census.instance_row(meta, owner["member"], 0, graph, profile="expanded",
                                  supplemental=typed, supplemental_tint=case.get("supplemental_tint") is True)
        require(row["status"] == "CANDIDATE", "unreviewed representative")
        row["variant_id"] = digest(["gdatb-static-object-local-v2", meta["build"], row["dependency_sha256"]])
    require(all(k in row and k in case and row[k] == case[k] for k in FIELDS)
            and type(case["slot"]) is int and case["slot"] == 0
            and all((k in row) == (k in case) and row.get(k) == case.get(k) for k in PROFILE)
            and all(k not in case or digest(row[k]) == digest(case[k]) for k in
                    ("transform","dependencies","member","owner_path_id","renderer_path_id")),
            "case and native packet disagree")
    return row


def _evidence(path, checked, case, output, recipe, texture_rows):
    meta, graph = checked["manifest"], checked["selection"]
    require(meta["game"] == gate.GAME and meta["build"] == recipe["build"], "foreign packet scope")
    row = binding(checked,case)
    vid = gate.hex_id(row["variant_id"])
    manifest = gate.file_hash(gate.confined(path,"manifest.json"))
    require(manifest == output["native_manifest_sha256"] and output["variant_id"] == vid
            and output["status"] == "PREVIEW" and output["runtime_verified"] is False,
            "wrong static packet/outcome")
    require({p.name for p in path.iterdir()} == {"manifest.json", *meta["files"]},
            "undeclared packet member")
    nodes = {item["id"]: item for item in graph["objects"]}
    deps = []
    for role, ident, file_hash, record_hash in row["dependencies"]:
        node = nodes[ident]
        require(node["source_sha256"] == file_hash, "dependency source changed")
        deps.append(dict(role=role.removesuffix("_id"), id=ident, sha256=record_hash, source=_source(meta,node)))
    roles = []
    if recipe.get("texture_census_sha256"):
        from .texture_v2 import packet_roles
        require(texture_rows is not None, "texture census missing")
        roles = packet_roles(checked,path,texture_rows)
    require("texture_roles" not in output or output["texture_roles"] == roles, "changed texture roles")
    job = dict(schema="gdatb.job.v2",game_id=meta["game"],build_id=meta["build"],kind="static",
               slot=0,recipe_version=recipe["recipe_version"],toolchain=recipe,
               owner=_source(meta,graph["root"]),renderer=_source(meta,nodes[row["renderer_id"]]),
               dependencies=deps,dependency_sha256=digest(deps),shader_sha256=row["shader_sha256"],
               transform=row["transform"],packet_sha256=manifest,
               source_dependency_sha256=row["dependency_sha256"],texture_roles=roles)
    if row.get("source_scope") == "prefab":
        job.update(source_scope="prefab",hierarchy_sha256=gate.hex_id(case["hierarchy_sha256"]))
    signed = dots_v2.validate_job(job,meta["game"],meta["build"])
    receipt = dict(schema="gdatb.receipt.v2",job_sha256=signed,status="PREVIEW",runtime_verified=False,
                   reason="Object-local representative; no runtime or scene-placement claim",
                   sha256=output["artifact_sha256"],evidence=dict(packet=manifest,
                       blender=output["receipt_sha256"],rgb=output["rgb_sha256"]))
    dots_v2.validate(job,receipt,meta["game"],meta["build"])
    return dict(job=job,receipt=receipt)


def packet_proof(path, case, output, recipe, texture_rows=None):
    from adapters.blender.proof_static import check_packet
    path = _directory(Path(path))
    require(path.name == case["variant_id"] and all(p.is_file() and not p.is_symlink()
            and not p.stat().st_mode & 0o222 for p in path.iterdir()), "mutable or foreign packet")
    if texture_rows is None:
        texture_rows = texture_catalog(path.parents[1],recipe)
    proof = _evidence(path,check_packet(path),case,output,recipe,texture_rows)
    require(output.get("packet_job_sha256") == proof["receipt"]["job_sha256"]
            and output.get("packet_receipt_sha256") == digest(proof["receipt"])
            and output.get("texture_roles") == proof["job"]["texture_roles"], "changed packet custody")
    return proof


def _share_keys(meta, case, recipe):
    # Never reuse selection, authored material, manifest, receipts or .blend.
    # Equal pixels in different roles, encodings or ID scopes do not alias.
    shared = {"mesh.obj": ("mesh",case["mesh_id"],meta["mesh"])}
    slot = meta["slots"][0] if case.get("typed_slots") else meta
    for role, key in (("texture","texture_id"),("emission","emission_texture_id"),("ao","ao_texture_id")):
        if key in case:
            filename = slot.get(role+"_file",role+".png")
            require(filename not in shared,"aliased packet roles")
            shared[filename] = (role,case[key],slot[role])
    return {name:digest([recipe,identity,meta["files"][name]]) for name,identity in shared.items()}


class PacketStore:
    """One newly created directory. Inputs must be fresh native files, never a shared cache."""

    def __init__(self, root, recipe, texture_rows=None):
        self.root = _directory(Path(root)) / "static-packets"
        self.root.mkdir(mode=0o700)
        self.recipe = recipe
        self.texture_rows = texture_rows
        self._kept = {}
        self._assets = {}

    def keep(self, path, case, output):
        from adapters.blender.proof_static import check_packet
        path = _directory(Path(path))
        checked = check_packet(path)
        proof = _evidence(path,checked,case,output,self.recipe,self.texture_rows)
        meta = checked["manifest"]
        hashes = dict(meta["files"], **{"manifest.json":output["native_manifest_sha256"]})
        keys = _share_keys(meta,case,self.recipe)
        vid = gate.hex_id(case["variant_id"])
        target = self.root/vid
        require(not os.path.lexists(target) and vid not in self._kept, "duplicate retained packet")
        for name, expected in hashes.items():
            src = gate.confined(path,name)
            st = src.lstat()
            require(stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and gate.file_hash(src) == expected,
                    "linked or changed native input")
        with tempfile.TemporaryDirectory(dir=self.root) as tmp:
            stage = Path(tmp)/vid
            stage.mkdir(mode=0o700)
            for name, expected in hashes.items():
                peer = self._assets.get(keys.get(name))
                src = path/name
                if peer is not None and os.path.lexists(peer):
                    require(gate.file_hash(peer) == expected and not peer.stat().st_mode & 0o222,
                            "changed private peer")
                    src = peer
                else:
                    src.chmod(0o400)
                os.link(src,stage/name,follow_symlinks=False)
                require(gate.file_hash(stage/name) == expected, "changed during retention")
            stage.rename(target)
        self._kept[vid] = target
        self._assets.update({v:target/k for k,v in keys.items()})
        return dict(packet_job_sha256=proof["receipt"]["job_sha256"],
                    packet_receipt_sha256=digest(proof["receipt"]),texture_roles=proof["job"]["texture_roles"])

    def discard(self, case):
        target = self._kept.pop(gate.hex_id(case["variant_id"]),None)
        if target is not None:
            shutil.rmtree(_directory(target))


def _pins(batch, report):
    require(report.get("schema") == "gdatb.batch.v1" and report.get("build_id") == gate.BUILD
            and report.get("runtime_verified") is False and report.get("ready") == 0
            and report.get("verified_sources") == 77 and report["recipe"]["build"] == gate.BUILD
            and report["recipe"].get("retain_packets") is True, "no sealed retained batch")
    for name in ("census/summary.json", "batch/outcome.jsonl", "records.jsonl", "placements.jsonl"):
        require(gate.file_hash(gate.confined(batch,name)) == report["files"][name],
                "changed worker or placement seal")
    census = gate.document(batch,"census/summary.json")
    path = static_streams.physical(batch/"census"/"instances.jsonl")
    require(census["schema"] == "gdatb.census.v1" and census["coverage_complete"] is True
            and census["runtime_verified"] is False and census["build"] == gate.BUILD
            and census["profile"] == report["profile"]
            and gate.file_hash(path) == census["files"][path.name], "missing or altered source references")
    require(gate.document(batch,"summary.json") == report, "changed worker summary")


def _checked_outputs(batch, report):
    directory = _directory(batch/"static-packets")
    recipe = report["recipe"]
    textures = texture_catalog(batch,recipe)
    results = gate.records(batch,"records.jsonl")
    verified, packets = {}, set()
    states = Counter()
    for i,row in enumerate(gate.records(batch,"batch/outcome.jsonl")):
        vid = gate.hex_id(row["variant_id"])
        public = next(results,None)
        require(public and public["schema"] == "gdatb.result.v1" and public["build_id"] == gate.BUILD
                and type(row["ordinal"]) is int and row["ordinal"] == i == public["ordinal"]
                and vid not in verified and public["variant_id"] == vid
                and all(public.get(k) == row.get(k) for k in (*FIELDS,*PROFILE,"instances"))
                and public["runtime_verified"] is False and public["status"] == dots.status(row["status"])
                and public["sha256"] == row.get("artifact_sha256")
                and isinstance(public["reason"],str) and public["reason"].strip(),
                "unbound, missing, or repeated representative")
        dots.validate(public,gate.BUILD)
        state = public["status"]
        require(state != "READY", "worker cannot certify READY")
        states[state] += 1
        path = exchange = None
        if state == "PREVIEW":
            packets.add(vid)
            path = directory/vid
            require(row["asset_path"] == "PREVIEW/"+vid+"/asset.blend"
                    and public["asset_path"] == "batch/"+row["asset_path"], "worker asset path mismatch")
            for name,key in (("receipt.json","receipt_sha256"),("rgb.json","rgb_sha256")):
                file = gate.confined(batch,f"batch/PREVIEW/{vid}/{name}")
                require(gate.file_hash(file) == row[key] == public[key], "changed Blender witness")
            with materialized(batch/"batch",vid,row["artifact_sha256"],case=row):
                pass
            exchange = packet_proof(path,row,row,recipe,textures)
        else:
            require(public.get("asset_path") is None and public.get("sha256") is None
                    and public["reason"] == row["reason"],"non-preview claimed an artifact")
        verified[vid] = (public,path,exchange)
    require(next(results,None) is None and len(verified) == report["unique_variants"]
            and states == report["statuses"] and len(packets) == report["files_verified"]
            and {p.name for p in directory.iterdir()} == packets, "missing or extra packet")
    return verified


def _alias(row, public):
    require(row["member"] == row["scene"] and row["path_id"] == row["owner_path_id"]
            and row["representative_owner_id"] == public["owner_id"]
            and all(public.get(k) == row.get(k) for k in (*FIELDS[2:7],"dependency_sha256","slot",*PROFILE))
            and type(row["slot"]) is int and row["slot"] == 0, "wrong alias representative")
    source = dict(game_id=gate.GAME,build_id=gate.BUILD,member=row["member"],source_sha256=row["source_sha256"])
    for item in ("owner","renderer"):
        require(dots.asset_id(dict(source,path_id=row[item+"_path_id"])) == row[item+"_id"],
                "source reference mismatch")
    transform = row["transform"]
    require(dots.asset_id(dict(source,path_id=transform["path_id"])) == transform["id"],
            "wrong source transform")
    roles = ["mesh_id","material_id","shader_id","texture_id"]
    roles.extend(k for k in ("emission_texture_id","ao_texture_id") if k in row)
    refs = row["dependencies"]
    require(len(refs) == len(roles)
            and all(r[0] == key and len(r) == 4 and r[1] == row[key]
                    and all(gate.hex_id(h) for h in r[1:]) for key,r in zip(roles,refs))
            and refs[2][3] == row["shader_sha256"]
            and digest(["gdatb-slot-v1",0,refs]) == row["dependency_sha256"]
            and digest(["gdatb-static-object-local-v2",gate.BUILD,row["dependency_sha256"]]) == row["variant_id"],
            "changed role order, payload, shader, or local variant")


def verified_static_packets(batch):
    """Yield every candidate placement, including deferrals. No metadata HOLD is a packet."""
    batch = _directory(Path(batch))
    report = gate.document(batch,"summary.json")
    _pins(batch,report)
    verified = _checked_outputs(batch,report)
    placements = gate.records(batch,"placements.jsonl")
    counts, owners = Counter(), set()
    for row in static_streams.records(batch,"census/instances.jsonl"):
        owner = gate.hex_id(row["owner_id"])
        require(owner not in owners and row["status"] in ("HOLD","CANDIDATE"), "duplicate or unknown owner")
        owners.add(owner)
        if row["status"] == "HOLD":
            continue
        vid = gate.hex_id(row["variant_id"])
        require(vid in verified,"no matching representative")
        public,path,exchange = verified[vid]
        _alias(row,public)
        if owner == public["owner_id"]:
            require(counts[vid] == 0 and public["renderer_id"] == row["renderer_id"]
                    and public["source_sha256"] == row["source_sha256"], "wrong representative source")
            if exchange is not None:
                require(digest(exchange["job"]["transform"]) == digest(row["transform"]),
                        "representative transform differs from native input")
        else:
            require(counts[vid] > 0,"alias before its representative")
        counts[vid] += 1
        expected = dict({k:row[k] for k in PLACEMENT},status=public["status"],sha256=public["sha256"],
                        runtime_verified=False,scope=SCOPE)
        require(gate.encode(expected) == gate.encode(next(placements,None)), "changed placement evidence")
        yield dict(row,**expected,reason=public["reason"],owner_sha256=row["sha256"],
                   instances=public["instances"]),path,exchange
    require(len(owners) == report["scene_placements"] and sum(counts.values()) == report["candidate_placements"]
            and counts == {v:q[0]["instances"] for v,q in verified.items()}
            and next(placements,None) is None, "incomplete or extra placement set")
    _pins(batch,report)
