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
