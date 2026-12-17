"""Bounded source-only baked color atlas diagnostic; never READY or a full map."""
import argparse
import hashlib
import os
import math
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from . import dots, scenes
from .dots import require
from .scene_export import REPO, check_packet, file_sha, native_scenes, put, qa_privacy
from adapters.blender.export_static import publish

MAX_RENDERERS = 2
MAX_EXR_BYTES = 129 << 20
STAGE_RESERVE = 80 << 20
# At most one complete uncompressed atlas in scratch. The verified artifact
# is a Blender compressed save, not a second loose copy of the atlas.


def checked_st(values):
    require(isinstance(values, list) and len(values) == 4
            and all(type(x) in (int, float) and math.isfinite(x) for x in values),
            "baked lightmap scale/offset must be finite xyzw")
    sx, sy, ox, oy = values
    require(0 < sx <= 1 and 0 < sy <= 1 and 0 <= ox <= 1 - sx and 0 <= oy <= 1 - sy,
            "baked lightmap chart outside atlas")
    return sx, sy, ox, oy


def pair_plan(scene, requested):
    require(0 < len(requested) <= MAX_RENDERERS and len(set(requested)) == len(requested)
            and all(re.fullmatch(r"-?[1-9][0-9]{0,18}", path) for path in requested),
            "request one or two exact renderer PathIDs")
    env = scene.summary["environment"]
    require(env["classes"].get("lightmap_settings") == 1, "exact LightmapSettings required")
    available = {r["renderer_path_id"]: r for r in scene.placements}
    planned = []
    pivot = {}
    for path in requested:
        row = available.get(path)
        require(row is not None, "renderer absent from exact scene")
        require(row["flags"] == ["lightmap"] and row["lod"] == []
                and row["lightmap_indexes"][1] == 65535 and len(row["material_ids"]) == 1
                and scenes.can_project(dict(row, flags=[], lightmap_indexes=[65535, 65535]), 0, typed=True),
                "only typed, unbatched, single-slot color-atlas placement is supported")
        index = row["lightmap_indexes"][0]
        require(type(index) is int and 0 <= index < len(env["lightmaps"]), "baked atlas index")
        color, direction, shadowmask = env["lightmaps"][index]
        require(all(item["file_id"] == 0 and item["path_id"] == "0" and item["texture_id"] is None for item in (direction, shadowmask))
                and isinstance(color["texture_id"], str) and re.fullmatch("[a-f0-9]{64}", color["texture_id"]),
                "requires exact color atlas without direction/shadowmask")
        offsets = row.get("lightmap_scale_offsets")
        require(isinstance(offsets, list) and len(offsets) == 2, "native scene census omitted scale/offset")
        st = checked_st(offsets[0])
        sidecar = scene.secondary.get(row["mesh_id"])
        require(sidecar is not None, "authored UV1 missing")
        scenes.check_uv(sidecar)
        require(sidecar["uv"] is not None, "authored UV1 channel unavailable")
        for n in reversed(scenes.chain(scene.nodes, row["instance_id"])):
            require(pivot.setdefault(n["instance_id"], n) == n, "inconsistent authored hierarchy")
        planned.append(dict(row, atlas_index=index, atlas_id=color["texture_id"], atlas_st=list(st)))
    first = planned[0]
    require(all(scenes.variant(row) == scenes.variant(first)
                and (row["atlas_id"], row["atlas_index"]) == (first["atlas_id"], first["atlas_index"])
                for row in planned), "bounded preview only shares one exact static/atlas dependency set")
    require(len({r["instance_id"] for r in planned}) == len(planned), "ambiguous shared pivot")
    return planned, pivot, scene.secondary[first["mesh_id"]]


