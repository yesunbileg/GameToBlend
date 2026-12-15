"""Bind one private Rusty stage, packed sources, and the selected legacy code.

The seal detects accidental mixing and code drift. It does not authenticate a
stage from an untrusted producer or replace independent source and Blender QA.
"""
import hashlib
import json
from pathlib import Path
import re
import stat

SCHEMA = "gdatb.rusty.private-stage.v1"
NAME = "stage-manifest.json"
SOURCE_ID = "d08f3d31d1c9c0c7612bfcee"
CORE = ("spec.json", "source-evidence.json", "action-oracle.json")


def require(ok, label):
    if not ok:
        raise ValueError(label)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def encode(doc):
    return json.dumps(doc, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf8")


def unique(pairs):
    d = dict(pairs)
    require(len(d) == len(pairs), "duplicate key in stage JSON")
    return d


def regular_bytes(path, limit):
    before = path.lstat()
    require(path.resolve(strict=True) == path and stat.S_ISREG(before.st_mode)
            and 0 < before.st_size <= limit, "unsupported stage file")
    with path.open("rb") as f:
        data = f.read(limit+1)
    after = path.lstat()
    snapshot = lambda x: (x.st_dev,x.st_ino,x.st_mode,x.st_size,x.st_mtime_ns,x.st_ctime_ns)
    require(len(data) == before.st_size and snapshot(before) == snapshot(after),
            "stage file changed during read")
    return data


def stable_json(data):
    return json.loads(data.decode("utf8"), object_pairs_hook=unique)


def legacy_digest(legacy):
    pkg = legacy / "gametoblend"
    require(pkg.is_dir() and pkg.resolve(strict=True) == pkg, "expected explicit trusted legacy package")
    rows = {}
    for p in sorted(pkg.rglob("*")):
        rel = p.relative_to(pkg)
        if "__pycache__" in rel.parts:
            continue
        require(not p.is_symlink(), "legacy package cannot contain symlinks")
        if p.is_dir():
            continue
        require(len(rows) < 512, "legacy package has too many files")
        rows[rel.as_posix()] = sha(regular_bytes(p, 8<<20))
    require("blender_worker.py" in rows, "missing legacy Blender worker")
    return sha(encode(rows))


def inspect(stage, legacy):
    require(stage.is_dir() and stage.resolve(strict=True) == stage and not stage.is_relative_to(legacy),
            "stage is not a separate private directory")
    raws = {name: regular_bytes(stage / name, 16<<20) for name in CORE}
    files = {name: sha(raw) for name, raw in raws.items()}
    spec, evidence, oracle = (stable_json(raws[name]) for name in CORE)
    require(spec["asset"]["id"] == SOURCE_ID and evidence["status"] == "SOURCE_STAGE"
            and evidence["ready"] is False and evidence["runtime_verified"] is False,
            "not a scoped Rusty stage")
    require(len(spec["images"]) == 2, "expected exactly two source textures")
    for row in spec["images"].values():
        name = row["path"]
        require(isinstance(name,str) and re.fullmatch(r"images/[0-9a-f]{24}\.png",name)
                and name not in files, "unexpected image path")
        checksum = sha(regular_bytes(stage / name, 32<<20))
        require(checksum == row["sha256"], "source image digest does not match plan")
        files[name] = checksum
    d = dict(schema=SCHEMA, asset_id=SOURCE_ID, legacy_package_sha256=legacy_digest(legacy),
             files=files)
    return d, spec, evidence, oracle


def seal_stage(stage, legacy):
    """Call after all exclusive producer writes have succeeded."""
    stage, legacy = Path(stage), Path(legacy)
    manifest, *_ = inspect(stage, legacy)
    raw = encode(manifest)
    with (stage / NAME).open("xb") as f:
        f.write(raw)
    return sha(raw)


def verify_stage(stage, legacy):
    """Call before importing the trusted legacy writer."""
    stage, legacy = Path(stage), Path(legacy)
    raw = regular_bytes(stage / NAME, 64<<10)
    expected = stable_json(raw)
    actual, spec, source, oracle = inspect(stage, legacy)
    require(expected == actual, "stage or legacy package no longer matches sealed bytes")
    return dict(spec=spec,source=source,oracle=oracle,manifest_sha256=sha(raw),
                legacy_package_sha256=actual["legacy_package_sha256"])
