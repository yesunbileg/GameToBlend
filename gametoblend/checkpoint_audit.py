"""Record and verify a content-addressed GameToBlend code and test checkpoint."""
import argparse
import hashlib
import json
import os
import re
import stat
import sys
from contextlib import contextmanager
from pathlib import Path, PurePosixPath

ROOTS = ("gametoblend", "tests")
CACHES = frozenset(("__pycache__", ".pytest_cache"))
SHA = re.compile(r"[0-9a-f]{64}\Z")
FIELDS = {"schema_version", "files", "tree_sha256"}
MANIFEST_LIMIT = 4 * 1024 * 1024


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


@contextmanager
def open_directory(path, *, dir_fd=None):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=dir_fd)
    try:
        yield fd
    finally:
        os.close(fd)


@contextmanager
def open_regular(path, *, dir_fd=None):
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    before = os.stat(path, dir_fd=dir_fd, follow_symlinks=False)
    if not stat.S_ISREG(before.st_mode):
        raise ValueError("Checkpoint input must be a regular file")
    fd = os.open(path, flags, dir_fd=dir_fd)
    with os.fdopen(fd, "rb") as stream:
        opened = os.fstat(stream.fileno())
        if not stat.S_ISREG(opened.st_mode) or (opened.st_dev, opened.st_ino) != (before.st_dev, before.st_ino):
            raise ValueError("Checkpoint input changed while opening")
        yield stream


def digests_in(directory, prefix):
    for name in sorted(os.listdir(directory)):
        mode = os.stat(name, dir_fd=directory, follow_symlinks=False).st_mode
        path = f"{prefix}/{name}"
        if stat.S_ISLNK(mode):
            raise ValueError(f"Unexpected code-tree symlink: {path}")
        if stat.S_ISDIR(mode):
            if name not in CACHES:
                with open_directory(name, dir_fd=directory) as child:
                    yield from digests_in(child, path)
        elif stat.S_ISREG(mode):
            with open_regular(name, dir_fd=directory) as stream:
                yield path, hashlib.file_digest(stream, "sha256").hexdigest()
        else:
            raise ValueError(f"Unexpected code-tree entry type: {path}")


def inventory(root):
    """Hash the code and tests without following links inside the selected tree."""
    entries = {}
    with open_directory(root) as directory:
        for name in ROOTS:
            with open_directory(name, dir_fd=directory) as top:
                entries.update(digests_in(top, name))
    return {"schema_version": 1, "files": entries, "tree_sha256": hashlib.sha256(canonical(entries)).hexdigest()}


def validate(manifest):
    if (not isinstance(manifest, dict) or manifest.keys() != FIELDS
            or type(manifest["schema_version"]) is not int or manifest["schema_version"] != 1
            or not isinstance(manifest["files"], dict) or not isinstance(manifest["tree_sha256"], str)):
        raise ValueError("Invalid checkpoint manifest")
    for name, digest in manifest["files"].items():
        if (not isinstance(name, str) or "\\" in name or any(v in ("", ".", "..") for v in name.split("/"))
                or PurePosixPath(name).parts[0] not in ROOTS or len(name.split("/")) < 2
                or not isinstance(digest, str) or not SHA.fullmatch(digest)):
            raise ValueError("Invalid path or digest in checkpoint manifest")
    if hashlib.sha256(canonical(manifest["files"])).hexdigest() != manifest["tree_sha256"]:
        raise ValueError("Checkpoint manifest digest is invalid")
    return manifest


def differences(expected, observed):
    a = validate(expected)["files"]
    b = validate(observed)["files"]
    return {"missing": sorted(a.keys()-b.keys()), "changed": sorted(k for k in a.keys()&b.keys() if a[k]!=b[k]),
            "unexpected": sorted(b.keys()-a.keys())}


def reject_duplicates(pairs):
    out = {}
    for name, value in pairs:
        if name in out:
            raise ValueError("Duplicate checkpoint manifest key")
        out[name] = value
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="op", required=True)
    for name in ("record","verify"):
        p = commands.add_parser(name)
        p.add_argument("root", type=Path)
        p.add_argument("manifest", type=Path)
        if name=="verify":
            p.add_argument("--expected-tree-sha256", help="Trusted published checkpoint tree pin")
    args = parser.parse_args(argv)
    try:
        observed = inventory(args.root)
        if args.op=="record":
            if args.manifest.resolve().is_relative_to(args.root.resolve()):
                raise ValueError("Store the manifest outside the repository it describes")
            data = canonical(validate(observed)) + b"\n"
            if len(data) > MANIFEST_LIMIT:
                raise ValueError("Checkpoint manifest exceeds size limit")
            with args.manifest.open("xb") as stream:
                stream.write(data)
            print(json.dumps({"files":len(observed["files"]),"tree_sha256":observed["tree_sha256"]},sort_keys=True))
            return 0
        with open_regular(args.manifest) as stream:
            data = stream.read(MANIFEST_LIMIT + 1)
        if len(data) > MANIFEST_LIMIT:
            raise ValueError("Checkpoint manifest exceeds size limit")
        expected = validate(json.loads(data.decode("utf-8"), object_pairs_hook=reject_duplicates))
        if args.expected_tree_sha256 is not None and args.expected_tree_sha256!=expected["tree_sha256"]:
            raise ValueError("Checkpoint manifest does not match the trusted tree pin")
        delta=differences(expected,observed)
        okay=not any(delta.values())
        print(json.dumps({"ok":okay,"files":len(observed["files"]),"tree_sha256":observed["tree_sha256"],**delta},sort_keys=True))
        return 0 if okay else 1
    except (OSError, ValueError, RecursionError) as exc:
        print(str(exc),file=sys.stderr)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
