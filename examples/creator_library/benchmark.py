"""Measure a real cold creator-library run and ten same-scope --resume runs.

Run from the checkout: python3 -B -m examples.creator_library.benchmark
--source SOURCE_ROOT --scratch PRIVATE_DIR --binary NATIVE --blender BLENDER.
Only temporary benchmark copies are removed; no installed library is an input.
"""

import argparse
import fcntl
import json
import math
import statistics
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from game_direct_api import library
from game_direct_api import library_gate as gate
from game_direct_api.dots import require


def summarize(trials):
    require(len(trials) == 11, "need a cold run and ten warm trials")
    first = trials[0]
    for i, row in enumerate(trials):
        require(
            row["index"] == i
            and row["scope"] == first["scope"]
            and row["files"] == first["files"] == row["rechecks"] > 0
            and row["cache_hits"] == (row["files"] if i else 0)
            and math.isfinite(row["wall_seconds"])
            and 0 < row["first_verified_seconds"] <= row["wall_seconds"]
            and row["worker_peak_bytes"] > 0
            and 0 < row["blend_bytes"] <= row["run_bytes"],
            "mismatched benchmark trial or incomplete evidence",
        )
    warm = trials[1:]
    walls = sorted(row["wall_seconds"] for row in warm)
    return dict(
        cold=first,
        warm=dict(
            trials=10,
            median_seconds=statistics.median(walls),
            p95_seconds=walls[math.ceil(0.95 * len(walls)) - 1],
            median_first_verified_seconds=statistics.median(
                row["first_verified_seconds"] for row in warm
            ),
            assets_per_second=10 * first["files"] / sum(walls),
            max_worker_peak_bytes=max(row["worker_peak_bytes"] for row in warm),
            max_run_bytes=max(row["run_bytes"] for row in warm),
            max_blend_bytes=max(row["blend_bytes"] for row in warm),
        ),
    )


@contextmanager
def scope(lock):
    if lock is None:
        yield
        return
    require(lock.is_file() and not lock.is_symlink(), "expected an existing coordinator lock")
    with lock.open("rb") as fd:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield


def run(args):
    source, scratch = args.source.resolve(strict=True), args.scratch.resolve(strict=True)
    require(
        scratch.is_dir() and not scratch.is_relative_to(source) and not scratch.is_relative_to(gate.ROOT),
        "scratch must be outside source and checkout",
    )
    trials = []
    with tempfile.TemporaryDirectory(dir=scratch, prefix="gdatb-measure-") as d:
        root = Path(d)
        for i in range(11):
            with tempfile.TemporaryDirectory(dir=root) as work:
                work = Path(work)
                dest, cache = work / "Library", work / ".Library.gdatb-cache"
                if i:
                    (root / "Library").rename(dest)
                    (root / ".Library.gdatb-cache").rename(cache)
                with scope(args.lock):
                    start = time.monotonic()
                    result = library.build(
                        source,
                        dest,
                        binary=args.binary,
                        blender=args.blender,
                        workers=args.workers,
                        resume=i > 0,
                        max_jobs=args.jobs,
                    )
                    audit = library.audit(dest, blender=args.blender)
                    wall = time.monotonic() - start
                receipt = gate.document(dest, "Reports/batch.json")
                paths = sorted(dest.rglob("*.blend"))
                require(
                    len(paths) == args.jobs
                    and result["variants"]["FAILED"] == 0
                    and result["variants"]["PREVIEW"] == audit["files_verified"],
                    "budget, failed file or incomplete QA; not a comparable run",
                )
                files = sum(f.stat().st_size for f in dest.rglob("*") if f.is_file())
                version = cache / result["run"]
                worker = sum(f.stat().st_size for f in (version / "batch").rglob("*") if f.is_file())
                config = (
                    [p.name for p in paths],
                    result["tools"],
                    receipt["recipe"],
                    result["profile"],
                    receipt["parallel"]["workers_effective"],
                )
                sample = dict(
                    index=i,
                    cache_hits=result["worker_cache"].get("hit", 0),
                    first_verified_seconds=result["first_verified_preview_seconds"],
                    wall_seconds=wall,
                    worker_peak_bytes=receipt["parallel"]["sampled_peak_rss_bytes"],
                    run_bytes=worker + files,
                    blend_bytes=sum(f.stat().st_size for f in paths),
                    files=len(paths),
                    rechecks=audit["blender_rechecked"],
                    scope=gate.digest(gate.encode(config)),
                )
                trials.append(sample)
                print(json.dumps(sample, sort_keys=True, allow_nan=False), flush=True)
                if i < 10:
                    # Keep exactly one complete, privately generated resume seed.
                    # Do not expose, mutate or clean up any user-managed directory.
                    dest.rename(root / "Library")
                    next_cache = root / ".Library.gdatb-cache"
                    next_cache.mkdir(mode=0o700)
                    (next_cache / result["run"]).mkdir(mode=0o700)
                    for name in ("batch", "sealed.sha256"):
                        (version / name).rename(next_cache / result["run"] / name)
    return summarize(trials)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("source", "scratch", "binary", "blender"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--lock", type=Path, help="existing advisory lock shared with other heavy jobs")
    parser.add_argument("--workers", type=int, choices=range(1, 5), default=1)
    parser.add_argument("--jobs", type=int, default=1)
    print(json.dumps(run(parser.parse_args()), sort_keys=True, allow_nan=False), flush=True)
