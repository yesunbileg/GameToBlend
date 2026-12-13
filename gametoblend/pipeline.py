import ctypes
import errno
import itertools
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import uuid
from collections import Counter
from datetime import datetime, timezone
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from time import perf_counter
from zlib import error as CompressionError

from . import __version__
from .analyzer import analyze
from .cache import SCENE_CODE as STREAMED_SCENE_CODE
from .cache import (
    companion_fingerprint,
    remember_scenes,
    reusable_publication,
    scene_options,
    source_fingerprints,
    unchanged_source,
)
from .category_overrides import load_category_overrides
from .common import (
    CATEGORIES,
    Hold,
    artifact,
    contained_path,
    data_hash,
    dump,
    encode,
    error_text,
    file_hash,
    read,
    safe_name,
)
from .isolation import PROJECT, TOOL_DIR, blender_executable, check_isolation, worker
from .learning import METHODS, Experience, fingerprint, now
from .library import annotate_variants
from .static_preview import draft_id
from .unityfs_intake import REJECTED as UNITYFS_HEADER_REJECTED
from .unityfs_intake import UNVERIFIED as UNITYFS_INTAKE_UNVERIFIED

ADAPTERS = {"unity": "UnityPy", "unity-package": "Unity package GUID index", "unity-mixed": "UnityPy and Unity package GUID index"}
HOLD_MESSAGES = {
    "unity-project": "This is Unity source. Provide a compiled asset bundle or Unity data folder.",
    "unity-unreadable": "Unity layout detected, but no supported unencrypted bundle or serialized file was found.",
    "archive": "Provide the unpacked, authorized Unity asset bundle or data directory.",
    "godot": "Godot detected. No verified Godot adapter is installed.",
    "unreal": "Unreal detected. No verified Unreal adapter is installed.",
    "source": "Source engine detected. No verified Source adapter is installed.",
    "unknown": "No supported engine signature was found.",
}
BLENDER_BATCH_SIZE = 32
CATALOG_NAMESPACE = uuid.UUID("afeb2301-a8fe-450e-ace1-738a5266d9d3")
RECOVERY_MODEL = TOOL_DIR / "AssetStudioMod" / "AssetStudioModCLI"
DECODER_PACKAGES = ("UnityPy", "Pillow", "PyYAML", "texture2ddecoder", "etcpak", "astc-encoder-py",
                    "lz4", "fmod_toolkit")


def toolchain():
    blender = blender_executable()
    if blender:
        result = subprocess.run([blender, "--version"], capture_output=True, text=True, timeout=15, check=True)
        lines = result.stdout.splitlines()
        if not lines or not lines[0].strip().startswith("Blender "):
            raise RuntimeError("Blender --version did not report a Blender build")
        blender_version = lines[0].strip()
        build = next((line.strip().partition(":")[2].strip() for line in lines[1:]
                      if line.strip().startswith("build hash:")), None)
        if build:
            blender_version += f" ({build})"
    else:
        blender_version = "Blender unavailable"
    return _toolchain_description(blender_version)


def _toolchain_description(blender_version):
    components = [blender_version, f"Python {'.'.join(map(str, sys.version_info[:3]))}"]
    for package in DECODER_PACKAGES:
        try:
            installed = version(package)
        except PackageNotFoundError:
            installed = "unavailable"
        components.append(f"{package} {installed}")
    return " / ".join(components)


def revision():
    sources = sorted(Path(__file__).resolve().parent.glob("*.py")) + [Path(__file__).with_name("skills.json")]
    return data_hash([(path.name, file_hash(path)) for path in sources])[:20]


def catalogs(path):
    paths = (*CATEGORIES, *(f"Preview/{name}" for name in CATEGORIES))
    ids = {name: str(uuid.uuid5(CATALOG_NAMESPACE, name)) for name in paths}
    definitions = ["# Blender Asset Library Catalog Definition File", "VERSION 1", ""]
    definitions.extend(f"{uid}:{name}:{name}" for name, uid in ids.items())
    (path / "blender_assets.cats.txt").write_text("\n".join(definitions) + "\n", encoding="utf-8")
    return ids


def hold_entry(entry, *reasons):
    return {**entry, "status": "HOLD", "reasons": [*entry.get("reasons", []), *reasons]}


def issue_entry(kind, source, reason):
    return {"id": data_hash([kind, source, reason])[:24], "name": source, "category": "Objects",
            "source": {"file": source, "class": kind}, "status": "HOLD", "reasons": [reason]}


