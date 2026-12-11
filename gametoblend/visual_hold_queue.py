"""Route visual HOLDs with exact indexed mesh and ownership evidence, never promote them."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZipFile

from .source_use_queue import _ID, _SHA, _rows

_GROUPS = {"INDEX_MATCH_NEEDS_NATIVE_QA", "NO_MATCH_IN_SELECTED_LANES"}
_FIELDS = {"original_id", "asset", "catalog", "status", "hold_group", "alternate_file"}
_ARCHIVE_LIMIT = 32 * 1024**2
_MEMBER_LIMIT = 128 * 1024**2
_BASE = "base-renderers/base-index.json"
_OTHER = "nonscene-renderers/nonscene-renderer-index.json"
_MANIFEST = "manifest/ready-manifest-crosswalk.jsonl"
_ORDER = [
    "OWNED_LINK_REQUIRES_NATIVE_QA",
    "DONOR_SIGNATURE_ONLY",
    "CONFLICTING_DONOR_SIGNATURES",
    "MISSING_MESH_DONOR",
    "NO_EXACT_MANIFEST",
]


def _read(archive, name):
    members = [r for r in archive.infolist() if r.filename == name]
    if len(members) != 1 or members[0].file_size > _MEMBER_LIMIT:
        raise ValueError(f"missing, duplicate or oversized source index member: {name}")
    return archive.read(members[0])


def _id(v):
    return isinstance(v, str) and _ID.fullmatch(v) is not None


def _typed_texture(mat):
    return any(
        (v.get("texture") or {}).get("class") == "Texture2D"
        and _id((v.get("texture") or {}).get("id"))
        for v in (mat.get("texture_refs") or [])
    )


def _scene_witnesses(scene_index, scene_sha, lineage, needed):
    if scene_index is None and scene_sha is None:
        return {}
    if (
        scene_index is None
        or not scene_sha
        or not _SHA.fullmatch(scene_sha)
        or len(scene_index) > _ARCHIVE_LIMIT
        or hashlib.sha256(scene_index).hexdigest() != scene_sha
    ):
        raise ValueError("scene index digest mismatch")
    with ZipFile(io.BytesIO(scene_index)) as z:
        report = json.loads(_read(z, "SCOPED-SCENE-MATERIALS.json"))
    if report.get("evidence_sha256") != lineage:
        raise ValueError("scene index lineage differs from source color index")
    result = defaultdict(list)
    for scene, spec in sorted(report["scenes"].items()):
        for row in spec.get("renderers", []):
            mesh = (row.get("mesh") or {}).get("id")
            if mesh not in needed:
                continue
            rend = (row.get("renderer") or {}).get("id")
            owner = (row.get("owner") or {}).get("id")
            slots = row.get("slots") or []
            if (
                not _id(rend)
                or not _id(owner)
                or not slots
                or not all(
                    _id(m.get("id")) and m.get("default") is False and _typed_texture(m)
                    for m in slots
                )
            ):
                continue
            if (
                type(row.get("renderer_enabled")) is not bool
                or type(row.get("owner_active")) is not bool
            ):
                continue
            result[mesh].append(
                dict(
                    scene=scene,
                    renderer=rend,
                    owner=owner,
                    material_ids=[m["id"] for m in slots],
                    renderer_enabled=row["renderer_enabled"],
                    owner_active_self=row["owner_active"],
                )
            )
    return {
        m: sorted(rows, key=lambda r: (r["scene"], r["renderer"], r["owner"]))
        for m, rows in result.items()
    }


def _from_base(report):
    for row in report["rows"]:
        materials = []
        for slot in row["slots"]:
            mat = slot.get("material") or {}
            mapped = _typed_texture(mat)
            materials.append(
                (slot["slot"], mat.get("id"), mat.get("default") is False, mapped)
            )
        yield (
            (row["mesh"] or {}).get("id"),
            row["renderer"]["id"],
            [n["id"] for n in row["ancestry"]],
            materials,
            "base",
        )


def _from_other(report):
    for row in report["renderers"]:
        materials = []
        for slot in row["slots"]:
            mid = slot.get("material")
            mat = report["materials"].get(mid) or {}
            mapped = any(
                v.get("texture_type") == "Texture2D" and _id(v.get("texture_id"))
                for v in (mat.get("slots") or {}).values()
            )
            non_default = bool(
                mat.get("name")
                and mat["name"] != "Default-Material"
                and _id(mat.get("shader_id"))
            )
            materials.append((slot["slot"], mid, non_default, mapped))
        yield (
            row.get("mesh"),
            row["renderer"],
            row.get("ancestry", ()),
            materials,
            "nonscene",
        )


def _reviewed_holds(data, expected_sha, source_sha, scene_sha):
    """Validate a separately approved blocker ledger; never treat a reason string as proof."""
    if data is None and expected_sha is None:
        return None
    if (
        data is None
        or not expected_sha
        or not _SHA.fullmatch(expected_sha)
        or len(data) > 2 * 1024**2
        or hashlib.sha256(data).hexdigest() != expected_sha
    ):
        raise ValueError("reviewed HOLD digest mismatch")

    def unique_object(pairs):
        out = {}
        for k, v in pairs:
            if k in out:
                raise ValueError("duplicate review JSON field")
            out[k] = v
        return out

    marker = json.loads(data, object_pairs_hook=unique_object)
    if (
        not isinstance(marker, dict)
        or marker.keys()
        != {"schema_version", "source_index_sha256", "scene_index_sha256", "reviews"}
        or type(marker["schema_version"]) is not int
        or marker["schema_version"] != 1
        or not isinstance(marker["reviews"], list)
    ):
        raise ValueError("invalid reviewed HOLD schema")
    if (marker["source_index_sha256"], marker["scene_index_sha256"]) != (
        source_sha,
        scene_sha,
    ):
        raise ValueError("reviewed HOLD source or scene lineage differs")
    result = {}
    for row in marker["reviews"]:
        if (
            not isinstance(row, dict)
            or row.keys()
            != {"original_id", "disposition", "hold_group", "hold_reason_sha256"}
            or not _id(row["original_id"])
            or row["disposition"] != "WAIT_FOR_NEW_EVIDENCE"
            or not isinstance(row["hold_group"], str)
            or row["hold_group"] not in _GROUPS
            or not isinstance(row["hold_reason_sha256"], str)
            or not _SHA.fullmatch(row["hold_reason_sha256"])
        ):
            raise ValueError("invalid reviewed HOLD row")
        if row["original_id"] in result:
            raise ValueError("duplicate reviewed HOLD original identity")
        result[row["original_id"]] = row
    return result


def _mark_review(queue_row, marks):
    review = marks.get(queue_row["original_id"])
    if review is None:
        return "UNREVIEWED"
    reason = queue_row.get("hold_reason")
    if (
        not reason
        or queue_row["hold_group"] != review["hold_group"]
        or hashlib.sha256(reason.encode("utf-8")).hexdigest()
        != review["hold_reason_sha256"]
    ):
        return "REVIEW_STALE"
    return review["disposition"]


def build_visual_queue(
    ledger: bytes,
    source_index: bytes,
    *,
    expected_sha256: str,
    scene_index: bytes | None = None,
    expected_scene_sha256: str | None = None,
    reviewed_holds: bytes | None = None,
    expected_reviewed_holds_sha256: str | None = None,
) -> dict:
    """Index potential links; lack of indexed witnesses is not absence in source."""
    if (
        not _SHA.fullmatch(expected_sha256)
        or len(source_index) > _ARCHIVE_LIMIT
        or hashlib.sha256(source_index).hexdigest() != expected_sha256
    ):
        raise ValueError("source color index digest mismatch")
    review_marks = _reviewed_holds(
        reviewed_holds,
        expected_reviewed_holds_sha256,
        expected_sha256,
        expected_scene_sha256,
    )
    required_fields = _FIELDS if review_marks is None else _FIELDS | {"hold_reason"}
    current = {
        k: v
        for k, v in _rows(ledger, required_fields).items()
        if v["status"] == "HOLD" and v["hold_group"] in _GROUPS
    }
    with ZipFile(io.BytesIO(source_index)) as z:
        manifests = {}
        for line in _read(z, _MANIFEST).splitlines():
            row = json.loads(line)
            sid, mids = row["id"], row["mesh_ids"]
            if (
                not _id(sid)
                or not isinstance(mids, list)
                or any(not _id(m) for m in mids)
            ):
                raise ValueError("invalid source manifest identities")
            if sid in manifests:
                raise ValueError("duplicate original identity in source manifest")
            manifests[sid] = tuple(sorted(set(mids)))
        needed = {m for sid in current for m in manifests.get(sid, ())}
        witnesses = defaultdict(dict)
        for index_member, reader in ((_BASE, _from_base), (_OTHER, _from_other)):
            for mesh, renderer, owners, mats, lane in reader(
                json.loads(_read(z, index_member))
            ):
                if mesh not in needed or not _id(renderer):
                    continue
                if not mats or any(type(slot) is not int for slot, _, _, _ in mats):
                    continue
                mats.sort(key=lambda v: v[0])
                if [s for s, _, _, _ in mats] != list(range(len(mats))):
                    continue
                if any(
                    not _id(mid) or not non_default or not mapped
                    for _, mid, non_default, mapped in mats
                ):
                    continue
                if not owners or any(not _id(v) for v in owners):
                    continue
                entry = (tuple(mid for _, mid, _, _ in mats), tuple(owners), lane)
                if renderer in witnesses[mesh]:
                    old = witnesses[mesh][renderer]
                    if old[:2] != entry[:2]:
                        raise ValueError(
                            "conflicting source records for the same renderer identity"
                        )
                    continue
                witnesses[mesh][renderer] = entry
    scene_witnesses = _scene_witnesses(
        scene_index, expected_scene_sha256, expected_sha256, needed
    )
    rows = []
    for sid, row in current.items():
        mesh_ids = manifests.get(sid) or ()
        meshes, owned = [], 0
        for mesh in mesh_ids:
            signatures = defaultdict(list)
            for rr, (sig, owners, lane) in sorted(witnesses[mesh].items()):
                signatures[sig].append(
                    dict(
                        renderer=rr,
                        root=owners[-1],
                        original_in_ancestry=sid in owners,
                        lane=lane,
                    )
                )
            owned_here = any(
                w["original_in_ancestry"] for ws in signatures.values() for w in ws
            )
            owned += owned_here
            meshes.append(
                dict(
                    mesh_id=mesh,
                    signatures=[
                        dict(material_ids=list(k), witnesses=v)
                        for k, v in sorted(signatures.items())
                    ],
                )
            )
        if not meshes:
            route = _ORDER[4]
        elif not all(x["signatures"] for x in meshes):
            route = _ORDER[3]
        elif any(len(x["signatures"]) > 1 for x in meshes):
            route = _ORDER[2]
        elif owned == len(meshes):
            route = _ORDER[0]
        else:
            route = _ORDER[1]
        rows.append(
            {
                **row,
                "routing": route,
                "same_original_mapped_meshes": owned,
                "mesh_evidence": meshes,
                "scene_mesh_evidence": [
                    dict(mesh_id=m, occurrences=scene_witnesses[m])
                    for m in mesh_ids
                    if m in scene_witnesses
                ],
            }
        )
    if review_marks is not None:
        for row in rows:
            row["review_disposition"] = _mark_review(row, review_marks)
    rows.sort(
        key=lambda r: (
            r.get("review_disposition") == "WAIT_FOR_NEW_EVIDENCE",
            _ORDER.index(r["routing"]),
            r["hold_group"] != "INDEX_MATCH_NEEDS_NATIVE_QA",
            bool(r["alternate_file"]),
            r["original_id"],
        )
    )
    result = dict(
        schema_version=1,
        source_index_sha256=expected_sha256,
        ledger_sha256=hashlib.sha256(ledger).hexdigest(),
        scene_index_sha256=expected_scene_sha256,
        scope="Typed texture PPtrs only; streamed local activation is not effective ancestry. No shader, submesh or runtime proof.",
        counts=dict(sorted(Counter(r["routing"] for r in rows).items())),
        rows=rows,
    )
    if review_marks is not None:
        result.update(
            reviewed_holds_sha256=expected_reviewed_holds_sha256,
            review_counts=dict(
                sorted(Counter(r["review_disposition"] for r in rows).items())
            ),
        )
    return result


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--ledger", type=Path, required=True)
    p.add_argument("--source-index", type=Path, required=True)
    p.add_argument("--source-index-sha256", required=True)
    p.add_argument("--scene-index", type=Path)
    p.add_argument("--scene-index-sha256")
    p.add_argument(
        "--reviewed-holds",
        type=Path,
        help="Pinned reviewed blocker records; retain but deprioritize unchanged reasons",
    )
    p.add_argument("--reviewed-holds-sha256")
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args(argv)
    out = build_visual_queue(
        a.ledger.read_bytes(),
        a.source_index.read_bytes(),
        expected_sha256=a.source_index_sha256,
        scene_index=a.scene_index.read_bytes() if a.scene_index else None,
        expected_scene_sha256=a.scene_index_sha256,
        reviewed_holds=a.reviewed_holds.read_bytes() if a.reviewed_holds else None,
        expected_reviewed_holds_sha256=a.reviewed_holds_sha256,
    )
    with a.output.open("x", encoding="utf-8") as f:
        f.write(json.dumps(out, ensure_ascii=False, sort_keys=True, indent=2) + "\n")


if __name__ == "__main__":
    main()
