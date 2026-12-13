"""Portable draft audit checks selection, bytes and original HOLD evidence."""

import pytest

from gametoblend.common import dump
from gametoblend.indexing import source_index
from gametoblend.static_preview import draft_id
from scripts.verify_static_previews import main, selection, verify
from tests.test_static_preview import light_fixture


def test_shards_cover_each_draft_exactly_once_and_reject_incomplete_index():
    entries = []
    for i in range(7):
        original = f"{i:024x}"
        uid = draft_id(original)
        entries.extend([
            {"id": original, "status": "HOLD", "static_preview_id": uid},
            {"id": uid, "status": "SOURCE_PASS", "static_preview": {"source_id": original, "omissions": ["lamp"]}},
        ])
    index = {"entries": entries}
    a, b = selection(index, "1/2"), selection(index, "2/2")
    assert not a.keys() & b.keys() and a | b == selection(index, "1/1")
    assert selection({"entries": entries[::-1]}, "2/2") == b
    for shard in ("0/2", "1/0", "3/2", "8/8", "none"):
        with pytest.raises(ValueError):
            selection(index, shard)
    for rows in (entries[:-1], entries + entries[-1:], entries[1:], []):
        with pytest.raises(ValueError):
            selection({"entries": rows}, "1/1")
    with pytest.raises(ValueError):
        selection(index | {"errors": ["read error"]}, "1/1")


@pytest.mark.parametrize("variant", ["identical", "conflicting", "unlinked"])
def test_selection_rejects_duplicate_index_ids_before_sharding(variant):
    original = "a" * 24
    uid = draft_id(original)
    held = {"id": original, "status": "HOLD", "static_preview_id": uid}
    draft = {"id": uid, "status": "SOURCE_PASS",
             "static_preview": {"source_id": original, "omissions": ["lamp"]}}
    duplicate = held.copy()
    if variant == "conflicting":
        duplicate["status"] = "SOURCE_PASS"
    elif variant == "unlinked":
        duplicate = {"id": original, "status": "INDEXED"}
    for rows in ([duplicate, held, draft], [held, draft, duplicate]):
        with pytest.raises(ValueError, match="Duplicate source index ID"):
            selection({"entries": rows}, "1/1")


