import hashlib
import json
import pytest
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


def test_exact_visible_same_root_find_validated_bytes(tmp_path):
    row = dict(
        id=D,
        source={"id": D, "class": "GameObject"},
        status="PREVIEW",
        features={"images": True},
        file="PREVIEW/item.blend",
        sha256=sha(b"B"),
        qa=["source_graph", "packed_images", "unmapped_source_textures"],
    )
    p = index(tmp_path, [row])
    (p / "PREVIEW").mkdir()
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
