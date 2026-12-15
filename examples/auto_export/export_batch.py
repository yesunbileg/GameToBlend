"""Single-index DOTS export. Use --verify for a separate, read-only ledger QA."""
import argparse
from collections import Counter
from contextlib import closing
from hashlib import sha256
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace

import auto_export as batch
import qa_auto_ledger as qa
from parallel_limits import allocation, Audit
from resume import POLICY, Resume
from adapters.blender import batch_census
from game_direct_api import dots


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("binary", "blender", "source", "output", "resume", "verify"):
        p.add_argument("--" + name, type=Path)
    p.add_argument("--max-seconds", type=int, default=1800)
    p.add_argument("--max-mib", type=int, default=250)
    p.add_argument("--max-jobs", type=int, default=100_000)
    p.add_argument("--blender-workers", type=int, choices=(1, 2, 3, 4), default=3)
    p.add_argument("--profile", choices=batch_census.PROFILES, default="all",
                   help="all: global WzDiffuse plus TrainStation emission; expanded: dual on all scenes")
    return p


def new_run(source, output, resume):
    source = source.resolve(strict=True)
    qa.need(source.is_dir() and output.name not in ("", ".", ".."), "invalid source/output")
    target = output.parent.resolve(strict=True) / output.name
    for path in (source, resume):
        if path is not None:
            other = qa.dirpath(path).resolve(strict=True)
            qa.need(not target.is_relative_to(other) and not other.is_relative_to(target),
                    "output overlaps source or previous run")
    # Exclusive mkdir is the reservation, including against concurrent starts.
    target.mkdir(mode=0o700)
    return target


class Progress:
    def __init__(self, root, started):
        self.root = root
        self.started = started
        self.export_started = started
        self.states = Counter()
        self.cache = Counter()
        self.retries = 0
        self.first = None
        self.dropped = 0

    def snapshot(self, phase, total=None, **extra):
        now = time.monotonic()
        elapsed = now - self.started
        if phase == "planning":
            self.export_started = now
        done = sum(self.states.values())
        # One-off indexing time is already spent; do not charge it per remaining job.
        window = now - self.export_started
        speed = done / window if window > 0 else 0.
        left = total - done if total is not None else None
        eta = left / speed if speed and left is not None else None
        return dict(phase=phase, processed=done, total=total, remaining=left,
                    cache_hits=self.cache["hit"], retries=self.retries,
                    invalid_cache=self.cache["invalid"], statuses=dict(self.states),
                    elapsed_seconds=round(elapsed, 3), jobs_per_second=round(speed, 5),
                    eta_seconds=round(eta, 2) if eta is not None else None,
                    first_verified_seconds=self.first, dropped_progress_updates=self.dropped, **extra)

    def write(self, phase, total=None, **extra):
        tick = self.snapshot(phase, total, **extra)
        # The progress heartbeat is not a publication ledger. Losing it must
        # not turn a completed sibling into a fabricated failure.
        try:
            with tempfile.NamedTemporaryFile(dir=self.root, prefix=".progress-", delete=False) as f:
                f.write(batch.encode(tick))
            os.replace(f.name, self.root / "progress.json")
        except OSError:
            self.dropped += 1
        return tick

    def record(self, row, total, previous_attempt=False):
        state = dots.status(row["status"])
        if previous_attempt or row.get("cache") in ("invalid", "retry"):
            self.retries += 1
        if state == "PREVIEW" and self.first is None:
            self.first = round(time.monotonic() - self.started, 3)
        self.cache[row.get("cache", "none")] += 1
        self.states[state] += 1
        self.write("export", total)


def _toolchain(binary, blender):
    """Bind recipe helpers by relative name *and* content, never by local paths."""
    root = qa.dirpath(batch.ROOT)
    inputs = [("native", qa.fh(binary)), ("blender", qa.fh(blender))]
    required = {"game_direct_api/__init__.py", "game_direct_api/dots.py", "docs/dots-v1.json",
                "examples/worm_pilot/qa_privacy.py", "adapters/blender/batch_census.py",
                "adapters/blender/export_static.py", "adapters/blender/proof_static.py",
                "adapters/blender/preview_mesh.py", "adapters/blender/preview_material.py",
                "adapters/blender/preview_static.py", "adapters/blender/verify_swatches.py"}
    for name in ("adapters", "examples", "game_direct_api", "docs", "examples/worm_pilot"):
        qa.dirpath(root / name)
    # Include added modules without having to maintain a second import graph
    # for embedded Blender Python. Tests, pycache and documentation are not inputs.
    for name in ("adapters/blender", "examples/auto_export"):
        for child in qa.dirpath(root / name).iterdir():
            if child.suffix == ".py" and not child.name.startswith("test_"):
                required.add(child.relative_to(root).as_posix())
    inputs.extend((name, qa.fh(root / name)) for name in sorted(required))
    return sha256(batch.encode(inputs)).hexdigest()


