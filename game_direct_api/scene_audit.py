"""Audit a streamed scene-census ledger without asserting exported or runtime coverage."""
from __future__ import annotations
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

from . import dots, scenes
from .dots import require


def rig_matches(row, descriptor):
    """A scene rig cannot be inferred from a prefab or a namesake."""
    d = descriptor
    dots.validate(d, row["build_id"])
    r = d["renderer"]
    require(d["schema"] == "gdatb.rig.v1" and d["scene"] is True and d["runtime_verified"] is False
            and d["game_id"] == row["game_id"] and r["member"] == row["member"]
            and r["source_sha256"] == row["source_sha256"]
            and r["path_id"] == row["renderer_path_id"] and r["class_id"] == row["class_id"] == 137
            and r["id"] == d["renderer_id"] == row["renderer_id"] and d["owner_id"] == row["owner_id"]
            and d["transform_id"] == row["instance_id"] and d["mesh_id"] == row["mesh_id"],
            "rig binding does not describe this renderer")
    return True


def rig_surfaces(scene, descriptor):
    """Match every attachment and ancestor, not just the skinned mesh's owner.

    The rig root's parent is external to the local animation packet. Verify that
    outer chain independently and do not treat rig-local data as map space.
    """
    d = descriptor
    placements = {p["renderer_id"]: p for p in scene.placements}
    primary = d["renderer_id"]
    require(primary in placements and rig_matches(placements[primary], d), "missing skinned renderer")
    actor = {n["id"]: n for n in d["nodes"]}
    root = d["animator_transform_id"]
    require(len(actor) == len(d["nodes"]) and root in actor
            and actor[root]["owner_id"] == d["root"]["id"]
            and actor[root]["parent_id"] is None, "invalid animation root")
    parents = scenes.chain(scene.nodes, root)[1:]
    require([{k:n[k] for k in ("member", "path_id", "position", "rotation", "scale")}
             for n in parents] == d["ancestors"]["parents"]
            and all(n["active_self"] for n in parents)
            and d["ancestors"]["active_in_hierarchy"] is True, "scene ancestors")
    renderer_ids, transforms = set(), set()
    for part in d["surfaces"]:
        ref = part["renderer"]
        key = ref["id"]
        require(key in placements and key not in renderer_ids, "duplicate or unknown attachment")
        renderer_ids.add(key)
        row = placements[key]
        require(row["class_id"] == ref["class_id"] == (137 if key == primary else 23)
                and ref["member"] == row["member"] and ref["source_sha256"] == row["source_sha256"]
                and ref["path_id"] == row["renderer_path_id"]
                and part["owner_id"] == row["owner_id"] and part["transform_id"] == row["instance_id"]
                and part["mesh"]["id"] == row["mesh_id"]
                and [part["material_id"]] == row["material_ids"]
                and part["skinned"] is (key == primary)
                and row["enabled"] and row["active"], "unmatched actor surface")
        for n in scenes.chain(scene.nodes, row["instance_id"]):
            tid = n["instance_id"]
            require(tid in actor, "surface outside declared rig")
            a = actor[tid]
            require(all(a[k] == n[k] for k in ("owner_id", "path_id", "position", "rotation", "scale"))
                    and a["active"] is True and (tid == root or a["parent_id"] == n["parent_id"]),
                    "local rig pose differs from source")
            transforms.add(tid)
            if tid == root:
                break
        else:
            raise ValueError("surface does not descend from animation root")
    require(primary in renderer_ids, "missing rig body")
    return dict(renderer_ids=sorted(renderer_ids), transform_count=len(transforms),
                outer_parents=len(parents), runtime_verified=False)


