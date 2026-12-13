"""A static draft audit binds its full index to classified inputs, not the machine path."""

import json
from hashlib import sha256

import pytest

from gametoblend import cache, indexing, unity
from gametoblend.analyzer import analyze
from gametoblend.common import data_hash, dump
from scripts import verify_static_previews as audit
from tests.test_static_preview import light_fixture


@pytest.fixture
def sample(tmp_path, monkeypatch):
    """Use a real, test-authored serialized fixture without starting a child worker."""
    source = tmp_path / "source"
    source.mkdir()
    light_fixture(source)
    (source / "paint.resS").write_bytes(b"green")
    calls = []

    def extract(root, probe, external, only, timeout, material_preview, **options):
        assert root == source and external is None
        stage = tmp_path / f"stage-{len(calls)}"
        stage.mkdir()
        calls.append(stage)
        return unity.extract(root, stage, probe["files"], only, probe["selected_file"],
                             index_only=True, material_preview=material_preview, **options)

    monkeypatch.setattr(indexing, "_extract_index", extract)
    return source


def test_key_vectors_and_classified_only_scope(tmp_path):
    # Frozen byte vectors from source_fingerprint before source-index v1.
    (tmp_path / "paint.resS").write_bytes(b"green")
    (tmp_path / "paint.manifest").write_text("unclassified", encoding="utf-8")
    probe = analyze(tmp_path)[2]
    args = "/portable-test-root", tmp_path, probe, ["revision", "test decoder"]
    expected = "5fa856dff361f8871b0775e09c65e5a02ade3f27afbf3f7d9ac19787b97eaa8a"
    portable = "5c63e45a7388bc52cbd8fa9d0ef9642e9bfa8c2e5e907cdc6a7788be755a5740"
    assert cache.source_fingerprint(*args) == expected
    assert cache.source_fingerprints(*args) == (expected, portable)
    assert audit.audited_source_digest(tmp_path) == portable


def test_existing_key_and_portable_digest_share_one_classified_read(sample, monkeypatch):
    source, root, probe = analyze(sample)
    context = ["revision", "test decoder"]
    files = [(kind, name, sha256((root / name).read_bytes()).hexdigest())
             for kind, names in sorted(probe["files"].items()) for name in names]
    expected = data_hash([str(source), None, context, files])
    portable = data_hash(["portable-source-audit", None, ["static-preview-source-v1"], files])
    assert cache.source_fingerprint(source, root, probe, context) == expected
    reads = []
    original = cache.file_hash

    def counted(path):
        reads.append(path)
        return original(path)

    monkeypatch.setattr(cache, "file_hash", counted)
    assert cache.source_fingerprints(source, root, probe, context) == (expected, portable)
    assert reads == [root / name for _, name, _ in files]


def test_index_binds_bytes_and_records_scope_on_cold_and_warm_cache(sample, tmp_path):
    options = dict(cache_db=tmp_path / "index.db", static_preview=True)
    cold = indexing.source_index(sample, **options)
    warm = indexing.source_index(sample, **options)
    assert not cold["cache_hit"] and warm["cache_hit"]
    assert cold["source_content_sha256"] == warm["source_content_sha256"] == audit.audited_source_digest(sample)
    assert cold["revision"] == indexing.revision()
    assert cold["toolchain"] == indexing._toolchain_description("index")
    assert cold["index_schema"] == "gametoblend-source-index-v1"
    assert cold["index_options"] == warm["index_options"] == {
        "only": None, "owners": None, "selected_file": None, "material_preview": False,
        "static_preview": True, "external_source_files": False, "category_overrides_sha256": data_hash({}),
    }
    filtered = indexing.source_index(sample, only="Panel", **options)
    assert filtered["index_options"]["only"] == "Panel"
    assert filtered["source_content_sha256"] == cold["source_content_sha256"]
    owner = indexing.source_index(sample, owners="Panel", **options)
    assert owner["cache_hit"] and owner["index_options"]["owners"] == "Panel"
    single = indexing.source_index(sample / "panel.assets", static_preview=True)
    assert single["index_options"]["selected_file"] == "panel.assets"
    assert single["source_content_sha256"] != cold["source_content_sha256"]