def publish_no_replace(temporary, destination):
    try:
        destination.hardlink_to(temporary)
        return
    except OSError as error:
        if error.errno not in {errno.EOPNOTSUPP, errno.ENOSYS, errno.EPERM}:
            raise
        link_error = error

    # A writable output filesystem may have no hard-link operation. Linux
    # renameat2 can still publish atomically without replacing a destination.
    rename = getattr(ctypes.CDLL(None, use_errno=True), "renameat2", None)
    if rename is None:
        raise link_error
    rename.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint)
    rename.restype = ctypes.c_int
    at_fdcwd, rename_noreplace = -100, 1
    if rename(at_fdcwd, os.fsencode(temporary), at_fdcwd, os.fsencode(destination), rename_noreplace) != 0:
        code = ctypes.get_errno()
        if code in {errno.ENOSYS, errno.EINVAL, errno.EOPNOTSUPP}:
            raise OSError(code, "Output filesystem does not support atomic no-replace publication", destination)
        raise OSError(code, os.strerror(code), destination)


def _valid_sha256(value):
    return isinstance(value, str) and len(value) == 64 and all(c in "0123456789abcdef" for c in value)


def publish_verified_pair(products):
    # The library itself is only made visible after publication. Verify both
    # private copies before publishing either, and never replace an earlier asset.
    pending, installed = [], []
    try:
        for source, destination, sha in products:
            if destination.exists() or destination.is_symlink():
                raise Hold(f"Asset output already exists: {destination.name}")
            if not _valid_sha256(sha):
                raise Hold(f"Missing Blender worker SHA-256 for {destination.suffix}")
            with tempfile.NamedTemporaryFile(dir=destination.parent, prefix=".publish-",
                                             suffix=".tmp", delete=False) as handle:
                copy = Path(handle.name)
            pending.append((copy, destination, sha))
            shutil.copyfile(source, copy)
            if file_hash(copy) != sha:
                raise Hold(f"Asset {destination.suffix} SHA-256 changed after Blender validation")
        for copy, destination, sha in pending:
            try:
                publish_no_replace(copy, destination)
            except FileExistsError:
                raise Hold(f"Asset output already exists: {destination.name}") from None
            installed.append(destination)
            if file_hash(destination) != sha:
                raise Hold(f"Published {destination.suffix} SHA-256 does not match Blender validation")
    except BaseException:
        for destination in installed:
            destination.unlink(missing_ok=True)
        raise
    finally:
        for copy, _, _ in pending:
            copy.unlink(missing_ok=True)


def install_outputs(entries, final, staging):
    by_hash = {}
    for entry in entries:
        name = f"{safe_name(entry['name'])} [{entry['id'][:12]}]"
        if entry["status"] == "FILE":
            try:
                filename = artifact(staging, entry.pop("staged_file"))
                sha = file_hash(filename)
                if sha != entry["file_meta"]["sha256"]:
                    raise Hold("Extracted media SHA-256 changed before publication")
                key = (entry["category"], filename.suffix, sha)
                if key in by_hash:
                    existing = by_hash[key]
                    entry["file"] = existing["file"]
                    entry["duplicate_of"] = existing["id"]
                else:
                    destination = final / entry["category"] / (name + filename.suffix)
                    # Do not expose partial bytes or replace a completed file until
                    # the copy on the destination filesystem has the recorded hash.
                    with tempfile.NamedTemporaryFile(dir=destination.parent, prefix=".media-",
                                                     suffix=".tmp", delete=False) as pending:
                        temporary = Path(pending.name)
                    try:
                        shutil.copyfile(filename, temporary)
                        if file_hash(temporary) != sha:
                            raise Hold("Copied media SHA-256 changed before publication")
                        try:
                            publish_no_replace(temporary, destination)
                        except FileExistsError:
                            raise Hold(f"Media output already exists: {destination.name}") from None
                    finally:
                        temporary.unlink(missing_ok=True)
                    entry["file"] = destination.relative_to(final).as_posix()
                    by_hash[key] = entry
                entry["sha256"] = sha
            except Exception as exc:
                entry.update(hold_entry(entry, error_text(exc)))
        if entry["status"] in {"READY", "PREVIEW"}:
            folder = final / entry["category"] if entry["status"] == "READY" else final / "PREVIEW"
            folder.mkdir(exist_ok=True)
            destination = folder / f"{name}.blend"
            preview = final / "previews" / f"{name}.png"
            try:
                source = artifact(staging, entry.pop("candidate"))
                thumbnail = artifact(staging, entry.pop("candidate_preview"))
                hashes = entry.pop("candidate_hashes", {})
                publish_verified_pair(((source, destination, hashes.get("blend")),
                                       (thumbnail, preview, hashes.get("preview"))))
                entry["file"] = destination.relative_to(final).as_posix()
                entry["sha256"] = hashes["blend"]
                entry["preview"] = preview.relative_to(final).as_posix()
                entry["preview_sha256"] = hashes["preview"]
                entry["preview_kind"] = "workbench_geometry_texture"
            except Exception as exc:
                entry.update(hold_entry(entry, error_text(exc)))
    # Derive choices from installed statuses, not construction plans. HOLD
    # reports and the manifest must expose the same final variant metadata.
    annotate_variants(entries)
    for entry in entries:
        if entry["status"] == "HOLD":
            # Report evidence must not share a path just because IDs share a display prefix.
            filename = final / "HOLD" / f"{safe_name(entry['name'])} [{entry['id']}].json"
            entry["report"] = filename.relative_to(final).as_posix()
            dump(filename, entry)
    return entries


