"""Independent offline library admission. Worker flags are *not* approvals."""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path

from .dots import asset_id, loads, require, status

ROOT = Path(__file__).resolve().parents[1]
BUILD = "938c808469fde00f4878eb4b2991f88e82dbda0ff7b39c8f95810a6fa1694549"
GAME = "wz2"
VERSION = "gdatb.library.v1"
BASIC = (
    "source",
    "dependencies",
    "slot",
    "owner",
    "variant",
    "geometry",
    "uv",
    "normals",
    "material",
    "color",
    "alpha",
    "packed",
    "scripts_off_reopen",
    "fresh_append",
    "editable",
    "asset_metadata",
    "relocated",
    "no_external_links",
    "no_scripts",
    "private_paths_absent",
    "final_sha256",
    "receipt",
)
REQUIRED = BASIC + (
    "source_and_staging_hidden",
    "complete_scope",
    "full_hierarchy",
    "motion_or_absence_proved",
    "skin_or_absence_proved",
    "morph_or_absence_proved",
    "shader_parity",
)
# Only exact, tested shader fingerprints; source-linked static recipes, not full
# reconstruction. A new READY recipe requires its own domain validator and tests.
RECIPES = {
    "wzdiffuse-v1": "75fb554d3eddaff21fc48493db5992d8dedcaab8c6386c660384d002ccdb8143",
    "wzcorewar-forward-v1": "16fe9617da4d53deab56f7e0afc60afe4dc7e066e10298f3796af8a0f9dc202a",
}


def worker_state(row):
    require(row.get("runtime_verified") is False, "upstream offline runtime assertion")
    value = status(row.get("status"))
    require(value != "READY", "upstream cannot certify READY")
    require(isinstance(row.get("reason"), str) and row["reason"].strip(), "missing reason")
    return value


def assess(recipe, checks):
    """Current recipes cover object-local previews only. Never promote by flags."""
    if recipe not in RECIPES and recipe != "gdatb.static.slots.v1":
        return "HOLD", "unsupported material recipe"
    missing = [name for name in REQUIRED if checks.get(name) is not True]
    if any(name in BASIC for name in missing):
        return "FAILED", "library QA: " + ", ".join(k for k in missing if k in BASIC)
    return "PREVIEW", (
        "object-local static scope only; not source-complete"
        + ("; unverified: " + ", ".join(missing) if missing else "")
    )


def encode(value):
    return (
        json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"))
        + "\n"
    ).encode()


def digest(value):
    return hashlib.sha256(value).hexdigest()


def hex_id(value):
    require(isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value), "invalid SHA-256")
    return value


def file_hash(path):
    require(path.is_file() and not path.is_symlink(), "not a regular file")
    with path.open("rb") as handle:
        before = os.fstat(handle.fileno())
        h = hashlib.file_digest(handle, "sha256").hexdigest()
        after = path.stat()
        require(
            (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns)
            == (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns)
            and not path.is_symlink(),
            "file changed during check",
        )
        return h


def confined(root, name):
    require(
        isinstance(name, str)
        and "\\" not in name
        and "\0" not in name
        and not root.is_symlink()
        and root.is_dir(),
        "invalid path",
    )
    path = root
    for part in name.split("/"):
        require(part not in ("", ".", ".."), "unsafe path")
        path /= part
        require(not path.is_symlink(), "symlink in path")
    require(path.is_file(), "file absent")
    return path


def document(root, name):
    path = confined(root, name)
    require(0 < path.stat().st_size <= 16 << 20, "invalid document size")
    value = loads(path.read_bytes())
    require(isinstance(value, dict), "expected object")
    return value


def records(root, name):
    with confined(root, name).open("rb") as handle:
        for line in handle:
            require(line.endswith(b"\n") and len(line) <= 8 << 20, "partial or oversized record")
            value = loads(line)
            require(isinstance(value, dict), "expected row")
            yield value


