"""A conversion publishes only outputs bound to one unchanged source snapshot."""
import os

import pytest

from gametoblend import pipeline
from gametoblend.cache import companion_fingerprint
from gametoblend.common import dump, read
from gametoblend.extract_worker import extract_inputs
from scripts.verify_static_previews import audited_source_digest
from tests.fixture import make_fixture
from tests.test_unitypackage import pack

NOTE = "Synthetic fixture"


def offline_pipeline(monkeypatch, change):
    """Run the real extraction in-process, apply `change`, and skip Blender."""
    monkeypatch.setattr(pipeline, "check_isolation", lambda *args, **kwargs: None)

    def unavailable():
        raise RuntimeError("Blender is not part of this test")

    def extract_fixture(command, stage, log, *, source, extras, timeout):
        assert command[-2].name == "extract_worker.py"
        dump(stage / "extraction.json", extract_inputs(source, stage, read(stage / "input.json")))
        change()
        return 0

    monkeypatch.setattr(pipeline, "toolchain", unavailable)
    monkeypatch.setattr(pipeline, "worker", extract_fixture)


def test_unchanged_source_publishes_its_content_digest(tmp_path, monkeypatch):
    source = make_fixture(tmp_path / "input")
    offline_pipeline(monkeypatch, lambda: None)
    final, index = pipeline.run(source, tmp_path / "out", tmp_path / "history.db", NOTE)
    assert index["source_content_sha256"] == audited_source_digest(source)
    assert read(final / "asset_index.json")["source_content_sha256"] == index["source_content_sha256"]


@pytest.mark.parametrize("mutation", ["same-size-bytes", "added-input"])
def test_source_change_during_conversion_publishes_nothing(tmp_path, monkeypatch, mutation):
    source = make_fixture(tmp_path / "input")
    bundle = source / "beacons.bundle"
    original = bundle.read_bytes()

    def change():
        if mutation == "added-input":
            (source / "late.bundle").write_bytes(original)
            return
        before = bundle.stat()
        bundle.write_bytes(original[:-1] + bytes([original[-1] ^ 1]))
        os.utime(bundle, ns=(before.st_atime_ns, before.st_mtime_ns))

    offline_pipeline(monkeypatch, change)
    with pytest.raises(RuntimeError, match="Nothing was published"):
        pipeline.run(source, tmp_path / "out", tmp_path / "history.db", NOTE)
    assert not any((tmp_path / "out" / "input").iterdir())


def test_companion_source_files_change_during_conversion_publishes_nothing(tmp_path, monkeypatch):
    companion = tmp_path / "SourceFiles"
    companion.mkdir()
    (companion / "notes.txt").write_text("companion", encoding="utf-8")
    archive = pack(tmp_path / "Trial.unitypackage", include_list=False)
    offline_pipeline(monkeypatch, lambda: (companion / "late.fbx").write_bytes(b"late"))
    with pytest.raises(RuntimeError, match="Nothing was published"):
        pipeline.run(archive, tmp_path / "out", tmp_path / "history.db", NOTE, source_files=companion)
    assert not any((tmp_path / "out" / "Trial").iterdir())


def test_companion_fingerprint_tracks_bytes_and_layout_but_not_link_targets(tmp_path):
    folder = tmp_path / "SourceFiles"
    (folder / "Models").mkdir(parents=True)
    model = folder / "Models" / "panel.fbx"
    model.write_bytes(b"abc")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "other.fbx").write_bytes(b"x")
    first = companion_fingerprint(folder)
    assert companion_fingerprint(folder) == first

    before = model.stat()
    model.write_bytes(b"abd")
    os.utime(model, ns=(before.st_atime_ns, before.st_mtime_ns))
    changed = companion_fingerprint(folder)
    assert changed != first

    model.rename(folder / "panel.fbx")
    moved = companion_fingerprint(folder)
    assert moved != changed

    (folder / "linked").symlink_to(outside, target_is_directory=True)
    linked = companion_fingerprint(folder)
    assert linked != moved
    (outside / "other.fbx").write_bytes(b"y")
    assert companion_fingerprint(folder) == linked
