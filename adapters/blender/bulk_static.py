"""Export an entire reviewed static-job ledger without a hand-curated batch size."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, nullcontext
import hashlib
from itertools import islice
import json
import os
from pathlib import Path
import re
import selectors
import shutil
import subprocess
import tempfile
from threading import Lock

from .export_static import digest, export_packet
from .proof_static import check_packet

SCOPE_FIELDS = ("owner_id", "renderer_id", "mesh_id", "source_sha256")
ID = re.compile(r"[0-9a-f]{64}")
MAX_JOBS = 120_000  # Native protocol capacity, not a batch size.
HEADROOM = 64 << 20


def require(condition, message):
    if not condition:
        raise ValueError(message)


def identity(value):
    require(isinstance(value, str) and ID.fullmatch(value), "invalid source identity")
    return value


def inputs(jobs, review):
    raw = jobs.read_bytes()
    rows = [json.loads(line) for line in raw.splitlines() if line.strip()]
    require(0 < len(rows) <= MAX_JOBS, "empty or oversized job ledger")
    by_id = {}
    for row in rows:
        key = identity(row["variant_id"])
        require(key not in by_id, "duplicate job identity")
        for field in (*SCOPE_FIELDS, "build_id"):
            identity(row[field])
        by_id[key] = row
    require(len({r["build_id"] for r in rows}) == 1, "mixed source builds")
    approved = set()
    for entry in json.loads(review.read_bytes())["rows"]:
        key = identity(entry["key"])
        require(key not in approved, "duplicate review identity")
        require(key in by_id and all(entry[k] == by_id[key][k] for k in SCOPE_FIELDS),
                "review does not match job source binding")
        approved.add(key)
    return rows, approved, hashlib.sha256(raw).hexdigest()


def dispatch(rows, approved, process, has_space, workers=1):
    """Keep all ledger entries visible, including scoped-out and deferred ones."""
    with ThreadPoolExecutor(max_workers=workers) as pool:
        iterator = iter(rows)
        while group := list(islice(iterator, workers)):
            queued = []
            for row in group:
                key = row["variant_id"]
                if key not in approved:
                    queued.append({"status": "HOLD_SCOPE", "reason": "no exact scenery review"})
                elif not has_space():
                    queued.append({"status": "DEFERRED_STORAGE", "reason": "free-space reserve"})
                else:
                    queued.append(pool.submit(process, row))
            for row, entry in zip(group, queued, strict=True):
                verdict = entry if isinstance(entry, dict) else entry.result()
                yield {**verdict, "variant_id": row["variant_id"], "mesh_id": row["mesh_id"]}


class NativeWorker:
    def __init__(self, proc, build):
        self.proc = proc
        self.seq = 0
        self.broken = False
        self.lock = Lock()
        start = self.receive(180)
        require(start.get("status") == "INDEX_READY" and start.get("build") == build,
                "native index disagrees with planned build")

    def receive(self, timeout):
        with selectors.DefaultSelector() as selector:
            selector.register(self.proc.stdout, selectors.EVENT_READ)
            if not selector.select(timeout):
                raise TimeoutError("native worker response timed out")
        raw = self.proc.stdout.readline(65537)
        require(raw.endswith(b"\n") and len(raw) <= 65536, "missing or invalid native response")
        return json.loads(raw)

    def select(self, row):
        with self.lock:
            if self.broken:
                raise RuntimeError("native worker unavailable")
            try:
                slots = bool(row.get("typed_slots"))
                data = {k: row[k] for k in ("owner_id", "renderer_id")}
                data["slots"] = slots
                self.proc.stdin.write(json.dumps(data).encode() + b"\n")
                self.proc.stdin.flush()
                reply = self.receive(90)
                seq = self.seq
                require(reply.get("seq") == seq and reply.get("status") in {"STATIC_INPUT", "HOLD"},
                        "out-of-order or invalid native response")
                self.seq += 1
                return seq, reply, slots
            except (OSError, ValueError, KeyError):
                self.broken = True
                raise


@contextmanager
def native_worker(binary, source, packets, log, build):
    with log.open("xb") as stderr, subprocess.Popen(
        [binary, "static-worker", source, packets], stdin=subprocess.PIPE,
        stdout=subprocess.PIPE, stderr=stderr,
    ) as proc:
        try:
            yield NativeWorker(proc, build)
        finally:
            try:
                proc.stdin.close()
            except BrokenPipeError:
                pass
            try:
                proc.wait(timeout=4)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


def verify_single_slot(manifest, row):
    """Handle the exact typed one-slot jobs in the current ledger."""
    require(len(manifest.get("slots", ())) == 1, "missing ordered multi-slot plan")
    slot = manifest["slots"][0]
    require(manifest["material_ids"] == [row["material_id"]]
            and slot["texture_id"] == row["texture_id"]
            and slot.get("emission_texture_id") == row.get("emission_texture_id")
            and slot.get("ao_texture_id") == row.get("ao_texture_id"),
            "typed single-slot plan differs")


def run(binary, blender, source, jobs, review, output, *, workers=2, min_free_mib=256):
    rows, approved, ledger_sha256 = inputs(jobs, review)
    require(1 <= workers <= 4 and min_free_mib >= 64, "invalid worker count or storage reserve")
    source, output = source.resolve(strict=True), output.resolve()
    require(source.is_dir() and not output.is_relative_to(source) and not source.is_relative_to(output),
            "output must not overlap source")
    threshold = (min_free_mib << 20) + workers * HEADROOM
    output.mkdir(mode=0o700)
    build = rows[0]["build_id"]
    has_space = lambda: shutil.disk_usage(output).free >= threshold
    with tempfile.TemporaryDirectory(dir=output, prefix=".work-") as location:
        work = Path(location)
        packets = work / "packets"
        packets.mkdir(mode=0o700)
        with (native_worker(binary, source, packets, output / "native.log", build)
              if approved and has_space() else nullcontext()) as native:
            def process(row):
                try:
                    seq, reply, slots = native.select(row)
                except (OSError, ValueError, RuntimeError, KeyError) as err:
                    return {"status": "DEFERRED_WORKER", "reason": type(err).__name__}
                if reply["status"] == "HOLD":
                    return {"status": "HOLD_SOURCE", "reason": reply["reason"]}
                packet = packets / f"{seq:06d}"
                key = row["variant_id"]
                expected = {"mesh_id": row["mesh_id"], "build": build}
                if not slots:
                    expected["texture_id"] = row["texture_id"]
                try:
                    packet_proof = check_packet(packet)
                    manifest = packet_proof["manifest"]
                    authored = packet_proof["authored"]["slots"]
                    selection = packet_proof["selection"]
                    require(selection["root"]["source_sha256"] == row["source_sha256"],
                            "unexpected source bytes")
                    if slots:
                        if "material_ids" in row and "texture_ids" in row:
                            require(manifest["material_ids"] == row["material_ids"]
                                    and manifest["texture_ids"] == row["texture_ids"], "slot plan differs")
                        else:
                            # The current ledger also records typed single-slot variants.
                            verify_single_slot(manifest, row)
                    else:
                        require([s["material_id"] for s in authored] == [row["material_id"]]
                                and manifest.get("emission_texture_id") == row.get("emission_texture_id"),
                                "material plan differs")
                    if "shader_sha256" in row:
                        shaders = [node["sha256"] for node in selection["linked"]
                                   if node.get("id") == authored[0]["shader_id"]]
                        require(shaders == [row["shader_sha256"]], "shader plan differs")
                    with tempfile.TemporaryDirectory(dir=work, prefix="blend-") as stage:
                        receipt = export_packet(blender, packet, reply, row["owner_id"], row["renderer_id"],
                                                output / key, Path(stage) / "result", slots=slots,
                                                sample_legacy=True, expected_ids=expected)
                    file = output / key / "asset.blend"
                    return {"status": "PREVIEW", "file": f"{key}/asset.blend",
                            "sha256": receipt["sha256"], "bytes": file.stat().st_size}
                except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as err:
                    return {"status": "HOLD_VERIFY", "reason": type(err).__name__ + ": " + str(err)[:240]}
                finally:
                    if packet.is_dir() and not packet.is_symlink():
                        shutil.rmtree(packet)

            counts = Counter()
            with (output / "results.jsonl").open("x", encoding="utf-8") as stream:
                for outcome in dispatch(rows, approved, process, lambda: native is not None and has_space(), workers):
                    stream.write(json.dumps(outcome, allow_nan=False) + "\n")
                    stream.flush()
                    counts[outcome["status"]] += 1
    summary = {"jobs": len(rows), "counts": dict(counts), "ledger_sha256": ledger_sha256,
               "results_sha256": digest(output / "results.jsonl"),
               "build": build, "ready": 0}
    (output / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    return summary


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for flag in ("binary", "blender", "source", "jobs", "review", "output"):
        cli.add_argument("--" + flag, type=Path, required=True)
    cli.add_argument("--workers", type=int, default=2)
    cli.add_argument("--min-free-mib", type=int, default=256)
    args = cli.parse_args()
    try:
        print(json.dumps(run(**vars(args))))
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()
