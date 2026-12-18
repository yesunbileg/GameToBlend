"""One fresh complete run. No selected proof from a manually prepared report."""

from contextlib import contextmanager
from dataclasses import dataclass, field
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

from . import library_gate as gate
from .dots import require
from .library_isolation import verification_context


def review_location(source, private):
    value = os.environ.get("GDATB_REVIEW_CACHE")
    if not value:
        return private
    root = Path(value)
    require(
        root.is_absolute()
        and root.is_dir()
        and root.resolve(strict=True) == root
        and root.stat().st_uid == os.getuid()
        and not root.stat().st_mode & 0o077,
        "expected a real, private review cache",
    )
    cache = private.parent
    output = cache.with_name(cache.name[1:].removesuffix(".gdatb-cache"))
    for path in (source, cache, output, gate.ROOT):
        require(
            not path.is_relative_to(root) and not root.is_relative_to(path),
            "overlapping review directory",
        )
    return root / private.name


def fresh(path):
    path.mkdir(mode=0o700)
    return path


def probes(source, private, review, stage):
    return dict(
        source=gate.confined(source, next(iter(gate.baseline()))),
        review=gate.confined(review, "rig/rig-census.json"),
        cache=gate.confined(private, "batch/summary.json"),
        stage=gate.confined(stage, "blender_assets.cats.txt"),
    )


def check_results(result, *, bounded, skip_maps=False):
    require(result.get("maps_requested", True) is (not skip_maps), "wrong map scope")
    if skip_maps:
        require(
            result["maps"] == {} and "Maps" not in result["collection_previews"],
            "unrequested map export",
        )
    require(result["blender_files"] > 0, "empty complete export")
    for label in ("variants", "maps"):
        states = result[label]
        require(not states.get("FAILED"), "failed " + label + ": inspect private ledger")
        require(bounded or not states.get("NOT_RUN_BUDGET"), "incomplete " + label + ": increase budget")


def relocate(stage, *, compact=False):
    """Copy only indexed bytes into a disjoint directory. Never mutate a public library."""
    from .library import INVENTORY, inspect

    require(stage.name == "unpublished", "expected a fresh unpublished stage")
    index = inspect(stage)
    target = fresh(stage.parent / "previous-library")
    for name, sha in index["files"].items():
        dest = target / name
        if sha is None:
            dest.mkdir(parents=True, exist_ok=True)
            continue
        source = gate.confined(stage, name)
        dest.parent.mkdir(parents=True, exist_ok=True)
        with source.open("rb") as reader, dest.open("xb") as writer:
            shutil.copyfileobj(reader, writer)
        require(gate.file_hash(source) == sha == gate.file_hash(dest), "copy changed")
        if compact and name.endswith(".blend"):
            require(source.stat().st_nlink == 1 and dest.stat().st_nlink == 1, "linked staging output")
            source.unlink()
    shutil.copyfile(stage / INVENTORY, target / INVENTORY)
    require(
        inspect(target) == index
        and gate.file_hash(stage / INVENTORY) == gate.file_hash(target / INVENTORY),
        "relocation failed",
    )
    return target


