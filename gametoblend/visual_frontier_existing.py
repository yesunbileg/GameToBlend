"""Locate byte-verified staged artifacts for exact candidate donor roots.

This is not a delivery check or proof of source fidelity. Existing artifacts
can be partial, have unmapped texture layers, or need new Blender validation.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path, PurePosixPath

from .common import SORTABLE_3D_CATEGORIES

_SHA = re.compile("[0-9a-f]{64}\\Z")
_ID = re.compile("[0-9a-f]{24}\\Z")
_LIMIT = 64 * 1024 * 1024
_ARTIFACT_LIMIT = 128 * 1024 * 1024


def _syntax(p: Path) -> bool:
    return not p.is_symlink() and p.is_file()


def _local_member(run: Path, rel, status, category):
    if not isinstance(rel, str) or "\\" in rel or "\x00" in rel:
        return None
    p = PurePosixPath(rel)
    if (
        p.is_absolute()
        or len(p.parts) != 2
        or p.as_posix() != rel
        or p.suffix != ".blend"
    ):
        return None
    # Current READY files use their model category. Older READY and all
    # PREVIEW files use the status folder. Never search for alternate paths.
    directory = p.parts[0]
    if directory != status and not (
        status == "READY" and category in SORTABLE_3D_CATEGORIES and directory == category
    ):
        return None
    folder, v = run / directory, run / p
    if folder.is_symlink() or not _syntax(v) or v.stat().st_size > _ARTIFACT_LIMIT:
        return None
    return v


def audit_existing(
    frontier: bytes,
    *,
    expected_sha256: str,
    catalog_root: Path,
    allowed_roots: set[str],
) -> dict:
    """Return exact donor byte hits without suppressing any candidate."""
    if (
        not _SHA.fullmatch(expected_sha256)
        or len(frontier) > _LIMIT
        or hashlib.sha256(frontier).hexdigest() != expected_sha256
    ):
        raise ValueError("frontier input digest mismatch")
    f = json.loads(frontier)
    if f["schema_version"] != 1:
        raise ValueError("unknown frontier version")
    if not allowed_roots or any(not _ID.fullmatch(k) for k in allowed_roots):
        raise ValueError("explicit candidate roots required")
    groups, original_ids = defaultdict(set), set()
    for row in f["rows"]:
        sid = row["original_id"]
        if not _ID.fullmatch(sid) or sid in original_ids:
            raise ValueError("invalid or duplicate original id")
        original_ids.add(sid)
        for r in row["ordinary_roots"]:
            k = r["root"]
            if not _ID.fullmatch(k):
                raise ValueError("invalid ordinary root")
            if k in allowed_roots:
                groups[k].add(sid)
    root = Path(catalog_root)
    if root.is_symlink() or not root.is_dir():
        raise ValueError("not an explicit local catalog directory")
    counts, hits = Counter(), defaultdict(dict)
    for p in sorted(root.glob("*/*/asset_index.json")):
        counts["discovered"] += 1
        run = p.parent
        if (
            run.is_symlink()
            or run.parent.is_symlink()
            or not _syntax(p)
            or p.stat().st_size > _LIMIT
        ):
            counts["skipped_untrusted_or_large_index"] += 1
            continue
        try:
            raw = p.read_bytes()
            d = json.loads(raw)
            if (
                d.get("format") != 1
                or d.get("engine") != "unity"
                or not isinstance(d.get("entries"), list)
            ):
                raise ValueError("not a native Unity index")
        except (ValueError, OSError, AttributeError):
            counts["skipped_malformed_index"] += 1
            continue
        counts["read"] += 1
        pin = hashlib.sha256(raw).hexdigest()
        for x in d["entries"]:
            if not isinstance(x, dict):
                continue
            k = x.get("id")
            if not isinstance(k, str) or k not in groups:
                continue
            status, sha = x.get("status"), x.get("sha256")
            source, feat, qa = x.get("source"), x.get("features"), x.get("qa")
            if (
                status not in ("READY", "PREVIEW")
                or not isinstance(sha, str)
                or not _SHA.fullmatch(sha)
                or not isinstance(source, dict)
                or source.get("id") != k
                or source.get("class") != "GameObject"
                or not isinstance(feat, dict)
                or feat.get("images") is not True
                or not isinstance(qa, list)
                or "source_graph" not in qa
                or "packed_images" not in qa
            ):
                continue
            counts["eligible_rows"] += 1
            try:
                artifact = _local_member(run, x.get("file"), status, x.get("category"))
                if artifact is None:
                    counts["ineligible_local_artifact"] += 1
                    continue
                with artifact.open("rb") as fp:
                    exact = hashlib.file_digest(fp, "sha256").hexdigest() == sha
            except OSError:
                counts["ineligible_local_artifact"] += 1
                continue
            if not exact:
                counts["invalid_artifact_sha"] += 1
                continue
            counts["verified_rows"] += 1
            hits[k].setdefault(
                sha,
                dict(
                    sha256=sha,
                    byte_count=artifact.stat().st_size,
                    native_status=status,
                    index_sha256=pin,
                    catalog_member=artifact.relative_to(root).as_posix(),
                    material_scope_unverified=True,
                ),
            )
    return dict(
        schema_version=1,
        frontier_sha256=expected_sha256,
        scope="Local native image-bearing artifacts, exact bytes only. No delivery, complete active style or material equivalence claim.",
        counts=dict(sorted(counts.items())),
        ordinary_roots_considered=len(groups),
        roots={r: list(v.values()) for r, v in sorted(hits.items())},
        originals_with_verified_staged_donor_bytes=sorted(
            set().union(*(groups[r] for r in hits))
        ),
    )


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--frontier", type=Path, required=True)
    p.add_argument("--frontier-sha256", required=True)
    p.add_argument("--allow-root", action="append", required=True)
    p.add_argument("--catalog-root", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    o = p.parse_args(argv)
    d = audit_existing(
        o.frontier.read_bytes(),
        expected_sha256=o.frontier_sha256,
        catalog_root=o.catalog_root,
        allowed_roots=set(o.allow_root),
    )
    with o.output.open("x", encoding="utf8") as fp:
        json.dump(d, fp, sort_keys=True, indent=2)
        fp.write("\n")


if __name__ == "__main__":
    main()
