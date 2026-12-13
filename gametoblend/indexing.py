"""Read-only source indexing and evidence-based tool selection."""
import sqlite3
import sys
import tempfile
from collections import Counter
from pathlib import Path
from zlib import error as CompressionError

from .analyzer import analyze
from .cache import remember_scenes, scene_options, source_fingerprints, unchanged_source
from .category_overrides import load_category_overrides
from .common import data_hash, dump, read
from .isolation import PROJECT, check_isolation, worker
from .learning import Experience
from .library import annotate_variants, find_owners
from .pipeline import (
    ADAPTERS,
    _toolchain_description,
    package_source_files,
    revision,
    validate_destinations,
)

INDEX_SCHEMA = "gametoblend-source-index-v1"

MATERIAL_ROUTE = (
    "material_mapping", "AssetRipper",
    "Inspect shader and material properties, then verify the Blender node mapping.",
)

ROUTES = (
    (("needs uv", "no source uv", "requires authored vertex colors"),
     "mesh_attributes", "UnityPy", "Check mesh UV and color channels. Use --static-preview for a separate draft."),
    (("light pathid",),
     "light_fidelity", "UnityPy", "Compare source color, intensity, transform and on/off state against Unity and Blender."),
    (("particlesystemrenderer", "linerenderer", "trailrenderer"),
     "effect_fidelity", "UnityPy", "Resolve effect materials and compare source timing, size, and color."),
    (("mecanim", "animator", "avatar", "clip ", "binding to a converted asset"),
     "animation_binding", "AssetStudioMod", "Compare Unity clip IDs, target bones and sampled playback in Blender."),
    (("shader", "unmapped textures", "source slots", "surface mode", "material slot", "texture wrap", "materiallist"),
     *MATERIAL_ROUTE),
    (("skin", "bind pose", "blend shape", "bone influence"),
     "deformation", "AssetStudioMod", "Check bone targets, source weights and deformed geometry."),
    (("pathid", "guid", "external", "missing", "dependency", "resource"),
     "source_dependency", "UnityPy", "Resolve source-file and PathID references before conversion."),
)


PREVIEW_ROUTES = (
    (("unity camera transitions",),
     "lod_fidelity", "UnityPy", "Compare source LOD thresholds, visibility, transitions and culling against Unity and Blender."),
    (("legacy quaternion source keys", "gameobject activation maps"),
     "animation_binding", "AssetStudioMod", "Compare source playback and Blender, including the disclosed runtime differences."),
)


def diagnostic(reason, *, preview=False):
    folded = reason.casefold()
    for phrases, code, tool, check in (PREVIEW_ROUTES + ROUTES if preview else ROUTES):
        if any(phrase in folded for phrase in phrases):
            return {"code": code, "tool": tool, "next_check": check}
    return {"code": "unsupported_feature", "tool": "UnityPy",
            "next_check": "Inspect the source object type and required dependencies."}


def entry_diagnostics(entry):
    for key, disposition in (("reasons", "hold"), ("preview_reasons", "preview")):
        for reason in entry.get(key, []):
            yield dict(diagnostic(reason, preview=disposition == "preview"), evidence=reason, disposition=disposition)
    for material in entry.get("material_approximations", []):
        for reason in material["reasons"]:
            evidence = f"Material {material['material']!r} (shader {material['shader']!r}): {reason}"
            code, tool, check = MATERIAL_ROUTE
            yield {"code": code, "tool": tool, "next_check": check, "evidence": evidence, "disposition": "preview"}


def _extract_index(root, probe, external, only, timeout, material_preview, *, category_overrides=None,
                   scene_exclusions=None, static_preview=False):
    extras = (external,) if external else ()
    with tempfile.TemporaryDirectory(prefix="gametoblend-index-") as directory:
        stage = Path(directory)
        check_isolation(stage, source=root, extras=extras)
        request = {"files": probe["files"], "selected_file": probe["selected_file"],
                   "only": only, "index_only": True, "material_preview": material_preview,
                   "source_files": str(external) if external else None}
        if category_overrides:
            request["category_overrides"] = category_overrides
        if scene_exclusions:
            request["scene_exclusions"] = scene_exclusions
        if static_preview:
            request["static_preview"] = True
        dump(stage / "input.json", request)
        log = stage / "index.log"
        status = worker([sys.executable, PROJECT / "gametoblend" / "extract_worker.py", stage],
                        stage, log, source=root, extras=extras, timeout=timeout)
        if status:
            raise RuntimeError(f"Index worker exited {status}. {log.read_text(errors='replace')[-1200:]}")
        return read(stage / "extraction.json")


