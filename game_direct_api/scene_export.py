"""Make an offline, source-bound static map projection; never a complete or READY scene."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import itertools
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

from . import dots, scenes
from .dots import require

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "examples/auto_export"))
sys.path.insert(0, str(REPO / "examples/worm_pilot"))
import auto_export as workers
import qa_privacy
from adapters.blender.proof_static import check_packet


def file_sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def put(path, data):
    with path.open("x", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        f.write("\n")


def native_scenes(binary, source, member):
    args = [binary, "scene-census", source]
    if member:
        args.append(member)
    args.append("--uv1")
    with subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE) as child:
        try:
            stream = iter(lambda: child.stdout.readline(scenes.MAX_LINE + 1), b"")
            first = next(stream, b"")
            require(first, "empty native census")
            build = dots.loads(first)["build_id"]
            for s in scenes.read_scenes(itertools.chain([first], stream), build):
                require(s.summary["verified_sources"] == 77 and s.summary.get("uv1_requested") is True,
                        "source census incomplete")
                yield s
            require(child.wait(timeout=60) == 0, "native scene census failed")
        finally:
            if child.poll() is None:
                child.kill()


def shared_packets(roots, candidates, build):
    """Reviewed native-worker directories, not an arbitrary collection of files.

    Check once here, again inside both Blender processes. Never copy/rewrite a
    packet. A shared mesh with a different material is a different variant.
    """
    wanted = {r["mesh_id"] for r in candidates.values()} if candidates is not None else None
    accepted = {}
    for i, root in enumerate(roots):
        require(root.is_dir() and not root.is_symlink(), "private packet root")
        for path in sorted(root.iterdir()):
            if not re.fullmatch(r"[0-9]{6}|[0-9a-f]{64}", path.name):
                continue
            require(path.is_dir() and not path.is_symlink(), "invalid packet folder")
            m = path / "manifest.json"
            require(not m.is_symlink() and m.is_file() and m.stat().st_size <= 1 << 20, "invalid manifest")
            manifest = dots.loads(m.read_bytes())
            require(manifest["build"] == build and manifest["game"] == "wz2", "cross-build packet")
            if wanted is not None and manifest["mesh_id"] not in wanted:
                continue
            packet = check_packet(path)
            key = scenes.packet_variant(packet)
            if candidates is None or key in candidates:
                accepted.setdefault(key, dict(group=i, leaf=path.name, sha256=file_sha(m)))
    return accepted


def complete(binary, source, packets, candidates, found, build, group, budget):
    missing = [(k, r) for k, r in candidates.items() if k not in found]
    if not missing:
        return {}
    held = {}
    packets.mkdir(mode=0o700)
    with workers.native(binary, source, packets, subprocess.DEVNULL) as worker:
        first = worker.line(240)
        require(first.get("status") == "INDEX_READY" and first.get("build") == build
                and first.get("verified_sources") == 77, "native source identity")
        for i, (key, row) in enumerate(missing):
            if i >= budget or shutil.disk_usage(packets).free < 576 << 20:
                held[key] = ("NOT_RUN_BUDGET", "packet_or_disk_budget")
                continue
            seq, reply = worker.job(row, 120)
            if reply["status"] != "STATIC_INPUT":
                held[key] = ("HOLD", workers.reason(reply.get("reason")))
                continue
            path = packets / f"{seq:06d}"
            packet = check_packet(path)
            sha = file_sha(path / "manifest.json")
            require(reply["runtime_verified"] is False and reply["manifest_sha256"] == sha
                    and all(reply[k] == row[k] == packet["manifest"][k]
                            for k in ("owner_id", "renderer_id", "mesh_id"))
                    and scenes.packet_variant(packet) == key, "wrong native packet")
            found[key] = dict(group=group, leaf=path.name, sha256=sha)
    return held


def render(blender, plan, roots, stage, delivery):
    staged = stage / "plan.json"
    saved = stage / "map.blend"
    receipt = stage / "verification.json"
    put(staged, plan)
    expected = file_sha(staged)
    deadline = time.monotonic() + 360

    def run(mode, asset):
        with (stage / f"{mode}.log").open("xb") as log:
            try:
                workers.blender_call(blender, "scene_collection.py",
                                     [mode, staged, expected, asset, receipt, *roots],
                                     stage, log, deadline)
            except subprocess.CalledProcessError as exc:
                print(exc.output[-2000:].decode("utf-8", errors="replace"), file=sys.stderr)
                raise

    run("make", saved)
    dest = delivery / "Preview/map.blend"
    before = file_sha(saved)
    # Relocate and test a private copy on the destination filesystem. Expose
    # nothing in Preview until saved-file proof and portability both succeed.
    with tempfile.TemporaryDirectory(prefix=".scene-check-", dir=delivery) as tmp:
        relocated = Path(tmp) / "map.blend"
        shutil.copyfile(saved, relocated)
        require(file_sha(relocated) == before and not relocated.is_symlink(), "relocation")
        run("verify", relocated)
        check = dots.loads(receipt.read_bytes())
        require(file_sha(staged) == expected == check["plan_sha256"]
                and file_sha(relocated) == before == check["sha256"]
                and check["checks"]["reopen"] == check["checks"]["append"]
                and check["checks"]["reopen"]["renderers"] == len(plan["placements"])
                and check["material_views"] > 0, "incomplete scene verification")
        traces = qa_privacy.matches(qa_privacy.plaintext(relocated))
        require(not any(traces.values()) and file_sha(relocated) == before, "nonportable map")
        dest.parent.mkdir(mode=0o700)
        os.link(relocated, dest)  # Atomic install; never clobber a prior export.
    return dict(check, private_path_matches=traces, asset_path="Preview/map.blend")


def assemble(s, args, stage, delivery):
    started = time.monotonic()
    selected = scenes.select(s, args.root)
    candidates = {}
    for r in selected:
        if scenes.can_project(r, args.lod_level):
            candidates.setdefault(scenes.variant(r), r)
    paths = list(args.packet_root)
    build = s.summary["build_id"]
    found = shared_packets(paths, candidates, build)
    omitted = {}
    if not args.shared_only and len(found) != len(candidates):
        folder = stage / "native"
        omitted = complete(args.binary, args.source, folder, candidates, found, build, len(paths), args.max_jobs)
        paths.append(folder)
    plan = scenes.project(s, args.root, args.lod_level, found, omitted)
    rows = plan["placements"]
    check = render(args.blender, scenes.validate_plan(plan), paths, stage, delivery) if rows else {
        "sha256": None, "asset_path": None, "checks": {}, "collection": None, "blender": None}
    report = {k: plan[k] for k in (
        "game_id", "build_id", "scene_id", "source_sha256", "member", "root", "lod_level",
        "status", "runtime_verified", "selected", "scene_total", "outside_scope", "omitted")}
    fields = ("owner_id", "renderer_id", "instance_id", "parent_id", "mesh_id", "material_ids",
              "variant_id", "category", "script_context", "renderer_path_id", "transform_path_id")
    report.update(check, schema="gdatb.scene_preview.v1", ready=False, full_scene=False,
                  placed=len(rows), placements=[{k: r[k] for k in fields} for r in rows],
                  variants=len(found), categories=dict(Counter(r["category"] for r in rows)),
                  omissions=dict(Counter(r["status"] for r in plan["omitted"])),
                  manifest_sha256={k: v["sha256"] for k, v in found.items()},
                  seconds_after_census=round(time.monotonic() - started, 4),
                  scope="Authored static projection only. No simulation, lights, sky, "
                        "baked lighting, rig, scripts, graphics or runtime parity claim.")
    put(delivery / "report.json", report)
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("binary", "source", "blender", "output"):
        p.add_argument("--" + key, type=Path, required=True)
    p.add_argument("--member", required=True, help="exact scene member, e.g. BuildPlayer-TrainStation")
    p.add_argument("--root", help="exact Transform PathID; not a label or GameObject")
    p.add_argument("--lod-level", type=int, choices=range(8))
    p.add_argument("--packet-root", type=Path, action="append", default=[])
    p.add_argument("--shared-only", action="store_true", help="never create additional worker packets")
    p.add_argument("--max-jobs", type=int, default=256)
    args = p.parse_args()
    require(0 <= args.max_jobs <= 2048 and (args.packet_root or not args.shared_only), "invalid worker budget")
    args.source = args.source.resolve(strict=True)
    args.binary = args.binary.resolve(strict=True)
    args.blender = args.blender.resolve(strict=True)
    args.packet_root = [x.absolute() for x in args.packet_root]
    output = args.output.parent.resolve(strict=True) / args.output.name
    require(args.member and not os.path.lexists(output) and not output.is_relative_to(args.source)
            and not output.is_relative_to(REPO)
            and not any(output.is_relative_to(r.resolve(strict=True)) for r in args.packet_root),
            "new output outside Source, repository and packet roots")
    scene, = native_scenes(args.binary, args.source, args.member)
    require(scene.summary["member"] == args.member, "wrong scene")
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        stage = Path(tmp)
        delivery = stage / "delivery"
        delivery.mkdir(mode=0o700)
        report = assemble(scene, args, stage, delivery)
        output.mkdir(mode=0o700)
        if report["placed"]:
            (output / "Preview").mkdir(mode=0o700)
            os.link(delivery / "Preview/map.blend", output / "Preview/map.blend")
        os.link(delivery / "report.json", output / "report.json")
    print(json.dumps({k:report[k] for k in ("member", "root", "status", "selected", "placed", "sha256")}))


if __name__ == "__main__":
    main()
