import hashlib
import json
import pytest
from gametoblend.visual_hold_frontier import build_frontier

A = "a" * 24
B = "b" * 24
R = "c" * 24
N = "d" * 24
ORIGINAL = "e" * 24
X = "f" * 24


def sig(renderer, root=R, lane="base"):
    return {
        "material_ids": [ORIGINAL],
        "witnesses": [
            dict(renderer=renderer, root=root, lane=lane, original_in_ancestry=False)
        ],
    }


def mesh(id, *s):
    return dict(mesh_id=id, signatures=list(s))


def occ(id, renderer, scene="s", active=True):
    return dict(
        mesh_id=id,
        occurrences=[
            dict(
                renderer=renderer,
                owner=ORIGINAL,
                scene=scene,
                material_ids=[ORIGINAL],
                owner_active_self=active,
                renderer_enabled=True,
            )
        ],
    )


def row(e, se=(), mark="UNREVIEWED"):
    return dict(
        original_id=ORIGINAL,
        asset="Exact source item",
        catalog="Objects",
        status="HOLD",
        review_disposition=mark,
        mesh_evidence=e,
        scene_mesh_evidence=list(se),
    )


def run(rows):
    b = json.dumps(
        dict(
            schema_version=1,
            rows=rows,
            source_index_sha256="5" * 64,
            ledger_sha256="6" * 64,
            scene_index_sha256="7" * 64,
        )
    ).encode()
    return build_frontier(b, expected_sha256=hashlib.sha256(b).hexdigest())


def test_disjoint_root_does_not_create_ordinary_candidate():
    r = row([mesh(A, sig(A)), mesh(B, sig(B, N))], [occ(A, A), occ(B, B)])
    data = run([r])
    assert data["rows"][0]["priority"] == "SCENE_UNION_ONLY"
    assert data["rows"][0]["ordinary_roots"] == []
    assert data["rows"][0]["locally_active_scene_union"] == ["s"]


def test_intersection_matches_only_single_root_per_lane():
    good = row([mesh(A, sig(A)), mesh(B, sig(B))])
    bad = row([mesh(A, sig(A)), mesh(B, sig(B, lane="nonscene"))])
    assert run([good])["rows"][0]["priority"] == "SAME_ORDINARY_ROOT"
    assert run([bad])["rows"][0]["priority"] == "NO_COMPLETE_GROUP"


def test_donor_duplicates_require_review_and_do_not_hide_other_root():
    rr = row(
        [mesh(A, sig(A), sig(B), sig(X, N)), mesh(B, sig("1" * 24), sig("2" * 24, N))]
    )
    o = run([rr])["rows"][0]
    assert o["priority"] == "SAME_ORDINARY_ROOT"
    by = {x["root"]: x for x in o["ordinary_roots"]}
    assert (
        by[R]["all_meshes_with_single_renderer"] is False
        and by[N]["all_meshes_with_single_renderer"] is True
    )


def test_inactive_scene_hits_and_unchanged_reviews_are_not_prioritized():
    r = row([mesh(A, sig(A)), mesh(B)], [occ(A, A), occ(B, B, active=False)])
    assert run([r])["rows"][0]["priority"] == "NO_COMPLETE_GROUP"
    r["review_disposition"] = "WAIT_FOR_NEW_EVIDENCE"
    o = run([r])
    assert not o["rows"] and o["counts"]["prior_review_skipped"] == 1


def test_no_cross_mesh_renderer_reuse_and_source_digest():
    r = row([mesh(A, sig(A)), mesh(B, sig(A))])
    with pytest.raises(ValueError, match="renderer"):
        run([r])
    with pytest.raises(ValueError, match="digest"):
        build_frontier(b"{}", expected_sha256="0" * 64)
