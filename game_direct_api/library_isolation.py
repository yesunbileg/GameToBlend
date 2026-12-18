"""Deny source, cache and review access at the Blender process boundary."""

from contextlib import contextmanager
from contextvars import ContextVar
import os
from pathlib import Path
import shutil

from .dots import require
from .dots_v2 import digest
from .library_gate import encode, file_hash

_active = ContextVar("library_isolation", default=None)
_log_dir = ContextVar("library_log_dir", default=None)
PROBES = ("cache", "review", "source", "stage")
RUNTIME = ("/usr", "/lib", "/lib64", "/bin", "/etc/fonts", "/etc/ld.so.cache")


def isolated():
    return _active.get() is not None


def probe_targets(targets, exposed=()):
    require(sorted(targets) == list(PROBES), "incomplete isolation probes")
    paths = {}
    seen = set()
    for role, p in targets.items():
        p = Path(p)
        require(
            p.is_absolute() and p.is_file() and p.resolve(strict=True) == p and not p.is_symlink(),
            "probe not a real regular file",
        )
        require(not any(p.is_relative_to(d) for d in (*RUNTIME, *exposed)), "probe would be exposed")
        with p.open("rb") as fh:
            st = os.fstat(fh.fileno())
            require(fh.read(1), "empty probe")
        key = st.st_dev, st.st_ino
        require(key not in seen, "duplicated probe")
        seen.add(key)
        paths[role] = str(p)
    return paths


def capture_failure(source):
    """Preserve a bounded traceback in the creating private run only, never in the library."""
    import stat

    directory = _log_dir.get()
    if directory is None or not source.is_file() or source.is_symlink():
        return
    require(
        directory.resolve(strict=True) == directory
        and directory.is_dir()
        and directory.stat().st_uid == os.getuid()
        and not directory.stat().st_mode & 0o077,
        "private log root changed",
    )
    with source.open("rb") as handle:
        handle.seek(max(0, os.fstat(handle.fileno()).st_size - 8192))
        raw = handle.read(8192)
    flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(directory / "isolation.log", flags, 0o600), "ab") as out:
        st = os.fstat(out.fileno())
        require(
            stat.S_ISREG(st.st_mode)
            and st.st_nlink == 1
            and st.st_uid == os.getuid()
            and not st.st_mode & 0o077,
            "unexpected private log",
        )
        if st.st_size < (1 << 20):
            out.write(raw + b"\n")


@contextmanager
def verification_context(targets, *, log_dir=None):
    token = _active.set(probe_targets(targets))
    log_token = _log_dir.set(log_dir)
    try:
        yield
    finally:
        _log_dir.reset(log_token)
        _active.reset(token)


def trusted_files(driver):
    """Exact source allowlist kept outside the data and review volumes."""
    package = driver.parents[2] / "game_direct_api"
    adapter_names = (
        "library_asset",
        "preview_static",
        "material_ready",
        "proof_static",
        "prefab_root",
        "scene_rig",
        "verify_geometry",
        "preview_mesh",
        "preview_material",
        "slot_packet",
        "material_sampling",
        "swatch_precision",
        "rig_contract",
        "rig_portable",
        "rig_source",
        "rig_oracle",
        "rig_material",
        "verify_rig",
    )
    script_paths = [package / name for name in ("__init__.py", "dots.py", "dots_v2.py")]
    script_paths.extend(driver.parent / (name + ".py") for name in adapter_names)
    return script_paths


def trusted_digest(driver):
    return digest({str(f.relative_to(driver.parents[2])): file_hash(f) for f in trusted_files(driver)})


def command(executable, driver, mode, requests, directory):
    """Only verified copies, pinned checker scripts and runtime data are visible."""
    require(isolated() and mode in ("verify", "collection"), "invalid detached verification")
    bwrap = shutil.which("bwrap")
    require(bwrap, "bubblewrap required for complete verification")
    executable = Path(executable).resolve(strict=True)
    driver = driver.resolve(strict=True)
    directory = directory.resolve(strict=True)
    targets = probe_targets(_active.get(), (executable.parent, driver.parent, directory))
    audited = []
    for request in requests:
        p = Path(request["file"])
        require(
            p.parent == directory
            and p.is_file()
            and not p.is_symlink()
            and p.suffix == ".blend"
            and p.stat().st_nlink == 1,
            "expected isolated local copy",
        )
        require(
            "source" not in request and "target" not in request and "packet" not in request,
            "unexpected private path in verification request",
        )
        audited.append(dict(request, file="/work/" + p.name))
    with (directory / "isolation.json").open("xb") as challenge:
        challenge.write(
            encode(
                dict(
                    targets=targets,
                    namespace=os.readlink("/proc/self/ns/mnt"),
                    driver_sha256=file_hash(driver),
                    trusted_sha256=trusted_digest(driver),
                )
            )
        )
    cmd = [
        bwrap,
        "--unshare-user",
        "--unshare-pid",
        "--unshare-ipc",
        "--unshare-uts",
        "--die-with-parent",
        "--new-session",
        "--cap-drop",
        "ALL",
        "--ro-bind",
        "/usr",
        "/usr",
        "--proc",
        "/proc",
        "--dev",
        "/dev",
        "--tmpfs",
        "/tmp",
    ]
    for path in map(Path, RUNTIME[1:]):
        if path.is_symlink():
            cmd.extend(("--symlink", os.readlink(path), str(path)))
        elif path.exists():
            cmd.extend(("--ro-bind", str(path), str(path)))
    if executable.is_relative_to("/usr"):
        exe = str(executable)
    else:
        cmd.extend(("--ro-bind", str(executable.parent), "/blender"))
        exe = "/blender/" + executable.name
    # Preserve the checkout-relative package boundary without exposing the
    # project, caches or user profile. Blender scripts import siblings, and
    # the independent material/rig checks import only the two DOTS contracts.
    trusted = Path("/trusted")
    for script in trusted_files(driver):
        require(
            script.is_file()
            and script.resolve(strict=True) == script
            and str(script) not in targets.values(),
            "unexpected trusted verifier script",
        )
        cmd.extend(("--ro-bind", str(script), str(trusted / script.relative_to(driver.parents[2]))))
    cmd.extend(
        (
            "--bind",
            str(directory),
            "/work",
            "--chdir",
            "/work",
            "--clearenv",
        )
    )
    for k, v in dict(
        PATH="/usr/bin:/bin",
        HOME="/tmp",
        TMPDIR="/tmp",
        LANG="C.UTF-8",
        PYTHONDONTWRITEBYTECODE="1",
        OMP_NUM_THREADS="1",
        OPENBLAS_NUM_THREADS="1",
    ).items():
        cmd.extend(("--setenv", k, v))
    cmd.extend(
        (
            "--",
            exe,
            "-b",
            "--factory-startup",
            "--disable-autoexec",
            "--threads",
            "1",
            "--python-exit-code",
            "91",
            "--python",
            "/trusted/adapters/blender/" + driver.name,
            "--",
            mode,
            "/work/jobs.json",
            "/work/results.jsonl",
        )
    )
    return cmd, audited


def check_receipt(receipt, driver):
    require(
        isinstance(receipt, dict)
        and receipt.get("driver_sha256") == file_hash(driver)
        and receipt.get("trusted_sha256") == trusted_digest(driver)
        and receipt.get("denied") == list(PROBES)
        and receipt.get("mount_namespace_changed") is True
        and receipt.get("edit_saved_reopened") is True,
        "invalid isolation/edit receipt",
    )