def test_audit_produces_verifiable_draft_and_rejects_damaged_thumbnail(tmp_path, required_blender, capsys):
    import json
    from pathlib import Path

    source = light_fixture(tmp_path)
    index = source_index(source, static_preview=True)
    location = tmp_path / "index.json"
    dump(location, index)
    assert main([str(source), "--index", str(location), "--output", str(tmp_path / "out"),
                 "--db", str(tmp_path / "db"), "--permission-note", "synthetic"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["verified_previews"] == result["selected"] == result["original_holds"] == 1
    library = Path(result["library"])
    manifest = json.loads((library / "asset_index.json").read_text())
    pairs = selection(index, "1/1")
    held, draft = manifest["entries"]
    (library / draft["preview"]).write_bytes(b"changed")
    with pytest.raises(ValueError, match="digest"):
        verify(library, manifest, pairs)
    held["status"] = "READY"
    with pytest.raises(ValueError, match="original HOLD"):
        verify(library, manifest, pairs)


def test_draft_build_failure_reports_the_blocker(tmp_path):
    source = "a" * 24
    uid = draft_id(source)
    held = {"id": source, "status": "HOLD", "static_preview_id": uid, "report": "held.json"}
    draft = {"id": uid, "status": "HOLD", "report": "draft.json", "reasons": ["bad geometry"],
             "static_preview": {"source_id": source, "omissions": ["lamp"]}}
    for row in (held, draft):
        dump(tmp_path / row["report"], row)
    result = verify(tmp_path, {"entries": [held, draft]}, {uid: source})
    assert result["verified_previews"] == 0 and result["draft_holds"] == 1
    assert result["failed_drafts"] == [{"id": uid, "reasons": ["bad geometry"]}]
    held["file"] = "READY/not-a-hold.blend"
    dump(tmp_path / held["report"], held)
    with pytest.raises(ValueError, match="original HOLD"):
        verify(tmp_path, {"entries": [held, draft]}, {uid: source})


def test_merge_receipts_checks_disk_hash_evidence_and_original_links():
    from copy import deepcopy

    from scripts.merge_static_preview_receipts import merge_receipts

    digest = "f" * 64
    rows, pairs = [], {}
    for i in range(4):
        o = f"{i:024x}"
        d = draft_id(o)
        pairs[d] = o
        rows.extend([
            {"id": o, "status": "HOLD", "static_preview_id": d},
            {"id": d, "status": "SOURCE_PASS", "static_preview": {"source_id": o, "omissions": ["light"]}},
        ])
    index = {"entries": rows}
    receipts = []
    known_hold = sorted(pairs)[0]
    for part in (1, 2):
        subset = selection(index, f"{part}/2")
        audited = {}
        holds = []
        for d, o in subset.items():
            values = {"source_id": o, "original_report_sha256": digest}
            if d == known_hold:
                values.update(status="HOLD", draft_report_sha256=digest)
                holds.append({"id": d, "reasons": ["precision"]})
            else:
                values.update(status="PREVIEW", sha256=digest, preview_sha256=digest)
            audited[d] = values
        receipts.append(dict(shard=f"{part}/2", revision="r1", toolchain="Blender 5.3 synthetic", source_index_sha256=digest,
                             audited_drafts=audited, original_holds=len(subset), selected=len(subset),
                             draft_holds=len(holds), verified_previews=len(subset)-len(holds), failed_drafts=holds))
    result = merge_receipts(index, digest, receipts[::-1], [known_hold])
    assert result["selected"] == result["original_holds"] == 4
    assert result["verified_previews"] == 3
    assert result["regressions"] == result["held_ids"] == [known_hold]
    for change in (
        lambda r: r.pop(),
        lambda r: r.__setitem__(1, r[0]),
        lambda r: r[1].update(source_index_sha256="a" * 64),
        lambda r: r[1].update(revision="r2"),
        lambda r: r[1].update(toolchain="other"),
        lambda r: r[0].update(toolchain=None),
        lambda r: [item.update(revision=None) for item in r],
        lambda r: r[0]["audited_drafts"][known_hold].update(source_id="a" * 24),
        lambda r: r[0]["audited_drafts"][known_hold].pop("draft_report_sha256"),
        lambda r: r[0]["audited_drafts"].pop(known_hold),
        lambda r: r[0].update(draft_holds=0),
    ):
        bad = deepcopy(receipts)
        change(bad)
        with pytest.raises(ValueError):
            merge_receipts(index, digest, bad)


def test_portable_source_audit_hash_rejects_same_id_changed_input(tmp_path):
    from scripts.verify_static_previews import audited_source_digest

    root1, root2 = tmp_path / "a", tmp_path / "b"
    root1.mkdir()
    root2.mkdir()
    for root in (root1, root2):
        (root / "paint.resS").write_bytes(b"green")
    original = audited_source_digest(root1)
    assert audited_source_digest(root2) == original
    (root2 / "paint.resS").write_bytes(b"other")
    assert audited_source_digest(root2) != original
    (root2 / "paint.resS").write_bytes(b"green")
    (root2 / "nested").mkdir()
    (root2 / "nested" / "paint.resS").write_bytes(b"green")
    assert audited_source_digest(root2) != original


def test_merger_rejects_cross_source_shards_and_marks_legacy():
    from scripts.merge_static_preview_receipts import merge_receipts

    digest = "f" * 64
    rows = []
    for original in ("a" * 24, "b" * 24):
        uid = draft_id(original)
        rows.extend([
            {"id": original, "status": "HOLD", "static_preview_id": uid},
            {"id": uid, "status": "SOURCE_PASS", "static_preview": {"source_id": original, "omissions": ["lamp"]}},
        ])
    index = {"entries": rows}
    receipts = []
    for shard in ("1/2", "2/2"):
        uid, owner = next(iter(selection(index, shard).items()))
        receipts.append(dict(shard=shard, revision="same", toolchain="Blender 5.3 synthetic", source_index_sha256=digest,
                             audited_drafts={uid: dict(status="PREVIEW", source_id=owner, original_report_sha256=digest,
                                                       sha256=digest, preview_sha256=digest)},
                             original_holds=1, selected=1, draft_holds=0, verified_previews=1, failed_drafts=[]))
    assert merge_receipts(index, digest, receipts)["source_content_sha256"] is None
    with pytest.raises(ValueError, match="source content"):
        merge_receipts(index, digest, receipts, expected_source_sha256=digest)
    receipts[0]["source_content_sha256"] = digest
    with pytest.raises(ValueError, match="source content"):
        merge_receipts(index, digest, receipts)
    receipts[1]["source_content_sha256"] = "9" * 64
    with pytest.raises(ValueError, match="source content"):
        merge_receipts(index, digest, receipts)
    receipts[1]["source_content_sha256"] = digest
    assert merge_receipts(index, digest, receipts, expected_source_sha256=digest)["source_content_sha256"] == digest


def merge_fixture():
    digest = "f" * 64
    rows = []
    for original in ("a" * 24, "b" * 24):
        uid = draft_id(original)
        rows.extend([
            {"id": original, "status": "HOLD", "static_preview_id": uid},
            {"id": uid, "status": "SOURCE_PASS", "static_preview": {"source_id": original, "omissions": ["lamp"]}},
        ])
    index = {"entries": rows}
    receipts = []
    for shard in ("1/2", "2/2"):
        uid, owner = next(iter(selection(index, shard).items()))
        receipts.append(dict(shard=shard, revision="r1", toolchain="Blender 5.3 synthetic", source_index_sha256=digest,
                             audited_drafts={uid: dict(status="PREVIEW", source_id=owner, original_report_sha256=digest,
                                                       sha256=digest, preview_sha256=digest)},
                             original_holds=1, selected=1, draft_holds=0, verified_previews=1, failed_drafts=[]))
    return index, digest, receipts


def test_merger_reports_publication_modes_and_can_require_fresh_shards():
    from scripts.merge_static_preview_receipts import merge_receipts

    index, digest, receipts = merge_fixture()
    assert merge_receipts(index, digest, receipts)["publication_modes"] == {"unrecorded": 2}
    receipts[0]["publication"], receipts[1]["publication"] = "fresh", "reused"
    assert merge_receipts(index, digest, receipts)["publication_modes"] == {"fresh": 1, "reused": 1}
    with pytest.raises(ValueError, match="fresh rebuild"):
        merge_receipts(index, digest, receipts, require_fresh=True)
    receipts[1]["publication"] = "fresh"
    assert merge_receipts(index, digest, receipts, require_fresh=True)["publication_modes"] == {"fresh": 2}
    receipts[1]["publication"] = "cached"
    with pytest.raises(ValueError, match="publication mode"):
        merge_receipts(index, digest, receipts)


def test_merger_pins_the_converter_revision():
    from scripts.merge_static_preview_receipts import merge_receipts

    index, digest, receipts = merge_fixture()
    assert merge_receipts(index, digest, receipts, expected_revision="r1")["revision"] == "r1"
    with pytest.raises(ValueError, match="trusted revision"):
        merge_receipts(index, digest, receipts, expected_revision="r0")
    bound = index | {"index_schema": "gametoblend-source-index-v1", "revision": "r0"}
    with pytest.raises(ValueError, match="source index revision"):
        merge_receipts(bound, digest, receipts)
    assert merge_receipts(bound | {"revision": "r1"}, digest, receipts)["revision"] == "r1"
