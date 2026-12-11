import hashlib
import io
import json
from zipfile import ZipFile

import pytest
from gametoblend.visual_hold_queue import build_visual_queue

A, M, N, D, E, R, S, T = (
    "a" * 24,
    "b" * 24,
    "c" * 24,
    "d" * 24,
    "e" * 24,
    "f" * 24,
    "1" * 24,
    "2" * 24,
)


def renderer(rid, owner, mesh, mat, default=False):
    return dict(
        renderer={"id": rid},
        ancestry=[{"id": owner}],
        mesh={"id": mesh},
        slots=[
            {
                "slot": 0,
                "material": {
                    "id": mat,
                    "default": default,
                    "texture_refs": [{"texture": {"id": T, "class": "Texture2D"}}],
                },
            }
        ],
    )


def fixture(rows=None, eligible=True, duplicate=False, nonscene=None):
    ledger = (
        f"original_id,asset,catalog,status,hold_group,alternate_file\n"
        f"{A},Bench,Objects,HOLD,INDEX_MATCH_NEEDS_NATIVE_QA,\n"
        f"{N},Desk,Objects,{'HOLD' if eligible else 'COLOR_PREVIEW'},NO_MATCH_IN_SELECTED_LANES,old.blend\n"
    ).encode()
    manifests = [{"id": A, "mesh_ids": [M]}, {"id": N, "mesh_ids": [E]}]
    base = (
        rows if rows is not None else [renderer(R, A, M, D, True), renderer(S, N, M, E)]
    )
    mem = io.BytesIO()
    with ZipFile(mem, "w") as z:
        for name, v in [
            ("base-renderers/base-index.json", {"rows": base}),
            (
                "nonscene-renderers/nonscene-renderer-index.json",
                nonscene or {"renderers": [], "materials": {}},
            ),
        ]:
            z.writestr(name, json.dumps(v))
        z.writestr(
            "manifest/ready-manifest-crosswalk.jsonl",
            "\n".join(
                map(json.dumps, manifests + ([manifests[0]] if duplicate else []))
            ),
        )
    a = mem.getvalue()
    return ledger, a, hashlib.sha256(a).hexdigest()


def run(data):
    ledger, a, sha = data
    return build_visual_queue(ledger, a, expected_sha256=sha)


def test_ordinary_donor_is_not_original_link_or_promotion():
    q = run(fixture())
    assert [r["original_id"] for r in q["rows"]] == [A, N]
    a, n = q["rows"]
    assert a["routing"] == "DONOR_SIGNATURE_ONLY"
    assert a["same_original_mapped_meshes"] == 0
    assert a["status"] == n["status"] == "HOLD"
    assert n["routing"] == "MISSING_MESH_DONOR"


def test_original_route_separate_and_existing_color_excluded():
    q = run(fixture(rows=[renderer(R, A, M, D)], eligible=False))
    assert len(q["rows"]) == 1
    assert q["rows"][0]["routing"] == "OWNED_LINK_REQUIRES_NATIVE_QA"
    assert q["rows"][0]["status"] == "HOLD"


def test_conflicting_authored_slots_not_selectable():
    q = run(fixture(rows=[renderer(R, A, M, D), renderer(S, A, M, E)]))
    assert q["rows"][0]["routing"] == "CONFLICTING_DONOR_SIGNATURES"


def test_duplicate_manifest_and_wrong_digest_rejected():
    with pytest.raises(ValueError, match="duplicate"):
        run(fixture(duplicate=True))
    ledger, a, _ = fixture()
    with pytest.raises(ValueError, match="digest"):
        run((ledger, a, "a" * 64))


def test_nonscene_real_texture_with_exact_ownership_and_incomplete_rows():
    material = {
        "name": "Authored",
        "shader_id": E,
        "slots": {"paint": {"texture_id": T, "texture_type": "Texture2D"}},
    }
    data = {
        "materials": {D: material},
        "renderers": [
            {"renderer": R, "renderer_error": "unresolved external", "slots": []},
            {
                "renderer": S,
                "mesh": M,
                "ancestry": [N, A],
                "slots": [{"slot": 0, "material": D}],
            },
        ],
    }
    row = run(fixture(rows=[], eligible=False, nonscene=data))["rows"][0]
    assert row["routing"] == "OWNED_LINK_REQUIRES_NATIVE_QA"
    assert row["mesh_evidence"][0]["signatures"][0]["witnesses"] == [
        {"renderer": S, "root": A, "original_in_ancestry": True, "lane": "nonscene"}
    ]


def test_unresolved_and_non_contiguous_materials_do_not_prove_links():
    malformed = renderer(R, A, M, D)
    malformed["slots"][0]["slot"] = 1
    row = run(fixture(rows=[malformed], eligible=False))["rows"][0]
    assert row["routing"] == "MISSING_MESH_DONOR"
    assert row["same_original_mapped_meshes"] == 0


