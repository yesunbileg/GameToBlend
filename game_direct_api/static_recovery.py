"""Discover a single private interrupted run. No file here is ever trusted."""
import os
from pathlib import Path
import re
import stat


def find_partial(cache, *, exclude_run):
    cache = Path(cache)
    if cache.is_symlink() or not cache.is_dir():
        return None
    candidates = []
    for root in cache.iterdir():
        if root.name == exclude_run or not re.fullmatch("[a-f0-9]{32}",root.name):
            continue
        batch = root/"batch"
        ledger = batch/"batch"/"outcome.jsonl"
        try:
            dirs = [item.lstat() for item in (root, batch, ledger.parent)]
            if not all(stat.S_ISDIR(i.st_mode) and i.st_uid == os.getuid()
                       and not i.st_mode & 0o077 for i in dirs):
                continue
            if os.path.lexists(batch/"summary.json"):
                continue
            info = ledger.lstat()
            if (stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid()
                and info.st_nlink == 1 and 0 < info.st_size <= 256 << 20):
                candidates.append((info.st_mtime_ns, root.name, batch))
        except OSError:
            continue
    return max(candidates)[2] if candidates else None