@dataclass
class CompleteRun:
    source: Path
    binary: Path
    blender: Path
    private: Path
    max_jobs: int | None = None
    timings: dict = field(default_factory=dict)
    skip_maps: bool = False

    def __post_init__(self):
        self.compact = os.environ.get("GDATB_COMPACT_PRIVATE") == "1"
        self.review = review_location(self.source, self.private)
        if self.review != self.private:
            fresh(self.review)
        self.textures = self.private.parent / "texture-cache"
        self.texture_report = self.private / "texture-census.json"
        self.batch = self.private / "batch"
        self.prefab = fresh(self.review / "prefab")
        self.scene = self.review / "scene"
        if not self.skip_maps:
            fresh(self.scene)
        self.rig = fresh(self.review / "rig")
        self.exchange = {}
        self.typed = {}
        self.hierarchy = {}
        self.roots = {}

    def _phase_event(self, phase, status, **fields):
        with (self.private / "phases.jsonl").open("ab") as log:
            log.write(gate.encode(dict(phase=phase, status=status, **fields)))

    @contextmanager
    def clock(self, phase):
        self._phase_event(phase, "started")
        started = time.monotonic()
        try:
            yield
        except BaseException as exc:
            self.timings[phase] = elapsed = round(time.monotonic() - started, 3)
            try:
                self._phase_event(phase, "failed", seconds=elapsed, error_type=type(exc).__name__)
            except OSError:
                # Progress logging must not hide the error that stopped the phase.
                exc.add_note("Could not record failure in the phase journal.")
            raise
        else:
            self.timings[phase] = elapsed = round(time.monotonic() - started, 3)
            self._phase_event(phase, "completed", seconds=elapsed)

    def prepare_textures(self):
        from .texture_v2 import prepare, validate_census

        with self.clock("textures"):
            data = prepare(self.binary, self.source, self.textures, self.texture_report, complete=True)
            validate_census(data, complete=True)
            require(gate.encode(data) == self.texture_report.read_bytes(), "changed texture evidence")

    def supplements(self):
        from .rig_complete import build_rigs

        args = dict(source=self.source, binary=self.binary, blender=self.blender, batch=self.batch)
        with self.clock("rigs"):
            rigs = build_rigs(**args, private=self.rig)
        if self.skip_maps:
            self._phase_event("scenes", "skipped", reason="not_requested")
            return (), rigs
        from .scene_complete import build_scenes

        with self.clock("scenes"):
            scenes = build_scenes(**args, private=self.scene, rig_reports=rigs, scratch_root=self.private)
        return scenes, rigs

    def prepare_static(self, variants):
        from .library_admission import read_scopes
        from .prefab_worker import build_prefabs
        from .scene_hierarchy import prefab_hierarchy
        from .static_packets import verified_static_packets

        with self.clock("static_proof"):
            for case, path, proof in verified_static_packets(self.batch):
                if proof is None or case["owner_id"] != case["representative_owner_id"]:
                    continue
                vid = gate.hex_id(case["variant_id"])
                require(
                    vid not in self.exchange and path == self.batch / "static-packets" / vid,
                    "duplicate or foreign representative",
                )
                self.exchange[vid] = proof
            require(
                set(self.exchange)
                == {vid for vid, row in variants.items() if row["status"] == "PREVIEW"},
                "missing verified static packets",
            )
            self.hierarchy, self.typed = read_scopes(self, variants)
        with self.clock("prefabs"):
            self.roots = prefab_hierarchy(source=self.source, binary=self.binary)
            return build_prefabs(
                source=self.source,
                binary=self.binary,
                blender=self.blender,
                private=self.prefab,
                hierarchy=self.roots,
                texture_report=self.texture_report,
            )

    def detached(self, stage):
        return verification_context(
            probes(self.source, self.private, self.review, stage), log_dir=self.private
        )

    def retire(self, row, target, sha):
        if not self.compact or row.get("source_scope") == "prefab":
            return
        from .static_archive import archive

        raw = gate.confined(
            self.batch, "batch/PREVIEW/" + gate.hex_id(row["variant_id"]) + "/asset.blend"
        )
        require(
            raw.stat().st_nlink == 1
            and gate.file_hash(raw) == row["sha256"]
            and gate.file_hash(target) == sha,
            "unconfirmed replacement",
        )
        evidence = archive(batch=self.batch, row=row)
        require(
            evidence["sha256"] == row["sha256"] == gate.file_hash(raw)
            and evidence["variant_id"] == row["variant_id"]
            and evidence["encoded_bytes"] > 0
            and gate.hex_id(evidence["dictionary_sha256"])
            and gate.hex_id(evidence["encoded_sha256"]),
            "unverified archive",
        )
        with (self.private / "compaction.jsonl").open("ab") as log:
            log.write(gate.encode(dict(evidence, marked_sha256=sha)))
            log.flush()
            os.fsync(log.fileno())
        raw.unlink()

    def final_audit(self, stage, result):
        from .library import audit

        if self.compact:
            with self.clock("archive_check"), (self.private / "worker.log").open("ab") as log:
                subprocess.run(
                    [
                        sys.executable,
                        "-B",
                        gate.ROOT / "examples/auto_export/export_batch.py",
                        "--verify",
                        self.batch,
                    ],
                    cwd=gate.ROOT,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    env=dict(os.environ, GDATB_TEXTURE_CACHE=str(self.textures)),
                    check=True,
                )
        with self.clock("copy"):
            relocated = relocate(stage, compact=self.compact)
        with self.clock("isolated_audit"), self.detached(stage):
            receipt = audit(relocated, blender=self.blender)
            require(
                receipt["files_verified"] == receipt["blender_rechecked"] == result["blender_files"]
                and receipt.get("isolated_recheck") is True,
                "incomplete isolated verification",
            )
            with (self.private / "detached-audit.json").open("xb") as stream:
                stream.write(gate.encode(receipt))
        result["phase_seconds"] = self.timings
        result["isolated_recheck"] = True
        return relocated