def test_changed_inventory_returns_an_unusable_index_and_skips_cache(sample, tmp_path, monkeypatch):
    extract = indexing._extract_index
    added = sample / "new.resS"

    def with_new_resource(*args, **kwargs):
        result = extract(*args, **kwargs)
        added.write_bytes(b"new")
        return result

    monkeypatch.setattr(indexing, "_extract_index", with_new_resource)
    index = indexing.source_index(sample, static_preview=True, cache_db=tmp_path / "index.db")
    assert index["source_content_sha256"] is None and not index["cache_hit"]
    assert not index["entries"] and "changed" in index["errors"][-1]["reason"]
    with pytest.raises(ValueError, match="Source indexing failed"):
        audit.selection(index, "1/1")


def audit_args(source, root, index):
    path = root / "index.json"
    dump(path, index)
    return [str(source), "--index", str(path), "--db", str(root / "history.sqlite"),
            "--output", str(root / "out"), "--permission-note", "synthetic"]


@pytest.mark.parametrize("change", ["bytes", "revision", "toolchain", "filter"])
def test_mismatched_or_filtered_index_stops_before_conversion(sample, tmp_path, monkeypatch, capsys, change):
    index = indexing.source_index(sample, only="Panel" if change == "filter" else None, static_preview=True)
    if change == "bytes":
        (sample / "paint.resS").write_bytes(b"other")
    elif change in ("revision", "toolchain"):
        index[change] = "prior run"
    monkeypatch.setattr(audit, "run", lambda *_a, **_k: pytest.fail("must stop before conversion"))
    assert audit.main(audit_args(sample, tmp_path, index)) == 1
    output = capsys.readouterr()
    assert not output.out and "index" in output.err.lower()


@pytest.mark.parametrize(("legacy", "binding"), [(False, "matched"), (True, "legacy_unbound")])
def test_receipt_distinguishes_source_bound_and_legacy_indices(sample, tmp_path, monkeypatch, capsys, legacy, binding):
    index = indexing.source_index(sample, static_preview=True)
    if legacy:
        index = {"entries": index["entries"], "errors": []}
    directory = tmp_path / "reports"
    directory.mkdir()

    def run(*args, **kwargs):
        held, draft = [dict(row) for row in index["entries"] if row["source"]["class"] == "GameObject"]
        held.update(report="original.json")
        draft.update(status="HOLD", report="draft.json", reasons=["synthetic geometry"])
        for row in (held, draft):
            dump(directory / row["report"], row)
        return directory, {"entries": [held, draft], "revision": indexing.revision(), "toolchain": "fixture"}

    monkeypatch.setattr(audit, "run", run)
    assert audit.main(audit_args(sample, tmp_path, index)) == 2
    result = json.loads(capsys.readouterr().out)
    assert result["source_index_binding"] == binding
    assert result["source_content_sha256"] == audit.audited_source_digest(sample)
    assert result["source_index_schema"] == index.get("index_schema")
    assert result["source_index_revision"] == index.get("revision")
    assert result["source_index_toolchain"] == index.get("toolchain")
    assert result["draft_holds"] == result["original_holds"] == 1
    assert result["publication"] == "fresh"


def test_receipt_marks_a_reused_publication(sample, tmp_path, monkeypatch, capsys):
    index = indexing.source_index(sample, static_preview=True)
    library = tmp_path / "out" / "source" / "20261213T000000Z-0123abcd"
    library.mkdir(parents=True)

    def run(*args, **kwargs):
        held, draft = [dict(row) for row in index["entries"] if row["source"]["class"] == "GameObject"]
        held.update(report="original.json")
        draft.update(status="HOLD", report="draft.json", reasons=["synthetic geometry"])
        for row in (held, draft):
            dump(library / row["report"], row)
        return library, {"entries": [held, draft], "revision": indexing.revision(), "toolchain": "fixture"}

    monkeypatch.setattr(audit, "run", run)
    assert audit.main(audit_args(sample, tmp_path, index)) == 2
    assert json.loads(capsys.readouterr().out)["publication"] == "reused"
