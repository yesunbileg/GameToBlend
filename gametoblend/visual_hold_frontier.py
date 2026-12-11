"""Read-only shortlist from pinned visual HOLD queue evidence.

An ordinary witness root intersection is not proof of effective activation or
an exact assembly. A scene intersection is only a union, never a shared root.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

_ID = re.compile("[0-9a-f]{24}\\Z")
_SHA = re.compile("[0-9a-f]{64}\\Z")
_LIMIT = 64 * 1024 * 1024
_PRIORITY = {
    n: i
    for i, n in enumerate(
        (
            "SAME_ORDINARY_ROOT",
            "SAME_ORDINARY_ROOT_REPEATED_RENDERERS",
            "SCENE_UNION_ONLY",
            "NO_COMPLETE_GROUP",
        )
    )
}
_MARKS = {"UNREVIEWED", "WAIT_FOR_NEW_EVIDENCE", "REVIEW_STALE"}


def _id(v):
    if not isinstance(v, str) or _ID.fullmatch(v) is None:
        raise ValueError("invalid typed identity")
    return v


def _sig(seq):
    if not isinstance(seq, list) or not seq:
        raise ValueError("incomplete typed slot mapping")
    return tuple(_id(x) for x in seq)


def _frontier(row):
    meshes, roots = set(), defaultdict(lambda: defaultdict(dict))
    renderer_mesh = {}
    for m in row["mesh_evidence"]:
        mid = _id(m["mesh_id"])
        if mid in meshes:
            raise ValueError("duplicate original mesh identity")
        meshes.add(mid)
        for s in m["signatures"]:
            mat = _sig(s["material_ids"])
            for r in s["witnesses"]:
                rr, root = _id(r["renderer"]), _id(r["root"])
                lane, own = r["lane"], r["original_in_ancestry"]
                if lane not in ("base", "nonscene") or type(own) is not bool:
                    raise ValueError("invalid ordinary witness")
                cur = (mid, lane, root, mat, own)
                if renderer_mesh.setdefault(rr, cur) != cur:
                    raise ValueError("conflicting ordinary renderer evidence")
                roots[(lane, root)][mid][rr] = (mat, own)
    ordinary = []
    for (lane, root), coverage in sorted(roots.items()):
        if set(coverage) != meshes:
            continue
        unique = all(len(w) == 1 for w in coverage.values())
        owned = all(any(own for _, own in w.values()) for w in coverage.values())
        ordinary.append(
            dict(
                root=root,
                lane=lane,
                all_meshes_with_single_renderer=unique,
                original_in_ancestry_for_every_mesh=owned,
                meshes=[
                    dict(
                        mesh_id=k,
                        renderers=[
                            dict(
                                renderer=rr,
                                material_ids=list(mat),
                                original_in_ancestry=own,
                            )
                            for rr, (mat, own) in sorted(w.items())
                        ],
                    )
                    for k, w in sorted(coverage.items())
                ],
            )
        )
    scene, seen_scene_mesh = defaultdict(set), set()
    for m in row["scene_mesh_evidence"]:
        mid = _id(m["mesh_id"])
        if mid not in meshes or mid in seen_scene_mesh:
            raise ValueError("unknown or duplicate scene mesh row")
        seen_scene_mesh.add(mid)
        for r in m["occurrences"]:
            if (
                type(r["owner_active_self"]) is not bool
                or type(r["renderer_enabled"]) is not bool
            ):
                raise ValueError("invalid scene activation witness")
            _id(r["owner"])
            _id(r["renderer"])
            _sig(r["material_ids"])
            if not isinstance(r["scene"], str) or not r["scene"]:
                raise ValueError("invalid scene identity")
            if r["owner_active_self"] and r["renderer_enabled"]:
                scene[r["scene"]].add(mid)
    union = sorted(s for s, cov in scene.items() if meshes and cov == meshes)
    if any(r["all_meshes_with_single_renderer"] for r in ordinary):
        priority = "SAME_ORDINARY_ROOT"
    elif ordinary:
        priority = "SAME_ORDINARY_ROOT_REPEATED_RENDERERS"
    elif union:
        priority = "SCENE_UNION_ONLY"
    else:
        priority = "NO_COMPLETE_GROUP"
    return dict(
        original_id=row["original_id"],
        asset=row["asset"],
        catalog=row["catalog"],
        review_disposition=row["review_disposition"],
        priority=priority,
        mesh_count=len(meshes),
        ordinary_roots=ordinary,
        locally_active_scene_union=union,
    )


def build_frontier(queue: bytes, *, expected_sha256: str) -> dict:
    """Reorder eligible HOLD witness sets without making conversion claims."""
    if (
        _SHA.fullmatch(expected_sha256) is None
        or len(queue) > _LIMIT
        or hashlib.sha256(queue).hexdigest() != expected_sha256
    ):
        raise ValueError("frontier input digest mismatch")
    q = json.loads(queue)
    if q["schema_version"] != 1 or any(
        not _SHA.fullmatch(q[k])
        for k in ("source_index_sha256", "ledger_sha256", "scene_index_sha256")
    ):
        raise ValueError("frontier requires a pinned v1 scene-aware queue")
    rows, seen, skipped = [], set(), 0
    for row in q["rows"]:
        sid = _id(row["original_id"])
        if (
            sid in seen
            or row["status"] != "HOLD"
            or row["review_disposition"] not in _MARKS
        ):
            raise ValueError("duplicate original or non-review row")
        seen.add(sid)
        if row["review_disposition"] == "WAIT_FOR_NEW_EVIDENCE":
            skipped += 1
        else:
            rows.append(_frontier(row))
    rows.sort(
        key=lambda r: (_PRIORITY[r["priority"]], r["mesh_count"], r["original_id"])
    )
    return dict(
        schema_version=1,
        queue_sha256=expected_sha256,
        scope="Exact indexed discovery only. Trust no output as an activation, assembly, shader or runtime proof.",
        counts={
            "prior_review_skipped": skipped,
            **dict(sorted(Counter(r["priority"] for r in rows).items())),
        },
        rows=rows,
    )


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--queue", type=Path, required=True)
    p.add_argument("--queue-sha256", required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args(argv)
    value = build_frontier(a.queue.read_bytes(), expected_sha256=a.queue_sha256)
    with a.output.open("x", encoding="utf8") as f:
        json.dump(value, f, indent=2, ensure_ascii=False, sort_keys=True)
        f.write("\n")


if __name__ == "__main__":
    main()
