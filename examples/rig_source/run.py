"""Offline profile export. Produce one new, independently checked PREVIEW folder.

No install-time v43 dependency. Blender only receives a packet and a private
work directory. UnityPy is solely an independent verifier, not the parser.
"""

import argparse
import fcntl
import hashlib
import json
import math
import os
import resource
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from adapters.blender.rig_contract import BUILD, PROFILES
from game_direct_api.dots import loads, require, validate


def destination(source, output, checkout=ROOT):
    require(not output.is_symlink() and not output.exists(), "destination exists")
    parent = output.parent.resolve(strict=True)
    path = parent / output.name
    require(
        parent.is_dir()
        and not path.is_relative_to(source.resolve(strict=True))
        and not path.is_relative_to(checkout.resolve(strict=True)),
        "use a fresh private directory",
    )
    return path


def checksum(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def verify_files(folder, reports):
    names = {r["file"] for r in reports}
    require(
        len(names) == len(reports) > 0 and names == {p.name for p in folder.glob("*.blend")},
        "extra or missing outputs",
    )
    for r in reports:
        file = folder / r["file"]
        require(
            file.parent == folder
            and not file.is_symlink()
            and file.is_file()
            and checksum(file) == r["sha256"],
            "file checksum mismatch",
        )


def check_material_proof(record):
    """A v1 viewport-only result cannot be reused as a v2 shader check."""
    checks = record["checks"]
    proof = checks["reopen"].get("material_proof")
    require(
        record.get("recipe_version") == "rig-local-2"
        and isinstance(proof, list)
        and proof
        and proof == checks["append"].get("material_proof")
        and all(p["cull"] == "Back" and p["cycles_backface_linked"] is True for p in proof),
        "missing, obsolete or mismatched material proof",
    )


@contextmanager
def exclusive(lock):
    if not lock:
        yield
        return
    fd = os.open(lock, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def run(args, private):
    timing = {}

    def execute(stage, cmd, **kwargs):
        with exclusive(args.lock):
            start = time.monotonic()
            subprocess.run(cmd, check=True, **kwargs)
            timing[stage] = time.monotonic() - start

    packet, check = private / "input.json", private / "oracle.json"
    stage, portable = private / "export", private / "delivery"
    with packet.open("xb") as stream:
        profile = "takes-v2" if getattr(args, "multitake", False) else args.profile
        execute("native", [args.cli, "rig-source", args.source, profile], stdout=stream)
    sha = checksum(packet)
    execute(
        "oracle",
        [
            getattr(args, "oracle_python", sys.executable),
            "-B",
            ROOT / "examples/rig_source/check_player.py",
            args.source,
            packet,
            sha,
            check,
        ],
    )
    require(checksum(packet) == sha, "packet changed after independent check")
    base = [
        args.blender,
        "--background",
        "--factory-startup",
        "--disable-autoexec",
        "--threads",
        "1",
        "--python-exit-code",
        "91",
        "--python",
    ]
    env = {
        k: v
        for k, v in os.environ.items()
        if k
        not in {
            "GDATB_TEST_SOURCE",
            "SOURCE_ROOT",
            "V43",
            "PYTHONPATH",
            "PYTHONHOME",
            "BLENDER_USER_SCRIPTS",
        }
    }
    scratch = private / "blender-tmp"
    scratch.mkdir(mode=0o700)
    env.update(
        HOME="/",
        XDG_CONFIG_HOME="/.config",
        XDG_DATA_HOME="/.local/share",
        XDG_CACHE_HOME=str(scratch / "cache"),
        TMPDIR=str(scratch),
        PYTHONDONTWRITEBYTECODE="1",
        OMP_NUM_THREADS="1",
        OPENBLAS_NUM_THREADS="1",
        MKL_NUM_THREADS="1",
        BLIS_NUM_THREADS="1",
        NUMEXPR_NUM_THREADS="1",
    )
    adapters = ROOT / "adapters/blender"
    execute(
        "blender", [*base, adapters / "rig_source.py", "--", packet, sha, stage], env=env, cwd=private
    )
    start = time.monotonic()
    exports = loads((stage / "exports.json").read_bytes())
    requested = getattr(args, "profile_keys", PROFILES)
    expected = list(requested) if args.profile == "all" else [args.profile]
    require([r["file"] for r in exports] == [key + ".blend" for key in expected], "output profiles")
    verify_files(stage, exports)
    portable.mkdir(mode=0o700)
    for r in exports:
        shutil.copyfile(stage / r["file"], portable / r["file"])
    shutil.copyfile(stage / "exports.json", portable / "exports.json")
    # Only this run's transient stage is removed. Neither Source nor a
    # previous delivery is touched. Do not rely on sidecars during reopen.
    shutil.rmtree(stage)
    timing["relocation"] = time.monotonic() - start
    reports = portable / "rig-receipts.json"
    execute(
        "qa",
        [*base, adapters / "verify_rig.py", "--", packet, sha, check, portable, reports],
        env=env,
        cwd=portable,
    )
    start = time.monotonic()
    result = loads(reports.read_bytes())
    require(len(result) == len(expected), "receipt count")
    for key, r in zip(expected, result, strict=True):
        validate(r, BUILD)
        check_material_proof(r)
        require(
            r["renderer_id"] == requested[key]
            and r["status"] == "PREVIEW"
            and r["profile"] == key
            and r["file"] == key + ".blend"
            and r["asset_browser_discovered"]
            and set(r["checks"]) == {"reopen", "append"},
            "unverified receipt",
        )
    verify_files(portable, result)
    timing["hash"] = time.monotonic() - start
    files = {p.name: p.stat().st_size for p in portable.iterdir()}
    return portable, {
        "steps": timing,
        "seconds": sum(timing.values()),
        "files": files,
        "packet_bytes": packet.stat().st_size,
        "children_kib_highwater": resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--cli", type=Path, required=True)
    parser.add_argument("--blender", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--profile", choices=["all", *PROFILES], default="all")
    parser.add_argument("--lock", type=Path, help="optional existing shared flock file")
    parser.add_argument(
        "--benchmark", action="store_true", help="fresh full run + 10 same-host repetitions"
    )
    args = parser.parse_args()
    args.source = args.source.resolve(strict=True)
    args.cli = args.cli.resolve(strict=True)
    args.blender = args.blender.resolve(strict=True)
    out = destination(args.source, args.out)
    series = []
    for i in range(11 if args.benchmark else 1):
        with tempfile.TemporaryDirectory(prefix=".gdatb-rig-", dir=out.parent) as scratch:
            delivery, stats = run(args, Path(scratch))
            series.append(stats)
            print(json.dumps(dict(repetition=i, **stats), sort_keys=True), flush=True)
            if i == 0:
                require(not out.is_symlink() and not out.exists(), "destination appeared during run")
                delivery.rename(out)
    if args.benchmark:
        times = sorted(s["seconds"] for s in series[1:])
        summary = {
            "runs": series,
            "warm_median": statistics.median(times),
            "warm_p95": times[math.ceil(0.95 * len(times)) - 1],
            "warm_files_per_second": (4 if args.profile == "all" else 1) / statistics.median(times),
        }
        with (out / "rig-benchmark.json").open("x") as f:
            json.dump(summary, f, sort_keys=True)


if __name__ == "__main__":
    main()