BASE_CHECKS = frozenset({"asset_catalog", "preview", "preview_center", "source_graph", "material_slot_order",
                         "packed_images", "live_material_graph", "collection_append"})
_MAPPING_CHECKS = {
    "diffuse_clamp": "diffuse_clamp_mapping",
    "normal": "normal_mapping", "emission": "emission_mapping", "layer": "surface_layer_mapping",
    "metallic": "metallic_red_channel", "roughness": "smoothness_alpha_channel", "opacity": "opacity_mapping",
    "retained_texture_slots": "unmapped_source_textures", "vertex_color": "vertex_color_mapping",
}
_FBX_PROVENANCE = {"material_approximations", "material_bindings", "fbx_import", "fbx_timing",
                   "fbx_action_bindings", "dependencies", "edges"}
_NATIVE_CHECKS = {
    "cast_shadows_off": "source_shadow_cast_off", "morph_only": "morph_only_renderer",
    "blend_shapes": "blend_shape_deltas", "shape_animation": "blend_shape_playback",
    "legacy_quaternion": "legacy_quaternion_playback", "streamed_jumps": "streamed_polynomial_endpoints",
    "loop": "action_loop", "clamp_forever": "action_clamp_forever",
    "normal_w": "source_normal_w", "separated_triangles": "repeated_triangle_indices",
    "uv_extra_components": "source_uv_extra_components",
}


def required_checks(entry, provenance):
    features = entry.get("features", {})
    result = set(BASE_CHECKS)
    if features.get("adapter") == "unitypackage-fbx":
        result.add("fbx_import_preservation")
        if provenance.get("fbx_action_bindings"):
            result.add("fbx_action_owner_bindings")
    else:
        result.update(("geometry", "uv_layers", "material_mappings", "unity_transforms", "source_activation_state"))
        if features.get("skin"):
            result.update(("bind_pose", "skin_weights", "source_skin_deformation"))
        if features.get("legacy_animation") or features.get("packed_animation"):
            result.update(("action_binding", "action_keyframes", "curve_interpolation", "action_playback"))
        if features.get("packed_animation"):
            result.add("packed_clip_binding")
        result.update(features.get("material_checks", ()))
        result.update(label for field, label in _NATIVE_CHECKS.items() if features.get(field))
        if features.get("activation"):
            result.update(("activation_playback", "activation_viewport_geometry"))
        elif "activation" in features:
            result.add("static_viewport_visibility")
        if features.get("static_preview") or entry.get("static_preview"):
            result.add("static_preview_omissions")
        if entry.get("lod_groups"):
            result.update(("lod_source_metadata", "lod_static_visibility"))
        if features.get("line_renderer"):
            result.update(("line_width", "line_centerline", "line_color", "line_initial_visibility",
                           "source_effect_properties"))
    for material in [*entry.get("material_approximations", []), *provenance.get("material_approximations", [])]:
        result.update(label for field, label in _MAPPING_CHECKS.items() if material.get(field))
    return result


def compile_result_error(stage, evidence, entry=None, catalog=None):
    """Only count a result as successful when both staged artifacts match."""
    error = evidence.get("error")
    if isinstance(error, str) and error.strip():
        return error
    checks = evidence.get("checks")
    if not isinstance(checks, list) or not checks or not all(isinstance(value, str) and value for value in checks):
        return "Blender worker did not report valid checks"
    entry = {} if entry is None else entry
    if "id" in entry and evidence.get("id") != entry["id"]:
        return "Blender worker result has a different asset identity"
    if catalog is not None and catalog != evidence.get("catalog"):
        return "Blender worker result has a different catalog"
    provenance = evidence.get("provenance", {})
    fbx = entry.get("features", {}).get("adapter") == "unitypackage-fbx"
    fields = _FBX_PROVENANCE if fbx else set()
    if (not isinstance(provenance, dict) or provenance.keys() != fields
            or fbx and not isinstance(provenance["material_approximations"], list)):
        return "Blender worker returned invalid or incomplete provenance"
    missing = required_checks(entry, provenance) - set(checks)
    if missing:
        return "Blender worker omitted required checks: " + ", ".join(sorted(missing))
    for name in ("file", "preview"):
        value = evidence.get(name)
        if not isinstance(value, str) or not value.strip():
            return f"Blender worker did not report a valid {name}"
    hashes = evidence.get("hashes")
    if not isinstance(hashes, dict) or not all(_valid_sha256(hashes.get(name)) for name in ("blend", "preview")):
        return "Blender worker did not report valid candidate hashes"
    for kind, field in (("blend", "file"), ("preview", "preview")):
        try:
            candidate = artifact(stage, evidence[field])
            if file_hash(candidate) != hashes[kind]:
                return f"Blender worker {kind} candidate SHA-256 does not match staged bytes"
        except (ValueError, OSError) as exc:
            return f"Blender worker {kind} candidate could not be verified: {error_text(exc)}"
    return None


