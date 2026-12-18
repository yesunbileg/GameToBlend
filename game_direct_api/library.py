"""Offline creator-library coordinator. Stages privately and never modifies a source."""

import ctypes
import os
import re
import shutil
import subprocess
import sys
import time
from contextlib import contextmanager, nullcontext
from pathlib import Path
from uuid import uuid4

from adapters.blender.export_static import publish as publish_new

from .dots import require
from .library_gate import (
    BUILD,
    ROOT,
    VERSION,
    confined,
    document,
    encode,
    file_hash,
    verify_source,
)

INVENTORY = "library.index.json"
COHORTS = ("all", "diffuse", "trainstation", "expanded")


def locations(source, output):
    source, output = Path(source), Path(output)
    require(source.is_dir() and not source.is_symlink(), "invalid input directory")
    source = source.resolve(strict=True)
    require(output.name not in ("", ".", "..") and not output.is_symlink(), "unsafe output")
    output = output.parent.resolve(strict=True) / output.name
    cache = output.with_name("." + output.name + ".gdatb-cache")
    for p in (output, cache):
        require(
            not p.is_symlink() and not p.is_relative_to(source) and not source.is_relative_to(p),
            "library and source must be separate",
        )
    return source, output


def inventory(root):
    require(root.is_dir() and not root.is_symlink(), "expected a library directory")
    files = {}
    for p in sorted(root.rglob("*")):
        require(not p.is_symlink(), "symlink in library")
        name = p.relative_to(root).as_posix()
        if name != INVENTORY:
            files[name] = None if p.is_dir() else file_hash(p)
    return files


def seal(root, run):
    with (root / INVENTORY).open("xb") as f:
        f.write(encode(dict(schema=VERSION, build=BUILD, run=run, files=inventory(root))))


def inspect(root):
    """Detect edited, missing, or added files before attempting a resume."""
    require(root.is_dir() and not root.is_symlink(), "unmanaged library")
    index = document(root, INVENTORY)
    require(
        index.get("schema") == VERSION
        and index.get("build") == BUILD
        and isinstance(index.get("run"), str)
        and re.fullmatch("[0-9a-f]{32}", index["run"]),
        "unrecognized library or source",
    )
    require(index.get("files") == inventory(root), "library changed; choose a new output")
    return index


def exchange(a, b):
    # Linux atomic RENAME_EXCHANGE: both names remain valid throughout. Never
    # emulate it with separate renames that can lose the old path after a crash.
    fn = getattr(ctypes.CDLL(None, use_errno=True), "renameat2", None)
    if fn is None or not sys.platform.startswith("linux"):
        raise OSError("atomic resume unavailable; use a fresh output")
    fn.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    fn.restype = ctypes.c_int
    if fn(-100, os.fsencode(a), -100, os.fsencode(b), 2):
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code))


def publish(stage, output, prior):
    """After exchange, the old version lives under the new run's backup name."""
    expected = inspect(stage)
    if prior is None:
        publish_new(stage, output)
        return
    require(inspect(output) == prior, "library changed while preparing update")
    exchange(stage, output)
    try:
        require(
            inspect(stage) == prior and inspect(output) == expected, "library changed during exchange"
        )
    except BaseException:
        exchange(stage, output)
        raise


def tool(explicit, variable, name):
    if explicit is not None or os.environ.get(variable):
        options = [Path(explicit or os.environ[variable]).expanduser()]
    else:
        options = []
        if variable == "GDATB_BINARY":
            target = Path(os.environ.get("CARGO_TARGET_DIR", ROOT / "target"))
            options.extend(target / p / name for p in ("release", "debug"))
        found = shutil.which(name)
        if found:
            options.append(Path(found))
    for option in options:
        if option.is_file() and os.access(option, os.X_OK):
            path = option.resolve(strict=True)
            if variable == "GDATB_BINARY":
                with path.open("rb") as f:
                    require(f.read(2) != b"#!", "point --binary at the native Rust executable")
            return path
    raise ValueError("missing " + name + "; set " + variable + " or supply the executable path")


