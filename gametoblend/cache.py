"""Keys for reusable source indexes and verified publication receipts."""

import os
from collections import Counter
from pathlib import Path

from .analyzer import analyze
from .common import artifact, data_hash, file_hash, read

SCENE_CODE = "unsupported_unity_streamed_scene"


def source_fingerprints(source, root, probe, context):
    """Return the local cache key and portable audit digest from one read.

    Only classified relative inputs participate, not unclassified .manifest
    sidecars or an external editor package's companion SourceFiles directory.
    """
    files = []
    for kind, names in sorted(probe["files"].items()):
        for name in names:
            path = artifact(root, name)
            before = path.stat()
            digest = file_hash(path)
            after = path.stat()
            if (before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns) != (
                after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns,
            ):
                raise ValueError(f"Source changed during hashing: {name}")
            files.append((kind, name, digest))
    local = data_hash([str(source), probe["selected_file"], context, files])
    portable = data_hash(["portable-source-audit", probe["selected_file"], ["static-preview-source-v1"], files])
    return local, portable


def source_fingerprint(source, root, probe, context):
    return source_fingerprints(source, root, probe, context)[0]


def unchanged_source(key, source, root, probe, context):
    # Recheck discovery too. An added bundle can make an earlier reference ambiguous.
    return analyze(source) == (source, root, probe) and key == source_fingerprint(source, root, probe, context)


def companion_fingerprint(folder):
    """Digest the layout and bytes of a companion SourceFiles folder.

    The package adapter discovers models and material lists in this folder, so
    every entry counts. Links are recorded by target and never followed.
    """
    rows = []
    for current, folders, names in os.walk(folder):
        folders.sort()
        base = Path(current)
        for name in sorted([*names, *(item for item in folders if (base / item).is_symlink())]):
            path = base / name
            relative = path.relative_to(folder).as_posix()
            if path.is_symlink():
                rows.append([relative, "link", os.readlink(path)])
            elif path.is_file():
                before = path.stat()
                digest = file_hash(path)
                after = path.stat()
                if (before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns) != (
                    after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns,
                ):
                    raise ValueError(f"SourceFiles changed during hashing: {relative}")
                rows.append([relative, "file", digest])
            else:
                rows.append([relative, "other", None])
    return data_hash(["companion-source-files-v1", rows])


def remember_scenes(store, key, extraction):
    """Share only positive scene exclusions between exact builds and searches."""
    scenes = {row["source"]: row["evidence"] for row in extraction.get("input_diagnostics", ())
              if row["code"] == SCENE_CODE and row.get("evidence")}
    if scenes:
        store.remember("scene-exclusions", key, {"flags": scenes, "digest": data_hash([key, scenes])})


def scene_options(store, key):
    receipt = store.cached("scene-exclusions", key)
    if not isinstance(receipt, dict):
        return {}
    flags = receipt.get("flags")
    if not isinstance(flags, dict) or receipt.get("digest") != data_hash([key, flags]):
        return {}
    if not all(isinstance(rows, list) and all(
        isinstance(row, dict) and row.get("field") == "m_IsStreamedSceneAssetBundle"
        and isinstance(row.get("container_chain"), list) and "value" in row for row in rows
    ) and any(row["value"] is True for row in rows) for rows in flags.values()):
        return {}
    return {"scene_exclusions": flags}


PUBLISHED_STATUSES = ("READY", "FILE", "PREVIEW", "HOLD")
# Fields each published status must carry. Hashes are rechecked against the bytes.
_STATUS_ARTIFACTS = {
    "READY": (("file", "sha256"), ("preview", "preview_sha256")),
    "PREVIEW": (("file", "sha256"), ("preview", "preview_sha256")),
    "FILE": (("file", "sha256"),),
    "HOLD": (),
    "INDEXED": (),
}


def _sha256(value):
    return isinstance(value, str) and len(value) == 64 and all(c in "0123456789abcdef" for c in value)


def _labels(value):
    return isinstance(value, list) and value and all(isinstance(item, str) and item for item in value)


def _published_entry(path, entry, required_checks):
    status = entry.get("status")
    if status not in _STATUS_ARTIFACTS or not isinstance(entry.get("name"), str):
        return False
    for field, digest in _STATUS_ARTIFACTS[status]:
        if not isinstance(entry.get(field), str) or not _sha256(entry.get(digest)):
            return False
        if file_hash(artifact(path, entry[field])) != entry[digest]:
            return False
    if status in {"READY", "PREVIEW"}:
        checks = entry.get("qa")
        if not _labels(checks) or not isinstance(entry.get("recipe"), str):
            return False
        # Provenance fields were merged into the entry when the worker passed.
        if required_checks(entry, entry) - set(checks):
            return False
    if status == "HOLD":
        if not _labels(entry.get("reasons")) or not isinstance(entry.get("report"), str):
            return False
    elif "report" in entry:
        return False
    return "report" not in entry or read(artifact(path, entry["report"])) == entry


def reusable_publication(game_folder, receipt, required_checks):
    """Verify the manifest schema and every linked file before returning a prior run.

    Reuse returns the earlier verified publication unchanged; it is not a rebuild,
    and the caller's progress message says so.
    """
    if not isinstance(receipt, dict) or not isinstance(receipt.get("manifest"), str):
        return None
    if not _sha256(receipt.get("sha256")) or not _sha256(receipt.get("catalog_sha256")):
        return None
    try:
        relative = Path(receipt["manifest"])
        if relative.is_absolute() or len(relative.parts) != 2 or relative.name != "asset_index.json":
            return None
        manifest = artifact(game_folder, relative)
        if file_hash(manifest) != receipt["sha256"]:
            return None
        report = read(manifest)
        if not isinstance(report, dict) or report.get("format") != 1 or report.get("run_id") != relative.parts[0]:
            return None
        entries = report.get("entries")
        if not isinstance(entries, list) or not all(isinstance(entry, dict) for entry in entries):
            return None
        ids = [entry.get("id") for entry in entries]
        if not all(isinstance(uid, str) and uid for uid in ids) or len(set(ids)) != len(ids):
            return None
        counts = Counter(entry.get("status") for entry in entries)
        summary = {status: counts[status] for status in PUBLISHED_STATUSES}
        if counts["INDEXED"]:
            summary["INDEXED"] = counts["INDEXED"]
        # Only runs with a verified Blender output are recorded for reuse.
        if report.get("summary") != summary or not (counts["READY"] or counts["PREVIEW"]):
            return None
        path = manifest.parent
        if not all(_published_entry(path, entry, required_checks) for entry in entries):
            return None
        if file_hash(artifact(path, "blender_assets.cats.txt")) != receipt["catalog_sha256"]:
            return None
        return path, report
    except (KeyError, OSError, ValueError, TypeError, AttributeError):
        return None