def _identity(binary, blender, build):
    version = subprocess.run([blender, "--version"], check=True, capture_output=True,
                             timeout=30, text=True).stdout.splitlines()[0]
    qa.need(version.startswith("Blender "), "unknown Blender build")
    return dict(build=build, blender_version=version, encoding="PNG", recipe_version=POLICY,
                toolchain_sha256=_toolchain(binary, blender))


def _current_census(worker, root, old, profile, recipe, progress, deadline):
    pages = 0

    def get(endpoint, query=""):
        nonlocal pages
        pages += 1
        if pages % 64 == 0:
            progress.write("census", pages=pages)
        return worker.page(endpoint, query, min(60, deadline-time.monotonic()))

    target = root / "census"
    status = get("/v1/status")
    qa.need(status["build"] == recipe["build"] and status["verified_sources"] == 77, "source drift")
    if old:
        # Same verified source + scanner + profile only. A bad or interrupted
        # census is recomputed; salvage of individual output rows is separate.
        try:
            previous = qa.doc(old / "summary.json")
            prior = qa.dirpath(old / "census")
            qa.need(previous["recipe"] == recipe and previous["profile"] == profile
                    and qa.fh(prior / "summary.json") == previous["files"]["census/summary.json"]
                    and qa.doc(prior / "summary.json")["profile"] == profile
                    and qa.doc(prior / "status.json") == status, "census cache miss")
            pins = qa.doc(prior / "summary.json")["files"]
            with tempfile.TemporaryDirectory(dir=root, prefix=".snapshot-") as temp:
                incoming = Path(temp) / "census"
                incoming.mkdir(mode=0o700)
                for name in (*qa.FILE_NAMES, "summary.json"):
                    src = qa.file(prior / name, 1 << 30)
                    shutil.copyfile(src, incoming / name)
                    expected = pins[name] if name != "summary.json" else previous["files"]["census/summary.json"]
                    qa.need(qa.fh(incoming / name) == expected, "changed census during copy")
                qa.census(incoming, recipe["build"], True)
                from adapters.blender.export_static import publish
                publish(incoming, target)
            return "verified-copy"
        except (OSError, ValueError, TypeError, KeyError, IndexError, RecursionError, OverflowError):
            pass
    target.mkdir(mode=0o700)
    summary = batch_census.run(get, target, profile=profile)
    qa.need(summary["coverage_complete"] is True, "incomplete census")
    return "fresh"


def process(args):
    from batch_seal import seal
    started = time.monotonic()
    source = args.source.resolve(strict=True)
    binary = args.binary.resolve(strict=True)
    blender = args.blender.resolve(strict=True)
    old = qa.dirpath(args.resume).resolve(strict=True) if args.resume else None
    qa.need(min(args.max_mib, args.max_jobs, args.max_seconds) > 0, "expected positive budgets")
    limits = allocation(args.blender_workers)
    root = new_run(source, args.output, old)
    out = root / "batch"
    out.mkdir(mode=0o700)
    packets = out / "packets"
    packets.mkdir(mode=0o700)
    progress = Progress(root, started)
    progress.write("index")
    deadline = started + args.max_seconds
    recipe = _identity(binary, blender, qa.KNOWN_BUILD)
    with (out / "concurrency.jsonl").open("xb") as trace, Audit(trace, limits) as audit, \
            (root / "native.log").open("xb") as log, \
            closing(batch.NativeWorker(binary, source, packets, log, census=True)) as worker:
        audit.native_start(worker)
        init = worker.line(min(240, deadline-time.monotonic()))
        qa.need(init == dict(status="CENSUS_READY", build=qa.KNOWN_BUILD, verified_sources=77),
                "not the pinned offline census protocol")
        progress.write("census", pages=0)
        mode = _current_census(worker, root, old, args.profile, recipe, progress, deadline)
        worker.finish_census()
        session = SimpleNamespace(worker=worker, output=out, audit=audit, limits=limits,
                                  started=started, progress=progress,
                                  cache=Resume(old / "batch" if old else None, recipe))
        progress.write("planning")
        report = batch.export_all(binary, blender, source, root / "census", out, args.max_mib,
                                  args.max_jobs, args.max_seconds, args.blender_workers, session=session)
    total = report["independent_static_variants"]
    progress.write("readback", total)
    summary = seal(root, recipe, mode, progress, total,
                   toolchain=lambda: _toolchain(binary, blender))
    progress.write("complete", total)
    return summary


def main(argv=None):
    from batch_seal import verify
    p = parser()
    args = p.parse_args(argv)
    if args.verify:
        if any((args.source, args.output, args.resume, args.binary, args.blender)):
            p.error("--verify accepts only an existing run")
        result = verify(args.verify)
    else:
        if not all((args.source, args.output, args.binary, args.blender)):
            p.error("expected --source, --output, --binary and --blender")
        result = process(args)
    print(batch.encode(result).decode(), end="")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, IndexError, RecursionError,
            EOFError, subprocess.SubprocessError, batch.LedgerWriteError) as exc:
        sys.exit("DOTS batch failed: " + str(exc))