def bounded_privacy(path, atlas=None, expected_sha=None):
    """Scan saved metadata; one byte-identical native EXR is opaque pixel data."""
    require(path.is_file() and not path.is_symlink() and 7 < path.stat().st_size <= MAX_EXR_BYTES + (16 << 20),
            "bounded preview for privacy readback")
    max_blend = MAX_EXR_BYTES + (16 << 20)
    prefix, atlas_size = None, 0
    if atlas is not None:
        atlas_size = atlas.stat().st_size
        require(atlas.is_file() and not atlas.is_symlink() and 512 <= atlas_size <= MAX_EXR_BYTES
                and file_sha(atlas) == expected_sha, "unknown native atlas to scan")
        with atlas.open("rb") as f:
            prefix = f.read(512)
        require(prefix.startswith(b"\x76\x2f\x31\x01"), "expected native OpenEXR byte range")

    def scan(handle):
        size, overlap, pending = 0, b"", b""
        seen, remaining, digest = False, 0, hashlib.sha256()

        def metadata(chunk):
            nonlocal overlap
            candidate = overlap + chunk
            require(prefix is None or prefix not in candidate, "multiple atlas ranges")
            require(not any(qa_privacy.matches(candidate).values()), "private Blender metadata path")
            overlap = candidate[-max(256, len(prefix or b"") - 1):]

        def consume(chunk):
            nonlocal remaining
            count = min(remaining, len(chunk))
            digest.update(chunk[:count])
            remaining -= count
            if remaining == 0:
                require(digest.hexdigest() == expected_sha, "packed atlas bytes differ; privacy check refused")
            return chunk[count:]

        while chunk := handle.read(1 << 20):
            require(size > 0 or chunk.startswith(b"BLENDER"), "invalid decompressed preview")
            size += len(chunk)
            require(size <= max_blend, "oversized decompressed preview")
            if remaining:
                metadata(consume(chunk))
            elif prefix is not None and not seen:
                data = pending + chunk
                index = data.find(prefix)
                if index < 0:
                    keep = len(prefix) - 1
                    metadata(data[:-keep])
                    pending = data[-keep:]
                    continue
                metadata(data[:index])
                pending, overlap, seen, remaining = b"", b"", True, atlas_size
                metadata(consume(data[index:]))
            else:
                metadata(chunk)
        require(size > 7 and remaining == 0 and seen == (prefix is not None),
                "missing or incomplete exact native EXR")
        metadata(pending)
        return {"linux":0,"desktop":0,"file_uri":0,"uncompressed_bytes":size,
                "verified_native_exr_opaque_bytes":atlas_size}

    with path.open("rb") as f:
        head = f.read(4)
        f.seek(0)
        if head == b"BLEN":
            return scan(f)
    require(head == qa_privacy.ZSTD and shutil.which("zstd"), "unknown preview compression or no zstd")
    with subprocess.Popen(["zstd", "-d", "-q", "-c", "--", path],
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as child:
        try:
            report = scan(child.stdout)
            require(child.wait(timeout=10) == 0, "failed preview decompression")
            return report
        finally:
            if child.poll() is None:
                child.kill()


def pipeline(args, stage, delivery):
    scene, = native_scenes(args.binary, args.source, args.member)
    rows, nodes, sidecar = pair_plan(scene, args.renderer)
    first = rows[0]
    geo = stage / "geometry"
    subprocess.run([args.binary, "static-slots", args.source, first["owner_id"],
                    first["renderer_id"], geo], check=True, timeout=240, capture_output=True)
    pkt = check_packet(geo)
    manifest = pkt["manifest"]
    require(scenes.packet_variant(pkt) == scenes.variant(first)
            and manifest["owner_id"] == first["owner_id"] and manifest["renderer_id"] == first["renderer_id"]
            and sidecar["payload_sha256"] == manifest["mesh"]["payload_sha256"], "source packet identity or UV1 mismatch")
    atlas = stage / "atlas.exr"
    # No resizing, approximation or secondary source files.
    receipt = dots.loads(subprocess.check_output([args.binary, "scene-lightmap", args.source,
                                                  args.member, str(first["atlas_index"]), first["atlas_id"], atlas],
                                                 timeout=240))
    tex = receipt["texture"]
    require(receipt["schema"] == "gdatb.scene-lightmap.v1"
            and receipt["verified_sources"] == scene.summary["verified_sources"] == 77
            and receipt["build_id"] == scene.summary["build_id"]
            and receipt["member"] == args.member and receipt["source_sha256"] == scene.summary["source_sha256"]
            and receipt["slot"] == first["atlas_index"] and receipt["texture_id"] == tex["texture_id"] == first["atlas_id"]
            and receipt["runtime_verified"] is False and receipt["lighting_parity"] is False
            and 0 < atlas.stat().st_size == receipt["encoded_bytes"] <= MAX_EXR_BYTES
            and tex["encoding"] == "EXR" and tex["orientation"] == "identity" and tex["color_space"] == "Non-Color"
            and tex["sha256"] == file_sha(atlas), "native atlas proof or byte budget")
    plan = {"member":args.member, "rows":rows, "nodes":nodes, "uv1":sidecar, "atlas":receipt,
            "manifest_sha256":file_sha(geo / "manifest.json"), "scene_id":scene.summary["scene_id"],
            "renderer_total":len(scene.placements), "runtime_verified":False,
            "lighting_parity":False, "full_scene":False, "ready":False, "status":"PREVIEW"}
    plan_path = stage / "plan.json"
    put(plan_path, plan)
    argv = [args.blender, "--background", "--factory-startup", "--disable-autoexec", "--threads", "2",
            "--python-exit-code", "42", "--python", REPO / "adapters/blender/lightmap_preview.py", "--"]
    saved = delivery / "Source-Lightmap-PREVIEW.blend"
    sha = file_sha(plan_path)
    tmp = stage / "blender-tmp"
    tmp.mkdir(mode=0o700)
    env = dict(os.environ, HOME="/", XDG_CONFIG_HOME="/.config", XDG_DATA_HOME="/.local/share",
               TMPDIR=str(tmp), XDG_CACHE_HOME=str(tmp / "cache"))
    for mode in ("make", "reopen", "append"):
        subprocess.run([*argv, mode, stage, sha, saved, delivery / f"{mode}.json"],
                       check=True, timeout=240, env=env, cwd=stage)
    require(file_sha(plan_path) == sha, "changed source plan")
    reopen, append = [dots.loads((delivery / f"{m}.json").read_bytes()) for m in ("reopen","append")]
    require(reopen == append and reopen["renderers"] == len(rows)
            and file_sha(saved) == reopen["sha256"], "inconsistent fresh readback")
    privacy = bounded_privacy(saved, atlas, tex["sha256"])
    require(file_sha(saved) == reopen["sha256"], "changed preview while checking private paths")
    put(delivery / "report.json", {
        "schema":"gdatb.scene-lightmap-trial.v1", "member":args.member, "scene_id":plan["scene_id"],
        "source_sha256":receipt["source_sha256"], "status":"PREVIEW", "ready":False, "full_scene":False,
        "runtime_verified":False, "lighting_parity":False, "renderer_total":len(scene.placements),
        "source_atlas":receipt, "static_packet_sha256":plan["manifest_sha256"],
        "placement_proof_sha256":sha, "asset":saved.name,
        "checks":["scripts_disabled_reopen", "scripts_disabled_fresh_collection_append"], "readback":reopen,
        "private_path_scan":privacy,
    })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("binary", "source", "blender", "scratch", "output"):
        parser.add_argument("--" + field, type=Path, required=True)
    parser.add_argument("--member", required=True)
    parser.add_argument("--renderer", action="append", required=True)
    args = parser.parse_args()
    args.source = args.source.resolve(strict=True)
    args.binary = args.binary.resolve(strict=True)
    args.blender = args.blender.resolve(strict=True)
    args.scratch = args.scratch.resolve(strict=True)
    require(not args.output.is_symlink() and not args.output.exists(), "fresh output required")
    args.output = args.output.resolve()
    parent = args.output.parent.resolve(strict=True)
    stage_need = MAX_EXR_BYTES + STAGE_RESERVE
    save_need = MAX_EXR_BYTES + (32 << 20)
    same_fs = args.scratch.stat().st_dev == parent.stat().st_dev
    require(not args.scratch.is_relative_to(args.source) and not args.output.is_relative_to(args.source)
            and shutil.disk_usage(args.scratch).free >= stage_need + (save_need if same_fs else 0)
            and shutil.disk_usage(parent).free >= save_need,
            "source isolation or insufficient atlas/delivery storage")
    with tempfile.TemporaryDirectory(prefix="lightmap-", dir=args.scratch) as tmp:
        with tempfile.TemporaryDirectory(prefix=".lightmap-delivery-", dir=parent) as temporary:
            delivery = Path(temporary) / "preview"
            delivery.mkdir(mode=0o700)
            pipeline(args, Path(tmp), delivery)
            publish(delivery, args.output)


if __name__ == "__main__":
    main()