@contextmanager
def locked(cache):
    """Serialize updates using the directory descriptor; no global lock files."""
    import fcntl

    cache.mkdir(mode=0o700, exist_ok=True)
    fd = os.open(cache, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        stat = os.fstat(fd)
        require(stat.st_uid == os.getuid() and not stat.st_mode & 0o077, "private cache required")
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


def run_batch(
    source,
    batch,
    binary,
    blender,
    workers,
    profile,
    max_jobs,
    previous,
    *,
    complete=False,
    textures=None,
    partial=None,
):
    runner = ROOT / "examples" / "auto_export" / "export_batch.py"
    args = [sys.executable, "-B", str(runner)]
    launch = args + [
        "--binary",
        binary,
        "--blender",
        blender,
        "--source",
        source,
        "--output",
        batch,
        "--blender-workers",
        str(workers),
        "--profile",
        profile,
    ]
    if max_jobs is not None:
        launch.extend(("--max-jobs", str(max_jobs)))
    if previous is not None:
        launch.extend(("--resume", previous))
    if partial is not None:
        launch.extend(("--partial", partial))
    environment = os.environ.copy()
    if complete:
        require(textures is not None, "texture cache missing")
        launch.extend(
            (
                "--compact-census",
                "--retain-packets",
                "--texture-report",
                batch.parent / "texture-census.json",
                "--max-seconds",
                "86400",
                "--max-mib",
                "8192",
            )
        )
        if os.environ.get("GDATB_COMPACT_PRIVATE") == "1":
            launch.append("--compact-workers")
        if profile == "expanded":
            launch.extend(("--supplemental", "--supplemental-tint"))
        environment["GDATB_TEXTURE_CACHE"] = str(textures)
    with (batch.parent / "worker.log").open("xb") as log:
        for command in (launch, args + ["--verify", batch]):
            ret = subprocess.run(
                command, cwd=ROOT, env=environment, stdout=log, stderr=subprocess.STDOUT, check=False
            )
            if ret.returncode:
                raise RuntimeError(
                    f"batch or ledger verification failed ({ret.returncode}); "
                    "see private run's worker.log"
                )


def build(
    source,
    output,
    *,
    binary=None,
    blender=None,
    workers=3,
    resume=False,
    max_jobs=None,
    profile="all",
    scene_reports=(),
    rig_reports=(),
    complete=False,
    skip_maps=False,
):
    """Build a new, sealed version; never resume from a changed public artifact."""
    require(type(skip_maps) is bool and (complete or not skip_maps), "--skip-maps requires --complete")
    require(
        not complete or not (scene_reports or rig_reports), "manual reports incompatible with --complete"
    )
    started = time.monotonic()
    source, output = locations(source, output)
    require(
        type(workers) is int and 1 <= workers <= 4 and profile in COHORTS,
        "invalid worker count or profile",
    )
    require(max_jobs is None or (type(max_jobs) is int and max_jobs > 0), "invalid job limit")
    if output.exists():
        require(resume, "output exists; choose a new folder or --resume")
        inspect(output)
    # An unchanged resume can reuse sealed assets without starting a Blender
    # worker. Leave those runs to the existing per-job post-index admission.
    if not resume:
        from examples.auto_export.parallel_limits import MIB, minimum_export_disk_bytes

        free = shutil.disk_usage(output.parent).free
        minimum = minimum_export_disk_bytes()
        if free < minimum:
            raise OSError(
                f"library export preflight: {free // MIB} MiB available, "
                f"at least {minimum // MIB} MiB required for one worker before indexing; "
                "choose a destination with more space"
            )
    binary = tool(binary, "GDATB_BINARY", "game-direct-api")
    blender = tool(blender, "BLENDER", "blender")
    cache = output.with_name("." + output.name + ".gdatb-cache")
    from .library_catalog import assemble

    with locked(cache):
        prior, previous = None, None
        if output.exists():
            require(resume, "output appeared before publication")
            prior = inspect(output)
            require(
                not skip_maps or not any(
                    name.startswith(("Maps/", "Preview/Maps/")) and name.endswith(".blend")
                    for name in prior["files"]
                ),
                "--skip-maps cannot replace a library containing maps; choose a new output",
            )
            prior_file = confined(cache, prior["run"] + "/sealed.sha256")
            require(
                prior_file.read_text() == file_hash(output / INVENTORY),
                "old library index changed; use fresh output",
            )
            previous = cache / prior["run"] / "batch"
            require(not previous.is_symlink() and previous.is_dir(), "no worker ledger to resume")
        run = uuid4().hex
        private = cache / run
        private.mkdir(mode=0o700)
        batch = private / "batch"
        stage = private / ("unpublished" if complete else "previous-library")
        known = verify_source(source)
        tools = dict(native=file_hash(binary), blender=file_hash(blender))
        plan = None
        partial = None
        if resume:
            from .static_recovery import find_partial

            partial = find_partial(cache, exclude_run=run)
        if complete:
            from .library_complete import CompleteRun, check_results

            plan = CompleteRun(source, binary, blender, private, max_jobs=max_jobs, skip_maps=skip_maps)
            plan.prepare_textures()
        with plan.clock("static") if plan else nullcontext():
            run_batch(
                source,
                batch,
                binary,
                blender,
                workers,
                profile,
                max_jobs,
                previous,
                complete=complete,
                textures=plan.textures if plan else None,
                partial=partial,
            )
        if plan:
            scene_reports, rig_reports = plan.supplements()
        stage.mkdir()
        result = assemble(
            batch,
            stage,
            blender,
            known,
            tools,
            profile,
            workers,
            started,
            scene_reports=scene_reports,
            rig_reports=rig_reports,
            plan=plan,
        )
        if plan:
            check_results(result, bounded=max_jobs is not None, skip_maps=skip_maps)
        require(
            tools == dict(native=file_hash(binary), blender=file_hash(blender)),
            "executables changed during build",
        )
        require(verify_source(source) == known, "input changed during build")
        seal(stage, run)
        if plan:
            stage = plan.final_audit(stage, result)
            require(
                tools == dict(native=file_hash(binary), blender=file_hash(blender))
                and verify_source(source) == known,
                "verification inputs changed",
            )
        if prior:
            # A smaller budget, classifier regression or bad QA must not replace
            # a previous working collection with fewer verified variants.
            existing = {name for name in prior["files"] if name.endswith(".blend")}
            after = set(inspect(stage)["files"])
            require(
                all(
                    name in after
                    or (
                        complete
                        and name.startswith("Preview/Props/")
                        and name.removeprefix("Preview/") in after
                    )
                    for name in existing
                ),
                "resume would remove verified assets",
            )
        with (private / "sealed.sha256").open("x") as f:
            f.write(file_hash(stage / INVENTORY))
        publish(stage, output, prior)
        result.update(
            run=run,
            resumed=prior is not None or partial is not None,
            wall_seconds=round(time.monotonic() - started, 3),
        )
        return result


def audit(output, *, blender=None):
    """Verify a previously published library without using any game files."""
    from .library_blender import verify_library
    from .library_catalog import check_catalog

    from .library_isolation import isolated, verification_context

    index = inspect(output)
    if blender is not None and not isolated() and os.environ.get("GDATB_ISOLATED_AUDIT") == "1":
        from .library_complete import probes, review_location

        require(os.environ.get("SOURCE_ROOT"), "SOURCE_ROOT required for host denial probes")
        source = Path(os.environ["SOURCE_ROOT"]).resolve(strict=True)
        private = output.resolve().with_name("." + output.name + ".gdatb-cache") / index["run"]
        review = review_location(source, private)
        with verification_context(probes(source, private, review, private / "unpublished")):
            return audit(output, blender=blender)
    executable = tool(blender, "BLENDER", "blender") if blender is not None else None
    refs, supplements = check_catalog(output, executable=executable, include_collections=True)
    rechecked = None
    if blender is not None:
        rechecked = verify_library(executable, output, refs)
        require(rechecked == len(refs), "incomplete fresh Blender checks")
        rechecked += supplements
    require(index == inspect(output), "library changed during audit")
    return dict(
        status="valid",
        run=index["run"],
        files_verified=len(refs) + supplements,
        blender_rechecked=rechecked,
        isolated_recheck=bool(blender and isolated()),
        runtime_verified=False,
    )