def inspect(scene, packet_keys, rigs):
    """Count overlaps separately. Binding policy is narrower than reference resolution."""
    s = scene.summary
    rows = scene.placements
    flags = Counter(flag for row in rows for flag in row["flags"])
    broken = sum(any(f.startswith("missing_") for f in r["flags"]) for r in rows)
    inactive = sum(not r["enabled"] or not r["active"] for r in rows)
    require(s["resolved"] + s["missing"] == len(rows) and s["missing"] == broken
            and s["inactive"] == inactive and dict(flags) == s["flags"], "native coverage mismatch")
    strict = [scenes.variant(r) for r in rows if scenes.can_project(r)]
    lod0 = [scenes.variant(r) for r in rows if scenes.can_project(r, 0)]
    bound = [r["renderer_id"] for r in rows if r["renderer_id"] in rigs
             and rig_matches(r, rigs[r["renderer_id"]])]
    attachments = {k: rig_surfaces(scene, rigs[k]) for k in bound if "surfaces" in rigs[k]}
    env = s["environment"]
    maps = [t for group in env["lightmaps"] for t in group if t["path_id"] != "0"]
    skies = [t for t in env["skyboxes"] if t["path_id"] != "0"]
    return dict(member=s["member"], scene_id=s["scene_id"], renderer_count=len(rows),
                owners=s["owners"], transforms=len(scene.nodes), resolved=s["resolved"], missing=broken,
                inactive=inactive, duplicates=s["duplicates"], unsupported=s["unsupported"],
                unowned=s["unowned_renderers"], external_count=len(s["externals"]),
                unresolved_externals=sum("error" in f for f in s["externals"]),
                environment_classes=env["classes"], enabled_lights=env["enabled_lights"],
                lightmap_textures=len(maps), skybox_materials=len(skies),
                missing_lightmaps=sum(x["texture_id"] is None for x in maps),
                missing_skyboxes=sum(x["material_id"] is None for x in skies),
                flags=dict(sorted(flags.items())), rig_bindings=bound, rig_surfaces=attachments,
                strict_candidates=len(strict), lod0_candidates=len(lod0),
                strict_packet_rows=sum(k in packet_keys for k in strict),
                lod0_packet_rows=sum(k in packet_keys for k in lod0),
                strict_packet_variants=len(packet_keys.intersection(strict)),
                lod0_packet_variants=len(packet_keys.intersection(lod0)),
                status="HOLD", runtime_verified=False, ready=False)


def audit(stream, build, packet_keys, rigs):
    coverage, all_rigs, all_variants, strict, flags = [], set(), set(), set(), Counter()
    for scene in scenes.read_scenes(stream, build):
        require(scene.summary["verified_sources"] == 77, "source count")
        report = inspect(scene, packet_keys, rigs)
        all_rigs.update(report["rig_bindings"])
        flags.update(report["flags"])
        coverage.append(report)
        for row in scene.placements:
            if scenes.can_project(row):
                strict.add(scenes.variant(row))
            if scenes.can_project(row, 0):
                all_variants.add(scenes.variant(row))
    totals = {k: sum(c[k] for c in coverage) for k in coverage[0] if type(coverage[0][k]) is int}
    require(len(coverage) == len({x["member"] for x in coverage}) == 50
            and totals["renderer_count"] == 117268, "pinned full-scene denominator changed")
    require(all_rigs == set(rigs), "unmatched scene rig descriptors")
    return dict(schema="gdatb.scene_audit.v1", game_id="wz2", build_id=build, totals=totals,
                strict_unique=len(strict), lod0_unique=len(all_variants), flags=dict(flags),
                packets_supplied=len(packet_keys), packet_variants_matched=len(packet_keys & all_variants),
                rows=coverage, runtime_verified=False, ready=False,
                scope="Reference counts overlap. No export, no runtime or complete scene inferred.")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--build", required=True)
    p.add_argument("--packet-root", type=Path, action="append", default=[])
    p.add_argument("--rig-file", type=Path, help="JSON array from rig-source SOURCE_ROOT all")
    args = p.parse_args()
    keyset = set()
    if args.packet_root:
        from .scene_export import shared_packets
        keyset = set(shared_packets(args.packet_root, None, args.build))
    rigs = {}
    if args.rig_file:
        require(args.rig_file.is_file() and not args.rig_file.is_symlink()
                and args.rig_file.stat().st_size <= 64 << 20, "bounded rig descriptors")
        for record in dots.loads(args.rig_file.read_bytes()):
            dots.validate(record, args.build)
            require(record["schema"] == "gdatb.rig.v1" and type(record["scene"]) is bool, "rig scope")
            if record["scene"]:
                require(record["renderer_id"] not in rigs, "duplicate rig")
                rigs[record["renderer_id"]] = record
    print(json.dumps(audit(sys.stdin.buffer, args.build, keyset, rigs), sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
