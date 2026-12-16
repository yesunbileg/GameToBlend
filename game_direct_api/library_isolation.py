"""Deny source, cache and review access at the Blender process boundary."""

from contextlib import contextmanager
from contextvars import ContextVar
import os
from pathlib import Path
import shutil

from .dots import require
from .library_gate import encode, file_hash

_active = ContextVar("library_isolation", default=None)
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


@contextmanager
def verification_context(targets):
    token = _active.set(probe_targets(targets))
    try:
        yield
    finally:
        _active.reset(token)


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
    cmd.extend(
        (
            "--ro-bind",
            str(driver.parent),
            "/trusted",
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
            "/trusted/" + driver.name,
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
        and receipt.get("denied") == list(PROBES)
        and receipt.get("mount_namespace_changed") is True
        and receipt.get("edit_saved_reopened") is True,
        "invalid isolation/edit receipt",
    )