def compile_assets(entries, stage, library, category_ids, experience, run_id, tools, rev, recipe, timeout, progress,
                   warn_history):
    queued = [entry for entry in entries if entry["status"] == "BUILD"]
    if not queued:
        return []
    blender = blender_executable()
    if not blender:
        for entry in queued:
            entry.update(hold_entry(entry, "Blender executable is unavailable"))
            entry.pop("spec", None)
        return []
    attempts = []
    configs = {}
    interrupted = {}
    ranked = {}
    for entry in queued:
        uid = entry["id"]
        key = fingerprint(entry["features"], tools, rev)
        methods = [recipe] if recipe else [method for method, settings in METHODS.items() if settings["baseline"]]
        if not recipe and experience is not None:
            try:
                if key not in ranked:
                    ranked[key] = experience.compatible(key, tools, rev)
                methods = ranked[key]
            except (OSError, sqlite3.Error) as exc:
                warn_history(exc)
                experience = None
        configs[uid] = (key, iter(methods))
        entry["attempts"] = []
    for batch_number in itertools.count(1):
        active, deferred, jobs = [], [], []
        for entry in queued:
            if len(jobs) == BLENDER_BATCH_SIZE:
                deferred.append(entry)
                continue
            uid = entry["id"]
            method = interrupted.pop(uid, None) or next(configs[uid][1], None)
            if method:
                category = entry["category"]
                if entry.get("preview_reasons") or entry.get("material_approximations"):
                    category = f"Preview/{category}"
                jobs.append({"id": uid, "spec": entry["spec"], "recipe": method,
                             "catalog": category_ids[category]})
                active.append(entry)
            else:
                entry.update(hold_entry(entry, "No compatible recipe passed Blender validation",
                                        *(item["error"] for item in entry["attempts"] if "error" in item)))
        if not jobs:
            break
        progress(f"Blender build and validation {batch_number} · {len(jobs)} asset(s)")
        request, result = f"build-{batch_number}.json", f"result-{batch_number}.json"
        dump(stage / request, jobs)
        log = library / "logs" / f"blender-{batch_number}.log"
        status = worker(
            [blender, "--background", "--threads", "2", "--factory-startup", "--disable-autoexec", "-noaudio",
             "--python-exit-code", "90", "--python", PROJECT / "gametoblend" / "blender_worker.py",
             "--", stage, request, result],
            stage, log, extras=(blender.parent,), timeout=timeout,
        )
        try:
            records = read(artifact(stage, result))
            results = {record["id"]: record for record in records}
            if len(results) != len(records) or not results.keys() <= {job["id"] for job in jobs}:
                results = {}
        except (KeyError, TypeError, ValueError, OSError):
            results = {}
        try:
            current = read(artifact(stage, Path(result).with_suffix(".active"))) if status else None
        except (ValueError, OSError):
            current = None
        if status and not results and current not in [job["id"] for job in jobs]:
            detail = log.read_text(errors="replace").strip()[-1200:]
            raise RuntimeError(f"Blender worker could not start a build (exit {status}). {detail}")
        queued = deferred
        after_interruption = False
        for entry, job in zip(active, jobs, strict=True):
            uid = entry["id"]
            method = job["recipe"]
            if after_interruption and uid not in results:
                interrupted[uid] = method
                queued.append(entry)
                continue
            after_interruption |= uid == current
            evidence = results.get(uid) or {"error": f"Blender worker returned {status} before producing validation evidence"}
            log_ref = log.relative_to(library).as_posix()
            failure = compile_result_error(stage, evidence, entry, job["catalog"])
            passed = failure is None
            detail = {"recipe": method, "checks": evidence["checks"], "log": log_ref} if passed else {
                "recipe": method, "error": failure, "log": log_ref,
            }
            entry["attempts"].append(detail)
            attempts.append((run_id, uid, configs[uid][0], method, "PASS" if passed else "FAIL", encode(detail)))
            if passed:
                entry.update(evidence.get("provenance", {}))
                entry["timings"] = evidence.get("timings", {})
                preview = entry.get("preview_reasons") or entry.get("material_approximations")
                entry.update(status="PREVIEW" if preview else "READY", recipe=method, qa=evidence["checks"],
                             candidate=evidence["file"], candidate_preview=evidence["preview"],
                             candidate_hashes=evidence["hashes"])
            else:
                queued.append(entry)
    for entry in entries:
        entry.pop("spec", None)
    return attempts


