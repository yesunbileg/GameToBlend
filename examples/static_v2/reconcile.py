"""Compare pinned V1 static worker evidence to a complete V2 candidate ledger.

Accepts a read-only V1 batch (or its sealed summary + three exchange streams).
Job identity, placement evidence and completed artifact QA are separate counts.
"""
import argparse
from collections import Counter
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
sys.path.insert(0,str(ROOT/"examples"/"auto_export"))
from game_direct_api import dots, library_gate as gate, static_packets
from game_direct_api.dots import require
from game_direct_api.dots_v2 import digest
from verify_parallel import compare

STREAMS = ("records.jsonl","receipts.jsonl","placements.jsonl")
PLACEMENT = ("scene","offset","owner_id","renderer_id","slot","transform","variant_id","dependency_sha256")
VISUAL = ("variant_id","mesh_id","material_id","shader_id","shader_sha256","texture_id",
          "emission_texture_id","slot","dependency_sha256")


def reference(root):
    meta = gate.document(root,"summary.json")
    require(meta["schema"] == "gdatb.batch.v1" and meta["build_id"] == gate.BUILD
            and meta["profile"] == "all" and meta["runtime_verified"] is False and meta["ready"] == 0
            and meta["verified_sources"] == 77 and meta["scene_placements"] == 117268
            and meta["candidate_placements"] == 721 and meta["unique_meshes"] == 178
            and meta["unique_variants"] == meta["files_verified"] == 179
            and meta["statuses"] == {"PREVIEW":179}, "not a sealed 179-static reference")
    pins = {name:meta["files"][name] for name in STREAMS}
    require(all(gate.file_hash(gate.confined(root,n)) == h for n,h in pins.items()),"changed baseline ledger")
    rows, aliases, manifests = {}, {}, {}
    receipts = gate.records(root,STREAMS[1])
    for i,row in enumerate(gate.records(root,STREAMS[0])):
        proof = next(receipts,None)
        dots.validate(row,gate.BUILD)
        dots.validate(proof,gate.BUILD)
        vid = gate.hex_id(row["variant_id"])
        require(vid not in rows and row["schema"] == "gdatb.result.v1" and row["status"] == "PREVIEW"
                and row["ordinal"] == i and proof == dict(row,schema="gdatb.receipt.v1",checks=proof["checks"]),
                "missing or changed baseline recipe")
        rows[vid] = row
        manifests[vid] = gate.hex_id(proof["checks"]["native_manifest_sha256"])
    require(len(rows) == 179 and next(receipts,None) is None, "wrong baseline job count")
    for link in gate.records(root,STREAMS[2]):
        owner, vid = gate.hex_id(link["owner_id"]), gate.hex_id(link["variant_id"])
        require(owner not in aliases and vid in rows and link["status"] == "PREVIEW"
                and link["runtime_verified"] is False and rows[vid]["sha256"] == link["sha256"]
                and rows[vid]["owner_id"] == link["representative_owner_id"]
                and rows[vid]["dependency_sha256"] == link["dependency_sha256"],"changed source alias")
        aliases[owner] = link
    require(len(aliases) == 721 and Counter(item["variant_id"] for item in aliases.values()) ==
            {v:r["instances"] for v,r in rows.items()}, "baseline alias count")
    require(all(gate.file_hash(gate.confined(root,n)) == h for n,h in pins.items())
            and gate.document(root,"summary.json") == meta, "changing baseline")
    return rows,aliases,manifests


def _same(left,right,fields):
    return all((k in left) == (k in right) and digest(left.get(k)) == digest(right.get(k)) for k in fields)


def coverage(prior,batch):
    rows,aliases,manifests = reference(prior)
    original, unchanged, links, mesh_ids = set(), set(), set(), set()
    baseline, extras, extra_ids = Counter(), Counter(), set()
    statuses, inherited = Counter(), Counter()
    matched_packets = 0
    for item,path,proof in static_packets.verified_static_packets(batch):
        owner,vid = item["owner_id"],item["variant_id"]
        if item.get("typed_slots"):
            extra_ids.add(vid)
            extras["placements"] += 1
            extras["variants"] += owner == item["representative_owner_id"]
        else:
            mesh_ids.add(item["mesh_id"])
            baseline["placements"] += 1
            baseline["variants"] += owner == item["representative_owner_id"]
        if owner == item["representative_owner_id"]:
            statuses[item["status"]] += 1
        if owner in aliases:
            require(_same(aliases[owner],item,PLACEMENT),"legacy placement identity or transform changed")
            links.add(owner)
        if vid in rows and item["representative_owner_id"] == owner:
            require(not item.get("typed_slots") and _same(rows[vid],item,VISUAL),"legacy dependencies changed")
            original.add(vid)
            inherited[item["status"]] += 1
            if rows[vid]["owner_id"] == owner:
                unchanged.add(vid)
                if proof is not None:
                    require(manifests[vid] == proof["job"]["packet_sha256"],"legacy native packet changed")
                    matched_packets += 1
    require(links == set(aliases) and original == set(rows) and not extra_ids.intersection(rows),
            "one or more original placements or variants missing")
    require(baseline == {"placements":33472,"variants":1232} and len(mesh_ids) == 1231,
            "expanded baseline changed")
    return dict(reference_placements=len(links),reference_variants=len(original),same_owner=len(unchanged),
                matched_native_previews=matched_packets,reference_current_outcomes=inherited,
                expanded=dict(baseline,distinct_meshes=len(mesh_ids)),supplemental=extras,
                variant_outcomes=statuses,runtime_verified=False)


def replay(cold,warm):
    """Measure semantic QA separately from bitwise reproducibility."""
    from batch_seal import verify
    before,after = verify(cold),verify(warm)
    require(before["recipe"] == after["recipe"] and before["statuses"] == after["statuses"]
            and before["profile"] == after["profile"],"not the same run scope")
    for file in ("jobs.jsonl","census/summary.json"):
        require(before["files"][file] == after["files"][file],"different job/alias source set")
    pairs = gate.records(warm,"placements.jsonl")
    count = 0
    for row in gate.records(cold,"placements.jsonl"):
        other = next(pairs,None)
        require(other is not None and _same(row,other,(*PLACEMENT,"representative_owner_id","scope",
                                                     "runtime_verified","status")),"different placement")
        count += 1
    require(next(pairs,None) is None and count == before["candidate_placements"],"wrong replay denominator")
    def outcomes(path):
        return {r["variant_id"]:r for r in gate.records(path,"batch/outcome.jsonl")}
    checks = compare(cold/"batch",outcomes(cold),warm/"batch",outcomes(warm))
    return dict(checked_placements=count,cache=after["cache"],runtime_verified=False,**checks)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference",type=Path,required=True)
    parser.add_argument("--run",type=Path,required=True)
    parser.add_argument("--warm",type=Path)
    args = parser.parse_args()
    result = coverage(args.reference,args.run)
    if args.warm:
        result["replay"] = replay(args.run,args.warm)
    print(gate.encode(result).decode(),end="")