def _annotate_entries(entries):
    routes = Counter()
    for entry in entries:
        entry["diagnostics"] = list(entry_diagnostics(entry))
        routes.update({item["code"] for item in entry["diagnostics"]})
        if entry["status"] == "SOURCE_PASS":
            entry["next_tool"] = "Blender"
            if entry.get("preview_reasons") or entry.get("material_approximations"):
                entry["next_check"] = "Validate the preview in Blender and review the disclosed source fidelity limits."
            else:
                entry["next_check"] = "Validate an exported file against source geometry, materials and Action playback."
        entry["clip_ids"] = [
            uid for uid, ref in entry.get("dependencies", {}).items() if ref["class"] == "AnimationClip"
        ]
    # Set order follows the per-process string hash seed; sorting keeps the index bytes reproducible.
    return dict(sorted(routes.items()))


def index_context():
    return [revision(), _toolchain_description("index")]


def source_index(source, only=None, timeout=900, *, source_files=None, material_preview=False,
                 category_overrides=None, owners=None, cache_db=None, static_preview=False):
    if owners is not None and only is not None:
        raise ValueError("Choose --only or --owners")
    if timeout < 1:
        raise ValueError("--timeout must be at least one second")
    source, root, probe = analyze(source)
    external = package_source_files(probe, source_files)
    if probe["engine"] not in ADAPTERS:
        raise ValueError(f"Source indexing requires readable Unity files. Detected {probe['engine']}.")
    overrides = load_category_overrides(Path(category_overrides).expanduser() if category_overrides is not None else None)
    options = {"category_overrides": overrides} if overrides else {}
    if static_preview:
        if not probe["files"].get("unity-native"):
            raise ValueError("--static-preview requires native Unity files")
        options["static_preview"] = True
    # Index the complete inventory when an owner query uses a reusable cache.
    if owners is not None and not owners.strip():
        raise ValueError("--owners requires a material or texture name or ID")
    context = index_context()
    source_key, digest = source_fingerprints(source, root, probe, context)
    index_options = {
        "only": only, "owners": owners, "selected_file": probe["selected_file"],
        "material_preview": material_preview, "static_preview": static_preview,
        "external_source_files": external is not None, "category_overrides_sha256": data_hash(overrides),
    }
    result = None
    cache = key = None
    if cache_db is not None and external is None:
        db = Path(cache_db).expanduser().resolve()
        if category_overrides is not None:
            override = Path(category_overrides).resolve()
            if db == override or db.is_file() and db.samefile(override):
                raise ValueError("Choose a cache database separate from the category override file")
        with tempfile.TemporaryDirectory(prefix="gametoblend-index-check-") as tmp:
            scratch = Path(tmp).resolve()
            validate_destinations(source, root, probe["files"], external, scratch, db, scratch)
        try:
            key = data_hash([source_key, only, material_preview, static_preview, overrides])
            cache = Experience(db)
            cached = cache.cached("source-index", key)
            if isinstance(cached, dict) and isinstance(cached.get("entries"), list):
                result = cached
            else:
                options.update(scene_options(cache, source_key))
        except (OSError, ValueError, sqlite3.Error, CompressionError):
            cache = None
    hit = result is not None
    if result is None:
        result = _extract_index(root, probe, external, only, timeout, material_preview, **options)
    # A changed input invalidates the returned index too, not only the cache write.
    if not unchanged_source(source_key, source, root, probe, index_context()):
        digest, hit = None, False
        issue = {"source": source.name, "reason": "Source or index toolchain changed during indexing. Reindex."}
        result = {"entries": [], "errors": [*result.get("errors", []), issue]}
    elif not hit and cache is not None and not result.get("errors"):
        try:
            remember_scenes(cache, source_key, result)
            cache.remember("source-index", key, result)
        except (OSError, ValueError, sqlite3.Error, CompressionError):
            pass
    entries = result["entries"]
    annotate_variants(entries)
    if owners is not None:
        entries = result["entries"] = find_owners(entries, owners)
    routes = _annotate_entries(entries)
    return {"engine": probe["engine"], "source_files": probe["files"], "mode": "source_index",
            "summary": dict(Counter(entry["status"] for entry in entries)),
            "diagnostic_counts": routes, **({"cache_hit": hit} if cache_db is not None else {}), **result,
            "index_schema": INDEX_SCHEMA, "index_options": index_options, "source_content_sha256": digest,
            "revision": context[0], "toolchain": context[1]}
