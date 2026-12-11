"""Verify selected exact source-root records and bytes in one historic color archive.

This is read-only. Embedded Blender identifiers and material behavior must
still be checked separately. Absence is scoped to the pinned input archive.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import re
import stat
from pathlib import Path, PurePosixPath
from zipfile import BadZipFile, ZipFile

_ID = re.compile(r"[0-9a-f]{24}")
_SHA = re.compile(r"[0-9a-f]{64}")
_CATEGORIES = {
    "Animals",
    "Buildings",
    "Characters",
    "Environments",
    "Nature",
    "Objects",
    "Unsorted",
    "VFX",
}
_MAX_ARCHIVE = 512 << 20
_MAX_MANIFEST = 8 << 20
_MAX_MEMBER = 128 << 20


def _member(z: ZipFile, name: str, limit: int):
    info = z.getinfo(name)
    mode = stat.S_IFMT(info.external_attr >> 16) if info.create_system == 3 else 0
    if (
        info.is_dir()
        or mode not in (0, stat.S_IFREG)
        or info.file_size > limit
        or info.flag_bits & 1
    ):
        raise ValueError(f"ineligible archive member: {name}")
    return info


def _safe_name(member: str, root: str) -> bool:
    p = PurePosixPath(member)
    return (
        p.as_posix() == member
        and len(p.parts) == 3
        and p.parts[0] == "COLOR_PREVIEW"
        and p.parts[1] in _CATEGORIES
        and not any(ord(c) < 32 or c == "\\" for c in member)
        and p.name.endswith(f" [{root[:12]}].blend")
    )


def inspect_archive(
    path: Path, *, expected_sha256: str, allowed_roots: set[str]
) -> dict:
    if (
        not _SHA.fullmatch(expected_sha256)
        or not allowed_roots
        or len(allowed_roots) > 64
    ):
        raise ValueError("archive pin and one to 64 explicit full root IDs required")
    if any(not _ID.fullmatch(root) for root in allowed_roots):
        raise ValueError("invalid source root ID")
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError("not an explicit regular archive")
    results = {}
    with path.open("rb") as fp:
        meta = os.fstat(fp.fileno())
        if not stat.S_ISREG(meta.st_mode) or meta.st_size > _MAX_ARCHIVE:
            raise ValueError("ineligible archive")
        if hashlib.file_digest(fp, "sha256").hexdigest() != expected_sha256:
            raise ValueError("archive digest mismatch")
        fp.seek(0)
        try:
            with ZipFile(fp) as z:
                names = z.namelist()
                if len(names) != len(set(names)) or len(names) > 12000:
                    raise ValueError("duplicate names or too many archive members")
                raw = z.read(_member(z, "SOURCE-CROSSWALK.csv", _MAX_MANIFEST))
                data = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""))
                columns = {
                    "Original geometry ID",
                    "Source prefab ID",
                    "Linked Blender file",
                }
                if (
                    data.fieldnames is None
                    or not columns.issubset(data.fieldnames)
                    or len(data.fieldnames) != len(set(data.fieldnames))
                ):
                    raise ValueError("unrecognized crosswalk columns")
                selected = {}
                ids_to_root = {}
                for row in data:
                    root = row["Source prefab ID"]
                    if root not in allowed_roots:
                        continue
                    original, name = (
                        row["Original geometry ID"],
                        row["Linked Blender file"],
                    )
                    if (
                        not original
                        or not _ID.fullmatch(original)
                        or not name
                        or not _safe_name(name, root)
                    ):
                        raise ValueError("invalid selected crosswalk row")
                    if original in ids_to_root and ids_to_root[original] != root:
                        raise ValueError("ambiguous selected original ID")
                    ids_to_root[original] = root
                    old_name, ids = selected.setdefault(root, (name, set()))
                    if name != old_name or original in ids:
                        raise ValueError("ambiguous selected archive record")
                    ids.add(original)
                sums = z.read(_member(z, "SHA256SUMS", _MAX_MANIFEST)).decode(
                    "utf-8-sig"
                )
                selected_names = {name for name, _ in selected.values()}
                if len(selected_names) != len(selected):
                    raise ValueError("archive member claimed by multiple source roots")
                digests = {}
                for line in sums.splitlines():
                    sha, _, name = line.partition("  ")
                    if name in selected_names:
                        if not _SHA.fullmatch(sha) or name in digests:
                            raise ValueError("ambiguous selected checksum")
                        digests[name] = sha
                for root, (name, ids) in sorted(selected.items()):
                    info = _member(z, name, _MAX_MEMBER)
                    if name not in digests:
                        raise ValueError("missing selected checksum")
                    with z.open(info) as f:
                        sha = hashlib.file_digest(f, "sha256").hexdigest()
                    if sha != digests[name]:
                        raise ValueError("archive member digest mismatch")
                    results[root] = dict(
                        member=name,
                        original_ids=sorted(ids),
                        sha256=sha,
                        byte_count=info.file_size,
                        embedded_source_id_unverified=True,
                    )
        except (BadZipFile, KeyError, csv.Error) as e:
            raise ValueError("invalid archive payload") from e
    return dict(
        schema_version=1,
        archive_sha256=expected_sha256,
        scope="One pinned historic archive: crosswalk and bytes only, not embedded identity, delivery, or material proof.",
        roots_missing=sorted(allowed_roots - results.keys()),
        matches=results,
    )


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--archive", type=Path, required=True)
    p.add_argument("--archive-sha256", required=True)
    p.add_argument("--allow-root", action="append", required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args(argv)
    evidence = inspect_archive(
        a.archive, expected_sha256=a.archive_sha256, allowed_roots=set(a.allow_root)
    )
    with a.output.open("x", encoding="utf8") as fp:
        json.dump(evidence, fp, indent=2, sort_keys=True)
        fp.write("\n")


if __name__ == "__main__":
    main()
