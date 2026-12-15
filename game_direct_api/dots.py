"""Versioned, JSON-compatible DOTS exchange boundary. No optional dependencies.

Validation establishes structure, pinned build and packet integrity, not artistic
fidelity or publication permission. Only the independent library gate publishes.
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
import re

STATUSES = ("READY", "PREVIEW", "HOLD", "FAILED", "NOT_RUN_BUDGET")
LEGACY = ("gdatb.static.v1", "gdatb.static.emission.v1")
SCHEMAS = {f"gdatb.{kind}.v1": fields.split() for kind, fields in {
    "texture": "texture_id payload_sha256 width height mip_count encoding color_space alpha orientation file sha256",
    "material": "renderer_id slot material_id shader_sha256 property texture_id uv_set scale offset sampler channel node",
    "job": "owner_id renderer_id dependency_sha256 recipe_version",
    "rig": "owner_id renderer_id joint_ids clip_ids",
    "scene": "scene_id instance_id parent_id owner_id renderer_id",
    "manifest": "files",
    "result": "owner_id renderer_id dependency_sha256 recipe_version status reason runtime_verified sha256",
    "receipt": "owner_id renderer_id dependency_sha256 recipe_version status reason runtime_verified sha256 checks",
}.items()}


def require(value, message):
    if not value:
        raise ValueError(message)


def _pairs(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "duplicate JSON key")
    return result


def _float(value):
    number = float(value)
    require(math.isfinite(number), "nonfinite JSON number")
    return number


def loads(data):
    return json.loads(data, object_pairs_hook=_pairs, parse_constant=_float, parse_float=_float)


def _text(s):
    return isinstance(s, str) and s.strip() and "\0" not in s


def _digest(s):
    require(isinstance(s, str) and re.fullmatch("[0-9a-f]{64}", s), "expected SHA-256")
    return s


def asset_id(source, media_id=None):
    """Match Rust asset_id(&AssetKey, Option<u32>); the JSON PathID is *always* text."""
    require(isinstance(source, dict) and all(_text(source.get(k)) for k in
            ("game_id", "build_id", "member", "path_id")), "incomplete source key")
    path = source["path_id"]
    require(re.fullmatch("-?[1-9][0-9]{0,18}", path) and -(1 << 63) <= int(path) < 1 << 63,
            "invalid signed PathID")
    key = dict(game_id=source["game_id"], build_id=source["build_id"],
               source_sha256=_digest(source.get("source_sha256")),
               serialized_file=source["member"], path_id=int(path))
    require(media_id is None or (type(media_id) is int and 0 <= media_id < 1 << 32),
            "invalid media ID")
    data = json.dumps([key, media_id], ensure_ascii=False, separators=(",", ":")).encode()
    return hashlib.sha256(data).hexdigest()


def status(value):
    if value == "ERROR":
        return "FAILED"
    require(value in STATUSES, "not a final status")
    return value


def _file(name, kind):
    require(isinstance(name, str) and re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]{0,199}", name)
            and kind in ("png", "exr", "dds", "obj", "bin", "json", "blend")
            and name.endswith("." + kind) and name != "manifest.json", "invalid payload file")


def validate(record, build_id):
    """Check a v1 exchange record. Extra fields may carry lane-specific proofs."""
    require(isinstance(record, dict) and isinstance(record.get("schema"), str), "invalid record")
    spec = SCHEMAS.get(record["schema"])
    require(spec and all(k in record for k in spec), "unsupported schema or missing field")
    require(_text(record.get("game_id")) and _text(build_id) and record.get("build_id") == build_id,
            "wrong source scope")
    kind = record["schema"].split(".")[1]
    for field in spec:
        value = record[field]
        if field == "parent_id" and value is None:
            continue
        if field == "sha256" and kind in ("result", "receipt") and record["status"] not in ("PREVIEW", "READY"):
            require(value is None, "unexpected output")
        elif field.endswith(("_id", "sha256")):
            _digest(value)
        elif field.endswith("_ids"):
            require(isinstance(value, list), "ordered references expected")
            for entry in value:
                _digest(entry)
        elif field in ("width", "height", "mip_count", "slot", "uv_set"):
            require(type(value) is int and value >= (0 if field in ("slot", "uv_set") else 1), field)
        elif field in ("scale", "offset"):
            require(isinstance(value, list) and len(value) == 2 and all(
                type(x) in (float, int) and math.isfinite(x) for x in value), field)
        elif field not in ("files", "checks", "runtime_verified", "reason"):
            require(_text(value), field)
    if kind == "texture":
        require(record["orientation"] in ("identity", "flip_v"), "orientation")
        require(record["encoding"] in ("PNG", "EXR", "DDS"), "encoding")
        _file(record["file"], record["encoding"].lower())
    elif kind == "manifest":
        files = record["files"]
        require(isinstance(files, list) and files, "empty payload")
        seen = set()
        for f in files:
            require(isinstance(f, dict), "invalid payload")
            _file(f.get("file"), f.get("type"))
            require(f["file"] not in seen, "duplicate payload")
            seen.add(f["file"])
            _digest(f.get("sha256"))
    elif kind in ("result", "receipt"):
        state = status(record["status"])
        require(state == record["status"], "normalize ERROR first")
        require(record["runtime_verified"] is False, "offline results cannot certify runtime")
        require(_text(record["reason"]) if state != "READY" else record["reason"] == "", "status reason")
        if kind == "receipt":
            require(isinstance(record["checks"], dict), "missing checks")
    return record


def read_manifest(directory, build_id):
    """Read original PNG packets through their original proof, or v1 typed files."""
    root = Path(directory)
    file = root / "manifest.json"
    require(root.is_dir() and not root.is_symlink() and file.is_file() and not file.is_symlink()
            and 0 < file.stat().st_size <= 8 << 20, "invalid manifest")
    manifest = loads(file.read_bytes())
    require(isinstance(manifest, dict), "invalid manifest")
    if manifest.get("schema") in LEGACY:
        from adapters.blender.proof_static import check_packet
        require(manifest.get("build") == build_id, "wrong legacy build")
        return check_packet(root)["manifest"]
    require(manifest.get("schema") == "gdatb.manifest.v1", "unsupported manifest")
    validate(manifest, build_id)
    for row in manifest["files"]:
        path = root / row["file"]
        require(path.is_file() and not path.is_symlink() and path.stat().st_size, "missing payload")
        with path.open("rb") as data:
            require(hashlib.file_digest(data, "sha256").hexdigest() == row["sha256"], "payload mismatch")
    return manifest
