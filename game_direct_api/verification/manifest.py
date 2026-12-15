"""Independent manifest file verification without mutating caller inputs."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path, PurePosixPath
from typing import Any

_CHUNK_SIZE = 65536


def _is_safe_relative_posix(rel: str) -> bool:
    if not rel or rel.startswith("/") or "\\" in rel:
        return False
    parts = PurePosixPath(rel).parts
    if not parts or any(part in ("", ".", "..") for part in parts):
        return False
    return True


def _has_symlink_in_chain(root_resolved: Path, target_path: Path) -> bool:
    try:
        rel_parts = target_path.relative_to(root_resolved).parts
    except ValueError:
        return True
    cur = root_resolved
    for part in rel_parts:
        cur = cur / part
        if cur.is_symlink():
            return True
    return False


def _compute_sha256(file_path: Path) -> str:
    digest = hashlib.sha256()
    with file_path.open("rb") as handle:
        while True:
            chunk = handle.read(_CHUNK_SIZE)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def verify_files(root: Path, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Verify manifest file entries against root without mutating input rows."""
    if not isinstance(rows, list):
        raise TypeError("rows must be a list of dicts")

    root_path = Path(root)
    results: list[dict[str, Any]] = []

    if not root_path.exists() or not root_path.is_dir():
        for row in rows:
            out = dict(row) if isinstance(row, dict) else {}
            out["ok"] = False
            out["error"] = "invalid_root"
            results.append(out)
        return results

    root_resolved = root_path.resolve()

    for row in rows:
        if not isinstance(row, dict):
            results.append({"ok": False, "error": "invalid_row"})
            continue

        out = dict(row)
        raw_rel = row.get("file")
        expected_hash = row.get("sha256")

        if not isinstance(raw_rel, str) or not _is_safe_relative_posix(raw_rel):
            out["ok"] = False
            out["error"] = "unsafe_path"
            results.append(out)
            continue

        if not isinstance(expected_hash, str) or len(expected_hash) != 64:
            out["ok"] = False
            out["error"] = "invalid_sha256"
            results.append(out)
            continue

        expected_norm = expected_hash.lower()
        if any(ch not in "0123456789abcdef" for ch in expected_norm):
            out["ok"] = False
            out["error"] = "invalid_sha256"
            results.append(out)
            continue

        candidate = root_resolved / PurePosixPath(raw_rel)
        if _has_symlink_in_chain(root_resolved, candidate):
            out["ok"] = False
            out["error"] = "symlink_escape"
            results.append(out)
            continue

        try:
            resolved_target = candidate.resolve(strict=True)
            common = os.path.commonpath([str(root_resolved), str(resolved_target)])
            if common != str(root_resolved) or resolved_target == root_resolved:
                out["ok"] = False
                out["error"] = "path_escape"
                results.append(out)
                continue
            if not resolved_target.is_file():
                out["ok"] = False
                out["error"] = "not_a_file"
                results.append(out)
                continue
        except OSError:
            out["ok"] = False
            out["error"] = "missing_file"
            results.append(out)
            continue

        try:
            actual_hash = _compute_sha256(resolved_target)
        except OSError:
            out["ok"] = False
            out["error"] = "read_error"
            results.append(out)
            continue

        if actual_hash != expected_norm:
            out["ok"] = False
            out["error"] = "sha256_mismatch"
            results.append(out)
            continue

        out["ok"] = True
        results.append(out)

    return results
