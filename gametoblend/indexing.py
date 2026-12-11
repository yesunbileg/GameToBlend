"""Read-only source indexing and evidence-based tool selection."""
import sys
import tempfile
from collections import Counter
from pathlib import Path

from .analyzer import analyze
from .category_overrides import load_category_overrides
from .common import dump, read
from .isolation import PROJECT, check_isolation, worker
from .pipeline import ADAPTERS, package_source_files

MATERIAL_ROUTE = (
    "material_mapping", "AssetRipper",
    "Inspect shader and material properties, then verify the Blender node mapping.",
)

ROUTES = (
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


def _extract_index(root, probe, external, only, timeout, material_preview, *, category_overrides=None):
    extras = (external,) if external else ()
    with tempfile.TemporaryDirectory(prefix="gametoblend-index-") as directory:
        stage = Path(directory)
        check_isolation(stage, source=root, extras=extras)
        request = {"files": probe["files"], "selected_file": probe["selected_file"],
                   "only": only, "index_only": True, "material_preview": material_preview,
                   "source_files": str(external) if external else None}
        if category_overrides:
            request["category_overrides"] = category_overrides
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
    return dict(routes)


def source_index(source, only=None, timeout=120, *, source_files=None, material_preview=False,
                 category_overrides=None):
    if timeout < 1:
        raise ValueError("--timeout must be at least one second")
    _, root, probe = analyze(source)
    external = package_source_files(probe, source_files)
    if probe["engine"] not in ADAPTERS:
        raise ValueError(f"Source indexing requires readable Unity files. Detected {probe['engine']}.")
    overrides = load_category_overrides(Path(category_overrides).expanduser() if category_overrides is not None else None)
    options = {"category_overrides": overrides} if overrides else {}
    result = _extract_index(root, probe, external, only, timeout, material_preview, **options)
    entries = result["entries"]
    routes = _annotate_entries(entries)
    return {"engine": probe["engine"], "source_files": probe["files"], "mode": "source_index",
            "summary": dict(Counter(entry["status"] for entry in entries)),
            "diagnostic_counts": routes, **result}