def recovery_hold(library, progress, code, reason, exports):
    report = library / "HOLD" / "assetstudio-recovery.json"
    result = {"status": "HOLD", "code": code, "reason": reason, "exports": exports}
    try:
        with tempfile.TemporaryDirectory(prefix=".assetstudio-recovery-", dir=report.parent) as pending:
            temporary = Path(pending) / report.name
            dump(temporary, result)
            temporary.replace(report)
    except OSError as exc:
        result["report_error"] = f"Could not write optional recovery report: {error_text(exc)}"
        progress(f"AssetStudio recovery HOLD: {reason} {result['report_error']} See asset_index.json.")
    else:
        progress(f"AssetStudio recovery HOLD: {reason} See HOLD/{report.name}.")
    return result


def _collect_fbx_export(directory, destination, library, mode):
    files, discarded_empty_files = [], []
    for path in sorted(directory.rglob("*")):
        # Skip arbitrary extensions, links, and anything outside the worker's export directory.
        if path.suffix.casefold() not in {".fbx", ".png", ".jpg", ".bmp", ".tga", ".webp"} or path.is_symlink():
            continue
        relative = path.relative_to(directory)
        try:
            path = artifact(directory, relative)
        except Hold:
            continue
        if path.stat().st_size == 0:
            discarded_empty_files.append(relative.as_posix())
            continue
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)
        files.append((library / "HOLD" / "AssetStudio" / mode / relative).relative_to(library).as_posix())
    return files, discarded_empty_files


def _recovery_outcome(exports):
    if any(export["exit"] != 0 or "error" in export for export in exports):
        return "worker_failed", "At least one AssetStudioMod export failed; check its log."

    def contains_fbx(field):
        return any(Path(file).suffix.casefold() == ".fbx" for export in exports for file in export[field])

    if contains_fbx("files"):
        return "validation_required", "FBX recovery assets require original source and Blender validation."
    if contains_fbx("discarded_empty_files"):
        return "empty_fbx", "AssetStudioMod produced only empty FBX files; check its export logs."
    return "no_fbx", "AssetStudioMod produced no FBX; check the source, filter and export logs."


def recover_fbx(stage, library, root, selected_file, only, timeout, progress):
    if not RECOVERY_MODEL.is_file() or not shutil.which(str(RECOVERY_MODEL)):
        return recovery_hold(
            library, progress, "tool_unavailable",
            f"AssetStudioMod CLI is missing or not executable at {RECOVERY_MODEL}. "
            "Run ./bin/setup --unity-tools with a writable GAMETOBLEND_TOOLS directory.", [],
        )
    progress("AssetStudioMod FBX export")
    exports = []
    asset_input = Path("/game-input") / (selected_file or "")
    extras = (TOOL_DIR / "AssetStudioMod", TOOL_DIR / "dotnet")
    for key, mode in (("objects", "splitObjects"), ("animators", "animator")):
        directory = stage / f"recovery-{key}"
        log = library / "logs" / f"assetstudio-{key}.log"
        cmd = [RECOVERY_MODEL, asset_input, "--mode", mode, "--fbx-animation", "auto", "--output", directory]
        if only:
            cmd.extend(("--filter-by-name", only))
        result = {"mode": key, "exit": None, "files": [], "discarded_empty_files": []}
        try:
            directory.mkdir()
            result["exit"] = worker(cmd, stage, log, source=root, extras=extras, timeout=timeout)
            destination = library / "HOLD" / "AssetStudio"
            destination.mkdir(exist_ok=True)
            with tempfile.TemporaryDirectory(prefix=".recovery-", dir=destination) as pending:
                candidate = Path(pending) / key
                candidate.mkdir()
                files, discarded_empty_files = _collect_fbx_export(directory, candidate, library, key)
                if files:
                    candidate.rename(destination / key)
            result.update(files=files, discarded_empty_files=discarded_empty_files)
        except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
            result["error"] = error_text(exc)
        if log.is_file():
            result["log"] = log.relative_to(library).as_posix()
        exports.append(result)
    code, reason = _recovery_outcome(exports)
    return recovery_hold(library, progress, code, reason, exports)


def _recover_admitted_fbx(stage, library, root, selected_file, only, timeout, progress, extraction):
    codes = tuple(item["code"] for item in extraction.get("input_diagnostics", []))
    if UNITYFS_HEADER_REJECTED in codes:
        return recovery_hold(
            library, progress, UNITYFS_HEADER_REJECTED,
            "Fix or remove rejected UnityFS inputs before FBX recovery.", [],
        )
    if extraction.get("native_intake_unverified") or UNITYFS_INTAKE_UNVERIFIED in codes:
        return recovery_hold(
            library, progress, UNITYFS_INTAKE_UNVERIFIED,
            "The source worker did not verify input admission; FBX recovery was not started.", [],
        )
    if selected_file is None:
        unsupported = sorted(item["source"] for item in extraction.get("input_diagnostics", [])
                             if item["code"] == STREAMED_SCENE_CODE)
        if unsupported:
            return recovery_hold(
                library, progress, "streamed_scene_mixed_input",
                "Directory recovery would include unsupported streamed scene files: "
                + ", ".join(unsupported)
                + ". Select one ordinary bundle file, or use a directory without streamed scenes.", [],
            )
    return recover_fbx(stage, library, root, selected_file, only, timeout, progress)


