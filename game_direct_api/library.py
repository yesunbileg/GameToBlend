"""Offline creator-library coordinator. Stages privately and never modifies a source."""

import ctypes
import os
import re
import shutil
import subprocess
import sys
import time
from contextlib import contextmanager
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


def run_batch(source, batch, binary, blender, workers, profile, max_jobs, previous):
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
    with (batch.parent / "worker.log").open("xb") as log:
        for command in (launch, args + ["--verify", batch]):
            ret = subprocess.run(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, check=False)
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
):
    """Build a new, sealed version; never resume from a changed public artifact."""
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
    binary = tool(binary, "GDATB_BINARY", "game-direct-api")
    blender = tool(blender, "BLENDER", "blender")
    cache = output.with_name("." + output.name + ".gdatb-cache")
    from .library_catalog import assemble

    with locked(cache):
        prior, previous = None, None
        if output.exists():
            require(resume, "output appeared before publication")
            prior = inspect(output)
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
        stage = private / "previous-library"
        known = verify_source(source)
        tools = dict(native=file_hash(binary), blender=file_hash(blender))
        run_batch(source, batch, binary, blender, workers, profile, max_jobs, previous)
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
        )
        require(
            tools == dict(native=file_hash(binary), blender=file_hash(blender)),
            "executables changed during build",
        )
        require(verify_source(source) == known, "input changed during build")
        seal(stage, run)
        if prior:
            # A smaller budget, classifier regression or bad QA must not replace
            # a previous working collection with fewer verified variants.
            existing = {name for name in prior["files"] if name.endswith(".blend")}
            require(existing <= set(inspect(stage)["files"]), "resume would remove verified assets")
        with (private / "sealed.sha256").open("x") as f:
            f.write(file_hash(stage / INVENTORY))
        publish(stage, output, prior)
        result.update(
            run=run, resumed=prior is not None, wall_seconds=round(time.monotonic() - started, 3)
        )
        return result


def audit(output, *, blender=None):
    """Verify a previously published library without using any game files."""
    from .library_blender import verify_library
    from .library_catalog import check_catalog

    index = inspect(output)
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
        runtime_verified=False,
    )
