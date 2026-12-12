from pathlib import Path

from gametoblend import pipeline
from gametoblend.indexing import source_index
from tests.fixture import make_fixture


def test_index_cache_is_invalidated_by_source_changes(tmp_path):
    source = make_fixture(tmp_path / "input")
    options = {"only": "Survey Beacon", "cache_db": tmp_path / "index.sqlite"}
    cold = source_index(source, **options)
    warm = source_index(source, **options)
    assert not cold["cache_hit"] and warm["cache_hit"]
    assert cold["entries"] == warm["entries"]
    with (source / "beacons.bundle").open("ab") as file:
        file.write(b"x")
    assert not source_index(source, **options)["cache_hit"]


def test_verified_reuse_checks_pair_hashes_and_source(tmp_path, monkeypatch):
    source = make_fixture(tmp_path / "input")
    args = source, tmp_path / "out", tmp_path / "history.sqlite", "test inputs"
    path, report = pipeline.run(*args, only="Survey Beacon")
    assert report["summary"]["READY"] == 1
    original = pipeline.compile_assets
    calls = []

    def observe(*args, **kwargs):
        calls.append(1)
        return original(*args, **kwargs)

    monkeypatch.setattr(pipeline, "compile_assets", observe)
    same, same_report = pipeline.run(*args, only="Survey Beacon")
    assert path == same and same_report == report and not calls
    artifact = path / report["entries"][0]["file"]
    artifact.write_bytes(b"creator's changed bytes")
    rebuilt, _ = pipeline.run(*args, only="Survey Beacon")
    assert path != rebuilt and calls == [1] and artifact.read_bytes() == b"creator's changed bytes"
    forced, _ = pipeline.run(*args, only="Survey Beacon", rebuild=True)
    assert forced != rebuilt and calls == [1, 1]
    assert Path(forced).is_dir()


def test_new_search_reuses_only_verified_scene_exclusions_and_rechecks_changes(tmp_path, monkeypatch):
    from gametoblend import indexing
    from gametoblend.common import read
    from tests.test_streamed_scene_diagnostics import write_scene

    source = make_fixture(tmp_path / "input")
    scene = source / "unrelated.bundle"
    write_scene(scene)
    db = tmp_path / "history.sqlite"
    first = source_index(source, only="Survey Beacon", cache_db=db)
    initial, = first["input_diagnostics"]
    original = indexing.worker
    exclusions = []

    def capture(command, stage, log, **options):
        exclusions.append(read(stage / "input.json").get("scene_exclusions", {}))
        return original(command, stage, log, **options)

    monkeypatch.setattr(indexing, "worker", capture)
    second = source_index(source, only="Calibration Beacon", cache_db=db)
    assert exclusions == [{scene.name: initial["evidence"]}]
    assert not second["cache_hit"] and second["input_diagnostics"] == [initial]
    write_scene(scene, marked=False)
    third = source_index(source, only="Survey Beacon", cache_db=db)
    assert not third["cache_hit"] and not exclusions[-1]
    assert not third.get("input_diagnostics") and "999" in third["errors"][0]["reason"]


def test_changed_file_inventory_during_index_never_becomes_a_cache_hit(tmp_path, monkeypatch):
    from gametoblend import indexing

    source = make_fixture(tmp_path / "input")
    extra = source / "new.resS"
    db = tmp_path / "reuse.sqlite"
    original = indexing.worker

    def add_dependency(*args, **kwargs):
        code = original(*args, **kwargs)
        extra.write_bytes(b"new input")
        return code

    monkeypatch.setattr(indexing, "worker", add_dependency)
    assert not source_index(source, only="Survey Beacon", cache_db=db)["cache_hit"]
    extra.unlink()
    monkeypatch.setattr(indexing, "worker", original)
    assert not source_index(source, only="Survey Beacon", cache_db=db)["cache_hit"]


def test_corrupt_cache_exclusions_are_not_used(tmp_path):
    from gametoblend.cache import remember_scenes, scene_options, SCENE_CODE
    from gametoblend.learning import Experience

    store = Experience(tmp_path / "reuse.sqlite")
    record = {"source": "scene", "code": SCENE_CODE, "evidence": [
        {"container_chain": ["part"], "field": "m_IsStreamedSceneAssetBundle", "value": True},
    ]}
    remember_scenes(store, "source", {"input_diagnostics": [record]})
    assert scene_options(store, "source")["scene_exclusions"]["scene"] == record["evidence"]
    receipt = store.cached("scene-exclusions", "source")
    receipt["flags"]["other.bundle"] = record["evidence"]
    store.remember("scene-exclusions", "source", receipt)
    assert not scene_options(store, "source")