def package_source_files(probe, source_files):
    if not source_files:
        return None
    if len(probe["files"].get("unity-package", [])) != 1:
        raise ValueError("SourceFiles requires a single Unity editor package")
    folder = Path(source_files).expanduser().resolve(strict=True)
    if not folder.is_dir():
        raise ValueError("SourceFiles must be a directory")
    return folder


def _initialize_workspace(pending):
    stage, library = Path(pending) / "stage", Path(pending) / "library"
    stage.mkdir()
    (stage / "candidates").mkdir()
    library.mkdir()
    for folder in (*CATEGORIES, "HOLD", "previews", "logs"):
        (library / folder).mkdir()
    return stage, library, catalogs(library)


def _extract_inputs(stage, library, source, root, probe, external, only, material_preview, timeout, progress,
                    *, category_overrides=None, asset_id=None, scene_exclusions=None, static_preview=False):
    extras = (external,) if external else ()
    check_isolation(stage, source=root, extras=extras)
    request = {
        "files": probe["files"], "only": only, "selected_file": probe["selected_file"],
        "material_preview": material_preview, "source_files": str(external) if external else None,
    }
    if asset_id:
        request["asset_id"] = asset_id
    if scene_exclusions:
        request["scene_exclusions"] = scene_exclusions
    if static_preview:
        request["static_preview"] = True
    if category_overrides:
        request["category_overrides"] = category_overrides
    dump(stage / "input.json", request)
    engine = probe["engine"]
    progress(f"{ADAPTERS[engine]} dependency mapping")
    log_name = {"unity": "unitypy.log", "unity-package": "unitypackage.log", "unity-mixed": "unity-mixed.log"}[engine]
    log = library / "logs" / log_name
    status = worker([sys.executable, PROJECT / "gametoblend" / "extract_worker.py", stage],
                    stage, log, source=root, extras=extras, timeout=timeout)
    if status == 0:
        try:
            extraction = read(artifact(stage, "extraction.json"))
            if extraction is not None:
                return extraction
        except (OSError, ValueError):
            pass
    return {
        "entries": [], "inventory": {}, "unity_versions": [], "native_intake_unverified": True,
        "errors": [{
            "source": source.name,
            "reason": f"Source worker did not complete a verified extraction (exit {status}). See logs/{log.name}.",
        }],
    }


def _record_extraction(index, extraction, source, probe, progress):
    entries = extraction["entries"]
    index["inventory"] = extraction["inventory"]
    index["profile"]["unity_versions"] = extraction["unity_versions"]
    if input_evidence := extraction.get("input_evidence"):
        index["input_evidence"] = input_evidence
    diagnostics = extraction.get("input_diagnostics", [])
    if diagnostics:
        index["input_diagnostics"] = diagnostics
        for diagnostic in diagnostics:
            progress(f"{diagnostic['source']}: {diagnostic['reason']}")

    config, selected = probe["files"], probe["selected_file"]
    selected_native = {selected} if selected else set(config.get("unity-native", []))
    unsupported_scenes = {item["source"] for item in diagnostics if item["code"] == STREAMED_SCENE_CODE}
    scene_only = bool(selected_native and selected_native <= unsupported_scenes and not config.get("unity-package"))

    entries.extend(issue_entry("unreadable", item["source"], item["reason"]) for item in extraction["errors"])
    entries.extend(issue_entry("unreadable", file, HOLD_MESSAGES["unity-unreadable"])
                   for file in config.get("unity-unreadable", []))
    selection = index.get("profile", {}).get("asset_id")
    if selection and not extraction["errors"] and not scene_only:
        targets = {selection} if isinstance(selection, str) else set(selection)
        found = {entry["id"] for entry in entries}
        # A blocked draft is already explained by its original HOLD report.
        found.update(draft_id(entry["id"]) for entry in entries if entry.get("static_preview_error"))
        for uid in sorted(targets - found):
            entries.append(issue_entry("missing_asset_id", uid, f"No matching native GameObject or enabled draft for {uid}"))
    if not entries and not scene_only:
        entries.append(issue_entry("empty", source.name, "No supported assets matched this input or filter"))
    return entries, scene_only


