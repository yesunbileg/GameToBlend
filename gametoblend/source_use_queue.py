"""Annotate a HOLD ledger using a pinned typed source-use audit.

An annotation is never a conversion, a status promotion, or proof of absent
runtime use. Trust anchors must be obtained outside the supplied archive.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
import zipfile
from collections import Counter
from pathlib import Path

COLLISION_ONLY = "COLLISION_ONLY_IN_INDEXED_SCOPE"
REVIEW = "REVIEW"
_AUDIT_COLLISION = "COLLIDER_LINK_NO_AUTHORED_VISUAL_FOUND"
_BASE_FIELDS = {"original_id", "asset", "category", "reason", "attempted"}
_ID = re.compile(r"[0-9a-f]{24}\Z")
_SHA = re.compile(r"[0-9a-f]{64}\Z")
_LIMIT = 16 * 1024 * 1024
_AUDIT_KINDS = {
    _AUDIT_COLLISION,
    "COLLIDER_LINK_VISUAL_OR_PARTIAL_EVIDENCE",
    "AUTHORED_SLOT_LINK_REQUIRES_REVIEW",
    "NO_COLLIDER_LINK_OR_AUTHORED_SLOT_FOUND",
    "NOT_RECHECKED_EXISTING_HOLD",
}


def _rows(data, fields):
    if len(data) > _LIMIT:
        raise ValueError("oversized ledger")
    reader = csv.DictReader(
        io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True
    )
    header = reader.fieldnames or []
    if len(set(header)) != len(header) or not fields <= set(header):
        raise ValueError("invalid ledger columns")
    result = {}
    for row in reader:
        if None in row or None in row.values() or not _ID.fullmatch(row["original_id"]):
            raise ValueError("invalid ledger row")
        aid = row["original_id"]
        if aid in result:
            raise ValueError("duplicate ledger identity")
        result[aid] = row
    return result


def _member(z, name):
    entries = [info for info in z.infolist() if info.filename == name]
    if len(entries) != 1 or entries[0].file_size > _LIMIT:
        raise ValueError(f"missing, duplicate or oversized audit member: {name}")
    return z.read(entries[0])


def _number(row, key):
    value = row.get(key, "")
    if not re.fullmatch(r"(0|[1-9][0-9]{0,8})", value):
        raise ValueError(f"invalid evidence count: {key}")
    return int(value)


def _check_collision_claim(row, raw, roles):
    meshes = row.get("collider_mesh_ids", "").split(";")
    size = _number(row, "mesh_count")
    if (
        not size
        or len(meshes) != size
        or len(set(meshes)) != size
        or _number(row, "collider_mesh_count") != size
        or any(not _ID.fullmatch(m) for m in meshes)
    ):
        raise ValueError("incomplete collision evidence")
    if any(
        _number(row, k)
        for k in (
            "scene_renderer_ref_count",
            "ordinary_prefab_renderer_mesh_count",
            "authored_material_mesh_count",
        )
    ):
        raise ValueError("contradictory authored visual evidence")
    refs = 0
    for m in meshes:
        rec = raw.get(m, {})
        colliders = rec.get("MeshCollider")
        if not isinstance(colliders, list) or not colliders:
            raise ValueError("incomplete typed collider evidence")
        for ref in colliders:
            if (
                not isinstance(ref, list)
                or len(ref) != 3
                or ref[0] not in roles
                or not isinstance(ref[1], str)
                or not re.fullmatch(r"-?[1-9][0-9]*", ref[1])
                or not isinstance(ref[2], list)
            ):
                raise ValueError("invalid typed collider reference")
        refs += len(colliders)
        filters = rec.get("MeshFilter", [])
        if rec.get("SkinnedMeshRenderer") or any(
            roles.get(ref[0]) != "ordinary" for ref in filters
        ):
            raise ValueError("contradictory direct scene or skin evidence")
    if refs != _number(row, "collider_ref_count"):
        raise ValueError("incomplete typed collider reference accounting")
    return refs, meshes


def build_queue(
    hold_csv: bytes,
    audit_zip: bytes,
    *,
    expected_audit_sha256: str,
    ordinary_bundles: int = 16,
    streamed_scenes: int = 48,
) -> dict:
    """Return a deterministic, one-row-per-HOLD queue with immutable audit provenance."""
    if (
        not _SHA.fullmatch(expected_audit_sha256)
        or len(audit_zip) > _LIMIT
        or hashlib.sha256(audit_zip).hexdigest() != expected_audit_sha256
    ):
        raise ValueError("source-use audit digest mismatch")
    if (
        any(type(n) is not int or n < 0 for n in (ordinary_bundles, streamed_scenes))
        or not ordinary_bundles + streamed_scenes
    ):
        raise ValueError("expected coverage must contain at least one bundle")
    expected_roles = +Counter(ordinary=ordinary_bundles, scene=streamed_scenes)
    current = _rows(hold_csv, _BASE_FIELDS)
    with zipfile.ZipFile(io.BytesIO(audit_zip)) as audit:
        evidence = _rows(
            _member(audit, "HOLD-SOURCE-USE-AUDIT.csv"), _BASE_FIELDS | {"audit_result"}
        )
        scan = json.loads(_member(audit, "source-use.json"))
        canonical = json.loads(_member(audit, "canonical-sha256.json"))
    coverage = scan["coverage"]
    roles = {fn: row["role"] for fn, row in coverage.items()}
    if (
        scan.get("graph_errors") != []
        or Counter(roles.values()) != expected_roles
        or {fn: row["sha256"] for fn, row in coverage.items()} != canonical
        or any(not _SHA.fullmatch(v) for v in canonical.values())
    ):
        raise ValueError("incomplete or inconsistent source bundle provenance")
    rows = []
    for aid, row in sorted(current.items()):
        obs = evidence.get(aid)
        if not obs or any(row[k] != obs[k] for k in _BASE_FIELDS):
            raise ValueError(f"stale source-use audit record: {aid}")
        kind = obs["audit_result"]
        if kind not in _AUDIT_KINDS:
            raise ValueError(f"unknown source-use audit label: {kind}")
        disposition = REVIEW
        entry = {**row, "status": "HOLD", "source_use_result": kind}
        if kind == _AUDIT_COLLISION:
            refs, meshes = _check_collision_claim(obs, scan["matches"], roles)
            disposition = COLLISION_ONLY
            entry.update(collider_ref_count=refs, collider_mesh_ids=sorted(meshes))
        rows.append({**entry, "queue": disposition})
    collision_count = sum(row["queue"] == COLLISION_ONLY for row in rows)
    return {
        "schema_version": 1,
        "audit_sha256": expected_audit_sha256,
        "current_hold_sha256": hashlib.sha256(hold_csv).hexdigest(),
        "scope": {
            "ordinary_bundles": ordinary_bundles,
            "streamed_scenes": streamed_scenes,
            "runtime_visual_use": "NOT_ASSESSED",
        },
        "counts": {
            "hold": len(rows),
            COLLISION_ONLY: collision_count,
            REVIEW: len(rows) - collision_count,
        },
        "rows": rows,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hold-csv", required=True, type=Path)
    parser.add_argument("--audit", required=True, type=Path)
    parser.add_argument("--audit-sha256", required=True)
    parser.add_argument(
        "--ordinary-bundles",
        type=int,
        default=16,
        help="Expected ordinary bundles in the pinned audit",
    )
    parser.add_argument(
        "--streamed-scenes",
        type=int,
        default=48,
        help="Expected streamed scenes in the pinned audit",
    )
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)
    result = build_queue(
        args.hold_csv.read_bytes(),
        args.audit.read_bytes(),
        expected_audit_sha256=args.audit_sha256,
        ordinary_bundles=args.ordinary_bundles,
        streamed_scenes=args.streamed_scenes,
    )
    # Exclusive creation protects the canonical ledger and earlier queue receipts.
    with args.output.open("x", encoding="utf-8") as f:
        f.write(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2) + "\n")


if __name__ == "__main__":
    main()
