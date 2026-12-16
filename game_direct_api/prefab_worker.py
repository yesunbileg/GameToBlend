"""Standalone, source-pinned prefab handoff. Never enters the scene census."""
from pathlib import Path
import os
import stat
import subprocess
import sys
import tempfile

from . import dots, library_gate as gate, static_packets
from .dots import require
from .dots_v2 import digest

RECIPE = "object-local-prefab.1"


def _private(private,source):
    private = static_packets._directory(Path(private))
    source = Path(source).resolve()
    st = private.stat()
    require(source not in (private,*private.parents) and private not in source.parents
            and st.st_uid == os.getuid() and stat.S_IMODE(st.st_mode) == 0o700
            and not any(private.iterdir()), "new empty private prefab directory required")
    return private


def prefab_case(checked):
    """Bind the already parsed graph to exactly one independently selected prefab."""
    from adapters.blender import batch_census as census, proof_static as proof
    meta, graph = checked["manifest"], checked["selection"]
    owner = graph["root"]
    require(meta.get("source_scope") == "prefab" and meta["schema"] == "gdatb.static.v1"
            and owner["type"] == "prefab" and meta["game"] == gate.GAME and meta["build"] == gate.BUILD,
            "not an isolated, pinned prefab")
    identity = census._stable_asset(meta,owner)
    ids, _, material, shader = proof._graph(meta,graph,allow_emission=False)
    ids.update(material_id=material["id"],shader_id=shader["id"])
    require(ids == proof.PREFAB_IDS and identity == ids["owner_id"], "wrong prefab closure")
    visual = census._visual_proof(graph,ids,shader)
    require(visual["transform"]["parents"] == [], "parented prefab")
    vid = digest(["gdatb-static-object-local-v2",meta["build"],visual["dependency_sha256"]])
    return dict(ids,**visual,scope="isolated_prefab",source_scope="prefab",representative_owner_id=identity,
                owner_sha256=owner["sha256"],member=owner["member"],name=owner["name"],
                path_id=owner["path_id"],instances=1,variant_id=vid)


def _witness(h):
    from adapters.blender.proof_static import PREFAB_IDS as pinned
    from .scene_hierarchy import verify_static_hierarchy
    require(h.get("source_scope") == "prefab" and h["game_id"] == gate.GAME and h["build_id"] == gate.BUILD
            and h["shader_id"] == pinned["shader_id"] and h["texture_id"] == pinned["texture_id"]
            and verify_static_hierarchy(h,owner_id=pinned["owner_id"],renderer_id=pinned["renderer_id"],
                                        mesh_id=pinned["mesh_id"],material_ids=[pinned["material_id"]]),
            "incomplete or foreign prefab witness")
    return gate.hex_id(h["witness_sha256"])


def checked_case(checked,h):
    case = prefab_case(checked)
    case.update(hierarchy_sha256=_witness(h))
    root,transform = h["root"],case["transform"]
    require(root["instance_id"] == transform["id"] and root["path_id"] == transform["path_id"]
            and root["owner_path_id"] == case["path_id"] and root["owner_sha256"] == case["owner_sha256"]
            and h["renderer_path_id"] == case["renderer_path_id"] and h["member"] == case["member"]
            and h["source_sha256"] == case["source_sha256"] and root["parent_id"] is None
            and all(gate.encode(root[k]) == gate.encode(transform[k]) for k in ("position","rotation","scale")),
            "changed root or renderer membership")
    meta = checked["manifest"]
    mesh,material,shader,texture = case["dependencies"]
    image = h["texture"]
    require(h["mesh_channels"]["mesh_sha256"] == mesh[3] and h["material_sha256"] == material[3]
            and h["shader_sha256"] == shader[3] and image["sha256"] == texture[3]
            and h["mesh_channels"]["vertices"] == meta["mesh"]["vertices"]
            and all(image[k] == meta["texture"][k] for k in
                    ("payload_sha256","format","color_space","width","height")),
            "wrong prefab mesh, shader or source texture")
    return case


def _readback(result,h,texture_sha):
    from adapters.blender.proof_static import check_packet
    record = gate.document(result,"prefab.json")
    row,receipt = record["worker"],record["worker_receipt"]
    for item in (row,receipt):
        dots.validate(item,gate.BUILD)
        require(item["source_scope"] == "prefab" and item["recipe_version"] == RECIPE
                and item["instances"] == 1 and gate.worker_state(item) == "PREVIEW",
                "wrong prefab worker scope")
    require(receipt["schema"] == "gdatb.receipt.v1" and row["schema"] == "gdatb.result.v1"
            and receipt == dict(row,schema="gdatb.receipt.v1",checks=receipt["checks"]),
            "mismatched prefab worker receipt")
    vid = gate.hex_id(row["variant_id"])
    packet = result/"static-packets"/vid
    case = checked_case(check_packet(packet),h)
    require(all(row[key] == case[key] for key in static_packets.FIELDS)
            and gate.encode(case) == gate.encode(record["case"]), "wrong prefab source binding")
    from adapters.blender.material_ready import verify_prefab_color
    _,proof,rgb = gate.preview(result,row)
    verify_prefab_color(rgb,proof["triangles"])
    outcome,recipe = record["outcome"],record["recipe"]
    require(recipe["recipe_version"] == RECIPE and recipe["texture_census_sha256"] == texture_sha
            and proof.get("source_scope") == "prefab" and row["sha256"] == outcome["artifact_sha256"]
            and proof["manifest_sha256"] == outcome["native_manifest_sha256"]
            and all(row[k] == outcome[k] for k in ("receipt_sha256","rgb_sha256")),
            "unbound prefab proof")
    exchange = static_packets.packet_proof(packet,case,outcome,recipe)
    require(gate.encode(exchange) == gate.encode(record["exchange"])
            and receipt["checks"]["packet_job_sha256"] == exchange["receipt"]["job_sha256"],
            "changed prefab exchange")
    return [(row,case,receipt,exchange)]


def build_prefabs(*,source,binary,blender,private,hierarchy,texture_report):
    """One eligible root in this pinned build. The caller accounts for the ten null maps."""
    from adapters.blender.export_static import publish
    from adapters.blender.proof_static import PREFAB_IDS as pinned
    source = Path(source).resolve(strict=True)
    private = _private(Path(private).absolute(),source)
    owner = pinned["owner_id"]
    require(len(hierarchy) == 11 and [k for k,h in hierarchy.items() if h["texture_id"] is not None] == [owner],
            "unexpected textured prefab census")
    h = hierarchy[owner]
    _witness(h)
    texture_report = Path(texture_report).absolute()
    texture_sha = gate.file_hash(texture_report)
    require(len(gate.verify_source(source)) == 77, "incomplete pinned source")
    with tempfile.TemporaryDirectory(dir=private,prefix=".prepare-") as temp:
        temp = Path(temp)
        witness = temp/"witness.json"
        witness.write_bytes(gate.encode(h))
        target = temp/"result"
        script = gate.ROOT/"examples"/"auto_export"/"prefab_export.py"
        args = [sys.executable,"-B",script,source,Path(binary).resolve(strict=True),Path(blender).resolve(strict=True),
                witness,texture_report,target]
        subprocess.run(args,check=True,timeout=600,cwd=gate.ROOT,stdin=subprocess.DEVNULL)
        result = _readback(target,h,texture_sha)
        require(gate.file_hash(texture_report) == texture_sha and len(gate.verify_source(source)) == 77,
                "texture census or source changed during prefab verification")
        for name in ("static-packets","batch","texture-census.json","prefab.json"):
            publish(target/name,private/name)
    return result