def baseline():
    files = {}
    for item in document(ROOT / "docs", "baseline.json")["files"]:
        p = item["path"]
        if p.startswith("mognol/") and (
            (p.startswith("mognol/StreamingAssets/Standalone/Bundles/") and not p.endswith(".manifest"))
            or p
            in {
                "mognol/Resources/unity default resources",
                "mognol/Resources/unity_builtin_extra",
                "mognol/globalgamemanagers",
                "mognol/level0",
                "mognol/level1",
            }
            or p.endswith((".assets", ".resS", ".resource"))
        ):
            require(p not in files, "duplicate baseline input")
            files[p] = [item["size"], hex_id(item["sha256"])]
    require(len(files) == 77 and digest(encode(files)[:-1]) == BUILD, "unexpected baseline")
    return files


def verify_source(root):
    files = baseline()
    for name, (size, expected) in files.items():
        path = confined(root, name)
        require(path.stat().st_size == size and file_hash(path) == expected, "source digest mismatch")
    return {d for _, d in files.values()}


def check_source(row, identifier, known):
    require(
        row.get("game_id", GAME) == GAME
        and row.get("build_id", BUILD) == BUILD
        and row.get("source_sha256") in known,
        "unverified source",
    )
    item = dict(
        game_id=GAME,
        build_id=BUILD,
        member=row.get("member"),
        path_id=row.get("path_id"),
        source_sha256=row["source_sha256"],
    )
    require(asset_id(item, row.get("media_id")) == identifier, "source identity mismatch")


def diagnostic_samples(triangles):
    # preview_material._samples is a bounded nearest-pixel diagnostic; the
    # independent CPU witness below still visits every triangle centroid.
    from adapters.blender.material_sampling import swatch_ranges

    swatch_ranges(triangles)  # validate the common all-triangle work budget
    step = (triangles + 1023) // 1024
    return (triangles + step - 1) // step


def preview(root, row):
    """Reconcile destination, content and the two independent producer witnesses."""
    vid = hex_id(row.get("variant_id"))
    folder = f"batch/PREVIEW/{vid}/"
    require(row.get("asset_path") == folder + "asset.blend", "unexpected worker path")
    path = confined(root, row["asset_path"])
    for filename, field in (
        ("asset.blend", "sha256"),
        ("receipt.json", "receipt_sha256"),
        ("rgb.json", "rgb_sha256"),
    ):
        require(
            file_hash(confined(root, folder + filename)) == hex_id(row.get(field)),
            "worker proof digest mismatch",
        )
    proof, rgb = (document(root, folder + f) for f in ("receipt.json", "rgb.json"))
    validate_producer(row, proof, rgb)
    return path, proof, rgb


def _prefab_producer(row, proof, rgb):
    """Enforce the pinned worker scope even before the independent material pass."""
    from adapters.blender import prefab_root, proof_static
    from adapters.blender.material_ready import verify_prefab_color

    root = proof.get("prefab_root")
    mat = proof.get("material")
    require(
        row.get("source_scope") == proof.get("source_scope") == "prefab"
        and row.get("recipe_version") == "object-local-prefab.1"
        and type(row.get("instances")) is int
        and row["instances"] == 1
        and type(row.get("slot")) is int
        and row["slot"] == 0
        and not row.get("typed_slots")
        and all(row.get(k) == v for k, v in proof_static.PREFAB_IDS.items())
        and isinstance(mat, dict)
        and mat.get("mapping") == "wzdiffuse-v1"
        and mat.get("packed_sha256") == proof_static.PREFAB_PNG
        and mat.get("chromatic_samples") == rgb.get("chromatic") == proof["triangles"]
        and type(rgb["chromatic"]) is int,
        "prefab producer scope",
    )
    require(
        isinstance(root, dict)
        and type(root.get("world_corners")) is int
        and root["world_corners"] == 3 * proof["triangles"]
        and type(root.get("max_world_error")) in (float, int)
        and 0 <= root["max_world_error"] < 1e-5,
        "incomplete prefab root",
    )
    prefab_root.basis(root.get("source"))
    verify_prefab_color(rgb, proof["triangles"])


