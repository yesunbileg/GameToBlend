"""Observe file access of an explicitly supplied authorized process using strace."""
import os
import shutil
import subprocess
from pathlib import Path
from .observer import parse_trace


def capture(command, log_path, *, timeout=30, cwd=None):
    if not command or timeout <= 0:
        raise ValueError("nonempty command and positive timeout required")
    executable = shutil.which("strace")
    if not executable:
        raise RuntimeError("strace not installed")
    path = Path(log_path)
    # Reserve an exclusive, private log before starting the observer.
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)
    args = [executable, "-f", "-qq", "-yy", "-s", "4096",
            "-e", "trace=open,openat,openat2", "-o", str(path.resolve()), "--", *command]
    try:
        proc = subprocess.run(args, cwd=cwd, timeout=timeout, check=False)
        status, code = "exited", proc.returncode
    except subprocess.TimeoutExpired:
        status, code = "timed_out", None
    events = parse_trace(path.read_text(errors="replace"))
    return {"status": status, "exit_code": code, "log": str(path),
            "events": events, "coverage": "file opens only; not internal engine calls"}