def validate_destinations(source, root, files, external, output, db, game_folder):
    """Reject source destinations and existing hard-link aliases before writes."""
    directories = [path for path in (source if source.is_dir() else None, external) if path]
    for directory in directories:
        if any(contained_path(directory, path) for path in (output, db, game_folder)):
            raise ValueError("Choose an output and experience database outside the input and SourceFiles directories")
    if not game_folder.is_relative_to(output):
        raise ValueError("Library destination resolves outside the output")

    input_files = {root / relative for paths in files.values() for relative in paths}
    if source.is_file():
        input_files.add(source)
    if db in input_files:
        raise ValueError("Choose an experience database that is not an input file")

    try:
        db_stat = db.stat()
    except FileNotFoundError:
        return
    if db_stat.st_nlink < 2 or not db.is_file():
        return

    def aliases_database(path, *, follow_symlinks):
        try:
            info = path.stat(follow_symlinks=follow_symlinks)
        except FileNotFoundError:
            return False
        return (info.st_dev, info.st_ino) == (db_stat.st_dev, db_stat.st_ino)

    def fail_walk(exc):
        raise exc

    message = "Choose an experience database that is not linked to an input file"
    if any(aliases_database(path, follow_symlinks=True) for path in input_files):
        raise ValueError(message)
    # Unrecognized files can still be user data. Scan only for a shared inode.
    for directory in directories:
        for parent, _, names in os.walk(directory, followlinks=False, onerror=fail_walk):
            if any(aliases_database(Path(parent) / name, follow_symlinks=False) for name in names):
                raise ValueError(message)


def _asset_selection(asset_id, only, recovery):
    """Canonicalize exact selections for reuse, keeping single-ID manifests compatible."""
    if asset_id is None:
        return None
    values = asset_id if isinstance(asset_id, (list, tuple)) else [asset_id]
    if not values or only is not None or recovery or not all(
        isinstance(uid, str) and re.fullmatch(r"[a-f0-9]{24}", uid) for uid in values
    ):
        raise ValueError("--asset-id requires complete 24-digit lowercase hexadecimal IDs without --only or --recovery")
    unique = sorted(set(values))
    return unique[0] if len(unique) == 1 else unique


