"""Equal-input 1/3/4 Blender comparison. Measures the packet→preview stage only."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import fcntl
from hashlib import sha256
import math
from pathlib import Path
import shutil
from statistics import median
import sys
import tempfile
import time

import auto_export as batch
from batch_seal import verify
from export_batch import _identity, _toolchain, new_run
from parallel_limits import Audit, frozen_packet_allocation, FROZEN_HOST_RESERVE_MIB
import qa_auto_ledger as qa
from resume import Resume
from verify_parallel import event_rows, semantic_receipt


WORKERS = (1, 3, 4)
WARM = 10
PANEL_RSS = 3 << 30
PANEL_DISK = 1 << 30
FIELDS = ("elapsed_seconds", "first_verified_seconds", "assets_per_second",
          "peak_rss_bytes", "disk_bytes", "blend_bytes")


def select(groups):
    """A deterministic balanced sample; never silently substitute for a failure."""
    ids = sorted(groups)
    selected = []
    for dual in (False, True):
        pair = [k for k in ids if ("emission_texture_id" in groups[k]) == dual][:2]
        qa.need(len(pair) == 2, "expected two objects from each reviewed profile")
        selected.extend(pair)
    return sorted(selected)


def aggregate(rows):
    expected = {(n, i) for n in WORKERS for i in range(WARM + 1)}
    qa.need(len(rows) == len(expected) and {(r["workers"], r["pass_id"]) for r in rows} == expected,
            "benchmark incomplete")
    for row in rows:
        counts = ("assets", "cache_hits", "workers", "observed_workers", "observed_children",
                  "pass_id", "peak_rss_bytes", "disk_bytes", "blend_bytes", "aggregate_rss_cap",
                  "free_disk_required")
        qa.need(all(type(row.get(k)) is int for k in counts)
                and row["assets"] == 4 and row["cache_hits"] == (4 if row["pass_id"] else 0)
                and row["workers"] == row["observed_workers"] == row["observed_children"]
                and qa.h(row["semantics_sha256"]) and row["semantics_sha256"] == rows[0]["semantics_sha256"]
                and all(type(row[k]) in (int, float) and math.isfinite(row[k]) and row[k] > 0 for k in FIELDS)
                and row["free_disk_required"] == PANEL_DISK
                and row["peak_rss_bytes"] <= row["aggregate_rss_cap"] == PANEL_RSS
                and row["first_verified_seconds"] <= row["elapsed_seconds"]
                and row["blend_bytes"] <= row["disk_bytes"]
                and row["assets_per_second"] == row["assets"] / row["elapsed_seconds"],
                "different cohort, cache, proof or actual worker count")
    result = {}
    for count in WORKERS:
        runs = sorted((r for r in rows if r["workers"] == count), key=lambda r:r["pass_id"])
        stats = {}
        for k in FIELDS:
            samples = sorted(r[k] for r in runs[1:])
            stats[k] = dict(median=median(samples), p95=samples[math.ceil(.95*WARM)-1], max=samples[-1])
        result[str(count)] = dict(cold={k:runs[0][k] for k in FIELDS}, warm=stats)
    return result


@contextmanager
def reservation(lock):
    if not lock:
        yield
    else:
        # Release after each bounded measurement so other tasks can progress.
        with lock.open("ab") as stream:
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
            yield


def freeze(args, directory):
    info = verify(args.run)
    base, groups, _ = qa.census(args.run / "census", qa.KNOWN_BUILD, True)
    recipe = _identity(args.binary, args.blender, base["build"])
    qa.need(info["recipe"] == recipe, "benchmark binary, Blender or recipe differs from baseline")
    cases = [groups[k] for k in select(groups)]
    references = {r["variant_id"]:r for r in batch.rows(args.run / "batch/outcome.jsonl")}
    packets = []
    work = directory / "packets"
    work.mkdir(mode=0o700)
    with (directory / "native.log").open("xb") as log, \
            batch.native(args.binary, args.source, work, log) as native:
        index = native.line(240)
        qa.need(index["status"] == "INDEX_READY" and index["verified_sources"] == 77
                and index["build"] == base["build"], "wrong verified index")
        for case in cases:
            seq, reply = native.job(case, 120)
            packet = work / f"{seq:06d}"
            ref = references[case["variant_id"]]
            qa.need(ref["status"] == "PREVIEW" and reply["status"] == "STATIC_INPUT"
                    and reply["manifest_sha256"] == ref["native_manifest_sha256"]
                    and sum(p.stat().st_size for p in packet.iterdir()) <= batch.PACKET_BYTES,
                    "changed or unconfirmed input")
            packets.append((case, reply, packet))
    qa.need(native.process.poll() == 0, "native index still live or did not close cleanly")
    return recipe, base, packets


def panel_limits(workers):
    """Admit even the serial pass only when all four slots could be admitted."""
    limits = frozen_packet_allocation(max(WORKERS))
    qa.need(workers in WORKERS and limits["workers_effective"] == max(WORKERS)
            and limits["sampled_aggregate_rss_limit_bytes"] >= PANEL_RSS
            and limits["disk_reserve_bytes"] == PANEL_DISK, "insufficient common benchmark capacity")
    return dict(limits, workers_requested=workers, workers_effective=workers,
                sampled_aggregate_rss_limit_bytes=PANEL_RSS)


def trial(dst, packets, blender, recipe, base, workers, pass_id, cold):
    start = time.monotonic()
    dst.mkdir(mode=0o700)
    (dst / "PREVIEW").mkdir(mode=0o700)
    limits = panel_limits(workers)
    qa.need(limits["workers_effective"] == workers
            and shutil.disk_usage(dst).free >= limits["disk_reserve_bytes"], "insufficient benchmark capacity")
    cache = Resume(cold if pass_id else None, recipe)
    first = None
    proofs = []
    hits = 0
    with (dst/"outcome.jsonl").open("xb") as ledger, (dst/"trace.jsonl").open("xb") as stream, \
            Audit(stream, limits) as audit, ThreadPoolExecutor(max_workers=workers) as pool:
        futures = []
        for i, (case, reply, packet) in enumerate(packets):
            temp = dst / str(i)
            temp.mkdir(mode=0o700)
            futures.append(pool.submit(batch.isolated_build, blender, case, reply, packet, temp,
                                       start+180, audit.observer(i), cache))
        for i, future in enumerate(futures):
            case = packets[i][0]
            evidence = future.result()
            vid = case["variant_id"]
            hits += evidence["cache"] == "hit"
            row = batch.validate_outcome(case, dict(case, **evidence, attempted=True, ordinal=i,
                                                    status="PREVIEW", asset_path=f"PREVIEW/{vid}/asset.blend"))
            (dst / str(i) / "result").rename(dst / "PREVIEW" / vid)
            qa.preview(dst, row, base, True)
            proofs.append(semantic_receipt(dst, row))
            ledger.write(batch.encode(row))
            ledger.flush()
            if first is None:
                first = time.monotonic() - start
    # Check actual child lifetimes, not only the executor size.
    traces = list(event_rows(dst / "trace.jsonl"))
    for i in range(len(packets)):
        observed = [(e["stage"], e.get("returncode")) for e in traces
                    if e.get("ordinal") == i and e["event"] == "BLENDER_END"]
        stages = ["verify", "rgb"] if pass_id else ["export", "verify", "rgb"]
        qa.need(observed == [(k, 0) for k in stages], "missing Blender QA")
    metrics = audit.summary()
    qa.need(not metrics["resource_limit_kills"] and metrics["sampled_peak_live_blender_children"] == workers,
            "not enough concurrent live Blender processes")
    disk = sum(p.stat().st_size for p in dst.rglob("*") if p.is_file())
    blend = sum(p.stat().st_size for p in dst.glob("PREVIEW/*/asset.blend"))
    elapsed = time.monotonic() - start
    return dict(workers=workers, pass_id=pass_id, assets=len(proofs), cache_hits=hits,
                observed_workers=metrics["peak_blender_children"], elapsed_seconds=elapsed,
                available_mib=metrics["available_mib_at_start"], free_disk_required=metrics["disk_reserve_bytes"],
                aggregate_rss_cap=metrics["sampled_aggregate_rss_limit_bytes"],
                observed_children=metrics["sampled_peak_live_blender_children"],
                first_verified_seconds=first, assets_per_second=len(proofs)/elapsed,
                peak_rss_bytes=metrics["sampled_peak_rss_bytes"], disk_bytes=disk, blend_bytes=blend,
                semantics_sha256=sha256(batch.encode(proofs)).hexdigest())


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("source", "binary", "blender", "run", "output", "lock"):
        p.add_argument("--"+key, type=Path, required=key!="lock")
    args = p.parse_args()
    for key in ("source", "binary", "blender", "run"):
        setattr(args, key, getattr(args,key).resolve(strict=True))
    root = new_run(args.source, args.output, args.run)
    for directory in (batch.ADAPTERS, batch.PRIVACY):
        sys.path.insert(0, str(directory))
    rows = []
    with tempfile.TemporaryDirectory(dir=root) as scratch, (root/"timings.jsonl").open("xb") as ledger:
        work = Path(scratch)
        with reservation(args.lock):
            recipe, base, packets = freeze(args, work)
        for i in range(WARM + 1):
            # Rotate the starting size to spread out host/temperature drift.
            offset = i % len(WORKERS)
            for n in WORKERS[offset:] + WORKERS[:offset]:
                cold = work / f"cold-{n}"
                with reservation(args.lock), tempfile.TemporaryDirectory(dir=work) as temp:
                    dst = Path(temp)/"warm" if i else cold
                    row = trial(dst, packets, args.blender, recipe, base, n, i, cold)
                rows.append(row)
                encoded = batch.encode(row)
                qa.need(ledger.write(encoded) == len(encoded), "short timing ledger write")
                ledger.flush()
                # Progress is outside the timed interval; stdout stays JSON-only.
                print(encoded.decode(), file=sys.stderr, end="", flush=True)
    with reservation(args.lock):
        qa.need(_toolchain(args.binary, args.blender) == recipe["toolchain_sha256"],
                "toolchain changed during benchmark")
    result = dict(scope="packet→preview including all Blender QA + byte scan; excludes native index and census",
                  workers=aggregate(rows), recipe=recipe, measured_runs=len(rows),
                  native_index_live=False, host_reserve_mib=FROZEN_HOST_RESERVE_MIB,
                  inputs=[case["variant_id"] for case, _, _ in packets], timings_sha256=qa.fh(root/"timings.jsonl"))
    with (root/"summary.json").open("xb") as f:
        f.write(batch.encode(result))
    print(batch.encode(result).decode(), end="")


if __name__ == "__main__":
    main()
