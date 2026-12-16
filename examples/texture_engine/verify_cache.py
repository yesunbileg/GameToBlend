"""Replay the sealed v1 catalog's 179 static texture packets; no object READY claims."""
import argparse
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import closing
from pathlib import Path
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from adapters.blender.proof_static import check_packet
from game_direct_api import dots, texture_v2
from game_direct_api.dots import require
from game_direct_api.library_gate import BUILD, confined, encode, file_hash

V1_DB = "7f79f87e02e06a1520c77a90c0f7523534067b66e2ea58b936c0d3bf5d742e2d"


def jobs(library, expected_hash):
    path = confined(library, "library.db")
    require(file_hash(path) == expected_hash, "catalog digest differs from the verified baseline")
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        rows = db.execute("SELECT id, owner_id, renderer_id FROM variants WHERE path IS NOT NULL ORDER BY id")
        expected = {}
        roles = {"texture_id": "_MainTex", "emission_texture_id": "_EmissivieTexture"}
        for vid, prop, tid in db.execute("""
            SELECT v.id,d.role,d.asset_id FROM variants v JOIN dependencies d ON d.variant_id=v.id
            JOIN assets a ON a.id=d.asset_id WHERE v.path IS NOT NULL AND a.kind='texture'
        """):
            expected.setdefault(vid, {})[roles[prop]] = tid
        queue = [(dict(owner_id=a, renderer_id=b), expected[vid]) for vid, a, b in rows]
    require(len(queue) == 179 and sum(map(len, expected.values())) == 326, "wrong v1 cohort")
    return queue


def checked_job(child, folder, seq, request, rows):
    child.stdin.write(encode(request))
    child.stdin.flush()
    result = dots.loads(child.stdout.readline(1 << 17))
    require(result["status"] == "STATIC_INPUT" and result["seq"] == seq, "native packet held")
    root = folder / f"{seq:06}"
    require(file_hash(confined(root, "manifest.json")) == result["manifest_sha256"], "packet hash")
    packet = check_packet(root)
    require(all(packet["manifest"][k] == v for k, v in request.items()), "wrong owner/renderer")
    roles = texture_v2.packet_roles(packet, root, rows)
    shutil.rmtree(root)  # Only this newly generated verified temporary packet.
    return roles


def run(args):
    queue = jobs(args.library, args.catalog_sha256)
    args.source = args.source.resolve(strict=True)
    args.work = args.work.resolve(strict=True)
    require(not args.work.is_relative_to(args.source) and not args.work.is_relative_to(args.library.resolve())
            and not args.work.is_relative_to(texture_v2.ROOT), "use a separate scratch parent")
    texture_v2._read_result(args.cache / "textures-v2", True)
    with tempfile.TemporaryDirectory(dir=args.work) as scratch:
        root = Path(scratch)
        before = perf_counter()
        report = texture_v2.prepare(args.binary, args.source, args.cache, root / "warm.json", complete=True)
        warm = perf_counter() - before
        rows = {r["texture_id"]: r for r in report["rows"]}
        require(report["decoded"] == 669, "incomplete census")
        packets = root / "packets"
        packets.mkdir(mode=0o700)
        original = args.cache / "textures-v2"
        copy = root / "textures-v2"
        (copy / "png").mkdir(parents=True, mode=0o700)
        shutil.copyfile(original / "png-index.json", copy / "png-index.json")
        for tid in texture_v2.verify_png_cache(original):
            name = tid + ".png"
            shutil.copyfile(confined(original / "png", name), copy / "png" / name)
        texture_v2.verify_png_cache(copy)
        started = perf_counter()
        ids, uses = set(), 0
        env = dict(os.environ, GDATB_TEXTURE_CACHE=str(root))
        with subprocess.Popen([args.binary, "static-worker", args.source, packets], env=env,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE) as worker:
            try:
                startup = dots.loads(worker.stdout.readline(1024))
                require(startup == dict(status="INDEX_READY", build=BUILD, verified_sources=77),
                        "wrong execution scope")
                for n, (job, expected) in enumerate(queue):
                    roles = checked_job(worker, packets, n, job, rows)
                    require({r["role"]: r["texture_id"] for r in roles} == expected, "v1 role identity")
                    if n == 0:
                        first = roles
                    ids.update(r["texture_id"] for r in roles)
                    uses += len(roles)
                require(len(ids) == 9 and uses == 326, "unexpected static texture roles")
                path = confined(copy / "png", first[0]["texture_id"] + ".png")
                path.write_bytes(b"not-a-verified-PNG")
                replay = checked_job(worker, packets, len(queue), queue[0][0], rows)
                require(replay == first, "corrupt cache changed texture output")
            finally:
                worker.stdin.close()
            require(worker.wait() == 0, "native worker failed")
        elapsed = perf_counter() - started
    print(json.dumps(dict(warm_census_s=warm, worker_and_checks_s=elapsed, static_jobs=len(queue),
                          bound_uses=uses, texture_ids=len(ids), corrupt_copy_recovered=True,
                          ready_claim=False), sort_keys=True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("binary", "source", "library", "cache", "work"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--catalog-sha256", default=V1_DB,
                        help="independently verified SQLite SHA for a recreated v1 catalog")
    run(parser.parse_args())