def test_scene_witness_scope_and_archive_lineage_are_separate():
    ledger, a, h = fixture(rows=[], eligible=False)
    mat = renderer(R, A, M, D)["slots"][0]["material"]
    scene = {
        "evidence_sha256": h,
        "scenes": {
            "town": {
                "renderers": [
                    {
                        "renderer": {"id": S},
                        "owner": {"id": N},
                        "mesh": {"id": M},
                        "slots": [mat],
                        "renderer_enabled": True,
                        "owner_active": True,
                    }
                ]
            }
        },
    }

    def archive(index):
        f = io.BytesIO()
        with ZipFile(f, "w") as z:
            z.writestr("SCOPED-SCENE-MATERIALS.json", json.dumps(index))
        data = f.getvalue()
        return dict(
            scene_index=data, expected_scene_sha256=hashlib.sha256(data).hexdigest()
        )

    q = build_visual_queue(ledger, a, expected_sha256=h, **archive(scene))
    row = q["rows"][0]
    assert row["routing"] == "MISSING_MESH_DONOR" and row["status"] == "HOLD"
    assert row["scene_mesh_evidence"] == [
        {
            "mesh_id": M,
            "occurrences": [
                {
                    "scene": "town",
                    "renderer": S,
                    "owner": N,
                    "material_ids": [D],
                    "renderer_enabled": True,
                    "owner_active_self": True,
                }
            ],
        }
    ]
    with pytest.raises(ValueError, match="lineage"):
        build_visual_queue(
            ledger,
            a,
            expected_sha256=h,
            **archive({**scene, "evidence_sha256": "0" * 64}),
        )


def review_fixture(reason="Pinned but unsupported source sampler"):
    ledger, a, h = fixture()
    ledger = (
        ledger.decode()
        .replace("alternate_file\n", "alternate_file,hold_reason\n")
        .replace(
            "INDEX_MATCH_NEEDS_NATIVE_QA,\n", f"INDEX_MATCH_NEEDS_NATIVE_QA,,{reason}\n"
        )
        .replace("old.blend\n", "old.blend,\n")
    ).encode()
    payload = dict(
        schema_version=1,
        source_index_sha256=h,
        scene_index_sha256=None,
        reviews=[
            dict(
                original_id=A,
                disposition="WAIT_FOR_NEW_EVIDENCE",
                hold_group="INDEX_MATCH_NEEDS_NATIVE_QA",
                hold_reason_sha256=hashlib.sha256(reason.encode()).hexdigest(),
            )
        ],
    )
    return ledger, a, h, payload


def apply_review(ledger, a, h, pin):
    data = json.dumps(pin).encode()
    return build_visual_queue(
        ledger,
        a,
        expected_sha256=h,
        reviewed_holds=data,
        expected_reviewed_holds_sha256=hashlib.sha256(data).hexdigest(),
    )


def test_reviewed_hold_is_deprioritized_without_dropping_counts():
    ledger, a, h, pin = review_fixture()
    default = build_visual_queue(ledger, a, expected_sha256=h)
    report = apply_review(ledger, a, h, pin)
    assert report["counts"] == default["counts"]
    assert [
        (r["original_id"], r["status"], r["review_disposition"]) for r in report["rows"]
    ] == [(N, "HOLD", "UNREVIEWED"), (A, "HOLD", "WAIT_FOR_NEW_EVIDENCE")]
    assert report["review_counts"] == {"UNREVIEWED": 1, "WAIT_FOR_NEW_EVIDENCE": 1}
    assert "review_disposition" not in default["rows"][0]


def test_changed_ledger_reason_reopens_scope_and_stale_pins_reject():
    ledger, a, h, pin = review_fixture()
    updated = ledger.replace(
        b"Pinned but unsupported source sampler", b"New source sampler located"
    )
    r = apply_review(updated, a, h, pin)
    assert [(x["original_id"], x["review_disposition"]) for x in r["rows"]] == [
        (A, "REVIEW_STALE"),
        (N, "UNREVIEWED"),
    ]
    pin["scene_index_sha256"] = "a" * 64
    with pytest.raises(ValueError, match="lineage"):
        apply_review(ledger, a, h, pin)


def test_review_source_pin_and_duplicate_rows_fail_closed():
    ledger, a, h, pin = review_fixture()
    data = json.dumps(pin).encode()
    with pytest.raises(ValueError, match="digest"):
        build_visual_queue(
            ledger,
            a,
            expected_sha256=h,
            reviewed_holds=data,
            expected_reviewed_holds_sha256="0" * 64,
        )
    pin["reviews"].append(pin["reviews"][0])
    with pytest.raises(ValueError, match="duplicate"):
        apply_review(ledger, a, h, pin)
