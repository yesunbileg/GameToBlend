"""Keys for reusable source indexes and verified publication receipts."""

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


def reusable_publication(game_folder, receipt):
    """Verify the manifest and every linked file before returning a prior run."""
    if not receipt:
        return None
    try:
        relative = Path(receipt["manifest"])
        if relative.is_absolute() or len(relative.parts) != 2 or relative.name != "asset_index.json":
            return None
        manifest = artifact(game_folder, relative)
        if file_hash(manifest) != receipt["sha256"]:
            return None
        report = read(manifest)
        path = manifest.parent
        for entry in report["entries"]:
            for field, digest in (("file", "sha256"), ("preview", "preview_sha256")):
                if field in entry and file_hash(artifact(path, entry[field])) != entry[digest]:
                    return None
            if entry.get("report") and read(artifact(path, entry["report"])) != entry:
                return None
        if file_hash(artifact(path, "blender_assets.cats.txt")) != receipt["catalog_sha256"]:
            return None
        return path, report
    except (KeyError, OSError, ValueError, TypeError):
        return None
