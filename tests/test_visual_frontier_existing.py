import hashlib
import json

import pytest

from gametoblend.common import SORTABLE_3D_CATEGORIES
from gametoblend.pipeline import install_outputs
from gametoblend.visual_frontier_existing import audit_existing

ORIGINAL = "0" * 24
D = "1" * 24
OTHER = "2" * 24


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def q():
    return dict(
        schema_version=1,
        rows=[dict(original_id=ORIGINAL, ordinary_roots=[{"root": D}])],
    )


def index(root, rows):
    p = root / "book" / "run"
    p.mkdir(parents=True, exist_ok=True)
    (p / "asset_index.json").write_text(
        json.dumps(dict(format=1, engine="unity", entries=rows))
    )
    return p


@pytest.mark.parametrize("category", SORTABLE_3D_CATEGORIES)
def test_ready_donor_uses_exact_category_published_by_pipeline(tmp_path, category):
    stage = tmp_path / "stage"
    stage.mkdir()
    (stage / "model.blend").write_bytes(b"verified candidate")
    (stage / "thumb.png").write_bytes(b"thumbnail")
    library = index(tmp_path, [])
    (library / "previews").mkdir()
    row = dict(
        id=D, name="Beacon", category=category, status="READY",
        source={"id": D, "class": "GameObject"}, features={"images": True},
        candidate="model.blend", candidate_preview="thumb.png",
        candidate_hashes={"blend": sha(b"verified candidate"), "preview": sha(b"thumbnail")},
        qa=["source_graph", "packed_images"],
    )
    install_outputs([row], library, stage)
    assert row["status"] == "READY" and row["file"].startswith(category + "/")
    index(tmp_path, [row])
    raw = json.dumps(q()).encode()
    result = audit_existing(
        raw, expected_sha256=sha(raw), catalog_root=tmp_path, allowed_roots={D}
    )
    assert result["counts"].get("verified_rows", 0) == 1, result["counts"]
    hit, = result["roots"][D]
    assert hit["catalog_member"] == "book/run/" + row["file"]
    assert hit["native_status"] == "READY" and hit["sha256"] == sha(b"verified candidate")
    assert hit["material_scope_unverified"]


@pytest.mark.parametrize(("status", "folder", "category"), [
    ("READY", "Objects", "Animals"),
    ("READY", "Objects", None),
    ("READY", "Textures", "Textures"),
    ("PREVIEW", "Objects", "Objects"),
])
def test_donor_must_match_its_declared_model_category_or_preview_folder(tmp_path, status, folder, category):
    row = dict(
        id=D, status=status, category=category, file=f"{folder}/item.blend",
        source={"id": D, "class": "GameObject"}, features={"images": True},
        sha256=sha(b"B"), qa=["source_graph", "packed_images"],
    )
    run = index(tmp_path, [row])
    (run / folder).mkdir()
    (run / row["file"]).write_bytes(b"B")
    raw = json.dumps(q()).encode()
    result = audit_existing(
        raw, expected_sha256=sha(raw), catalog_root=tmp_path, allowed_roots={D}
    )
    assert result["counts"]["ineligible_local_artifact"] == 1
    assert not result["roots"]


@pytest.mark.parametrize("status", ["PREVIEW", "READY"])
def test_exact_visible_same_root_find_validated_bytes(tmp_path, status):
    row = dict(
        id=D,
        source={"id": D, "class": "GameObject"},
        status=status,
        features={"images": True},
        file=f"{status}/item.blend",
        sha256=sha(b"B"),
        qa=["source_graph", "packed_images", "unmapped_source_textures"],
    )
    p = index(tmp_path, [row])
    (p / status).mkdir()
    (p / row["file"]).write_bytes(b"B")
    raw = json.dumps(q()).encode()
    o = audit_existing(
        raw, expected_sha256=sha(raw), catalog_root=tmp_path, allowed_roots={D}
    )
    assert list(o["roots"]) == [D] and o["roots"][D][0]["sha256"] == row["sha256"]
    assert o["roots"][D][0]["material_scope_unverified"]
    assert o["originals_with_verified_staged_donor_bytes"] == [ORIGINAL]


def test_wrong_source_texture_or_hash_cannot_suppress(tmp_path):
    a = dict(
        id=D,
        source={"id": OTHER, "class": "GameObject"},
        status="PREVIEW",
        features={"images": True},
        file="PREVIEW/item.blend",
        sha256=sha(b"B"),
        qa=["source_graph", "packed_images"],
    )
    p = index(tmp_path, [a])
    (p / "PREVIEW").mkdir()
    (p / a["file"]).write_bytes(b"A")
    raw = json.dumps(q()).encode()
    assert not audit_existing(
        raw, expected_sha256=sha(raw), catalog_root=tmp_path, allowed_roots={D}
    )["roots"]
    a["source"]["id"] = D
    index(tmp_path, [a])
    assert not audit_existing(
        raw, expected_sha256=sha(raw), catalog_root=tmp_path, allowed_roots={D}
    )["roots"]
    a["sha256"] = sha(b"A")
    a["features"]["images"] = False
    index(tmp_path, [a])
    assert not audit_existing(
        raw, expected_sha256=sha(raw), catalog_root=tmp_path, allowed_roots={D}
    )["roots"]


def test_reject_nonlocal_artifact_paths_or_links(tmp_path):
    payload = tmp_path / "outside.blend"
    payload.write_bytes(b"B")
    a = dict(
        id=D,
        source={"id": D, "class": "GameObject"},
        status="READY",
        features={"images": True},
        file="../../outside.blend",
        sha256=sha(b"B"),
        qa=["source_graph", "packed_images"],
    )
    p = index(tmp_path, [a])
    raw = json.dumps(q()).encode()
    assert not audit_existing(
        raw, expected_sha256=sha(raw), catalog_root=tmp_path, allowed_roots={D}
    )["roots"]
    (p / "READY").mkdir()
    (p / "READY/item.blend").symlink_to(payload)
    a["file"] = "READY/item.blend"
    index(tmp_path, [a])
    assert not audit_existing(
        raw, expected_sha256=sha(raw), catalog_root=tmp_path, allowed_roots={D}
    )["roots"]


def test_unpinned_frontier_rejected(tmp_path):
    with pytest.raises(ValueError, match="digest"):
        audit_existing(
            b"{}", expected_sha256="1" * 64, catalog_root=tmp_path, allowed_roots={D}
        )


def test_explicit_scope_excludes_other_roots(tmp_path):
    row = dict(
        id=D,
        source={"id": D, "class": "GameObject"},
        status="PREVIEW",
        features={"images": True},
        file="PREVIEW/item.blend",
        sha256=sha(b"B"),
        qa=["source_graph", "packed_images"],
    )
    p = index(tmp_path, [row])
    (p / "PREVIEW").mkdir()
    (p / row["file"]).write_bytes(b"B")
    raw = json.dumps(q()).encode()
    out = audit_existing(
        raw, expected_sha256=sha(raw), catalog_root=tmp_path, allowed_roots={OTHER}
    )
    assert not out["roots"] and not out["ordinary_roots_considered"]
    with pytest.raises(ValueError, match="explicit"):
        audit_existing(
            raw, expected_sha256=sha(raw), catalog_root=tmp_path, allowed_roots=set()
        )