def validate_producer(row, proof, rgb):
    """Shared fresh and portable readback; typed and single-slot checks remain disjoint."""
    require(
        proof.get("schema") == "gdatb.static.receipt.v1"
        and proof.get("status") == "STATIC_PREVIEW"
        and proof.get("runtime_verified") is False
        and proof.get("ready") is False
        and proof.get("build") == BUILD
        and proof.get("game") == GAME
        and proof.get("sha256") == row["sha256"]
        and proof.get("checks") == ["scripts_off_reopen", "fresh_object_append"]
        and proof.get("material_views", 0) > 0,
        "bad preview receipt",
    )
    for key in ("owner_id", "renderer_id", "mesh_id"):
        require(proof.get(key) == hex_id(row.get(key)), "wrong receipt " + key)
    hex_id(proof.get("manifest_sha256"))
    for key in ("vertices", "triangles"):
        require(type(proof.get(key)) is int and proof[key] > 0, "invalid mesh counts")
    mat = proof.get("material")
    if (
        "source_scope" in row
        or "source_scope" in proof
        or "prefab_root" in proof
        or "native_uv" in rgb
        or row.get("recipe_version") == "object-local-prefab.1"
    ):
        _prefab_producer(row, proof, rgb)
    if row.get("typed_slots") is True:
        from adapters.blender.material_ready import verify_typed_receipt

        return verify_typed_receipt(row, proof, rgb)
    require(proof.get("texture_id") == hex_id(row.get("texture_id")), "wrong receipt texture_id")
    require(
        isinstance(mat, dict)
        and mat.get("mapping") in RECIPES
        and mat.get("shader_sha256") == RECIPES[mat["mapping"]]
        and mat.get("material_id") == hex_id(row.get("material_id"))
        and mat.get("texture_id") == row["texture_id"]
        and mat.get("property") == "_MainTex"
        and mat.get("cull") == "Back"
        and mat.get("tint_property") == "_StandaloneColor"
        and mat.get("centroid_samples") == diagnostic_samples(proof["triangles"])
        and 0 <= mat.get("chromatic_samples", -1) <= mat["centroid_samples"],
        "wrong material evidence",
    )
    hex_id(mat.get("packed_sha256"))
    multi = mat["mapping"] == "wzcorewar-forward-v1"
    require(
        multi == ("emission" in mat) == bool(row.get("emission_texture_id"))
        and proof.get("emission_texture_id") == row.get("emission_texture_id"),
        "emission scope",
    )
    from adapters.blender.swatch_precision import verify_raster_witness

    verify_raster_witness(rgb, proof["triangles"], multi)
    if multi:
        em = mat["emission"]
        require(
            em.get("property") == "_EmissivieTexture"
            and em.get("texture_id") == hex_id(row["emission_texture_id"])
            and em.get("strength", 0) > 0,
            "emission binding",
        )
        hex_id(em.get("packed_sha256"))
        witness = rgb.get("emission")
        require(
            isinstance(witness, dict)
            and witness.get("control_peak", 0) > 1e-5
            and 0 <= witness.get("max_linear_rgb_error", 1) < 1e-5
            and 0 <= witness.get("nonzero_centroids", -1) <= proof["triangles"],
            "emission QA",
        )
        verify_raster_witness(witness, proof["triangles"], multi)
    require(
        rgb.get("blend_sha256") == row["sha256"]
        and rgb.get("backface_culled") is True
        and rgb.get("uv_centroids") == proof["triangles"]
        and 0 <= rgb.get("chromatic", -1) <= proof["triangles"]
        and rgb.get("tint") == mat["tint"][:3]
        and 0 <= rgb.get("max_linear_rgb_error", 1) < 1e-5,
        "wrong independent RGB proof",
    )
