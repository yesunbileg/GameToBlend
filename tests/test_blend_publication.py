import shutil
from pathlib import Path

import pytest

from gametoblend.common import file_hash, read
from gametoblend.pipeline import install_outputs


@pytest.fixture
def candidate(tmp_path):
    stage = tmp_path / "stage"
    stage.mkdir()
    blend = stage / "asset.blend"
    png = stage / "sheet.png"
    blend.write_bytes(b"complete verified Blender candidate")
    png.write_bytes(b"complete verified preview candidate")
    library = tmp_path / "private-building-library"
    for name in ("Objects", "PREVIEW", "previews", "HOLD"):
        (library / name).mkdir(parents=True)
    entry = {"id": "123456789abc0", "name": "Lamp", "category": "Objects", "status": "READY",
             "candidate": blend.name, "candidate_preview": png.name,
             "candidate_hashes": {"blend": file_hash(blend), "preview": file_hash(png)}}
    return stage, library, entry


@pytest.mark.parametrize("bad", ["asset.blend", "sheet.png"])
def test_silent_short_copy_cannot_publish_blend_or_thumbnail(candidate, monkeypatch, bad):
    stage, library, entry = candidate
    original = shutil.copyfile

    def copy(src, dest):
        if src.name == bad:
            Path(dest).write_bytes(b"partial")
        else:
            original(src, dest)

    monkeypatch.setattr("gametoblend.pipeline.shutil.copyfile", copy)
    install_outputs([entry], library, stage)

    assert entry["status"] == "HOLD"
    assert "SHA-256" in " ".join(entry["reasons"])
    assert not list((library / "Objects").iterdir())
    assert not list((library / "previews").iterdir())
    assert read(library / entry["report"]) == entry


def test_post_validation_source_change_is_rejected(candidate):
    stage, library, entry = candidate
    (stage / entry["candidate"]).write_bytes(b"changed after worker validated it")
    install_outputs([entry], library, stage)
    assert entry["status"] == "HOLD"
    assert "SHA-256" in " ".join(entry["reasons"])
    assert not list((library / "Objects").iterdir())
    assert not list((library / "previews").iterdir())


def test_valid_pair_publishes_both_checksums(candidate):
    stage, library, entry = candidate
    hashes = entry["candidate_hashes"].copy()
    install_outputs([entry], library, stage)
    assert entry["status"] == "READY"
    assert entry["sha256"] == file_hash(library / entry["file"]) == hashes["blend"]
    assert entry["preview_sha256"] == file_hash(library / entry["preview"]) == hashes["preview"]


def test_preexisting_destination_is_not_destroyed_on_pair_conflict(candidate):
    stage, library, entry = candidate
    existing = library / "previews" / "Lamp [123456789abc].png"
    existing.write_bytes(b"other completed preview")
    install_outputs([entry], library, stage)
    assert entry["status"] == "HOLD"
    assert existing.read_bytes() == b"other completed preview"
    assert not list((library / "Objects").iterdir())


def test_second_link_failure_rolls_back_first_candidate(candidate, monkeypatch):
    stage, library, entry = candidate
    original = Path.hardlink_to

    def hardlink(destination, source):
        if destination.suffix == ".png":
            raise OSError("simulated thumbnail link failure")
        return original(destination, source)

    monkeypatch.setattr(Path, "hardlink_to", hardlink)
    install_outputs([entry], library, stage)

    assert entry["status"] == "HOLD"
    assert "simulated thumbnail link failure" in " ".join(entry["reasons"])
    assert not list((library / "Objects").iterdir())
    assert not list((library / "previews").iterdir())


def test_preview_created_during_copy_is_never_replaced(candidate, monkeypatch):
    stage, library, entry = candidate
    preview = library / "previews" / "Lamp [123456789abc].png"
    existing_bytes = b"another completed preview"
    original = shutil.copyfile

    def copy(source, destination):
        original(source, destination)
        if source.name == "sheet.png":
            preview.write_bytes(existing_bytes)

    monkeypatch.setattr("gametoblend.pipeline.shutil.copyfile", copy)
    install_outputs([entry], library, stage)

    assert entry["status"] == "HOLD"
    assert not list((library / "Objects").iterdir())
    assert list(preview.parent.iterdir()) == [preview]
    assert preview.read_bytes() == existing_bytes


def test_publication_does_not_require_hardlinks_when_atomic_rename_is_supported(candidate, monkeypatch):
    import errno

    stage, library, entry = candidate

    def unavailable(*args, **kwargs):
        raise OSError(errno.EOPNOTSUPP, "simulated output filesystem without hard-link support")

    monkeypatch.setattr(Path, "hardlink_to", unavailable)
    install_outputs([entry], library, stage)
    assert entry["status"] == "READY"
    assert file_hash(library / entry["file"]) == entry["sha256"]
    assert file_hash(library / entry["preview"]) == entry["preview_sha256"]


def test_atomic_rename_fallback_never_overwrites_a_destination(tmp_path, monkeypatch):
    import errno

    from gametoblend.pipeline import publish_no_replace

    source = tmp_path / "verified-copy"
    source.write_bytes(b"new product")
    destination = tmp_path / "already-published"
    destination.write_bytes(b"first product")

    def unavailable(*args, **kwargs):
        raise OSError(errno.EOPNOTSUPP, "simulated output filesystem without hard-link support")

    monkeypatch.setattr(Path, "hardlink_to", unavailable)
    with pytest.raises(FileExistsError):
        publish_no_replace(source, destination)
    assert destination.read_bytes() == b"first product"
    assert source.read_bytes() == b"new product"
