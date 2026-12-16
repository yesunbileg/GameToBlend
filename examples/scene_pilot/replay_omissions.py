"""Replay all 143 V1 budget omissions from the exact V1 selection rule.

Run with python -m examples.scene_pilot.replay_omissions. These are direct
source packet gates, NOT publication, Blender verification or READY claims.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import shutil
import subprocess
import tempfile

from game_direct_api import scene_audit, scene_complete, scene_export, scenes
from game_direct_api.dots import require
from game_direct_api.dots_v2 import digest
from game_direct_api.library_gate import BUILD, document, file_hash, verify_source


def baseline(batch):
    """Verify the sealed all-profile census, not labels or a list of mesh names."""
    from game_direct_api.static_streams import physical, records
    summary = document(batch, "census/summary.json")
    stream = physical(batch/"census/instances.jsonl")
    require(summary["profile"] == "all" and summary["game"] == "wz2" and summary["build"] == BUILD
            and summary["coverage_complete"] is True and summary["verified_sources"] == 77
            and summary["files"][stream.name] == file_hash(stream), "wrong reference census")
    candidates = []

    def rows():
        for row in records(batch,"census/instances.jsonl"):
            if row["status"] == "CANDIDATE":
                candidates.append(row)
            yield row

    jobs = scene_export.workers.plan(rows(), 117_268, BUILD, require_claims=True)
    require(len(candidates) == 721 and len(jobs) == 179
            and file_hash(stream) == summary["files"][stream.name], "incomplete V1 reference")
    return candidates


def partition(stream, candidates):
    """Check each reference row against the independent scene scan."""
    owners, bindings = {}, set()
    for c in candidates:
        key = scenes.variant(dict(build_id=BUILD,mesh_id=c["mesh_id"],material_ids=[c["material_id"]],
                                  shader_sha256=[c["shader_sha256"]]))
        require(c["owner_id"] not in owners, "duplicate reference alias")
        owners[c["owner_id"]] = key, c
        bindings.add(key)
    require(len(bindings) == 179 and len(owners) == 721, "wrong reference denominator")
    selected, reports, gaps = {}, {}, []
    for scene in stream:
        summary = scene_audit.inspect(scene,bindings,{})
        member = summary["member"]
        require(member not in reports and scene.summary["verified_sources"] == 77, "scene coverage")
        reports[member] = summary
        if member in scene_complete.FIRST:
            selected[member] = []
        for r in scene.placements:
            if missing := scene_complete.missing(r):
                gaps.append(dict(member=member,**missing))
            key = scenes.variant(r)
            if r["owner_id"] in owners:
                binding, case = owners.pop(r["owner_id"])
                require(case["status"] == "CANDIDATE" and case["slot"] == 0, "wrong reference status")
                signature = digest([case["owner_id"],case["renderer_id"],case["owner_path_id"],
                                    case["renderer_path_id"],case["source_sha256"],case["scene"],
                                    case["offset"],case["mesh_id"],[case["material_id"]],case["transform"]])
                scene_complete.verify_alias(scene,r,signature)
                require(binding == key, "wrong reference variant")
            if not scenes.can_project(r,0) or member not in selected:
                continue
            require(r["mesh_id"] in scene.secondary, "secondary UV route changed")
            if key not in bindings:
                selected[member].append(r)
    require(not owners and len(reports) == 50 and len(gaps) == 8
            and sum(r["renderer_count"] for r in reports.values()) == 117_268
            and sum(r["transforms"] for r in reports.values()) == 141_080
            and {k for k,r in reports.items() if not r["renderer_count"]} == {"level0", "level1"},
            "scope incomplete")
    for member, counts in zip(scene_complete.FIRST, ((1762,372,11),(6456,238,132)), strict=True):
        report = reports[member]
        require((report["renderer_count"],report["lod0_packet_rows"],len(selected[member])) == counts,
                "reference omissions differ")
    return reports, gaps, selected


def replay(source,binary,work,selected):
    """One source call for each placement, including repeats of a visual key."""
    receipts = []
    with scene_export.workers.native(binary,source,work,subprocess.DEVNULL) as worker:
        header = worker.line(240)
        require(header["status"] == "INDEX_READY" and header["build"] == BUILD
                and header["verified_sources"] == 77, "wrong worker scope")
        for member in scene_complete.FIRST:
            for r in selected[member]:
                require(shutil.disk_usage(work).free > 128 << 20, "not enough packet scratch space")
                seq, reply = worker.job(r,120)
                path = work / f"{seq:06d}"
                result = {k:r[k] for k in ("member","renderer_id","owner_id","instance_id",
                                              "mesh_id","material_ids","renderer_path_id","path_id")}
                result.update(variant=scenes.variant(r),status=reply["status"],runtime_verified=False)
                if result["status"] == "STATIC_INPUT":
                    packet = scene_export.check_packet(path)
                    sha = file_hash(path/"manifest.json")
                    require(sha == reply["manifest_sha256"] and reply["runtime_verified"] is False
                            and all(packet["manifest"][k] == reply[k] == r[k]
                                    for k in ("renderer_id","owner_id","mesh_id"))
                            and scenes.packet_variant(packet) == result["variant"], "source packet mismatch")
                    result["manifest_sha256"] = sha
                else:
                    require(result["status"] == "HOLD" and not path.exists(), "unrecognized source result")
                    result["reason"] = scene_export.workers.reason(reply["reason"])
                receipts.append(result)
    require(worker.process.returncode == 0 and len({r["renderer_id"] for r in receipts}) == 143,
            "incomplete native worker replay")
    return receipts


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ("source","binary","batch","output"):
        p.add_argument("--"+arg,required=True,type=Path)
    args = p.parse_args()
    for excluded in (scene_export.REPO,args.source,args.batch):
        require(not args.output.resolve().is_relative_to(excluded.resolve()), "use a fresh private output")
    args.output.mkdir(mode=0o700)
    initial = verify_source(args.source)
    candidates = baseline(args.batch)
    reports,gaps,selected = partition(scene_export.native_scenes(args.binary,args.source,None),candidates)
    with tempfile.TemporaryDirectory(dir=args.output) as tmp:
        rows = replay(args.source,args.binary,Path(tmp),selected)
    require(initial == verify_source(args.source), "source altered")
    totals = defaultdict(Counter)
    for row in rows:
        totals[row["member"]][row["status"]] += 1
    scene_export.put(args.output/"report.json",dict(schema="gdatb.scene_replay.v2",build_id=BUILD,
                 scenes=reports,missing=gaps,original_scope=179,results=totals,rows=rows,
                 ready=False,runtime_verified=False,scope="native worker only; no Blender or release claim"))


if __name__ == "__main__":
    main()