def run(
    source, output, db, permission, *, name=None, only=None, recovery=False, timeout=900,
    progress=print, recipe=None, material_preview=False, source_files=None, category_overrides=None,
    asset_id=None, rebuild=False, static_preview=False,
):
    started = perf_counter()
    if not permission or not permission.strip():
        raise ValueError("A permission note is required for the input files")
    if timeout < 1:
        raise ValueError("--timeout must be at least one second")
    asset_id = _asset_selection(asset_id, only, recovery)
    if recipe and recipe not in METHODS:
        raise ValueError("Unknown Blender recipe")
    override_path = Path(category_overrides).expanduser().resolve() if category_overrides is not None else None
    overrides = load_category_overrides(override_path)
    options = {"category_overrides": overrides} if overrides else {}
    source, root, probe = analyze(source)
    external = package_source_files(probe, source_files)
    if static_preview:
        if not probe["files"].get("unity-native"):
            raise ValueError("--static-preview requires native Unity files")
        options["static_preview"] = True
    if asset_id:
        if not probe["files"].get("unity-native"):
            raise ValueError("--asset-id requires a native Unity GameObject")
        options["asset_id"] = asset_id
    output = Path(output).expanduser().resolve()
    db = Path(db).expanduser().resolve()
    if override_path is not None and (db == override_path or db.is_file() and db.samefile(override_path)):
        raise ValueError("Choose an experience database that is not the category override file")
    project_name = name or (source.name if source.is_dir() else source.stem)
    game_folder = (output / safe_name(project_name)).resolve()
    validate_destinations(source, root, probe["files"], external, output, db, game_folder)
    game_folder.mkdir(parents=True, exist_ok=True)
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8]
    library_final = game_folder / run_id
    engine = probe["engine"]
    input_count = len(probe["files"].get("unity-native", [])) + len(probe["files"].get("unity-package", []))
    progress(f"Detected {engine} · {input_count} Unity input file(s)")
    blender_error = None
    try:
        tools = toolchain()
    except (OSError, RuntimeError, UnicodeError, subprocess.SubprocessError) as exc:
        blender_error = f"Blender version probe failed: {error_text(exc)}"
        tools = _toolchain_description("Blender unverified")
        progress(blender_error)
    rev = revision()
    history_warnings = []

    def warn_history(exc):
        message = f"Experience database {db} is unavailable ({error_text(exc)}). Use --db to select a writable SQLite file."
        history_warnings.append(message)
        progress(message)

    try:
        store = Experience(db)
    except (OSError, sqlite3.Error) as exc:
        warn_history(exc)
        store = None
    cache_context = [tools, str(game_folder), project_name, only, asset_id, recipe, material_preview, static_preview, overrides,
                     permission.strip()]
    cache_key = source_key = source_digest = companion = None
    if engine in ADAPTERS:
        # Bind the run to the input bytes it starts from; publication re-checks them.
        source_key, source_digest = source_fingerprints(source, root, probe, [rev, _toolchain_description("index")])
        companion = companion_fingerprint(external) if external else None
    if not recovery and external is None and engine in ADAPTERS and store and not blender_error:
        try:
            cache_key = data_hash([source_key, cache_context])
            cached = None if rebuild else reusable_publication(
                game_folder, store.cached("publication", cache_key), required_checks,
            )
            if not rebuild and not cached:
                options.update(scene_options(store, source_key))
        except (OSError, ValueError, sqlite3.Error, CompressionError) as exc:
            progress(f"Could not reuse prior conversion: {error_text(exc)}")
        else:
            if cached:
                progress(f"Reused verified library in {perf_counter() - started:.2f}s "
                         "(earlier Blender QA, hashes rechecked; not rebuilt)")
                return cached
    with tempfile.TemporaryDirectory(prefix=".building-", dir=game_folder) as pending:
        staging, library, category_ids = _initialize_workspace(pending)
        config = probe["files"]
        index = {
            "format": 1, "pipeline": __version__, "run_id": run_id, "engine": engine, "name": project_name,
            "created_at": now(), "toolchain": tools, "revision": rev,
            "profile": {"permission_note": permission.strip(), "file_filter": only, "input": source.name, "files": config},
            "catalogs": category_ids,
        }
        if asset_id:
            index["profile"]["asset_id"] = asset_id
        if static_preview:
            index["profile"]["static_preview"] = True
        if external:
            index["profile"]["source_files"] = external.name
        if blender_error:
            index["toolchain_warnings"] = [blender_error]
        attempts = []
        phase_seconds = index["phase_seconds"] = {}
        if engine in ADAPTERS:
            extraction_started = perf_counter()
            extraction = _extract_inputs(
                staging, library, source, root, probe, external, only, material_preview, timeout, progress, **options,
            )
            phase_seconds["source_extraction"] = perf_counter() - extraction_started
            entries, scene_only = _record_extraction(index, extraction, source, probe, progress)
            if blender_error:
                for entry in entries:
                    if entry["status"] == "BUILD":
                        entry.update(hold_entry(entry, blender_error))
                        entry.pop("spec", None)
            else:
                build_started = perf_counter()
                attempts = compile_assets(entries, staging, library, category_ids, store, run_id, tools, rev, recipe,
                                          timeout, progress, warn_history)
                phase_seconds["blender"] = perf_counter() - build_started
            if recovery and config.get("unity-native") and not scene_only:
                index["recovery"] = _recover_admitted_fbx(
                    staging, library, root, probe["selected_file"], only, timeout, progress, extraction,
                )
        else:
            entries = [issue_entry(engine, source.name, HOLD_MESSAGES[engine])]
            index["inventory"] = {}
        publish_started = perf_counter()
        install_outputs(entries, library, staging)
        phase_seconds["publication"] = perf_counter() - publish_started
        phase_seconds["elapsed"] = perf_counter() - started
        index["entries"] = entries
        counts = Counter(entry["status"] for entry in entries)
        index["summary"] = {status: counts[status] for status in ("READY", "FILE", "PREVIEW", "HOLD")}
        if counts["INDEXED"]:
            index["summary"]["INDEXED"] = counts["INDEXED"]
        if history_warnings:
            index["experience_warnings"] = history_warnings
        if source_digest is not None:
            index["source_content_sha256"] = source_digest
        dump(library / "asset_index.json", index)
        # Fail closed before the final path exists: outputs must match one unchanged source.
        if source_key is not None and not (
            unchanged_source(source_key, source, root, probe, [revision(), _toolchain_description("index")])
            and (companion_fingerprint(external) if external else None) == companion
        ):
            raise RuntimeError("Source files, SourceFiles or the converter changed during conversion. "
                               "Nothing was published; convert again.")
        library.rename(library_final)
    if store is not None:
        try:
            store.record(run_id, index, library_final, attempts)
            # The source may still change after the publication gate; such runs are not reused.
            if cache_key and not extraction["errors"] and unchanged_source(
                source_key, source, root, probe, [revision(), _toolchain_description("index")],
            ):
                remember_scenes(store, source_key, extraction)
                if (counts["READY"] or counts["PREVIEW"]) and not any(
                    entry.get("attempts") and entry["status"] == "HOLD" for entry in entries
                ):
                    manifest = library_final / "asset_index.json"
                    store.remember("publication", cache_key, {
                        "manifest": manifest.relative_to(game_folder).as_posix(), "sha256": file_hash(manifest),
                        "catalog_sha256": file_hash(library_final / "blender_assets.cats.txt"),
                    })
        except (OSError, ValueError, sqlite3.Error) as exc:
            progress(f"Library saved. Experience write failed: {error_text(exc)}")
    progress(" · ".join(f"{status} {count}" for status, count in index["summary"].items()))
    return library_final, index
