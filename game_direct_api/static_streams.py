"""Lossless private storage adapter. Logical names are stable across both formats."""
from contextlib import contextmanager
import gzip
import os
from pathlib import Path
import zlib

from .dots import loads, require

NAMES = ("instances.jsonl", "assets.jsonl")
MAX_LINE = 1 << 20
MAX_BYTES = 1 << 30


@contextmanager
def writer(path, *, compact):
    require(path.name in NAMES and not any(os.path.lexists(x) for x in (path, path.with_suffix(".jsonl.gz"))),
            "existing census stream")
    target = path.with_suffix(".jsonl.gz") if compact else path
    with target.open("xb") as stream:
        if compact:
            with gzip.GzipFile(filename="",mode="wb",fileobj=stream,compresslevel=1,mtime=0) as compressed:
                yield compressed
        else:
            yield stream


def physical(path):
    require(path.name in NAMES and path.parent.is_dir() and not path.parent.is_symlink(),
            "unrecognized census stream")
    found = [p for p in (path, path.with_suffix(".jsonl.gz")) if os.path.lexists(p)]
    require(len(found) == 1, "ambiguous or missing census stream")
    path = found[0]
    require(not path.is_symlink() and path.is_file() and 0 < path.stat().st_size <= MAX_BYTES,
            "invalid census stream")
    return path


def names(root):
    return ("status.json", *(physical(root/name).name for name in NAMES))


def raw_lines(path):
    target = physical(path)
    opener = gzip.open if target.suffix == ".gz" else open
    total = 0
    try:
        with opener(target, "rb") as stream:
            while line := stream.readline(MAX_LINE + 1):
                total += len(line)
                require(total <= MAX_BYTES and line.endswith(b"\n") and len(line) <= MAX_LINE,
                        "partial or oversized census stream")
                yield line
    except (EOFError, gzip.BadGzipFile, zlib.error) as exc:
        raise ValueError("truncated or invalid census compression") from exc


def records(root, name):
    root = Path(root)
    require(name in (*NAMES, *("census/" + filename for filename in NAMES)),
            "unrecognized census path")
    path = root / name
    require(all(p.is_dir() and not p.is_symlink() for p in (root, path.parent)),
            "invalid census directory")
    for line in raw_lines(path):
        row = loads(line)
        require(isinstance(row, dict), "expected census object")
        yield row
